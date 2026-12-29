# FootVision

FootVision is a local, CPU-friendly football video tracking demo with a match-data dashboard, plus
a prepared $0 deployment path (Render Free backend + Vercel Hobby frontend). It is
**demo-finished for short clips** (20-30 s, 720p or lower) on an 8 GB CPU-only machine. It is **not**
a production match-analytics system, and it does not compute physical pitch metrics.

**Demo status:** scoped local demo finished and Render/Vercel free-deploy preparation added (no
hosted deployment was performed by the assistant; owner steps are in [DEPLOY.md](DEPLOY.md)). See
[DEMO.md](DEMO.md) for the measured run and [docs/PRESENTATION.md](docs/PRESENTATION.md) for a
2-minute demo script.

## Limitations (read first)

- **No homography or camera calibration.** There are no distance, speed, sprint, heatmap, passing,
  or possession metrics. Positions are image pixels in the video frame (origin top-left, X right,
  Y down), not pitch coordinates.
- **ByteTrack IDs can switch, merge, or split.** Unique track counts are tracking IDs, not verified
  players or squad sizes. Team labels are HSV/CIE-Lab heuristics and can flip between frames; the
  analytics endpoint uses each track's majority label (ties resolved alphabetically).
- **Ball visibility is low with COCO.** Detection uses COCO class `sports ball`, which misses small
  and occluded balls at 720p. Ball visibility is a sampled-frame detection rate, not a guarantee.
- **No jersey OCR or player re-identification (Re-ID).** Referee identification is heuristic, not
  identity tracking.
- **CPU-only and slower than real time.** The measured 20 s clip took about 85 s on this 8 GB CPU
  host. Keep demo clips short (20-30 s) and use frame stride 3 (public-demo default; stride 2 also
  works and is faster than stride 1).
- **Not production infrastructure.** Video jobs are in memory (restarting the backend loses job
  status), there is no auth, database, queue, or multi-user isolation. Football-data endpoints need
  your own API keys; missing keys are reported honestly rather than faked.
- **Hosted free tier is a public demo.** Render Free has 512 MB RAM, sleeps after inactivity, and
  cold-starts; uploads/outputs are ephemeral; only one video job runs at a time (a second request
  gets `429`); accepted jobs are rate-limited per client; a 180 s job timeout applies. Current
  public defaults are 20 MB, 30 s, `yolov8n`, stride 3, `YOLO_IMG_SIZE=480` on Render, 1
  Torch/OpenCV thread, and cleanup of finished jobs after 30 min or 8 retained jobs. See
  [DEPLOY.md](DEPLOY.md).
- **Planned features are not implemented.** No numerical ML models (XGBoost/LightGBM), no live
  stream/URL ingestion, no player OCR, no pitch calibration.
- **Security note:** rotate any credentials that were previously stored in a local `.env` file or
  git history. Never commit `.env` files, API keys, clips, weights, or generated outputs.

## What works today

- **YOLOv8 COCO detection** (`person` and `sports ball`) with **ByteTrack** tracking.
- **Pitch polygon filtering**, turf-color/aspect-ratio checks, and a static-object filter.
- **Jersey color team classification** into Team A / Team B, heuristic **referee** detection, and
  basic **ball tracking** with short-occlusion smoothing.
- **Annotated MP4 output** and sampled tracking telemetry JSON in `BackEnd/Data/`.
- **Telemetry-only honest analytics** from the saved JSON (no inference rerun): unique tracks, team
  track counts, ball visibility, observed track duration, and average image position per track.
- **Next.js dashboard** for video upload/processing, side-by-side annotated playback, telemetry,
  and the honest analytics panel with its limitations box.
- **Football data clients** for football-data.org, API-Football, Sportmonks, and Apify FotMob when
  keys are configured, plus a basic Poisson forecast demo.

### Not implemented (do not assume from UI wording)

- Jersey number / text OCR, player re-identification.
- Pitch homography / calibration, distance, speed, sprint, heatmap, possession.
- XGBoost / LightGBM models.
- PostgreSQL, Redis, Celery, authentication, persistent multi-user jobs.
- Live stream ingestion or remote video URL ingestion.

## Measured Phase 2 demo results

Environment: Windows host, 8 GB RAM, CPU-only PyTorch (`torch 2.14.0+cpu`, CUDA unavailable),
`yolov8n.pt`. The measured run set local caps `MAX_UPLOAD_SIZE_MB=50`,
`MAX_VIDEO_DURATION_SECONDS=60`; current public-demo defaults are 20 MB / 30 s, and the measured
4.2 MB / 20.0 s clip is within both.

| Item | Measured result |
| --- | --- |
| Clip | `Data/raw/demo_clip_20s.mp4`: 20.0 s, 720x720, 30 fps, 600 frames, 4,230,822 bytes (local, gitignored) |
| Processing | 84.39 s pipeline / 85.23 s wall upload-to-complete; 600/600 frames; stride 3 (200 inferences) |
| Speed | 3.3 inference FPS reported; ~7.1 rendered frames/s end-to-end (~0.24x real time) |
| Memory | Backend process-tree peak RSS 382.6 MB; min system-available RAM 317.7 MB on this busy host |
| Tracking | 97 unique ByteTrack IDs; 12 tracks changed team label; 4 tracks flagged referee on at least one sample |
| Honest team counts | Majority label per track: Team A 56, Team B 38, REFEREE 3 (= 97 IDs). Earlier per-frame label sets 60/45 overlap and are not squad counts |
| Ball | Pipeline status: 5.2% (31 detections / 600 processed frames); telemetry-only analytics: **15.5%** (31 / 200 sampled frames) |
| Output | Annotated MP4 4,199,784 bytes; OpenCV decoded 600/600 frames; ffmpeg full decode return code 0; telemetry JSON 200 samples (357,213 bytes) |
| Verification | Stream/download 200; analytics 200; frontend build passed; Next server 200 and headless Chrome rendered the video tab |

The complete run notes, API examples, and caveats are in [DEMO.md](DEMO.md).

## Architecture

```text
FrontEnd (Next.js/React/TypeScript)
  └─ VideoProcessor
       ├─ POST /api/v1/video/upload (file + process_every_n/max_frames)
       ├─ polls GET /api/v1/video/status/{id}
       ├─ GET /api/v1/video/tracking/{id}        -> telemetry JSON
       ├─ GET /api/v1/analytics/match/{id}       -> telemetry-only analytics
       └─ plays GET /api/v1/video/original|stream/{id}, downloads /download/{id}
                         │
BackEnd (FastAPI)
  ├─ app/api/v1/endpoints/video.py        upload safety, in-memory jobs, playback
  ├─ app/services/video_analysis_service.py
  │     YOLO + ByteTrack + pitch/team/referee/ball filters
  │     -> annotated_<id>.mp4 + tracking_<id>.json
  ├─ app/services/telemetry_analytics.py  reads tracking_<id>.json only
  │     -> unique tracks, team counts, ball %, durations, avg image positions
  ├─ app/api/v1/endpoints/analytics.py    GET /analytics/match/{id}
  └─ app/services/football_data, api_football...  optional live data clients
                         │
AI/ (Python helpers)
  └─ detection / tracking / team_classifier / referee_detector / ball_tracker / pitch_filter
                         │
Storage (local, gitignored)
  ├─ BackEnd/Data/uploads/                uploaded clips
  └─ BackEnd/Data/processed/              annotated MP4 + tracking JSON
```

The analytics layer never reruns a model and never invents pitch metrics: it loads the saved
telemetry JSON and returns image-space observations plus the limitations list.

## Tech stack

- **Backend:** Python, FastAPI, Uvicorn, Pydantic v2, python-multipart, python-dotenv, httpx, pytest.
- **Computer vision:** Ultralytics YOLOv8 + ByteTrack, PyTorch (CPU), OpenCV, NumPy,
  imageio-ffmpeg (web-compatible H.264 encoding).
- **Frontend:** Next.js 16.3.7 (webpack), React 19.2.8, TypeScript 5, Tailwind CSS 4,
  lucide-react.
- **Data clients:** football-data.org, API-Football, Sportmonks, Apify FotMob (optional keys).
- **Storage:** local files for demo outputs; in-memory video job status (no database/queue).
- **Deployment:** Render Free Python web service + Vercel Hobby; see [DEPLOY.md](DEPLOY.md). Optional
  Docker files remain for a paid Hugging Face Space.

## Setup

### 1. Environment variables

Copy the example files and fill in your own values. Never commit `.env` files or real keys.

```powershell
Copy-Item BackEnd\.env.example BackEnd\.env
Copy-Item FrontEnd\.env.example FrontEnd\.env.local
```

`BackEnd/.env` video demo defaults (keys are optional and empty in `.env.example`):

```dotenv
FOOTBALL_DATA_API_KEY=
API_FOOTBALL_KEY=
SPORTMONKS_API_TOKEN=
APIFY_API_TOKEN=
FRONTEND_ORIGIN=http://localhost:3000
BACKEND_CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000
MAX_UPLOAD_SIZE_MB=20
MAX_VIDEO_DURATION_SECONDS=30
FRAME_STRIDE=3
JOB_TIMEOUT_SECONDS=180
RATE_LIMIT_MAX_REQUESTS=5
RATE_LIMIT_WINDOW_SECONDS=600
TORCH_NUM_THREADS=1
OPENCV_NUM_THREADS=1
YOLO_IMG_SIZE=640
JOB_RETENTION_SECONDS=1800
MAX_STORED_JOBS=8
# YOLO_MODEL_PATH=/absolute/path/to/AI/models/yolov8n.pt
```

`FrontEnd/.env.local` (the limit values are optional and default to the same public-demo values):

```dotenv
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
NEXT_PUBLIC_MAX_UPLOAD_SIZE_MB=20
NEXT_PUBLIC_MAX_VIDEO_DURATION_SECONDS=30
NEXT_PUBLIC_DEFAULT_FRAME_STRIDE=3
```

### 2. Backend (Python)

From the repository root (PowerShell example):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r BackEnd\requirements.txt
.\.venv\Scripts\python.exe AI\models\setup_model.py
cd BackEnd
..\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

`setup_model.py` downloads the pretrained COCO `yolov8n.pt` weights into `AI/models/` and verifies
the `person` class. Weights are gitignored. The video demo works without any football API keys.

### 3. Frontend

```powershell
cd FrontEnd
npm install
npm run build
npm run start
```

If PowerShell blocks `npm.ps1`, use `npm.cmd run build` / `npm.cmd run start`. Open
`http://localhost:3000/#video`.

## Demo steps

Full measured steps, clip requirements, failure states, and limitations are in **[DEMO.md](DEMO.md)**.
Short version:

1. Prepare a 20-30 s, <=720p clip (within the 20 MB / 30 s defaults). Do not commit clips.
2. Start the backend and frontend as above.
3. Open `http://localhost:3000/#video`; keep the default **CPU Default (Every 3rd Frame -
   Recommended)** and choose **Complete Video (Full Duration)**; upload the clip.
4. Watch progress poll, then play original vs annotated video, inspect telemetry, and view the
   **Honest Telemetry Analytics** panel and limitations box.
5. Keep expectations honest: the measured 20 s run took ~85 s on 8 GB CPU, with 97 track IDs and
   low COCO ball visibility.

For presenting, use the timed 2-minute script and Q&A in **[docs/PRESENTATION.md](docs/PRESENTATION.md)**.

## Free deployment preparation (Render Free + Vercel Hobby)

The repository includes a root `render.yaml` Blueprint, pinned CPU deployment requirements,
environment-driven CORS, and public demo safeguards (20 MB / 30 s limits, stride 3, one active job,
per-client rate limit, 180 s job timeout). The backend is tuned for Render Free's 512 MB RAM:
`YOLO_IMG_SIZE=480`, 1 Torch/OpenCV thread, cleanup of failed/old outputs, and clear out-of-memory
errors. **Owner accounts are required**; follow **[DEPLOY.md](DEPLOY.md)** for exact Render/Vercel
steps, verification checks, free-tier sleep/ephemeral caveats, quota cleanup, and the optional paid
Hugging Face Docker note. No secrets belong in code or chat, and the local demo remains unchanged.

## Screenshots (placeholders and capture instructions)

No screenshots are committed yet. Add them locally under `docs/screenshots/` after running the demo
and checking that no API keys, personal browser data, or unlicensed broadcast footage are visible.

| Placeholder | Suggested path | What to capture |
| --- | --- | --- |
| Dashboard overview | `docs/screenshots/01-dashboard.png` | Landing dashboard / Matches tab |
| Video upload | `docs/screenshots/02-video-upload.png` | Video tab with settings and upload drop zone |
| Annotated playback | `docs/screenshots/03-annotated-playback.png` | Side-by-side original + annotated video after completion |
| Honest analytics | `docs/screenshots/04-honest-analytics.png` | Telemetry analytics cards, limitations box, track table |
| Telemetry table | `docs/screenshots/05-telemetry.png` | Expanded per-frame telemetry log |

Instructions:

1. Run the app per [DEMO.md](DEMO.md) and wait for `AI Video Tracking Analysis Complete!`.
2. Use a desktop browser window at least 1440 px wide; capture the relevant section cleanly.
3. Save as PNG under `docs/screenshots/` with the names above. Do not add API keys or private data.
4. Once images exist, embed them in this section with markdown such as
   `![Honest analytics](docs/screenshots/04-honest-analytics.png)`.

<!-- Screenshot placeholder: docs/screenshots/01-dashboard.png -->
<!-- Screenshot placeholder: docs/screenshots/02-video-upload.png -->
<!-- Screenshot placeholder: docs/screenshots/03-annotated-playback.png -->
<!-- Screenshot placeholder: docs/screenshots/04-honest-analytics.png -->
<!-- Screenshot placeholder: docs/screenshots/05-telemetry.png -->

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd FrontEnd
npm.cmd run build   # use npm.cmd if PowerShell blocks npm.ps1
```

Current result: **67 passed**, 1 Starlette/httpx deprecation warning; Next.js production
build succeeds (native SWC `.node` warning on this host falls back to WASM). The suite covers secret
scanning, upload validation, pipeline helpers, telemetry-only analytics honesty (including a check
that no speed/distance/heatmap/possession/sprint keys are returned), public-deploy safeguards
(rate limit, busy guard, job timeout, cleanup), and Render Free config/low-RAM/OOM/pruning checks.

## API overview

- `GET /api/v1/health` - service health.
- `POST /api/v1/video/upload?max_frames=&process_every_n=` - validate and upload a clip (default
  caps 20 MB / 30 s, stride 3); starts background tracking. Returns `429` with a clear busy/rate
  message when one job is active or the per-client limit is reached.
- `POST /api/v1/video/process-sample?max_frames=&process_every_n=` - process the local sample clip;
  same busy/rate/limit safeguards.
- `GET /api/v1/video/status/{video_id}` - in-memory job status and pipeline summary.
- `GET /api/v1/video/stream/{video_id}`, `/original/{video_id}`, `/download/{video_id}` - playback
  and download.
- `GET /api/v1/video/tracking/{video_id}` - sampled tracking telemetry JSON.
- `GET /api/v1/analytics/match/{video_id}` - telemetry-only analytics: unique tracks, team track
  counts, ball visibility, observed track durations, average image positions (px), limitations.
  Returns 404 when telemetry is missing; incomplete in-memory jobs return 400.
- Football data routes under `/api/v1/football`, `/api/v1/calendar`, `/api/v1/apify`.
- `POST /api/v1/prediction/predict` - basic Poisson forecast demo (placeholder parameters).

## Licence notes

- This repository's own code is under the Apache-2.0 licence (`LICENSE`).
- **Ultralytics YOLO and pretrained `yolov8n.pt` weights are AGPL-3.0.** Review obligations before
  distributing or offering this as a network service; commercial use may require a separate
  Ultralytics licence.
- Football data providers (football-data.org, API-Football, Sportmonks, Apify FotMob) have their
  own terms and rate limits; use your own keys and respect provider licences.
- Uploaded clips, generated outputs, and model weights are gitignored and must not be committed.
  Ensure you have rights to any clip used in a demo or screenshot.

## Project conventions

- Keep credentials in environment variables only; `.env` files are gitignored.
- Do not commit model weights, uploaded videos, annotated videos, or tracking JSON outputs.
- Analytics endpoints must not invent distance/speed/heatmap/possession metrics without a real
  homography/calibration step.
