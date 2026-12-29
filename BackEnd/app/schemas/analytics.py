from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class ImagePositionPx(BaseModel):
    """Average bounding-box center in original video pixels (origin top-left)."""

    x: Optional[float] = None
    y: Optional[float] = None


class TrackAnalytics(BaseModel):
    """Telemetry-derived observations for one ByteTrack ID."""

    track_id: int
    team: str
    samples: int = 0
    first_seen_seconds: float = 0.0
    last_seen_seconds: float = 0.0
    duration_seconds: float = 0.0
    avg_image_position_px: ImagePositionPx = Field(default_factory=ImagePositionPx)
    referee_samples: int = 0
    team_label_variants: int = 1


class MatchAnalyticsResponse(BaseModel):
    """Honest image-space analytics computed from saved tracking telemetry only.

    Distance, speed, sprint, heatmap and possession metrics require pitch
    homography/calibration and are intentionally not computed or returned here.
    """

    video_id: str
    status: str = "completed"
    duration_seconds: float = 0.0
    telemetry_samples: int = 0
    video_width_px: Optional[int] = None
    video_height_px: Optional[int] = None
    unique_tracks: int = 0
    team_track_counts: Dict[str, int] = Field(default_factory=dict)
    tracks_with_team_label_changes: int = 0
    referee_detected: bool = False
    referee_flagged_tracks: int = 0
    ball_detected_samples: int = 0
    ball_visibility_percentage: float = 0.0
    image_coordinate_system: str = (
        "Image coordinates in original video pixels: origin top-left, x increases right, "
        "y increases down. Not pitch coordinates."
    )
    track_duration_basis: str = (
        "Observed span in seconds between a track's first and last sampled telemetry frame; "
        "not continuous presence and not a physical distance."
    )
    ball_visibility_basis: str = (
        "Percentage of telemetry-sampled frames where ball.detected is true."
    )
    tracks: List[TrackAnalytics] = Field(default_factory=list)
    note: str = (
        "Telemetry-derived, image-space statistics only. Distance, speed, sprint, heatmap, "
        "and possession metrics are not computed because they require pitch homography/calibration."
    )
    limitations: List[str] = Field(default_factory=list)
