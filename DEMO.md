# FootVision Local CPU Demo (Measured)

This is the proven, low-resource demo path for an 8 GB CPU-only machine. It uses a short clip,
`yolov8n`, frame stride 3, and current server-side defaults of 20 MB / 30 s. No model training,
GPU, or external video download is required. For the prepared Render Free + Vercel hosted path,
see [DEPLOY.md](DEPLOY.md).

## Measured result

Run on a Windows host with 8 GB RAM, CPU-only PyTorch (`torch 2.14.0+cpu`, CUDA unavailable),
`yolov8n.pt`, and (at the time of the measured run) local caps `MAX_UPLOAD_SIZE_MB=50`,
`MAX_VIDEO_DURATION_SECONDS=60`. Current defaults are 20 MB / 30 s; the measured 4.2 MB / 20.0 s
clip is valid under both.

| Item | Measured value |
| --- | --- |
| Demo clip | `Data/raw/demo_clip_20s.mp4`, 20.0 s, 720x720, 30 fps, 600 frames, 4,230,822 bytes |
| Clip source | Existing local `Data/raw/test.mp4` (113 s) trimmed locally to 20 s; both files are gitignored |
| Upload request | `POST /api/v1/video/upload?process_every_n=3` (no `max_frames` cap) |
| Upload -> completed (wall) | **85.23 s** |
| Pipeline processing time | **84.39 s** |
| Frames | **600 processed / 600 total** |
| Reporting FPS | **3.3 FPS** inference throughput (200 YOLO inferences, every 3rd frame); **~7.1 rendered frames/s** end-to-end |
| Unique ByteTrack IDs | **97** |
| Pipeline status team IDs | **60 / 45** (Team A/B per-frame label sets; sets can overlap when one ID changes label, so not a squad count) |
| Telemetry majority team tracks | **56 Team A / 38 Team B / 3 REFEREE** (= 97 IDs); 12 tracks changed team label; ties resolved alphabetically |
| Referee detected | Yes (4 referee-flagged track IDs; 3 majority REFEREE) |
| Ball visibility | Pipeline status **5.2%** (31 detections / 600 processed frames); telemetry-only analytics **15.5%** (31 / 200 sampled frames) |
| Telemetry JSON | Valid, 200 sampled frames (357,213 bytes) |
| Backend peak RSS (process tree) | **382.6 MB** |
| Minimum system available RAM | **317.7 MB** (host already had other apps open; no RAM abort) |
| Annotated MP4 | 4,199,784 bytes, 720x720, 30 fps, 600 frames; OpenCV decoded 600/600 frames; ffmpeg full decode returned 0 |
| Stream / download | `GET /stream/{id}` 200 `video/mp4`; `GET /download/{id}` 200, same 4,199,784 bytes |
| Analytics | `GET /api/v1/analytics/match/{id}` 200, telemetry-only unique tracks, team counts, ball visibility, per-track observed duration and average image position (px); explicit no speed/distance/heatmap/possession |
| CORS | `access-control-allow-origin: http://localhost:3000` observed |

### After the run

- `pytest -q` at Phase 2: **49 passed**, 1 Starlette/httpx deprecation warning. After Phase 5 deploy
  safeguards were added, the suite was **56 passed**; after Phase 6 Render Free preparation it is
  **67 passed** (same single warning).
- `npm run build` in `FrontEnd`: succeeded (Next.js 16.3.7, webpack). The host's native SWC
  `.node` binary fails to load, so Next falls back to WASM; the build completes normally.
- Frontend smoke check: `next start` served `http://127.0.0.1:3000/` with 200; headless Chrome
  rendered `http://127.0.0.1:3000/#video` and showed the "Match Video Intelligence" heading,
  upload drop zone, and "Inference Settings"; the built client bundle contains the default API
  base `http://localhost:8000/api/v1`.
- The upload -> poll status -> tracking -> analytics -> stream -> download request sequence was
  executed end-to-end against the live backend (the same sequence `VideoProcessor.tsx` performs).
  A browser click-through upload was deliberately not repeated, to keep the 20 s demo clip
  processed once and because free RAM on this host was already tight (the separate headless
  Chrome render peaked at 551 MB RSS).

## Clip requirements

- 20-30 s, 720p or lower, H.264 MP4 is ideal for this demo (10-20 s is safer on the Render Free
  backend with its 180 s job timeout and 512 MB RAM limit).
- Upload limit: **20 MB** and **30 s** by default (`MAX_UPLOAD_SIZE_MB`,
  `MAX_VIDEO_DURATION_SECONDS`; override in `BackEnd/.env` for local experiments).
- Use your own short football clip, or trim an existing local sample. Do not commit clips;
  `Data/raw/` is gitignored.
- If you only have the 113 s `Data/raw/test.mp4`, trim it first; it exceeds the 30 s upload cap
  (and the older 60 s cap too).

## Setup (PowerShell)

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r BackEnd\requirements.txt
Copy-Item BackEnd\.env.example BackEnd\.env
Copy-Item FrontEnd\.env.example FrontEnd\.env.local
.\.venv\Scripts\python.exe AI\models\setup_model.py
```

`setup_model.py` downloads `AI/models/yolov8n.pt` once (gitignored) and verifies it. Optional
football-data API keys are not needed for the video demo; leave them blank.

## Run the demo

### 1. Backend

```powershell
cd BackEnd
..\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Check health from another terminal:

```powershell
curl.exe http://127.0.0.1:8000/api/v1/health
```

### 2. Frontend

```powershell
cd FrontEnd
npm install
npm run build
npm run start
```

If PowerShell blocks `npm.ps1`, use `npm.cmd` (for example `npm.cmd run build`). Open
`http://localhost:3000/#video`.

To reproduce the measured run in the UI:

1. Keep **Processing Mode** at the default **CPU Default (Every 3rd Frame - Recommended)**.
2. Set **Sample Duration** to **Complete Video (Full Duration)**. The default 180-frame option
   is a faster ~6 s preview and will not process the whole 20 s clip.
3. Click the upload drop zone and choose `Data\raw\demo_clip_20s.mp4`.
4. Wait through the progress stepper; the page polls `/video/status/{id}` and loads telemetry.
5. Play the side-by-side original and annotated videos, inspect the tracking cards and telemetry
   table, and use **Download Annotated MP4**.

### 3. API alternative

From the repository root, with the backend running:

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/v1/video/upload?process_every_n=3" -F "file=@Data/raw/demo_clip_20s.mp4"
```

Copy the returned `video_id`, then poll and fetch results:

```powershell
curl.exe "http://127.0.0.1:8000/api/v1/video/status/<video_id>"
curl.exe "http://127.0.0.1:8000/api/v1/video/tracking/<video_id>"
curl.exe "http://127.0.0.1:8000/api/v1/analytics/match/<video_id>"
curl.exe -o annotated.mp4 "http://127.0.0.1:8000/api/v1/video/download/<video_id>"
```

Outputs are written to `BackEnd/Data/processed/annotated_<video_id>.mp4` and
`tracking_<video_id>.json`; both are gitignored. Delete them and `BackEnd/Data/uploads/` when
done to reclaim disk space.

## Failure states

The test suite covers these behaviors:

- Unsupported file extension, empty file, or non-video bytes with a `.mp4` extension: rejected.
- File larger than `MAX_UPLOAD_SIZE_MB`: rejected with 413 (the UI also pre-checks 20 MB).
- Video longer than `MAX_VIDEO_DURATION_SECONDS`: rejected with 400 (for example, the 113 s
  `Data/raw/test.mp4` with the 30 s default; the UI also pre-checks 30 s).
- Second upload while a job is active: `429` with a clear busy message (`Retry-After: 30`); no
  queue and only one active job at a time.
- More than 5 accepted video jobs per client in 10 minutes: `429` rate-limit message with
  `Retry-After`; invalid uploads do not consume quota.
- Job exceeding `JOB_TIMEOUT_SECONDS` (default 180 s): marked failed with a timeout message and
  partial output is removed.
- Missing model weights: `VideoAnalysisPipeline` raises `FileNotFoundError` telling you to run
  `python AI/models/setup_model.py` (asserted in `Tests/backend/test_video_pipeline.py`).
- Unknown video id on status/stream/download: 404.

## Known limitations

- Measured speed is slower than real time on this CPU: a 20 s clip took ~85 s (~0.24x real time)
  with stride 3. Keep clips short and expect longer full-match runs to be impractical on 8 GB.
- Counts are ByteTrack track-ID counts, not verified squad headcounts. ID switches and per-frame
  team-label flips can inflate or overlap per-frame Team A/B label sets (60/45 here); the
  telemetry analytics majority-label counts (56/38/3) still count track IDs, not squad members.
- Ball visibility is low here: pipeline status reports 5.2% (31/600 processed frames) and
  telemetry-sampled detection rate is 15.5% (31/200 sampled frames), because the ball is small at
  720p and COCO's `sports ball` class misses occlusions. Both definitions are reported explicitly.
- No jersey OCR, player Re-ID, homography/calibration, distance, speed, sprint, heatmap, or
  possession analytics. `/analytics/match/{video_id}` returns image-space track observations only
  (average bbox centers in original video pixels; origin top-left).
- Video jobs are in memory only; restarting the backend loses job status (generated files remain
  on disk).
- Ultralytics YOLO and its pretrained `yolov8n.pt` weights are AGPL-3.0; review the licence
  before distribution or network-service use.
- Local `BackEnd/.env` and git history previously contained exposed keys; rotate any credentials
  that were ever stored there. This demo does not print or commit secrets.
