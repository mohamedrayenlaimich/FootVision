# FootVision

**Status: in development.** FootVision is a football match video analysis and match-data dashboard. The current
working scope is computer-vision tracking on uploaded video clips plus live football data clients. Several planned
features are not implemented yet (see [Current scope](#current-scope) and [Not implemented](#not-implemented)).

## Repository layout

- `AI/` - YOLO detection, ByteTrack tracking helpers, jersey color team classification, referee and ball heuristics
- `BackEnd/` - FastAPI backend, video analysis pipeline, football data API clients
- `FrontEnd/` - Next.js / React / TypeScript dashboard
- `Tests/` - pytest test suite
- `Data/` - pitch polygon input and generated data (generated outputs are gitignored)

## Current scope

Implemented today:

- **YOLO COCO detection** of `person` (class 0) and `sports ball` (class 32) using Ultralytics YOLOv8.
- **ByteTrack** multi-object tracking via Ultralytics `model.track(..., tracker="bytetrack.yaml")`.
- **Pitch filtering** with a saved pitch polygon and turf-color/aspect-ratio heuristics, plus a static-object filter.
- **Jersey color team classification** into Team A / Team B using torso HSV / Lab color clustering (no jersey number
  recognition), plus heuristic **referee** detection and basic ball tracking for short occlusions.
- **Annotated MP4 output** and structured tracking telemetry JSON (sampled bounding boxes, team labels, ball state).
- **Live match data clients** for football-data.org, API-Football, Sportmonks and Apify FotMob (only when the
  corresponding environment keys are set).
- **Basic Poisson forecast endpoint** using default placeholder team parameters (not yet fed by live team form).
- Frontend dashboard for matches, calendar, API-Football match statistics, video upload/processing, and forecast demo.

### Not implemented

The following are **not** implemented and must not be assumed from older docs or UI wording:

- Jersey number / text OCR
- Player re-identification (Re-ID)
- Pitch homography / camera calibration, and therefore **no distance, speed, sprint or heatmap metrics**
- XGBoost / LightGBM models
- PostgreSQL, Redis, or Celery
- Live stream ingestion or remote video URL ingestion
- Authentication / multi-user job persistence (video jobs are kept in memory)

## Setup

### 1. Environment variables

Copy the example files and fill in your own values. Never commit `.env` files or real keys.

```bash
cp BackEnd/.env.example BackEnd/.env
cp FrontEnd/.env.example FrontEnd/.env.local
```

`BackEnd/.env` keys (empty placeholders in `.env.example`):

```dotenv
FOOTBALL_DATA_API_KEY=
API_FOOTBALL_KEY=
SPORTMONKS_API_TOKEN=
APIFY_API_TOKEN=
```

Optional backend settings:

- `MAX_UPLOAD_SIZE_MB` (default `50`)
- `MAX_VIDEO_DURATION_SECONDS` (default `60`)
- `FRAME_STRIDE` (default `2`, runs inference every Nth frame for CPU demos)
- `YOLO_MODEL_PATH` (default `AI/models/yolov8n.pt`)

`FrontEnd/.env.local`:

```dotenv
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
```

### 2. Backend (Python)

From the repository root (PowerShell example):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r BackEnd\requirements.txt
```

Run the API from `BackEnd/`:

```powershell
cd BackEnd
uvicorn main:app --reload --port 8000
```

### 3. Model download

The default model for the CPU demo is **`yolov8n.pt`** (small, CPU-friendly). Download it into `AI/models/`:

```powershell
.\.venv\Scripts\python.exe AI\models\setup_model.py
```

The script downloads the pretrained COCO `yolov8n.pt` weights through Ultralytics and verifies the `person` class.
Model weights (`*.pt`) are gitignored.

**Licence note:** Ultralytics YOLO and its pretrained weights are distributed under **AGPL-3.0**. Review the
obligations before distributing or using this project as a network service; commercial use may require a separate
Ultralytics licence. See the Ultralytics repository for current terms.

### 4. Frontend (Next.js)

```powershell
cd FrontEnd
npm install
npm run dev
```

Set `NEXT_PUBLIC_API_URL` in `FrontEnd/.env.local` for non-local backends. If unset, the frontend defaults to
`http://localhost:8000/api/v1` for local development.

### 5. Local CPU demo

See [DEMO.md](DEMO.md) for a measured end-to-end run on an 8 GB CPU-only machine, including clip requirements,
frontend steps, failure states, and known limitations.

## Video upload safety

`POST /api/v1/video/upload` enforces:

- Allowed extensions: `.mp4`, `.avi`, `.mov`, `.mkv` (other files are rejected with a clear error)
- Maximum file size: `MAX_UPLOAD_SIZE_MB` (default 50 MB), streamed to disk in chunks instead of loading into RAM
- Maximum duration: `MAX_VIDEO_DURATION_SECONDS` (default 60 s), checked by reading video metadata with OpenCV
- Uploaded files must be readable videos; non-video content with a video extension is rejected
- Filenames are sanitized and prefixed with a generated UUID
- Partial uploads are deleted on rejection

The demo uses frame stride (`process_every_n`, default `FRAME_STRIDE=2`) and an optional `max_frames` preview cap to
stay usable on an 8 GB CPU machine. Uploaded clips and generated outputs are gitignored.

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest
cd FrontEnd; npm run build
```

The test suite includes a secret scan over tracked files, upload validation tests, and the existing API/pipeline
unit tests.

## API overview

- `GET /api/v1/health` - service health
- `POST /api/v1/video/upload?max_frames=&process_every_n=` - upload and start tracking
- `GET /api/v1/video/status/{video_id}` - job status and tracking counts
- `GET /api/v1/video/stream/{video_id}`, `/original/{video_id}`, `/download/{video_id}` - video playback/download
- `GET /api/v1/video/tracking/{video_id}` - tracking telemetry JSON
- `GET /api/v1/analytics/match/{video_id}` - honest tracking summary (counts only; no speed/distance/heatmap)
- Football data routes under `/api/v1/football`, `/api/v1/calendar`, `/api/v1/apify`
- `POST /api/v1/prediction/predict` - basic Poisson forecast demo

## Project conventions

- Keep credentials in environment variables only; `.env` files are gitignored.
- Do not commit model weights, uploaded videos, annotated videos, or tracking JSON outputs.
- Analytics endpoints must not invent distance/speed/heatmap metrics without a real homography/calibration step.
