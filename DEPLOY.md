# Free Deployment Guide: Render Free + Vercel Hobby

This guide prepares the FootVision demo for **$0 hosting with no credit card** and without committing
secrets or deploying on your behalf. You need two free accounts (owner action required):

- **Backend:** [Render](https://render.com), **Free** web service from the repository's `render.yaml`
- **Frontend:** [Vercel](https://vercel.com/new), **Hobby** plan, root directory `FrontEnd`

No GPU is required. The backend is CPU-only (`torch==2.14.0+cpu`), uses `yolov8n`, and is tuned for
Render Free's **512 MB RAM** and single worker. If either provider asks for payment information,
stop and use the local demo in [README.md](README.md).

> **Scope:** this is a public demo, not production infrastructure. Jobs are in memory, files are
> ephemeral, there is no auth/database/queue, and abuse controls are conservative limits, not a
> security boundary. Ultralytics YOLO and `yolov8n.pt` are **AGPL-3.0**; review obligations before
> commercial or network-service use. Never put API keys or `.env` files in git, build commands, this
> guide, or chat.

## 1. Public demo limits and low-RAM defaults

These are enforced by `BackEnd/app/core/config.py` and `video.py` and displayed by the frontend:

| Control | Render default | Environment variable |
| --- | --- | --- |
| Max upload size | 20 MB | `MAX_UPLOAD_SIZE_MB` |
| Max video duration | 30 s | `MAX_VIDEO_DURATION_SECONDS` |
| Model | `yolov8n.pt` | `YOLO_MODEL_PATH` |
| Default frame stride | 3 | `FRAME_STRIDE` |
| Job timeout | 180 s | `JOB_TIMEOUT_SECONDS` |
| Concurrent jobs | 1 active job (second request gets `429` busy) | fixed in code |
| Rate limit | 5 accepted video jobs / client / 10 min | `RATE_LIMIT_MAX_REQUESTS`, `RATE_LIMIT_WINDOW_SECONDS` |
| Inference image size | 480 px on Render (`320-640` clamp; local default 640) | `YOLO_IMG_SIZE` |
| Torch / OpenCV threads | 1 each | `TORCH_NUM_THREADS`, `OPENCV_NUM_THREADS` |
| Retained finished jobs | 8 jobs / 30 min | `MAX_STORED_JOBS`, `JOB_RETENTION_SECONDS` |

`render.yaml` also sets `OMP_NUM_THREADS`, `MKL_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, and
`NUMEXPR_NUM_THREADS` to `1`. The backend caps finished-job storage and deletes old/stale uploads,
annotated videos, web-transcoded files, and telemetry JSON. Failed, timed-out, and out-of-memory jobs
are marked `failed` with a clear message and their partial artifacts are removed.

Video job routes (`POST /video/upload` and `POST /video/process-sample`) return clear `429` errors
when the analyzer is busy or the client rate limit is reached; invalid uploads do not consume the
quota. The rate limiter is in-memory per process and resets on restart. Errors are honest: no fake
metrics or fallback results. The same measured CPU limitations from [README.md](README.md) apply.

Frontend limits are build-time `NEXT_PUBLIC_*` values and should match the backend:

```dotenv
NEXT_PUBLIC_MAX_UPLOAD_SIZE_MB=20
NEXT_PUBLIC_MAX_VIDEO_DURATION_SECONDS=30
NEXT_PUBLIC_DEFAULT_FRAME_STRIDE=3
```

## 2. Deploy the backend to Render Free

The repository root contains `render.yaml`, a Render Blueprint for one free Python web service:

- `rootDir: BackEnd`
- Build: installs pinned CPU wheels from `BackEnd/requirements-deploy.txt`, then runs
  `python ../AI/models/setup_model.py` to download and verify `yolov8n.pt` at build time
- Start: `uvicorn main:app --host 0.0.0.0 --port $PORT --workers 1`
- Health check: `/api/v1/health`
- Python `3.11.9`, `plan: free`, manual deploys (`autoDeploy: false`)

### 2.1 Create the Blueprint service

1. Push this repository to GitHub (already done if you are reading the pushed `main` branch).
2. Sign in to <https://dashboard.render.com> with GitHub. Do **not** add a payment method.
3. Choose **New + -> Blueprint**, select the FootVision repository and branch `main`, and apply.
   Render reads the root `render.yaml`.
4. Review the service before applying:
   - Service name `footvision-api`, runtime Python, **Free** plan
   - Root directory `BackEnd`
   - The build/start commands and health check above
   - `FRONTEND_ORIGIN` is a required placeholder (`sync: false`). Enter
     `http://localhost:3000` for now, or your Vercel URL if you already deployed the frontend.
     You will update this in section 3.
   - Keep the public limits, stride 3, thread settings, and `YOLO_IMG_SIZE=480`.
5. Confirm there is no paid plan/card requirement. If Render asks for payment information, stop.
6. Apply and wait for the first build. It downloads CPU PyTorch/Ultralytics and `yolov8n.pt` (~6 MB);
   the model is not committed to git. The first build can take several minutes.

### 2.2 Record the backend URL and check health

Render gives the service a URL such as `https://<render-service>.onrender.com`. Verify:

```powershell
curl.exe https://<render-service>.onrender.com/api/v1/health
```

Expected JSON contains `"status":"online"`. The API base is that URL plus `/api/v1`. The first
request after idle can take 30-90 seconds to wake the free service.

**Build notes:** the build installs CPU PyTorch and Ultralytics and downloads `yolov8n.pt` with
`AI/models/setup_model.py`; weights remain gitignored. Start with a single uvicorn worker because jobs
are in-memory and the pipeline is a process-wide singleton. If the build fails, check the Render
build log and use the local demo in [README.md](README.md) as the fallback.

## 3. Deploy the frontend to Vercel

1. Sign in to <https://vercel.com/new> with GitHub and use the free **Hobby** plan (no card).
2. Import the FootVision repository and configure:
   - **Root Directory:** `FrontEnd`
   - **Framework Preset:** Next.js (auto-detected)
   - **Build Command:** `npm run build` (default; runs `next build --webpack`)
   - **Install Command:** `npm install` (default, uses `package-lock.json`)
   - **Output Directory:** `.next` (default)
3. Add environment variables for **Production** (and Preview if you want preview deployments):

   ```dotenv
   NEXT_PUBLIC_API_URL=https://<render-service>.onrender.com/api/v1
   NEXT_PUBLIC_MAX_UPLOAD_SIZE_MB=20
   NEXT_PUBLIC_MAX_VIDEO_DURATION_SECONDS=30
   NEXT_PUBLIC_DEFAULT_FRAME_STRIDE=3
   ```

   `NEXT_PUBLIC_*` values are embedded at build time. Change them in Vercel and redeploy if you
   change the backend URL or limits.
4. Deploy. Copy the production URL (for example `https://footvision-demo.vercel.app`).
5. Go back to the Render service -> **Environment** and set `FRONTEND_ORIGIN` to that Vercel
   production origin with no trailing slash. For multiple origins, use comma-separated values in
   `FRONTEND_ORIGIN`. Save; trigger **Manual Deploy** if Render does not restart automatically.
   Do not use `*`.

Use the free plans with no paid add-ons. Avoid committing any `.env` file to either project.

## 4. Verify the deployed demo

1. Health check:

   ```powershell
   curl.exe https://<render-service>.onrender.com/api/v1/health
   ```

2. CORS check (replace origins):

   ```powershell
   curl.exe -i -H "Origin: https://<vercel-project>.vercel.app" https://<render-service>.onrender.com/api/v1/health
   ```

   The response should include `access-control-allow-origin: https://<vercel-project>.vercel.app`.

3. Open the Vercel URL -> **Video Pipeline**. Before uploading you should see the public limits:
   max 20 MB, max 30 s, YOLOv8n, default stride 3, one job at a time.
4. Upload a short 10-20 s, <=720p clip (H.264 MP4 is best). The first request may wait for Render
   to wake. Confirm validation rejects an oversized file or a clip longer than 30 s in the UI/API,
   then confirm progress, annotated playback, original playback, telemetry, honest analytics, and
   download all work.
5. While a job is running, a second upload should show the busy `429` message. After 5 accepted jobs
   from the same client in 10 minutes, uploads should return the rate-limit `429` message.
6. Confirm analytics IDs and limitations match the local honest analytics semantics; do not present
   track IDs as verified players or image pixels as pitch coordinates.

## 5. Free tier behavior, cleanup, and quota

- **Sleep / cold start:** Render Free web services spin down after inactivity. The first request can
  take roughly 30-90 seconds to wake, or briefly return `502`/`503`/`504`. The frontend shows a
  waking/retrying notice and upload errors explain how to retry. Wake the service before a demo or
  use the local demo for a live presentation.
- **Ephemeral storage:** uploads, annotated videos, tracking JSON, and in-memory job status are lost
  whenever Render restarts, redeploys, spins down, or is deleted. There is no persistent disk. Do not
  upload private or sensitive footage; use clips you have rights to share.
- **512 MB RAM:** the local Phase 2 backend measured 382.6 MB peak RSS on an 8 GB host. Render Free
  has only 512 MB, so the deployment uses `YOLO_IMG_SIZE=480`, stride 3, and 1 Torch/OpenCV thread.
  If a clip runs out of memory, the job fails with an error suggesting a shorter clip (10-20 s), a
  higher frame stride, or a lower `YOLO_IMG_SIZE`. Use 10-20 s clips for hosted demos.
- **CPU speed:** the measured local 20 s clip took ~85 s wall on an 8 GB CPU host. Render Free CPU
  is shared and can be slower; a busy 30 s clip may approach the 180 s job timeout. Shorter clips
  (10-20 s) and default stride 3 are the safe demo path. A timed-out job is marked failed with a
  clear timeout message and partial output is removed.
- **Single job and rate limit:** one active video job at a time by design; the second request gets
  `429` with a clear busy message and `Retry-After: 30`. There is no queue. The limiter allows 5
  accepted video jobs per client IP per 10 minutes (in-memory, reset on restart) and uses
  `X-Forwarded-For` from the proxy; it is a demo guard, not DDoS protection.
- **Artifact retention:** completed/failed jobs and their files are pruned after 30 minutes or when
  more than 8 finished jobs are stored. Failed/timeout/OOM jobs clean up their upload and partial
  outputs immediately.
- **Saving quota / cleanup:** Render's free workspace has monthly usage limits, so this Blueprint
  uses manual deploys (`autoDeploy: false`) to avoid surprise builds. When not demoing, open the
  Render service settings and **Suspend** (or delete) it; delete or suspend the Vercel project too.
  Remove any optional API keys from provider settings. The local demo in [README.md](README.md)
  remains available with no hosting dependencies.

## 6. Optional paid alternative: Hugging Face Docker Spaces

Hugging Face Docker Spaces are **not** part of the $0 path (check current Hugging Face pricing; a
paid plan may be required). The repository keeps `Dockerfile`, `.dockerignore`, and
`deploy/hf-space/README.md` only as an optional container deployment for owners who choose a paid
Space. The same backend safeguards and environment variables apply; set `FRONTEND_ORIGIN` to the
Vercel origin and put optional football API keys only in Space Secrets. Do not select a paid plan
for the Render + Vercel path.

## 7. Local checks before/after deploy

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd FrontEnd
npm.cmd run build
```

The current suite result is **67 passed**, 1 Starlette/httpx deprecation warning; the Next.js
production build succeeds (native SWC `.node` warning on this host falls back to WASM). To run the
app locally, follow [README.md](README.md). PowerShell may block `npm.ps1`; use `npm.cmd`.

If Docker is installed, the optional container can also be checked locally:

```powershell
docker build -t footvision-api .
docker run --rm -p 7860:7860 -e FRONTEND_ORIGIN=http://localhost:3000 footvision-api
curl.exe http://127.0.0.1:7860/api/v1/health
```

## 8. Security and licence checklist

- No secrets in the repository, build commands, frontend, provider config, or chat. Put optional
  football API keys only in Render/Vercel runtime environment settings.
- Rotate any credentials that were ever stored in local `.env` files or old git history; they must
  be considered exposed.
- `FRONTEND_ORIGIN` / `BACKEND_CORS_ORIGINS` restrict browser CORS to your deployed frontend. CORS
  is not authentication; do not add sensitive data or paid keys to a public demo.
- This repo's own code is Apache-2.0; Ultralytics YOLO and `yolov8n.pt` weights are AGPL-3.0. The
  source is public in the repository; review AGPL obligations before offering it as a network
  service or using it commercially.
- Football data providers have their own terms and rate limits. The video demo needs no football
  API keys.
