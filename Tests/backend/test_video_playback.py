import cv2
import numpy as np
from fastapi.testclient import TestClient

from main import app
from app.api.v1.endpoints import video as video_api
from app.services import video_analysis_service as vas

client = TestClient(app)


def _make_clip(path, frames=4, fps=5.0, size=(32, 32)):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, size)
    assert writer.isOpened()
    for _ in range(frames):
        writer.write(np.zeros((size[1], size[0], 3), dtype=np.uint8))
    writer.release()


def _install_dummy_pipeline_components(monkeypatch):
    class DummyComponent:
        def __init__(self, *args, **kwargs):
            self.polygon = None
            self.centroid_a = None
            self.centroid_b = None

        def filter(self, tracks, **kwargs):
            return tracks

        def identify_referees(self, **kwargs):
            return {}

        def update_and_classify(self, frame, track_id, xyxy, is_referee=False):
            return {
                "team": "Team A",
                "label": "Team A",
                "confidence": 0.9,
                "color_code": "blue",
                "is_gk": False,
            }

        def enforce_team_and_gk_constraints(self, tracks, **kwargs):
            return tracks

        def update(self, **kwargs):
            return {"detected": False}

        def annotate_frame(self, **kwargs):
            return kwargs["frame"]

    class FakeModel:
        def track(self, **kwargs):
            return []

    monkeypatch.setattr(vas, "PitchFilter", DummyComponent)
    monkeypatch.setattr(vas, "TeamClassifier", DummyComponent)
    monkeypatch.setattr(vas, "RefereeDetector", DummyComponent)
    monkeypatch.setattr(vas, "BallTracker", DummyComponent)
    monkeypatch.setattr(vas, "VideoAnnotator", DummyComponent)
    return FakeModel()


def test_rendered_video_is_h264_yuv420p_faststart(monkeypatch, tmp_path):
    model = _install_dummy_pipeline_components(monkeypatch)
    input_path = tmp_path / "input.avi"
    _make_clip(input_path, frames=4)
    output_path = tmp_path / "annotated_h264.mp4"
    telemetry_path = tmp_path / "tracking_h264.json"

    pipeline = object.__new__(vas.VideoAnalysisPipeline)
    pipeline.model = model
    pipeline.process_every_n = 1
    pipeline.conf_thresh = 0.4
    pipeline.iou_thresh = 0.45
    pipeline.polygon_path = str(tmp_path / "unused_polygon.json")
    pipeline.img_size = 320

    summary = pipeline.process_video(
        video_id="h264-unit",
        input_path=str(input_path),
        output_video_path=str(output_path),
        output_telemetry_path=str(telemetry_path),
        max_frames=3,
    )

    assert output_path.exists()
    assert summary["processed_frames"] == 3
    assert summary["output_codec"] == "h264"
    assert summary["output_pix_fmt"] == "yuv420p"
    assert summary["output_frame_count"] == 3
    assert summary["output_duration_seconds"] > 0
    assert summary["output_faststart"] is True

    metadata = vas._probe_video_metadata(str(output_path))
    assert metadata["codec_name"] == "h264"
    assert metadata["pix_fmt"] == "yuv420p"
    assert metadata["frame_count"] == 3
    assert metadata["duration_seconds"] > 0
    assert metadata["faststart"] is True

    content = output_path.read_bytes()
    moov_pos = content.find(b"moov")
    mdat_pos = content.find(b"mdat")
    assert moov_pos != -1 and mdat_pos != -1
    assert moov_pos < mdat_pos


def test_stream_endpoint_supports_range_and_head(monkeypatch, tmp_path):
    media_path = tmp_path / "annotated_range.mp4"
    payload = bytes(range(256)) * 4
    media_path.write_bytes(payload)
    video_id = "range-unit"
    video_api.processing_jobs[video_id] = {
        "video_id": video_id,
        "filename": "clip.mp4",
        "status": "completed",
        "output_video_path": str(media_path),
    }
    try:
        partial = client.get(
            f"/api/v1/video/stream/{video_id}",
            headers={"Range": "bytes=10-19"},
        )
        assert partial.status_code == 206
        assert partial.headers["accept-ranges"] == "bytes"
        assert partial.headers["content-range"] == f"bytes 10-19/{len(payload)}"
        assert partial.headers["content-length"] == "10"
        assert partial.content == payload[10:20]

        suffix = client.get(
            f"/api/v1/video/stream/{video_id}",
            headers={"Range": "bytes=-16"},
        )
        assert suffix.status_code == 206
        assert suffix.content == payload[-16:]

        head = client.head(
            f"/api/v1/video/stream/{video_id}",
            headers={"Range": "bytes=0-0"},
        )
        assert head.status_code == 206
        assert head.headers["content-range"] == f"bytes 0-0/{len(payload)}"
        assert head.content == b""

        invalid = client.get(
            f"/api/v1/video/stream/{video_id}",
            headers={"Range": f"bytes={len(payload)}-"},
        )
        assert invalid.status_code == 416
        assert invalid.headers["content-range"] == f"bytes */{len(payload)}"

        full = client.get(f"/api/v1/video/stream/{video_id}")
        assert full.status_code == 200
        assert full.headers["accept-ranges"] == "bytes"
        assert full.content == payload
    finally:
        video_api.processing_jobs.pop(video_id, None)
