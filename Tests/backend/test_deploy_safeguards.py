import os

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from main import app
from app.api.v1.endpoints import video as video_api
from app.core import config as config_module
from app.core.config import settings
from app.services import video_analysis_service as vas

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    with video_api._rate_limit_lock:
        video_api._rate_limit_events.clear()
    yield
    with video_api._rate_limit_lock:
        video_api._rate_limit_events.clear()


def _video_bytes(tmp_path, fps=5.0, frames=5, size=(32, 32)):
    path = tmp_path / "clip.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, size)
    assert writer.isOpened()
    frame = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    for _ in range(frames):
        writer.write(frame)
    writer.release()
    return path.read_bytes()


def _upload(payload):
    files = {"file": ("clip.avi", payload, "video/x-msvideo")}
    return client.post("/api/v1/video/upload?max_frames=1&process_every_n=3", files=files)


def _cleanup_jobs(job_ids):
    for video_id in job_ids:
        job = video_api.processing_jobs.pop(video_id, None)
        if job and job.get("file_path") and os.path.exists(job["file_path"]):
            os.remove(job["file_path"])


def test_cors_origins_are_env_driven(monkeypatch):
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://footvision.vercel.app/")
    monkeypatch.setenv(
        "BACKEND_CORS_ORIGINS",
        "https://footvision.vercel.app,https://footvision-preview.vercel.app/",
    )
    origins = config_module._load_cors_origins()
    assert origins == [
        "https://footvision.vercel.app",
        "https://footvision-preview.vercel.app",
    ]

    monkeypatch.delenv("FRONTEND_ORIGIN")
    monkeypatch.delenv("BACKEND_CORS_ORIGINS")
    assert "http://localhost:3000" in config_module._load_cors_origins()


def test_public_demo_defaults():
    assert settings.MAX_UPLOAD_SIZE_MB == 20
    assert settings.MAX_VIDEO_DURATION_SECONDS == 30
    assert settings.DEFAULT_FRAME_STRIDE == 3
    assert settings.JOB_TIMEOUT_SECONDS == 180
    assert settings.RATE_LIMIT_MAX_REQUESTS == 5
    assert settings.RATE_LIMIT_WINDOW_SECONDS == 600


def test_invalid_uploads_do_not_consume_rate_limit(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "RATE_LIMIT_MAX_REQUESTS", 1)
    monkeypatch.setattr(settings, "RATE_LIMIT_WINDOW_SECONDS", 60)
    made = []

    def fake_completed_job(video_id, file_path, max_frames=None, process_every_n=None):
        made.append(video_id)
        video_api.processing_jobs[video_id]["status"] = "completed"

    monkeypatch.setattr(video_api, "run_video_pipeline_job", fake_completed_job)
    bad = client.post(
        "/api/v1/video/upload",
        files={"file": ("fake.mp4", b"not a video", "video/mp4")},
    )
    assert bad.status_code == 400

    payload = _video_bytes(tmp_path)
    try:
        good = _upload(payload)
        assert good.status_code == 200
    finally:
        _cleanup_jobs(made)


def test_rate_limit_blocks_excess_accepted_uploads(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "RATE_LIMIT_MAX_REQUESTS", 2)
    monkeypatch.setattr(settings, "RATE_LIMIT_WINDOW_SECONDS", 60)

    def fake_completed_job(video_id, file_path, max_frames=None, process_every_n=None):
        video_api.processing_jobs[video_id]["status"] = "completed"

    monkeypatch.setattr(video_api, "run_video_pipeline_job", fake_completed_job)
    payload = _video_bytes(tmp_path)
    made = []
    try:
        for _ in range(2):
            response = _upload(payload)
            assert response.status_code == 200
            made.append(response.json()["video_id"])
        blocked = _upload(payload)
        assert blocked.status_code == 429
        assert "rate limit" in blocked.json()["detail"].lower()
        assert int(blocked.headers["Retry-After"]) >= 1
    finally:
        _cleanup_jobs(made)


def test_busy_guard_rejects_second_active_job(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "RATE_LIMIT_MAX_REQUESTS", 5)
    monkeypatch.setattr(settings, "RATE_LIMIT_WINDOW_SECONDS", 600)

    def fake_pending_job(video_id, file_path, max_frames=None, process_every_n=None):
        # Leave the job in "uploaded" to simulate a clip still being processed.
        pass

    monkeypatch.setattr(video_api, "run_video_pipeline_job", fake_pending_job)
    payload = _video_bytes(tmp_path)
    made = []
    try:
        first = _upload(payload)
        assert first.status_code == 200
        made.append(first.json()["video_id"])

        before = set(os.listdir(settings.UPLOAD_DIR))
        second = _upload(payload)
        assert second.status_code == 429
        assert "busy" in second.json()["detail"].lower()
        assert second.headers["Retry-After"] == "30"
        assert set(os.listdir(settings.UPLOAD_DIR)) == before
    finally:
        _cleanup_jobs(made)


def test_job_timeout_is_passed_and_marks_job_failed(monkeypatch):
    class TimeoutPipeline:
        process_every_n = 3

        def process_video(self, **kwargs):
            assert kwargs["timeout_seconds"] == settings.JOB_TIMEOUT_SECONDS
            raise TimeoutError("Video processing exceeded the 180-second job timeout.")

    monkeypatch.setattr(settings, "JOB_TIMEOUT_SECONDS", 180)
    monkeypatch.setattr(video_api, "get_pipeline", lambda: TimeoutPipeline())
    video_id = "timeout-test-job"
    video_api.processing_jobs[video_id] = {
        "video_id": video_id,
        "filename": "clip.mp4",
        "status": "uploaded",
        "file_path": "missing.mp4",
    }
    try:
        video_api.run_video_pipeline_job(video_id, "missing.mp4")
        job = video_api.processing_jobs[video_id]
        assert job["status"] == "failed"
        assert "timeout" in job["error_message"].lower()
        assert job["current_stage"] == "Timed Out"
    finally:
        video_api.processing_jobs.pop(video_id, None)


def test_pipeline_cooperative_timeout_cleans_partial_output(monkeypatch, tmp_path):
    class DummyComponent:
        def __init__(self, *args, **kwargs):
            self.polygon = None
            self.centroid_a = None
            self.centroid_b = None

        def filter(self, tracks, **kwargs):
            return tracks

    monkeypatch.setattr(vas, "PitchFilter", DummyComponent)
    monkeypatch.setattr(vas, "TeamClassifier", DummyComponent)
    monkeypatch.setattr(vas, "RefereeDetector", DummyComponent)
    monkeypatch.setattr(vas, "BallTracker", DummyComponent)
    monkeypatch.setattr(vas, "VideoAnnotator", DummyComponent)

    input_path = tmp_path / "tiny.avi"
    writer = cv2.VideoWriter(
        str(input_path), cv2.VideoWriter_fourcc(*"MJPG"), 5.0, (32, 32)
    )
    assert writer.isOpened()
    writer.write(np.zeros((32, 32, 3), dtype=np.uint8))
    writer.release()

    pipeline = object.__new__(vas.VideoAnalysisPipeline)
    pipeline.model = None
    pipeline.process_every_n = 1
    pipeline.conf_thresh = 0.4
    pipeline.iou_thresh = 0.45
    pipeline.polygon_path = str(tmp_path / "unused_polygon.json")

    output_path = tmp_path / "annotated_timeout.mp4"
    telemetry_path = tmp_path / "tracking_timeout.json"
    with pytest.raises(TimeoutError, match="timeout"):
        pipeline.process_video(
            video_id="timeout-unit",
            input_path=str(input_path),
            output_video_path=str(output_path),
            output_telemetry_path=str(telemetry_path),
            timeout_seconds=0,
        )
    assert not output_path.exists()
    assert not telemetry_path.exists()
