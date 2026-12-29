import json
import os

from fastapi.testclient import TestClient

from main import app
from app.api.v1.endpoints.video import processing_jobs
from app.core.config import settings
from app.services.telemetry_analytics import compute_telemetry_analytics

client = TestClient(app)

PROHIBITED_METRIC_KEYS = ("speed", "distance", "heatmap", "possession", "sprint")


def _sample_telemetry():
    return {
        "summary": {
            "video_id": "test-video",
            "status": "completed",
            "duration_seconds": 2.0,
            "fps": 10.0,
            "width": 200,
            "height": 100,
        },
        "frames": [
            {
                "frame_index": 1,
                "timestamp": 0.0,
                "tracks": [
                    {"track_id": 1, "team": "Team A", "is_referee": False, "bbox": [0, 0, 10, 20]},
                    {"track_id": 2, "team": "Team B", "is_referee": False, "bbox": [100, 100, 120, 140]},
                ],
                "ball": {"detected": False},
            },
            {
                "frame_index": 2,
                "timestamp": 1.0,
                "tracks": [
                    {"track_id": 1, "team": "Team B", "is_referee": False, "bbox": [20, 0, 40, 20]},
                    {"track_id": 2, "team": "Team B", "is_referee": False, "bbox": [100, 120, 120, 160]},
                    {"track_id": 3, "team": "REFEREE", "is_referee": True, "bbox": [50, 50, 60, 70]},
                ],
                "ball": {"detected": True},
            },
            {
                "frame_index": 3,
                "timestamp": 2.0,
                "tracks": [
                    {"track_id": 1, "team": "Team A", "is_referee": False, "bbox": [10, 0, 30, 20]},
                    {"track_id": 3, "team": "REFEREE", "is_referee": True, "bbox": [50, 50, 60, 70]},
                ],
                "ball": {"detected": True},
            },
        ],
    }


def _all_keys(value):
    keys = set()
    if isinstance(value, dict):
        for key, child in value.items():
            keys.add(str(key).lower())
            keys.update(_all_keys(child))
    elif isinstance(value, list):
        for child in value:
            keys.update(_all_keys(child))
    return keys


def test_fake_sample_analytics_endpoint_removed():
    response = client.get("/api/v1/analytics/sample")
    assert response.status_code == 404


def test_analytics_unknown_video_returns_404():
    response = client.get("/api/v1/analytics/match/does-not-exist")
    assert response.status_code == 404


def test_analytics_computed_from_telemetry_only():
    result = compute_telemetry_analytics(_sample_telemetry(), "test-video")

    assert result["video_id"] == "test-video"
    assert result["telemetry_samples"] == 3
    assert result["duration_seconds"] == 2.0
    assert result["video_width_px"] == 200
    assert result["video_height_px"] == 100
    assert result["unique_tracks"] == 3
    assert result["team_track_counts"] == {"REFEREE": 1, "Team A": 1, "Team B": 1}
    assert result["tracks_with_team_label_changes"] == 1
    assert result["referee_flagged_tracks"] == 1
    assert result["referee_detected"] is True
    assert result["ball_detected_samples"] == 2
    assert result["ball_visibility_percentage"] == 66.7
    assert "video pixels" in result["image_coordinate_system"]
    assert "homography" in result["note"].lower()

    tracks = {track["track_id"]: track for track in result["tracks"]}
    assert list(tracks) == [1, 2, 3]

    track_1 = tracks[1]
    assert track_1["team"] == "Team A"
    assert track_1["samples"] == 3
    assert track_1["first_seen_seconds"] == 0.0
    assert track_1["last_seen_seconds"] == 2.0
    assert track_1["duration_seconds"] == 2.0
    assert track_1["avg_image_position_px"] == {"x": 18.3, "y": 10.0}
    assert track_1["team_label_variants"] == 2

    track_2 = tracks[2]
    assert track_2["samples"] == 2
    assert track_2["duration_seconds"] == 1.0
    assert track_2["avg_image_position_px"] == {"x": 110.0, "y": 130.0}

    track_3 = tracks[3]
    assert track_3["team"] == "REFEREE"
    assert track_3["samples"] == 2
    assert track_3["duration_seconds"] == 1.0
    assert track_3["avg_image_position_px"] == {"x": 55.0, "y": 60.0}
    assert track_3["referee_samples"] == 2


def test_analytics_contains_no_fabricated_pitch_metrics():
    result = compute_telemetry_analytics(_sample_telemetry(), "test-video")
    keys = _all_keys(result)
    for forbidden in PROHIBITED_METRIC_KEYS:
        assert not any(forbidden in key for key in keys), f"Unexpected metric key: {forbidden}"


def test_analytics_endpoint_reads_saved_telemetry_without_in_memory_job(monkeypatch, tmp_path):
    video_id = "test-video"
    processing_jobs.pop(video_id, None)
    monkeypatch.setattr(settings, "PROCESSED_DIR", str(tmp_path))
    with open(os.path.join(tmp_path, f"tracking_{video_id}.json"), "w", encoding="utf-8") as f:
        json.dump(_sample_telemetry(), f)

    response = client.get(f"/api/v1/analytics/match/{video_id}")
    assert response.status_code == 200
    payload = response.json()
    assert payload["unique_tracks"] == 3
    assert payload["team_track_counts"] == {"REFEREE": 1, "Team A": 1, "Team B": 1}
    assert payload["ball_visibility_percentage"] == 66.7
    assert payload["tracks"][0]["avg_image_position_px"] == {"x": 18.3, "y": 10.0}
    assert payload["image_coordinate_system"].startswith("Image coordinates")


def test_analytics_endpoint_refuses_incomplete_in_memory_job(monkeypatch, tmp_path):
    video_id = "processing-video"
    processing_jobs[video_id] = {"status": "processing"}
    monkeypatch.setattr(settings, "PROCESSED_DIR", str(tmp_path))
    try:
        with open(os.path.join(tmp_path, f"tracking_{video_id}.json"), "w", encoding="utf-8") as f:
            json.dump(_sample_telemetry(), f)
        response = client.get(f"/api/v1/analytics/match/{video_id}")
        assert response.status_code == 400
    finally:
        processing_jobs.pop(video_id, None)
