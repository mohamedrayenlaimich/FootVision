from pydantic import BaseModel


class MatchAnalyticsResponse(BaseModel):
    """Honest tracking summary for a processed video.

    Distance, speed, sprint and heatmap metrics require pitch homography /
    calibration and are intentionally not computed or returned here.
    """

    video_id: str
    status: str = "completed"
    duration_seconds: float = 0.0
    total_detected_players: int = 0
    team_a_players_count: int = 0
    team_b_players_count: int = 0
    referee_detected: bool = False
    ball_visibility_percentage: float = 0.0
    note: str = (
        "Tracking counts only. Distance, speed, sprint and heatmap metrics "
        "require homography/calibration and are not computed."
    )
