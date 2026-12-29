import os

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from main import app
from app.api.v1.endpoints import video as video_api
from app.core.config import settings

client = TestClient(app)


def _make_test_video(path, fps=5.0, frames=20, size=(32, 32)):
    writer = cv2.VideoWriter(
        str(path),
        cv2.VideoWriter_fourcc(*"MJPG"),
        fps,
        size,
    )
    assert writer.isOpened(), "OpenCV test video writer could not be opened"
    frame = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    for _ in range(frames):
        writer.write(frame)
    writer.release()
    return path


def test_sanitize_filename():
    assert video_api.sanitize_filename("../../etc/passwd.mp4") == "passwd.mp4"
    assert video_api.sanitize_filename("my match (final)!.MP4") == "my_match_final.mp4"
    assert video_api.sanitize_filename("...") == "video"


def test_upload_rejects_non_video_content_with_video_extension():
    files = {"file": ("fake.mp4", b"this is not a video", "video/mp4")}
    response = client.post("/api/v1/video/upload", files=files)
    assert response.status_code == 400
    assert "not a readable video" in response.json()["detail"].lower()


def test_upload_rejects_empty_file():
    files = {"file": ("empty.mp4", b"", "video/mp4")}
    response = client.post("/api/v1/video/upload", files=files)
    assert response.status_code == 400
    assert "empty" in response.json()["detail"].lower()


def test_upload_rejects_oversized_file_and_cleans_up(monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 1)
    before = set(os.listdir(settings.UPLOAD_DIR))
    files = {"file": ("big.mp4", b"x" * (1024 * 1024 + 16), "video/mp4")}
    response = client.post("/api/v1/video/upload", files=files)
    assert response.status_code == 413
    assert "too large" in response.json()["detail"].lower()
    after = set(os.listdir(settings.UPLOAD_DIR))
    assert after == before


def test_upload_rejects_video_over_duration_cap(monkeypatch, tmp_path):
    video_path = _make_test_video(tmp_path / "long.avi", fps=5.0, frames=20)
    monkeypatch.setattr(settings, "MAX_VIDEO_DURATION_SECONDS", 1)
    before = set(os.listdir(settings.UPLOAD_DIR))
    with open(video_path, "rb") as f:
        payload = f.read()
    files = {"file": ("long.avi", payload, "video/x-msvideo")}
    response = client.post("/api/v1/video/upload", files=files)
    assert response.status_code == 400
    assert "too long" in response.json()["detail"].lower()
    after = set(os.listdir(settings.UPLOAD_DIR))
    assert after == before


def test_upload_streams_sanitizes_and_uses_configured_stride(monkeypatch, tmp_path):
    made = []

    def fake_job(video_id, file_path, max_frames=None, process_every_n=None):
        made.append((video_id, file_path, max_frames, process_every_n))

    monkeypatch.setattr(video_api, "run_video_pipeline_job", fake_job)
    video_path = _make_test_video(tmp_path / "clip.avi", fps=5.0, frames=5)
    with open(video_path, "rb") as f:
        payload = f.read()

    files = {"file": ("..\\..\\evil name<script>.avi", payload, "video/x-msvideo")}
    response = client.post(
        "/api/v1/video/upload?process_every_n=3&max_frames=4",
        files=files,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["filename"] == "evil_name_script.avi"
    assert data["file_size_bytes"] == len(payload)

    video_id = data["video_id"]
    try:
        assert len(made) == 1
        assert made[0][0] == video_id
        assert made[0][2] == 4
        assert made[0][3] == 3
        stored = made[0][1]
        assert os.path.basename(stored) == f"{video_id}_evil_name_script.avi"
        assert os.path.exists(stored)
        assert os.path.getsize(stored) == len(payload)
    finally:
        video_api.processing_jobs.pop(video_id, None)
        if made:
            stored = made[0][1]
            if os.path.exists(stored):
                os.remove(stored)
