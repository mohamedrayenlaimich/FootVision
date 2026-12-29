"""Telemetry-only analytics for processed video.

All values here are derived exclusively from the saved tracking telemetry JSON
(``frames`` + ``summary``). No inference is run and no pitch-space metrics are
estimated. Coordinates are image pixels in the original video frame.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from statistics import mean
from typing import Any, Dict, List, Optional


LIMITATIONS = [
    "ByteTrack IDs can switch, merge, or split, so unique track counts are not verified player identities or squad sizes.",
    "Team counts use each track's majority label across sampled frames (ties resolved alphabetically); team labels can flip between samples.",
    "Ball visibility uses COCO 'sports ball' detections and is typically low at 720p and during occlusions.",
    "No homography or camera calibration is available, so distance, speed, sprint, heatmap, and possession metrics are not computed.",
    "Telemetry is sampled (for example every 3rd frame), so observed track duration is the first-to-last sampled span and may miss gaps.",
]

NOTE = (
    "Telemetry-derived, image-space statistics only. Values come from saved sampled "
    "tracking frames. Distance, speed, sprint, heatmap, and possession metrics are "
    "not computed because they require pitch homography/calibration."
)

IMAGE_COORDINATE_SYSTEM = (
    "Image coordinates in original video pixels: origin top-left, x increases right, "
    "y increases down. Not pitch coordinates."
)

TRACK_DURATION_BASIS = (
    "Observed span in seconds between a track's first and last sampled telemetry frame; "
    "not continuous presence and not a physical distance."
)

BALL_VISIBILITY_BASIS = (
    "Percentage of telemetry-sampled frames where ball.detected is true."
)


def _frame_timestamp(frame: Dict[str, Any], fps: float) -> float:
    timestamp = frame.get("timestamp")
    if isinstance(timestamp, (int, float)):
        return float(timestamp)
    frame_index = frame.get("frame_index")
    if isinstance(frame_index, (int, float)) and fps > 0:
        return round(float(frame_index) / fps, 3)
    return 0.0


def compute_telemetry_analytics(telemetry: Dict[str, Any], video_id: str) -> Dict[str, Any]:
    """Compute honest image-space analytics from tracking telemetry only."""
    summary = telemetry.get("summary") or {}
    frames: List[Dict[str, Any]] = telemetry.get("frames") or []

    fps = float(summary.get("fps") or 0.0)
    samples_by_track: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    ball_detected_samples = 0

    for frame in frames:
        ball = frame.get("ball") or {}
        if ball.get("detected"):
            ball_detected_samples += 1

        timestamp = _frame_timestamp(frame, fps)
        for track in frame.get("tracks") or []:
            track_id = track.get("track_id")
            if track_id is None:
                continue

            bbox = track.get("bbox") or []
            center_x: Optional[float] = None
            center_y: Optional[float] = None
            if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
                try:
                    center_x = (float(bbox[0]) + float(bbox[2])) / 2.0
                    center_y = (float(bbox[1]) + float(bbox[3])) / 2.0
                except (TypeError, ValueError):
                    center_x = None
                    center_y = None

            samples_by_track[int(track_id)].append(
                {
                    "timestamp": timestamp,
                    "team": str(track.get("team") or "UNKNOWN"),
                    "center_x": center_x,
                    "center_y": center_y,
                    "is_referee": bool(track.get("is_referee", False)),
                }
            )

    tracks: List[Dict[str, Any]] = []
    majority_team_labels: Counter = Counter()
    tracks_with_team_label_changes = 0
    referee_flagged_tracks = 0

    for track_id in sorted(samples_by_track):
        samples = samples_by_track[track_id]
        team_counter = Counter(sample["team"] for sample in samples)
        majority_team = sorted(team_counter.items(), key=lambda item: (-item[1], item[0]))[0][0]

        timestamps = [sample["timestamp"] for sample in samples]
        first_seen = round(min(timestamps), 3)
        last_seen = round(max(timestamps), 3)

        xs = [sample["center_x"] for sample in samples if sample["center_x"] is not None]
        ys = [sample["center_y"] for sample in samples if sample["center_y"] is not None]
        avg_x = round(mean(xs), 1) if xs else None
        avg_y = round(mean(ys), 1) if ys else None

        referee_samples = sum(1 for sample in samples if sample["is_referee"])
        team_label_variants = len(team_counter)

        majority_team_labels[majority_team] += 1
        if team_label_variants > 1:
            tracks_with_team_label_changes += 1
        if referee_samples > 0:
            referee_flagged_tracks += 1

        tracks.append(
            {
                "track_id": track_id,
                "team": majority_team,
                "samples": len(samples),
                "first_seen_seconds": first_seen,
                "last_seen_seconds": last_seen,
                "duration_seconds": round(last_seen - first_seen, 2),
                "avg_image_position_px": {"x": avg_x, "y": avg_y},
                "referee_samples": referee_samples,
                "team_label_variants": team_label_variants,
            }
        )

    telemetry_samples = len(frames)
    ball_visibility_percentage = (
        round((ball_detected_samples / telemetry_samples) * 100.0, 1)
        if telemetry_samples
        else 0.0
    )

    duration_seconds = summary.get("duration_seconds")
    if duration_seconds is None:
        timestamps = [_frame_timestamp(frame, fps) for frame in frames]
        duration_seconds = max(timestamps) if timestamps else 0.0

    width = summary.get("width") or telemetry.get("width")
    height = summary.get("height") or telemetry.get("height")

    return {
        "video_id": str(summary.get("video_id") or telemetry.get("video_id") or video_id),
        "status": str(summary.get("status") or "completed"),
        "duration_seconds": round(float(duration_seconds or 0.0), 2),
        "telemetry_samples": telemetry_samples,
        "video_width_px": int(width) if width else None,
        "video_height_px": int(height) if height else None,
        "unique_tracks": len(tracks),
        "team_track_counts": dict(sorted(majority_team_labels.items())),
        "tracks_with_team_label_changes": tracks_with_team_label_changes,
        "referee_detected": bool(summary.get("referee_detected", False) or referee_flagged_tracks > 0),
        "referee_flagged_tracks": referee_flagged_tracks,
        "ball_detected_samples": ball_detected_samples,
        "ball_visibility_percentage": ball_visibility_percentage,
        "image_coordinate_system": IMAGE_COORDINATE_SYSTEM,
        "track_duration_basis": TRACK_DURATION_BASIS,
        "ball_visibility_basis": BALL_VISIBILITY_BASIS,
        "tracks": tracks,
        "note": NOTE,
        "limitations": list(LIMITATIONS),
    }
