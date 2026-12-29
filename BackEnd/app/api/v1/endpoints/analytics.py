from fastapi import APIRouter, HTTPException
from app.schemas.analytics import MatchAnalyticsResponse
from app.api.v1.endpoints.video import processing_jobs

router = APIRouter()


@router.get(
    "/match/{video_id}",
    response_model=MatchAnalyticsResponse,
    summary="Get tracking summary for a processed video",
)
def get_match_analytics(video_id: str):
    if video_id not in processing_jobs:
        raise HTTPException(
            status_code=404,
            detail="Analytics data unavailable for this video ID. Please upload a match video first.",
        )

    job = processing_jobs[video_id]
    if job.get("status") != "completed":
        raise HTTPException(
            status_code=400,
            detail=f"Video processing is currently '{job.get('status')}'. Summary will be available once processing completes.",
        )

    return MatchAnalyticsResponse(
        video_id=video_id,
        status="completed",
        duration_seconds=float(job.get("duration_seconds") or 0.0),
        total_detected_players=int(job.get("total_detected_players") or 0),
        team_a_players_count=int(job.get("team_a_players_count") or 0),
        team_b_players_count=int(job.get("team_b_players_count") or 0),
        referee_detected=bool(job.get("referee_detected", False)),
        ball_visibility_percentage=float(job.get("ball_visibility_percentage") or 0.0),
    )
