from pathlib import Path
from time import monotonic

import cv2
import numpy as np
import pytest
import torch

from app.api.v1.endpoints import video as video_api
from app.core import config as config_module
from app.core.config import settings
from app.services import video_analysis_service as vas

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_render_blueprint_matches_free_cpu_contract():
    render_yaml = (PROJECT_ROOT / "render.yaml").read_text(encoding="utf-8")

    assert "type: web" in render_yaml
    assert "runtime: python" in render_yaml
    assert "plan: free" in render_yaml
    assert "rootDir: BackEnd" in render_yaml
    assert "pip install -r requirements-deploy.txt" in render_yaml
    assert "python ../AI/models/setup_model.py" in render_yaml
    assert "uvicorn main:app --host 0.0.0.0 --port $PORT --workers 1" in render_yaml
    assert "healthCheckPath: /api/v1/health" in render_yaml
    assert "FRONTEND_ORIGIN" in render_yaml
    assert "sync: false" in render_yaml
    assert 'MAX_UPLOAD_SIZE_MB\n        value: "20"' in render_yaml
    assert 'MAX_VIDEO_DURATION_SECONDS\n        value: "30"' in render_yaml
    assert 'FRAME_STRIDE\n        value: "3"' in render_yaml
    assert 'TORCH_NUM_THREADS\n        value: "1"' in render_yaml
    assert 'OPENCV_NUM_THREADS\n        value: "1"' in render_yaml
    assert 'YOLO_IMG_SIZE\n        value: "480"' in render_yaml


def test_low_ram_defaults_and_img_size_clamp(monkeypatch):
    import main  # noqa: F401

    assert settings.TORCH_NUM_THREADS == 1
    assert settings.OPENCV_NUM_THREADS == 1
    assert settings.YOLO_IMG_SIZE == 640
    assert settings.JOB_RETENTION_SECONDS == 1800
    assert settings.MAX_STORED_JOBS == 8
    vas.configure_torch_runtime()
    assert torch.get_num_threads() == 1

    monkeypatch.setenv("YOLO_IMG_SIZE", "9999")
    assert config_module._env_clamped_int("YOLO_IMG_SIZE", 640, 320, 640) == 640
    monkeypatch.setenv("YOLO_IMG_SIZE", "1")
    assert config_module._env_clamped_int("YOLO_IMG_SIZE", 640, 320, 640) == 320
    monkeypatch.setenv("YOLO_IMG_SIZE", "not-a-number")
    assert config_module._env_clamped_int("YOLO_IMG_SIZE", 640, 320, 640) == 640
    monkeypatch.setenv("YOLO_IMG_SIZE", "480")
    assert config_module._env_clamped_int("YOLO_IMG_SIZE", 640, 320, 640) == 480


@pytest.mark.parametrize(
    ("requested", "expected"),
    [(1, 320), (480, 480), (640, 640), (9999, 640)],
)
def test_pipeline_clamps_img_size_and_sets_opencv_threads(monkeypatch, tmp_path, requested, expected):
    model_path = tmp_path / "fake.pt"
    model_path.write_bytes(b"fake")
    calls = {}

    class FakeYOLO:
        def __init__(self, path):
            calls["model_path"] = path

    monkeypatch.setattr(vas, "YOLO", FakeYOLO)
    monkeypatch.setattr(vas.cv2, "setNumThreads", lambda value: calls.setdefault("cv2_threads", value))
    monkeypatch.setattr(settings, "OPENCV_NUM_THREADS", 1)

    pipeline = vas.VideoAnalysisPipeline(model_path=str(model_path), img_size=requested)

    assert pipeline.img_size == expected
    assert calls["cv2_threads"] == 1


def test_pipeline_passes_configured_img_size_and_cpu_device(monkeypatch, tmp_path):
    class DummyComponent:
        def __init__(self, *args, **kwargs):
            self.polygon = None
            self.centroid_a = None
            self.centroid_b = None
            self.confirmed_referee_id = None

        def filter(self, tracks, **kwargs):
            return tracks

        def identify_referees(self, **kwargs):
            return {}

        def update_and_classify(self, frame, track_id, xyxy, is_referee=False):
            return {"team": "Team A", "label": "Team A", "confidence": 0.9, "color_code": "blue", "is_gk": False}

        def enforce_team_and_gk_constraints(self, tracks, **kwargs):
            return tracks

        def update(self, **kwargs):
            return {"detected": False}

        def annotate_frame(self, **kwargs):
            return kwargs["frame"]

    captured = {}

    class FakeModel:
        def track(self, **kwargs):
            captured.update(kwargs)
            return []

    monkeypatch.setattr(vas, "PitchFilter", DummyComponent)
    monkeypatch.setattr(vas, "TeamClassifier", DummyComponent)
    monkeypatch.setattr(vas, "RefereeDetector", DummyComponent)
    monkeypatch.setattr(vas, "BallTracker", DummyComponent)
    monkeypatch.setattr(vas, "VideoAnnotator", DummyComponent)

    input_path = tmp_path / "tiny.avi"
    writer = cv2.VideoWriter(str(input_path), cv2.VideoWriter_fourcc(*"MJPG"), 5.0, (32, 32))
    assert writer.isOpened()
    for _ in range(2):
        writer.write(np.zeros((32, 32, 3), dtype=np.uint8))
    writer.release()

    pipeline = object.__new__(vas.VideoAnalysisPipeline)
    pipeline.model = FakeModel()
    pipeline.process_every_n = 1
    pipeline.conf_thresh = 0.4
    pipeline.iou_thresh = 0.45
    pipeline.polygon_path = str(tmp_path / "unused_polygon.json")
    pipeline.img_size = 480

    summary = pipeline.process_video(
        video_id="img-size-unit",
        input_path=str(input_path),
        output_video_path=str(tmp_path / "annotated_out.mp4"),
        output_telemetry_path=str(tmp_path / "tracking_out.json"),
    )

    assert summary["processed_frames"] == 2
    assert captured["imgsz"] == 480
    assert captured["device"] == "cpu"
    assert captured["tracker"] == "bytetrack.yaml"
    assert captured["classes"] == [0, 32]


@pytest.mark.parametrize(
    "error",
    [
        MemoryError("cannot allocate memory"),
        RuntimeError("DefaultCPUAllocator: can't allocate memory"),
        RuntimeError("CUDA out of memory"),
    ],
)
def test_oom_marks_job_failed_with_clear_message_and_cleans_outputs(monkeypatch, tmp_path, error):
    upload_dir = tmp_path / "uploads"
    processed_dir = tmp_path / "processed"
    upload_dir.mkdir()
    processed_dir.mkdir()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(upload_dir))
    monkeypatch.setattr(settings, "PROCESSED_DIR", str(processed_dir))
    jobs = {}
    monkeypatch.setattr(video_api, "processing_jobs", jobs)

    class OomPipeline:
        process_every_n = 3

        def process_video(self, **kwargs):
            raise error

    monkeypatch.setattr(video_api, "get_pipeline", lambda: OomPipeline())

    video_id = "oom-test-job"
    input_path = upload_dir / f"{video_id}_clip.mp4"
    output_path = processed_dir / f"annotated_{video_id}.mp4"
    web_output_path = processed_dir / f"annotated_{video_id}_web.mp4"
    telemetry_path = processed_dir / f"tracking_{video_id}.json"
    for path in (input_path, output_path, web_output_path, telemetry_path):
        path.write_bytes(b"partial")
    jobs[video_id] = {
        "video_id": video_id,
        "filename": "clip.mp4",
        "status": "uploaded",
        "file_path": str(input_path),
        "created_at": monotonic(),
    }

    video_api.run_video_pipeline_job(video_id, str(input_path))

    job = jobs[video_id]
    assert job["status"] == "failed"
    assert job["current_stage"] == "Out of Memory"
    assert "512 MB" in job["error_message"]
    assert "shorter clip" in job["error_message"]
    assert not input_path.exists()
    assert not output_path.exists()
    assert not web_output_path.exists()
    assert not telemetry_path.exists()


def test_finished_job_pruning_removes_old_and_excess_artifacts(monkeypatch, tmp_path):
    upload_dir = tmp_path / "uploads"
    processed_dir = tmp_path / "processed"
    upload_dir.mkdir()
    processed_dir.mkdir()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(upload_dir))
    monkeypatch.setattr(settings, "PROCESSED_DIR", str(processed_dir))
    monkeypatch.setattr(settings, "JOB_RETENTION_SECONDS", 60)
    monkeypatch.setattr(settings, "MAX_STORED_JOBS", 8)

    def make_job(video_id, finished_at):
        input_path = upload_dir / f"{video_id}_clip.mp4"
        output_path = processed_dir / f"annotated_{video_id}.mp4"
        telemetry_path = processed_dir / f"tracking_{video_id}.json"
        for path in (input_path, output_path, telemetry_path):
            path.write_bytes(b"artifact")
        return {
            "video_id": video_id,
            "filename": "clip.mp4",
            "status": "completed",
            "file_path": str(input_path),
            "output_video_path": str(output_path),
            "output_telemetry_path": str(telemetry_path),
            "created_at": finished_at,
            "finished_at": finished_at,
        }, (input_path, output_path, telemetry_path)

    now = monotonic()
    old_id = "old-job"
    old_job, old_paths = make_job(old_id, now - 120)
    recent_id = "recent-job"
    recent_job, recent_paths = make_job(recent_id, now - 5)

    jobs = {}
    monkeypatch.setattr(video_api, "processing_jobs", jobs)
    jobs[old_id] = old_job
    jobs[recent_id] = recent_job

    with video_api._job_state_lock:
        video_api._prune_finished_jobs_locked(now)

    assert old_id not in jobs
    assert recent_id in jobs
    assert all(not path.exists() for path in old_paths)
    assert all(path.exists() for path in recent_paths)

    monkeypatch.setattr(settings, "MAX_STORED_JOBS", 1)
    third_id = "third-job"
    third_job, third_paths = make_job(third_id, now)
    jobs[third_id] = third_job
    with video_api._job_state_lock:
        video_api._prune_finished_jobs_locked(now + 1)

    assert list(jobs) == [third_id]
    assert all(not path.exists() for path in recent_paths)
    assert all(path.exists() for path in third_paths)
