import json
import os
import re

from fastapi import APIRouter, HTTPException

from app.api.v1.endpoints.video import processing_jobs
from app.core.config import settings
from app.schemas.analytics import MatchAnalyticsResponse
from app.services.telemetry_analytics import compute_telemetry_analytics

router = APIRouter()

_SAFE_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]+$")


@router.get(
    "/match/{video_id}",
    response_model=MatchAnalyticsResponse,
    summary="Get honest telemetry-only tracking analytics for a processed video",
)
def get_match_analytics(video_id: str):
    if not _SAFE_VIDEO_ID.fullmatch(video_id):
        raise HTTPException(
            status_code=404,
            detail="Analytics data unavailable for this video ID.",
        )

    job = processing_jobs.get(video_id)
    if job is not None and job.get("status") != "completed":
        raise HTTPException(
            status_code=400,
            detail=f"Video processing is currently '{job.get('status')}'. Summary will be available once processing completes.",
        )

    telemetry_file = os.path.join(settings.PROCESSED_DIR, f"tracking_{video_id}.json")
    if not os.path.isfile(telemetry_file):
        raise HTTPException(
            status_code=404,
            detail="Analytics data unavailable for this video ID. Tracking telemetry was not found.",
        )

    try:
        with open(telemetry_file, "r", encoding="utf-8") as f:
            telemetry = json.load(f)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="Stored tracking telemetry could not be read.") from exc

    analytics = compute_telemetry_analytics(telemetry, video_id=video_id)
    return MatchAnalyticsResponse(**analytics)
