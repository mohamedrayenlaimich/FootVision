"""
FootVision AI — Match Video Analysis & Visual Tracking Service
Script: video_analysis_service.py

PURPOSE
-------
Asynchronous background pipeline service that processes football match video clips:
1. Ingests video stream frame-by-frame (memory safe).
2. Runs YOLOv8 person & sports ball detection + ByteTrack tracking.
3. Filters off-pitch detections using PitchFilter polygon.
4. Identifies referee with RefereeDetector.
5. Classifies field players into Team A (Blue) vs Team B (Red) with TeamClassifier.
6. Tracks football dynamics and short occlusions with BallTracker.
7. Renders colored overlays and HUD with VideoAnnotator.
8. Encodes annotated video to MP4 and stores structured JSON tracking telemetry.
9. Updates job progress percentages and stage statuses for the frontend.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Callable

import cv2
import numpy as np

# Ensure AI packages can be imported
PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "AI" / "detection"))
sys.path.insert(0, str(PROJECT_ROOT / "AI" / "analysis"))
sys.path.insert(0, str(PROJECT_ROOT / "AI" / "tracking"))

from app.core.config import settings
from pitch_filter import PitchFilter
from team_classifier import TeamClassifier
from referee_detector import RefereeDetector
from ball_tracker import BallTracker
from video_annotator import VideoAnnotator

logger = logging.getLogger("footvision.video_analysis")

YOLO = None


def configure_torch_runtime() -> None:
    import torch

    torch.set_num_threads(settings.TORCH_NUM_THREADS)


def _load_yolo_class():
    global YOLO
    if YOLO is None:
        from ultralytics import YOLO as UltralyticsYOLO

        YOLO = UltralyticsYOLO
    return YOLO


def _ffmpeg_candidates() -> List[str]:
    candidates: List[str] = []
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        candidates.append(system_ffmpeg)
    try:
        import imageio_ffmpeg

        imageio_ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        if imageio_ffmpeg_exe and imageio_ffmpeg_exe not in candidates:
            candidates.append(imageio_ffmpeg_exe)
    except Exception as exc:
        logger.debug("imageio-ffmpeg unavailable: %s", exc)
    return candidates


def _find_ffprobe(ffmpeg_exe: Optional[str] = None) -> Optional[str]:
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        return ffprobe
    if ffmpeg_exe:
        ffmpeg_path = Path(ffmpeg_exe)
        for candidate_name in ("ffprobe", "ffprobe.exe"):
            candidate = ffmpeg_path.with_name(candidate_name)
            if candidate.is_file():
                return str(candidate)
    return None


def _has_faststart(video_path: str) -> bool:
    moov_pos: Optional[int] = None
    mdat_pos: Optional[int] = None
    offset = 0
    with open(video_path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            if moov_pos is None:
                index = chunk.find(b"moov")
                if index != -1:
                    moov_pos = offset + index
            if mdat_pos is None:
                index = chunk.find(b"mdat")
                if index != -1:
                    mdat_pos = offset + index
            if moov_pos is not None and mdat_pos is not None:
                break
            offset += len(chunk)
    return moov_pos is not None and mdat_pos is not None and moov_pos < mdat_pos


def _probe_video_metadata(video_path: str, ffmpeg_exe: Optional[str] = None) -> Dict[str, object]:
    ffprobe_exe = _find_ffprobe(ffmpeg_exe)
    if ffprobe_exe:
        try:
            cmd = [
                ffprobe_exe,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-count_frames",
                "-show_entries",
                "stream=codec_name,pix_fmt,duration,nb_read_frames:format=duration",
                "-of",
                "json",
                video_path,
            ]
            completed = subprocess.run(cmd, capture_output=True, text=True, check=True)
            payload = json.loads(completed.stdout or "{}")
            stream = (payload.get("streams") or [{}])[0]
            format_info = payload.get("format") or {}
            frames_raw = stream.get("nb_read_frames") or 0
            duration_raw = stream.get("duration") or format_info.get("duration") or 0
            return {
                "codec_name": str(stream.get("codec_name") or "").lower(),
                "pix_fmt": str(stream.get("pix_fmt") or "").lower(),
                "duration_seconds": float(duration_raw or 0),
                "frame_count": int(frames_raw or 0),
                "faststart": _has_faststart(video_path),
            }
        except Exception as exc:
            logger.warning("ffprobe metadata check failed for %s: %s", video_path, exc)

    ffmpeg = ffmpeg_exe or next(iter(_ffmpeg_candidates()), None)
    if not ffmpeg:
        raise RuntimeError("Neither ffprobe nor ffmpeg is available to verify the annotated video.")

    completed = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", video_path],
        capture_output=True,
        text=True,
    )
    info = completed.stderr or ""
    duration_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", info)
    duration_seconds = 0.0
    if duration_match:
        hours, minutes, seconds = duration_match.groups()
        duration_seconds = int(hours) * 3600 + int(minutes) * 60 + float(seconds)

    codec_name = ""
    pix_fmt = ""
    for line in info.splitlines():
        if "Video:" not in line:
            continue
        video_info = line.split("Video:", 1)[1].strip()
        codec_name = video_info.split()[0].split(",")[0].strip().lower()
        pix_match = re.search(r"\b(yuv420p|yuvj420p|yuv422p|yuv444p|nv12|rgb24|bgr24|gray)\b", video_info)
        if pix_match:
            pix_fmt = pix_match.group(1).lower()
        break

    frame_count = 0
    try:
        import imageio_ffmpeg

        frame_count, counted_seconds = imageio_ffmpeg.count_frames_and_secs(video_path)
        if duration_seconds <= 0:
            duration_seconds = float(counted_seconds or 0)
    except Exception as exc:
        logger.debug("imageio-ffmpeg frame count unavailable for %s: %s", video_path, exc)

    if frame_count <= 0:
        cap = cv2.VideoCapture(video_path)
        try:
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            if duration_seconds <= 0:
                fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
                if fps > 0:
                    duration_seconds = frame_count / fps
        finally:
            cap.release()

    return {
        "codec_name": codec_name,
        "pix_fmt": pix_fmt,
        "duration_seconds": duration_seconds,
        "frame_count": int(frame_count or 0),
        "faststart": _has_faststart(video_path),
    }


def _transcode_to_h264(source_path: str, target_path: str) -> Dict[str, object]:
    candidates = _ffmpeg_candidates()
    if not candidates:
        raise RuntimeError(
            "FFmpeg is unavailable. Install ffmpeg or imageio-ffmpeg to encode playable H.264 video."
        )

    target = Path(target_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    failures: List[str] = []
    for ffmpeg_exe in candidates:
        try:
            if target.exists():
                target.unlink()
            cmd = [
                ffmpeg_exe,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                source_path,
                "-map",
                "0:v:0",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-vf",
                "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                "-movflags",
                "+faststart",
                "-f",
                "mp4",
                str(target),
            ]
            completed = subprocess.run(cmd, capture_output=True, text=True)
            if completed.returncode != 0:
                detail = (completed.stderr or completed.stdout or "").strip()[-800:]
                raise RuntimeError(detail or f"ffmpeg exited with code {completed.returncode}")
            if not target.exists() or target.stat().st_size <= 0:
                raise RuntimeError("ffmpeg did not produce a non-empty output file")

            metadata = _probe_video_metadata(str(target), ffmpeg_exe=ffmpeg_exe)
            if metadata.get("codec_name") != "h264" or metadata.get("pix_fmt") != "yuv420p":
                raise RuntimeError(
                    f"unexpected codec/pix_fmt: {metadata.get('codec_name')}/{metadata.get('pix_fmt')}"
                )
            if int(metadata.get("frame_count") or 0) <= 0 or float(metadata.get("duration_seconds") or 0) <= 0:
                raise RuntimeError("encoded video has zero frames or zero duration")
            if not metadata.get("faststart"):
                raise RuntimeError("encoded MP4 is missing faststart moov placement")
            return metadata
        except Exception as exc:
            failures.append(f"{ffmpeg_exe}: {exc}")
            if target.exists():
                try:
                    target.unlink()
                except OSError:
                    pass

    raise RuntimeError(
        "Failed to re-encode annotated video to H.264/yuv420p/faststart. "
        + " | ".join(failures)
    )


def _output_artifact_paths(output_video_path: str, output_telemetry_path: str) -> List[str]:
    output_path = Path(output_video_path)
    return [
        str(output_path),
        str(output_path.with_suffix(".avi")),
        str(output_path.with_name(f"{output_path.stem}_web.mp4")),
        output_telemetry_path,
    ]


def _cleanup_output_files(paths: List[str]) -> None:
    for path in set(p for p in paths if p):
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError as cleanup_err:
                logger.warning(f"Could not remove partial output {path}: {cleanup_err}")


class StaticAdFilter:
    """
    Detects and filters out stationary objects (advertising hoardings,
    static stadium logos, fixed perimeter graphics) that YOLO falsely detects as people.

    Heuristic:
    - Real players are dynamic athletes: they run, shift weight, turn, and reposition.
    - Advertising boards and billboard graphics are rigidly fixed to the stadium.
    - If a track ID's center position has virtually zero displacement over multiple frames
      (movement std < 2.5 pixels over >= 12 frames), it is confirmed as a static advertisement.
    """

    def __init__(self, min_frames: int = 12, max_movement_std: float = 2.5) -> None:
        self.min_frames = min_frames
        self.max_movement_std = max_movement_std
        # track_id -> list of (cx, cy)
        self.position_history: Dict[int, List[Tuple[float, float]]] = {}
        self.confirmed_static_ids: set[int] = set()

    def update_and_filter(self, tracks: List[Dict]) -> List[Dict]:
        active_tracks = []
        for t in tracks:
            tid = t["track_id"]
            if tid in self.confirmed_static_ids:
                continue

            x1, y1, x2, y2 = t["xyxy"]
            cx = (x1 + x2) / 2.0
            cy = (y1 + y2) / 2.0

            if tid not in self.position_history:
                self.position_history[tid] = []
            self.position_history[tid].append((cx, cy))
            if len(self.position_history[tid]) > 40:
                self.position_history[tid].pop(0)

            # Check if static
            if len(self.position_history[tid]) >= self.min_frames:
                pts = np.array(self.position_history[tid])
                std_x = float(np.std(pts[:, 0]))
                std_y = float(np.std(pts[:, 1]))
                movement_std = (std_x**2 + std_y**2)**0.5

                if movement_std < self.max_movement_std:
                    logger.info(f"Filtering static advertising fixture track #{tid} (std={movement_std:.2f}px)")
                    self.confirmed_static_ids.add(tid)
                    continue

            active_tracks.append(t)

        return active_tracks


class VideoAnalysisPipeline:
    """
    Production-grade video analysis and multi-object tracking pipeline.
    """

    def __init__(
        self,
        model_path: Optional[str] = None,
        polygon_path: Optional[str] = None,
        process_every_n: int = 1,
        conf_thresh: float = 0.40,
        iou_thresh: float = 0.45,
        img_size: Optional[int] = None,
    ) -> None:
        self.model_path = model_path or settings.YOLO_MODEL_PATH
        self.polygon_path = polygon_path or str(PROJECT_ROOT / "Data" / "processed" / "pitch_polygon.json")
        self.process_every_n = max(1, process_every_n)
        self.conf_thresh = conf_thresh
        self.iou_thresh = iou_thresh
        configured_img_size = img_size if img_size is not None else settings.YOLO_IMG_SIZE
        self.img_size = max(320, min(640, int(configured_img_size)))
        cv2.setNumThreads(settings.OPENCV_NUM_THREADS)

        if not os.path.exists(self.model_path):
            raise FileNotFoundError(
                f"YOLO model not found at {self.model_path}. "
                "Download it with: python AI/models/setup_model.py"
            )

        configure_torch_runtime()
        yolo_class = _load_yolo_class()
        logger.info(f"Initializing YOLO model from {self.model_path}")
        self.model = yolo_class(self.model_path)

    def process_video(
        self,
        video_id: str,
        input_path: str,
        output_video_path: str,
        output_telemetry_path: str,
        progress_callback: Optional[Callable[[Dict], None]] = None,
        max_frames: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
    ) -> Dict:
        """
        Processes the input video file and writes:
        - Annotated MP4 video file
        - JSON telemetry file
        """
        cap = cv2.VideoCapture(input_path)
        if not cap.isOpened():
            raise RuntimeError(f"Could not open input video file: {input_path}")

        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

        if max_frames is not None and max_frames > 0:
            total_frames = min(total_frames, max_frames)

        logger.info(f"Video {video_id}: {width}x{height} @ {fps:.1f} FPS, {total_frames} frames")

        # Initialize sub-modules
        pitch_filter = PitchFilter(
            video_path=input_path,
            polygon_path=self.polygon_path,
            margin=15,
            show_overlay=False,
            debug=False,
        )
        team_classifier = TeamClassifier(history_window=30)
        referee_detector = RefereeDetector()
        static_ad_filter = StaticAdFilter()
        ball_tracker = BallTracker()
        annotator = VideoAnnotator(
            show_boxes=True,
            show_ids=True,
            show_referee=True,
            show_ball=True,
            show_trails=True,
            show_hud=True,
        )

        final_output_path = str(Path(output_video_path).with_suffix(".mp4"))
        working_output_path = final_output_path

        # Video writer setup
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        os.makedirs(os.path.dirname(final_output_path) or ".", exist_ok=True)
        writer = cv2.VideoWriter(working_output_path, fourcc, fps, (width, height))
        if not writer.isOpened():
            # Fallback to XVID in AVI, then re-encode to H.264 MP4 below.
            alt_path = str(Path(final_output_path).with_suffix(".avi"))
            writer = cv2.VideoWriter(alt_path, cv2.VideoWriter_fourcc(*"XVID"), fps, (width, height))
            if not writer.isOpened():
                _cleanup_output_files(_output_artifact_paths(final_output_path, output_telemetry_path))
                raise RuntimeError("Could not initialize annotated video writer.")
            working_output_path = alt_path

        frame_idx = 0
        ball_detected_count = 0
        all_unique_ids = set()
        team_a_ids = set()
        team_b_ids = set()
        referee_ids = set()
        per_frame_telemetry = []

        last_tracks: List[Dict] = []
        last_ball: Optional[Dict] = None

        t_start = time.perf_counter()

        while True:
            if max_frames and frame_idx >= max_frames:
                break
            ret, frame = cap.read()
            if not ret:
                break

            frame_idx += 1

            if timeout_seconds is not None and (time.perf_counter() - t_start) >= timeout_seconds:
                cap.release()
                writer.release()
                _cleanup_output_files(_output_artifact_paths(final_output_path, output_telemetry_path))
                raise TimeoutError(
                    f"Video processing exceeded the {timeout_seconds:g}-second job timeout. "
                    "Try a shorter clip or a higher frame stride."
                )

            timestamp_sec = round(frame_idx / max(1.0, fps), 3)

            # Every Nth frame: run inference and full tracking
            if frame_idx % self.process_every_n == 0 or frame_idx == 1:
                t0 = time.perf_counter()

                # Run YOLO tracking (person class 0, sports ball class 32)
                # tracker="bytetrack.yaml" provides stable tracking IDs
                try:
                    results = self.model.track(
                        source=frame,
                        tracker="bytetrack.yaml",
                        conf=self.conf_thresh,
                        iou=self.iou_thresh,
                        classes=[0, 32],
                        imgsz=getattr(self, "img_size", settings.YOLO_IMG_SIZE),
                        device="cpu",
                        persist=True,
                        verbose=False,
                    )
                except Exception:
                    cap.release()
                    writer.release()
                    _cleanup_output_files(_output_artifact_paths(final_output_path, output_telemetry_path))
                    raise

                person_tracks: List[Dict] = []
                ball_detections: List[Dict] = []

                if results and len(results) > 0 and results[0].boxes is not None:
                    res_boxes = results[0].boxes
                    track_ids = res_boxes.id.cpu().numpy() if res_boxes.id is not None else None

                    for i, box in enumerate(res_boxes):
                        cls_id = int(box.cls[0])
                        conf = float(box.conf[0])
                        x1, y1, x2, y2 = map(int, box.xyxy[0])

                        if cls_id == 0:  # person
                            tid = int(track_ids[i]) if track_ids is not None else (1000 + i)
                            person_tracks.append({
                                "track_id": tid,
                                "xyxy": (x1, y1, x2, y2),
                                "conf": round(conf, 2),
                                "cls_id": cls_id,
                            })
                        elif cls_id == 32:  # sports ball
                            ball_detections.append({
                                "xyxy": (x1, y1, x2, y2),
                                "conf": round(conf, 2),
                                "cls_id": cls_id,
                            })

                # Pitch filtering: keep only valid players with feet on the pitch (rejects TV logos, scoreboards, stands, ads)
                on_pitch_tracks = pitch_filter.filter(person_tracks, frame_shape=(height, width), frame=frame)

                # Filter out stationary advertising boards and fixed graphics
                on_pitch_tracks = static_ad_filter.update_and_filter(on_pitch_tracks)

                # Referee identification with kit separation against team kit colors
                ref_map = referee_detector.identify_referees(
                    frame=frame,
                    tracks=on_pitch_tracks,
                    centroid_a=team_classifier.centroid_a,
                    centroid_b=team_classifier.centroid_b,
                )

                # Team classification
                for pt in on_pitch_tracks:
                    tid = pt["track_id"]
                    all_unique_ids.add(tid)
                    is_ref = ref_map.get(tid, False)
                    pt["is_referee"] = is_ref

                    if is_ref:
                        if referee_detector.confirmed_referee_id == tid:
                            referee_ids.add(tid)
                        pt["classification"] = {
                            "team": "REFEREE",
                            "label": "REFEREE",
                            "confidence": 0.95,
                            "color_code": "yellow",
                            "is_gk": False,
                        }
                    else:
                        classification = team_classifier.update_and_classify(
                            frame,
                            tid,
                            pt["xyxy"],
                            is_referee=False,
                        )
                        pt["classification"] = classification
                        if classification["team"] == "Team A":
                            team_a_ids.add(tid)
                        elif classification["team"] == "Team B":
                            team_b_ids.add(tid)

                # Enforce football match rules: STRICT MAXIMUM OF 1 GK PER TEAM & GOAL DEPTH VERIFICATION
                team_classifier.enforce_team_and_gk_constraints(on_pitch_tracks, frame_shape=(height, width))

                # Ball tracking update with pitch constraint and overlay rejection
                player_boxes = [t["xyxy"] for t in on_pitch_tracks]
                ball_info = ball_tracker.update(
                    ball_detections=ball_detections,
                    player_bboxes=player_boxes,
                    frame_shape=(height, width),
                    pitch_polygon=pitch_filter.polygon,
                )
                if ball_info and ball_info.get("detected"):
                    ball_detected_count += 1

                t1 = time.perf_counter()
                current_fps = 1.0 / max(t1 - t0, 1e-6)

                last_tracks = on_pitch_tracks
                last_ball = ball_info
            else:
                # Skipped frame: reuse last tracks and ball for smooth visual continuity
                current_fps = fps

            # Render overlays onto frame
            annotated_frame = annotator.annotate_frame(
                frame=frame,
                frame_idx=frame_idx,
                tracks=last_tracks,
                ball_info=last_ball,
                proc_fps=current_fps,
            )

            # Write annotated frame
            writer.write(annotated_frame)

            # Record per-frame telemetry (sample every 3 frames for telemetry compactness)
            if frame_idx % 3 == 0 or frame_idx == total_frames:
                frame_telemetry = {
                    "frame_index": frame_idx,
                    "timestamp": timestamp_sec,
                    "tracks": [
                        {
                            "track_id": t["track_id"],
                            "team": t.get("classification", {}).get("team", "UNKNOWN"),
                            "is_gk": t.get("classification", {}).get("is_gk", False),
                            "is_referee": t.get("is_referee", False),
                            "bbox": list(t["xyxy"]),
                            "conf": t.get("conf", 0.0),
                        }
                        for t in last_tracks
                    ],
                    "ball": {
                        "detected": bool(last_ball.get("detected")) if last_ball else False,
                        "center": list(last_ball["center"]) if last_ball and last_ball.get("center") else None,
                        "conf": last_ball.get("confidence", 0.0) if last_ball else 0.0,
                    } if last_ball else {"detected": False},
                }
                per_frame_telemetry.append(frame_telemetry)

            # Report progress via callback
            if progress_callback and (frame_idx % 10 == 0 or frame_idx == total_frames):
                pct = round((frame_idx / max(1, total_frames)) * 100, 1)
                progress_callback({
                    "video_id": video_id,
                    "processed_frames": frame_idx,
                    "total_frames": total_frames,
                    "progress_percentage": pct,
                    "status": "processing",
                    "current_fps": round(current_fps, 1),
                    "players_tracked_now": len(last_tracks),
                    "team_a_count": len(team_a_ids),
                    "team_b_count": len(team_b_ids),
                    "referee_detected": bool(len(referee_ids) > 0),
                    "ball_detected": bool(last_ball.get("detected")) if last_ball else False,
                })

        cap.release()
        writer.release()

        # Re-encode to browser-compatible H.264/yuv420p/faststart MP4 and verify it.
        try:
            web_output_path = str(
                Path(final_output_path).with_name(f"{Path(final_output_path).stem}_web.mp4")
            )
            _transcode_to_h264(working_output_path, web_output_path)
            os.replace(web_output_path, final_output_path)
            if working_output_path != final_output_path and os.path.exists(working_output_path):
                os.remove(working_output_path)

            metadata = _probe_video_metadata(final_output_path)
            if metadata.get("codec_name") != "h264" or metadata.get("pix_fmt") != "yuv420p":
                raise RuntimeError(
                    f"Final output is {metadata.get('codec_name')}/{metadata.get('pix_fmt')}, expected h264/yuv420p."
                )
            if int(metadata.get("frame_count") or 0) != frame_idx:
                raise RuntimeError(
                    f"Final output frame count {metadata.get('frame_count')} does not match processed frames {frame_idx}."
                )
            if float(metadata.get("duration_seconds") or 0) <= 0:
                raise RuntimeError("Final output duration is zero.")
            if not metadata.get("faststart"):
                raise RuntimeError("Final output MP4 is missing faststart moov placement.")
            output_video_path = final_output_path
            logger.info(
                "Successfully encoded %s as H.264/yuv420p/faststart (%s frames, %.2fs).",
                output_video_path,
                metadata.get("frame_count"),
                metadata.get("duration_seconds"),
            )
        except Exception:
            _cleanup_output_files(_output_artifact_paths(final_output_path, output_telemetry_path))
            raise

        elapsed_total = round(time.perf_counter() - t_start, 2)
        ball_visibility_pct = round((ball_detected_count / max(1, frame_idx)) * 100, 1)

        summary_data = {
            "video_id": video_id,
            "status": "completed",
            "progress_percentage": 100.0,
            "total_frames": frame_idx,
            "processed_frames": frame_idx,
            "duration_seconds": round(frame_idx / max(1.0, fps), 2),
            "fps": round(fps, 1),
            "width": width,
            "height": height,
            "elapsed_processing_seconds": elapsed_total,
            "total_unique_players": len(all_unique_ids),
            "team_a_players_count": len(team_a_ids),
            "team_b_players_count": len(team_b_ids),
            "referee_detected": len(referee_ids) > 0,
            "referee_ids": list(referee_ids),
            "ball_visibility_percentage": ball_visibility_pct,
            "output_video_path": output_video_path,
            "output_codec": metadata.get("codec_name"),
            "output_pix_fmt": metadata.get("pix_fmt"),
            "output_duration_seconds": metadata.get("duration_seconds"),
            "output_frame_count": metadata.get("frame_count"),
            "output_faststart": metadata.get("faststart"),
            "telemetry_samples_count": len(per_frame_telemetry),
        }

        # Save structured telemetry JSON
        os.makedirs(os.path.dirname(output_telemetry_path), exist_ok=True)
        with open(output_telemetry_path, "w", encoding="utf-8") as f:
            json.dump({
                "summary": summary_data,
                "frames": per_frame_telemetry,
            }, f, indent=2)

        logger.info(f"Video {video_id} processing complete in {elapsed_total}s: {summary_data}")

        if progress_callback:
            progress_callback(summary_data)

        return summary_data
