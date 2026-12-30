import gc
import json
import logging
import math
import os
import re
import shutil
import uuid
from collections import deque
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Optional, TYPE_CHECKING, Tuple

from fastapi import APIRouter, UploadFile, File, HTTPException, BackgroundTasks, Query, Request
from fastapi.responses import FileResponse, Response, StreamingResponse

from app.core.config import settings
from app.schemas.video import VideoUploadResponse, VideoStatusResponse, VideoTelemetryResponse

if TYPE_CHECKING:
    from app.services.video_analysis_service import VideoAnalysisPipeline

logger = logging.getLogger("footvision.video_api")

router = APIRouter()

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".avi", ".mov", ".mkv"}

# In-memory status store for video analysis jobs
processing_jobs = {}

# Public-demo safeguards: one active job at a time and per-client sliding-window rate limit.
ACTIVE_JOB_STATUSES = {"uploaded", "processing"}
TERMINAL_JOB_STATUSES = {"completed", "failed"}
OOM_ERROR_MARKERS = (
    "out of memory",
    "cannot allocate memory",
    "can't allocate memory",
    "not enough memory",
    "defaultcpuallocator",
    "bad_alloc",
)
OOM_ERROR_MESSAGE = (
    "Video analysis ran out of memory on the 512 MB free demo instance. "
    "Try a shorter clip (10-20 seconds), a higher frame stride, or a lower YOLO_IMG_SIZE (for example 480)."
)
_job_state_lock = Lock()
_rate_limit_lock = Lock()
_rate_limit_events: dict[str, deque[float]] = {}

# Lazy pipeline singleton instance
_pipeline: Optional["VideoAnalysisPipeline"] = None


def _client_identifier(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        client_ip = forwarded.split(",")[0].strip()
        if client_ip:
            return client_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _prune_rate_limit_events(events: deque[float], cutoff: float) -> None:
    while events and events[0] <= cutoff:
        events.popleft()


def _check_rate_limit(request: Request) -> None:
    key = _client_identifier(request)
    now = monotonic()
    window = settings.RATE_LIMIT_WINDOW_SECONDS
    max_requests = settings.RATE_LIMIT_MAX_REQUESTS
    with _rate_limit_lock:
        events = _rate_limit_events.get(key)
        if not events:
            return
        _prune_rate_limit_events(events, now - window)
        if not events:
            _rate_limit_events.pop(key, None)
            return
        if len(events) >= max_requests:
            retry_after = max(1, int(math.ceil(events[0] + window - now)))
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Rate limit exceeded: maximum {max_requests} video analysis requests "
                    f"per {window} seconds. Please retry in {retry_after} seconds."
                ),
                headers={"Retry-After": str(retry_after)},
            )


def _consume_rate_limit(key: str) -> None:
    now = monotonic()
    window = settings.RATE_LIMIT_WINDOW_SECONDS
    max_requests = settings.RATE_LIMIT_MAX_REQUESTS
    with _rate_limit_lock:
        if len(_rate_limit_events) > 2048:
            cutoff = now - window
            for existing_key in list(_rate_limit_events):
                events = _rate_limit_events[existing_key]
                _prune_rate_limit_events(events, cutoff)
                if not events:
                    _rate_limit_events.pop(existing_key, None)
        events = _rate_limit_events.setdefault(key, deque())
        _prune_rate_limit_events(events, now - window)
        if len(events) >= max_requests:
            retry_after = max(1, int(math.ceil(events[0] + window - now)))
            raise HTTPException(
                status_code=429,
                detail=(
                    f"Rate limit exceeded: maximum {max_requests} video analysis requests "
                    f"per {window} seconds. Please retry in {retry_after} seconds."
                ),
                headers={"Retry-After": str(retry_after)},
            )
        events.append(now)


def _active_job_ids_locked() -> list[str]:
    return [
        job_id
        for job_id, job in processing_jobs.items()
        if job.get("status") in ACTIVE_JOB_STATUSES
    ]


def _is_oom_error(err: BaseException) -> bool:
    if isinstance(err, MemoryError):
        return True
    if "outofmemory" in type(err).__name__.lower():
        return True
    message = str(err).lower()
    return any(marker in message for marker in OOM_ERROR_MARKERS)


def _processed_artifact_paths(video_id: str) -> list[str]:
    safe_id = Path(video_id).name
    output_base = os.path.join(settings.PROCESSED_DIR, f"annotated_{safe_id}")
    return [
        f"{output_base}.mp4",
        f"{output_base}.avi",
        f"{output_base}_web.mp4",
        os.path.join(settings.PROCESSED_DIR, f"tracking_{safe_id}.json"),
    ]


def _job_artifact_paths(video_id: str, job: Optional[dict] = None) -> list[str]:
    paths = _processed_artifact_paths(video_id)
    if job:
        for key in ("file_path", "output_video_path", "output_telemetry_path"):
            if job.get(key):
                paths.append(job[key])
    safe_id = Path(video_id).name
    prefix = f"{safe_id}_"
    if os.path.isdir(settings.UPLOAD_DIR):
        try:
            for name in os.listdir(settings.UPLOAD_DIR):
                if name.startswith(prefix):
                    paths.append(os.path.join(settings.UPLOAD_DIR, name))
        except OSError as err:
            logger.warning(f"Could not scan upload directory for {safe_id}: {err}")
    unique_paths = []
    seen = set()
    for path in paths:
        absolute_path = os.path.abspath(path)
        if absolute_path not in seen:
            seen.add(absolute_path)
            unique_paths.append(absolute_path)
    return unique_paths


def _cleanup_job_artifacts(video_id: str, job: Optional[dict] = None) -> None:
    for path in _job_artifact_paths(video_id, job):
        if os.path.isfile(path):
            try:
                os.remove(path)
            except OSError as err:
                logger.warning(f"Could not remove job artifact {path}: {err}")


def _job_finished_at(job: dict) -> Optional[float]:
    value = job.get("finished_at", job.get("created_at"))
    return float(value) if value is not None else None


def _prune_finished_jobs_locked(now: Optional[float] = None) -> None:
    now = monotonic() if now is None else now
    terminal_ids = [
        job_id
        for job_id, job in processing_jobs.items()
        if job.get("status") in TERMINAL_JOB_STATUSES
    ]
    removals: list[str] = []

    for job_id in terminal_ids:
        finished_at = _job_finished_at(processing_jobs[job_id])
        if finished_at is not None and now - finished_at >= settings.JOB_RETENTION_SECONDS:
            removals.append(job_id)

    retained_ids = [job_id for job_id in terminal_ids if job_id not in removals]
    overflow = len(retained_ids) - settings.MAX_STORED_JOBS
    if overflow > 0:
        retained_ids.sort(
            key=lambda job_id: (
                _job_finished_at(processing_jobs[job_id]) is None,
                _job_finished_at(processing_jobs[job_id]) or 0.0,
            )
        )
        removals.extend(retained_ids[:overflow])

    for job_id in dict.fromkeys(removals):
        job = processing_jobs.pop(job_id, None)
        _cleanup_job_artifacts(job_id, job)


def _prune_finished_jobs() -> None:
    with _job_state_lock:
        _prune_finished_jobs_locked()


def _busy_error() -> HTTPException:
    return HTTPException(
        status_code=429,
        detail=(
            "The demo analyzer is busy processing another clip. "
            "Only one video job runs at a time; please retry in about 30 seconds."
        ),
        headers={"Retry-After": "30"},
    )


def _ensure_not_busy() -> None:
    with _job_state_lock:
        if _active_job_ids_locked():
            raise _busy_error()


def _register_job(request: Request, video_id: str, job_data: dict) -> None:
    """Atomically enforce single-job and rate limits, then record the accepted job."""
    now = monotonic()
    job_data.setdefault("created_at", now)
    job_data["updated_at"] = now
    with _job_state_lock:
        if _active_job_ids_locked():
            raise _busy_error()
        _consume_rate_limit(_client_identifier(request))
        processing_jobs[video_id] = job_data
        _prune_finished_jobs_locked(now)


def get_pipeline() -> "VideoAnalysisPipeline":
    global _pipeline
    if _pipeline is None:
        from app.services.video_analysis_service import VideoAnalysisPipeline

        _pipeline = VideoAnalysisPipeline(
            process_every_n=settings.DEFAULT_FRAME_STRIDE,
            img_size=settings.YOLO_IMG_SIZE,
        )
    return _pipeline


def sanitize_filename(filename: Optional[str]) -> str:
    """Return a safe basename (no path components, limited charset/length)."""
    base = Path(filename or "").name
    ext = Path(base).suffix.lower()
    stem = Path(base).stem
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")
    if not stem:
        stem = "video"
    return f"{stem[:80]}{ext}"


def inspect_video_duration_seconds(file_path: str) -> Optional[float]:
    """Return video duration in seconds, or None if the file is not a readable video."""
    import cv2

    cap = cv2.VideoCapture(file_path)
    try:
        if not cap.isOpened():
            return None
        width = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
        height = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
        if width <= 0 or height <= 0:
            return None
        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if fps and fps > 0 and frame_count and frame_count > 0:
            return float(frame_count) / float(fps)
        return 0.0
    finally:
        cap.release()


def validate_uploaded_video(file_path: str) -> float:
    """Validate that the upload is a readable video within the duration cap."""
    duration = inspect_video_duration_seconds(file_path)
    if duration is None:
        raise HTTPException(
            status_code=400,
            detail="Invalid video file. The uploaded file is not a readable video.",
        )
    if duration > settings.MAX_VIDEO_DURATION_SECONDS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Video is too long ({duration:.1f}s). Maximum allowed duration is "
                f"{settings.MAX_VIDEO_DURATION_SECONDS} seconds."
            ),
        )
    return duration


def _mark_job_failed(video_id: str, error_message: str, current_stage: str) -> None:
    job = processing_jobs.get(video_id)
    if job is not None:
        job["status"] = "failed"
        job["error_message"] = error_message
        job["current_stage"] = current_stage
        job["finished_at"] = monotonic()
        job["updated_at"] = job["finished_at"]
    _cleanup_job_artifacts(video_id, job)
    _prune_finished_jobs()
    gc.collect()


def run_video_pipeline_job(
    video_id: str,
    file_path: str,
    max_frames: Optional[int] = None,
    process_every_n: Optional[int] = None,
):
    """
    Background worker that runs the computer vision tracking & analysis pipeline.
    """
    try:
        processing_jobs[video_id]["status"] = "processing"
        processing_jobs[video_id]["current_stage"] = "Multi-Object Tracking & Color Classification"
        processing_jobs[video_id]["started_at"] = monotonic()
        processing_jobs[video_id]["updated_at"] = processing_jobs[video_id]["started_at"]

        output_video_path = os.path.join(settings.PROCESSED_DIR, f"annotated_{video_id}.mp4")
        output_telemetry_path = os.path.join(settings.PROCESSED_DIR, f"tracking_{video_id}.json")

        stride = process_every_n if process_every_n is not None else settings.DEFAULT_FRAME_STRIDE
        pipeline = get_pipeline()
        pipeline.process_every_n = max(1, stride)

        def on_progress(data: dict):
            # Update in-memory job status with live pipeline metrics
            job = processing_jobs.get(video_id)
            if job:
                job.update(data)
                job["updated_at"] = monotonic()
                job["processed_video_url"] = f"/api/v1/video/stream/{video_id}"
                job["original_video_url"] = f"/api/v1/video/original/{video_id}"
                job["download_url"] = f"/api/v1/video/download/{video_id}"
                job["telemetry_url"] = f"/api/v1/video/tracking/{video_id}"

        summary = pipeline.process_video(
            video_id=video_id,
            input_path=file_path,
            output_video_path=output_video_path,
            output_telemetry_path=output_telemetry_path,
            progress_callback=on_progress,
            max_frames=max_frames,
            timeout_seconds=settings.JOB_TIMEOUT_SECONDS,
        )

        processing_jobs[video_id]["status"] = "completed"
        processing_jobs[video_id]["progress_percentage"] = 100.0
        processing_jobs[video_id]["current_stage"] = "Analysis Complete"
        processing_jobs[video_id]["output_video_path"] = summary.get("output_video_path", output_video_path)
        processing_jobs[video_id]["output_telemetry_path"] = output_telemetry_path
        processing_jobs[video_id]["total_detected_players"] = summary.get("total_unique_players", 0)
        processing_jobs[video_id]["team_a_players_count"] = summary.get("team_a_players_count", 0)
        processing_jobs[video_id]["team_b_players_count"] = summary.get("team_b_players_count", 0)
        processing_jobs[video_id]["referee_detected"] = summary.get("referee_detected", False)
        processing_jobs[video_id]["ball_visibility_percentage"] = summary.get("ball_visibility_percentage", 0.0)
        processing_jobs[video_id]["duration_seconds"] = summary.get("duration_seconds", 0.0)
        processing_jobs[video_id]["processed_video_url"] = f"/api/v1/video/stream/{video_id}"
        processing_jobs[video_id]["original_video_url"] = f"/api/v1/video/original/{video_id}"
        processing_jobs[video_id]["download_url"] = f"/api/v1/video/download/{video_id}"
        processing_jobs[video_id]["telemetry_url"] = f"/api/v1/video/tracking/{video_id}"
        processing_jobs[video_id]["finished_at"] = monotonic()
        processing_jobs[video_id]["updated_at"] = processing_jobs[video_id]["finished_at"]

        logger.info(f"Video job {video_id} completed successfully.")
        _prune_finished_jobs()
        gc.collect()

    except TimeoutError as err:
        logger.warning(f"Video job {video_id} timed out: {err}")
        _mark_job_failed(video_id, str(err), "Timed Out")

    except Exception as err:
        if _is_oom_error(err):
            logger.warning(f"Video job {video_id} ran out of memory: {err}")
            _mark_job_failed(video_id, OOM_ERROR_MESSAGE, "Out of Memory")
        else:
            logger.exception(f"Error in video pipeline job {video_id}: {err}")
            _mark_job_failed(video_id, str(err), "Failed")


@router.post("/upload", response_model=VideoUploadResponse, summary="Upload match video for AI visual tracking")
async def upload_video(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    max_frames: Optional[int] = Query(None, description="Optional limit of frames to process for quick preview"),
    process_every_n: Optional[int] = Query(
        None,
        ge=1,
        le=10,
        description="Inference frame stride (1=every frame, 3=public CPU default)",
    ),
):
    _check_rate_limit(request)
    _ensure_not_busy()

    display_filename = sanitize_filename(file.filename)
    extension = Path(display_filename).suffix.lower()
    if extension not in ALLOWED_VIDEO_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Invalid video format. Supported: MP4, AVI, MOV, MKV",
        )

    video_id = str(uuid.uuid4())
    safe_filename = f"{video_id}_{display_filename}"
    file_path = os.path.join(settings.UPLOAD_DIR, safe_filename)
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    file_size = 0

    try:
        with open(file_path, "wb") as f:
            while True:
                chunk = await file.read(settings.UPLOAD_CHUNK_SIZE)
                if not chunk:
                    break
                file_size += len(chunk)
                if file_size > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=(
                            f"File too large. Maximum allowed size is "
                            f"{settings.MAX_UPLOAD_SIZE_MB} MB."
                        ),
                    )
                f.write(chunk)

        if file_size == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")

        validate_uploaded_video(file_path)

        _register_job(request, video_id, {
            "video_id": video_id,
            "filename": display_filename,
            "status": "uploaded",
            "current_stage": "Video Ingestion & Validation",
            "progress_percentage": 0.0,
            "total_frames": 0,
            "processed_frames": 0,
            "file_path": file_path,
            "original_video_url": f"/api/v1/video/original/{video_id}",
        })

        # Launch real AI computer vision pipeline asynchronously in background
        background_tasks.add_task(
            run_video_pipeline_job,
            video_id,
            file_path,
            max_frames,
            process_every_n,
        )

        return VideoUploadResponse(
            video_id=video_id,
            filename=display_filename,
            status="uploaded",
            message="Video uploaded successfully. AI Computer Vision tracking initiated in background.",
            file_size_bytes=file_size,
        )
    except HTTPException:
        processing_jobs.pop(video_id, None)
        if os.path.exists(file_path):
            os.remove(file_path)
        raise
    except Exception as e:
        processing_jobs.pop(video_id, None)
        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=500, detail=f"Failed to process video upload: {str(e)}")


@router.post("/process-sample", response_model=VideoUploadResponse, summary="Process existing test sample video")
def process_sample_video(
    request: Request,
    background_tasks: BackgroundTasks,
    max_frames: Optional[int] = Query(150, description="Number of frames to process (default 150 for quick demo)"),
    process_every_n: Optional[int] = Query(None, ge=1, le=10),
):
    """
    Convenience endpoint: process Data/raw/test.mp4 directly without uploading.
    """
    _check_rate_limit(request)
    _ensure_not_busy()

    raw_sample = os.path.join(settings.BASE_DIR, "Data", "raw", "test.mp4")
    if not os.path.exists(raw_sample):
        raise HTTPException(status_code=404, detail="Data/raw/test.mp4 sample video not found on server.")

    video_id = str(uuid.uuid4())
    target_path = os.path.join(settings.UPLOAD_DIR, f"{video_id}_sample_test.mp4")
    try:
        shutil.copy2(raw_sample, target_path)
        file_size = os.path.getsize(target_path)
        if file_size > settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024:
            raise HTTPException(
                status_code=413,
                detail=f"Sample video too large. Maximum allowed size is {settings.MAX_UPLOAD_SIZE_MB} MB.",
            )
        validate_uploaded_video(target_path)

        _register_job(request, video_id, {
            "video_id": video_id,
            "filename": "sample_match.mp4",
            "status": "uploaded",
            "current_stage": "Sample Ingested",
            "progress_percentage": 0.0,
            "total_frames": 0,
            "processed_frames": 0,
            "file_path": target_path,
            "original_video_url": f"/api/v1/video/original/{video_id}",
        })

        background_tasks.add_task(
            run_video_pipeline_job,
            video_id,
            target_path,
            max_frames,
            process_every_n,
        )

        return VideoUploadResponse(
            video_id=video_id,
            filename="sample_match.mp4",
            status="uploaded",
            message="Sample match video loaded. AI tracking started in background.",
            file_size_bytes=file_size,
        )
    except HTTPException:
        processing_jobs.pop(video_id, None)
        if os.path.exists(target_path):
            os.remove(target_path)
        raise
    except Exception as e:
        processing_jobs.pop(video_id, None)
        if os.path.exists(target_path):
            os.remove(target_path)
        raise HTTPException(status_code=500, detail=f"Failed to process sample video: {str(e)}")


@router.get("/status/{video_id}", response_model=VideoStatusResponse, summary="Get tracking job status and metrics")
def get_video_status(video_id: str):
    if video_id not in processing_jobs:
        raise HTTPException(status_code=404, detail="Video job not found")

    job = processing_jobs[video_id]
    return VideoStatusResponse(
        video_id=video_id,
        filename=job["filename"],
        status=job["status"],
        progress_percentage=job.get("progress_percentage", 0.0),
        total_frames=job.get("total_frames", 0),
        processed_frames=job.get("processed_frames", 0),
        error_message=job.get("error_message"),
        current_stage=job.get("current_stage"),
        current_fps=job.get("current_fps"),
        total_detected_players=job.get("total_detected_players"),
        team_a_players_count=job.get("team_a_players_count"),
        team_b_players_count=job.get("team_b_players_count"),
        referee_detected=job.get("referee_detected"),
        ball_detected=job.get("ball_detected"),
        ball_visibility_percentage=job.get("ball_visibility_percentage"),
        duration_seconds=job.get("duration_seconds"),
        processed_video_url=job.get("processed_video_url"),
        original_video_url=job.get("original_video_url"),
        download_url=job.get("download_url"),
        telemetry_url=job.get("telemetry_url"),
    )


def find_processed_video(video_id: str, job: Optional[dict] = None) -> Optional[str]:
    if job and "output_video_path" in job and os.path.exists(job["output_video_path"]):
        return job["output_video_path"]

    candidates = [
        os.path.join(settings.PROCESSED_DIR, f"annotated_{video_id}.mp4"),
        os.path.join(settings.BASE_DIR, "Data", "processed", f"annotated_{video_id}.mp4"),
        os.path.join(settings.BASE_DIR, "..", "Data", "processed", f"annotated_{video_id}.mp4"),
        os.path.join(settings.PROCESSED_DIR, f"annotated_{video_id}.avi"),
    ]
    for c in candidates:
        if os.path.exists(c):
            return os.path.abspath(c)
    return None


def find_original_video(video_id: str, job: Optional[dict] = None) -> Optional[str]:
    if job and "file_path" in job and os.path.exists(job["file_path"]):
        return job["file_path"]

    search_dirs = [
        settings.UPLOAD_DIR,
        os.path.join(settings.BASE_DIR, "Data", "uploads"),
        os.path.join(settings.BASE_DIR, "..", "Data", "uploads"),
    ]
    for d in search_dirs:
        if os.path.exists(d):
            for f in os.listdir(d):
                if f.startswith(video_id):
                    return os.path.join(d, f)
    return None


def _video_media_type(file_path: str) -> str:
    extension = Path(file_path).suffix.lower()
    return {
        ".mp4": "video/mp4",
        ".avi": "video/x-msvideo",
        ".mov": "video/quicktime",
        ".mkv": "video/x-matroska",
    }.get(extension, "application/octet-stream")


def _parse_range_header(range_header: str, file_size: int) -> Optional[Tuple[int, int]]:
    if not range_header:
        return None
    value = range_header.strip()
    if not value.lower().startswith("bytes="):
        raise ValueError("Unsupported range unit")
    spec = value[6:].strip()
    if not spec or "," in spec or "-" not in spec:
        raise ValueError("Invalid range specification")
    start_text, end_text = spec.split("-", 1)
    if not start_text and not end_text:
        raise ValueError("Empty range specification")
    if not start_text:
        suffix_length = int(end_text)
        if suffix_length <= 0 or file_size <= 0:
            raise ValueError("Invalid suffix range")
        start = max(file_size - suffix_length, 0)
        end = file_size - 1
        return start, end
    start = int(start_text)
    end = int(end_text) if end_text else file_size - 1
    if start < 0 or end < start or start >= file_size:
        raise ValueError("Range is outside file bounds")
    return start, min(end, file_size - 1)


def _iter_file_range(file_path: str, start: int, end: int, chunk_size: int = 256 * 1024):
    with open(file_path, "rb") as file_handle:
        file_handle.seek(start)
        remaining = end - start + 1
        while remaining > 0:
            chunk = file_handle.read(min(chunk_size, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


def _range_file_response(request: Request, file_path: str):
    media_type = _video_media_type(file_path)
    file_size = os.path.getsize(file_path)
    range_header = request.headers.get("range")
    if not range_header:
        if request.method == "HEAD":
            return Response(
                status_code=200,
                media_type=media_type,
                headers={
                    "Accept-Ranges": "bytes",
                    "Content-Length": str(file_size),
                },
            )
        return FileResponse(
            file_path,
            media_type=media_type,
            headers={"Accept-Ranges": "bytes"},
        )

    try:
        byte_range = _parse_range_header(range_header, file_size)
    except ValueError:
        return Response(
            status_code=416,
            headers={
                "Accept-Ranges": "bytes",
                "Content-Range": f"bytes */{file_size}",
            },
        )
    if byte_range is None:
        return Response(
            status_code=416,
            headers={
                "Accept-Ranges": "bytes",
                "Content-Range": f"bytes */{file_size}",
            },
        )

    start, end = byte_range
    content_length = end - start + 1
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Content-Length": str(content_length),
    }
    if request.method == "HEAD":
        return Response(status_code=206, media_type=media_type, headers=headers)
    return StreamingResponse(
        _iter_file_range(file_path, start, end),
        status_code=206,
        media_type=media_type,
        headers=headers,
    )


@router.api_route("/stream/{video_id}", methods=["GET", "HEAD"], summary="Stream annotated video")
def stream_processed_video(video_id: str, request: Request):
    job = processing_jobs.get(video_id)
    out_path = find_processed_video(video_id, job)

    if not out_path or not os.path.exists(out_path):
        raise HTTPException(status_code=404, detail="Processed video not available yet")

    return _range_file_response(request, out_path)


@router.api_route("/original/{video_id}", methods=["GET", "HEAD"], summary="Stream original uploaded video")
def stream_original_video(video_id: str, request: Request):
    job = processing_jobs.get(video_id)
    orig_path = find_original_video(video_id, job)
    if not orig_path or not os.path.exists(orig_path):
        raise HTTPException(status_code=404, detail="Original video file not found")

    return _range_file_response(request, orig_path)


@router.get("/download/{video_id}", summary="Download processed annotated video")
def download_processed_video(video_id: str):
    job = processing_jobs.get(video_id)
    out_path = find_processed_video(video_id, job)

    if not out_path or not os.path.exists(out_path):
        raise HTTPException(status_code=404, detail="Processed video file not available for download")

    filename = job.get("filename", "match.mp4") if job else "match.mp4"
    return FileResponse(
        out_path,
        media_type=_video_media_type(out_path),
        filename=f"annotated_{filename}",
    )


@router.get("/tracking/{video_id}", summary="Get structured tracking telemetry JSON")
def get_video_tracking_data(video_id: str):
    telemetry_file = os.path.join(settings.PROCESSED_DIR, f"tracking_{video_id}.json")
    if not os.path.exists(telemetry_file):
        raise HTTPException(status_code=404, detail="Tracking telemetry data not found for this video")

    with open(telemetry_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    return data
