# Free Deployment Guide: Hugging Face Spaces + Vercel

This guide prepares the FootVision demo for **$0 hosting** without committing secrets or deploying on
your behalf. You need two free accounts (owner action required):

- **Backend:** [Hugging Face Spaces](https://huggingface.co/new-space), Docker SDK, CPU Basic (free)
- **Frontend:** [Vercel](https://vercel.com/new), Hobby plan (free), root directory `FrontEnd`

No GPU is required. The backend image is CPU-only (`torch==2.14.0+cpu`) and uses `yolov8n`. If either
provider asks for payment information, stop and keep using the local demo in [README.md](README.md).

> **Scope:** this is a public demo, not production infrastructure. Jobs are in memory, files are
> ephemeral, there is no auth/database/queue, and abuse controls are conservative limits, not a
> security boundary. Ultralytics YOLO and `yolov8n.pt` are **AGPL-3.0**; review obligations before
> commercial or network-service use. Never put API keys or `.env` files in git, Docker build args,
> this guide, or chat.

## 1. Public demo limits

These are enforced by `BackEnd/app/core/config.py` / `video.py` and displayed by the frontend:

| Control | Default | Environment variable |
| --- | --- | --- |
| Max upload size | 20 MB | `MAX_UPLOAD_SIZE_MB` |
| Max video duration | 30 s | `MAX_VIDEO_DURATION_SECONDS` |
| Model | `yolov8n.pt` | `YOLO_MODEL_PATH` |
| Default frame stride | 3 | `FRAME_STRIDE` |
| Job timeout | 180 s | `JOB_TIMEOUT_SECONDS` |
| Concurrent jobs | 1 active job (second request gets `429` busy) | fixed in code |
| Rate limit | 5 accepted video jobs / client / 10 min | `RATE_LIMIT_MAX_REQUESTS`, `RATE_LIMIT_WINDOW_SECONDS` |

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

## 2. Deploy the backend to Hugging Face Spaces

The repository root contains:

- `Dockerfile` — Python 3.11 slim, pinned CPU wheels from
  `https://download.pytorch.org/whl/cpu`, `yolov8n.pt` downloaded during image build, non-root
  UID 1000 user, port `7860`, single uvicorn worker.
- `.dockerignore` — keeps `FrontEnd`, tests, docs, local `.env`, clips, weights, and generated
  outputs out of the image context.
- `deploy/hf-space/README.md` — Hugging Face metadata template (`sdk: docker`, `app_port: 7860`).

### 2.1 Create a blank Docker Space

1. Open <https://huggingface.co/new-space>.
2. Choose a name such as `footvision-api`, select **Docker** as the SDK, choose **CPU Basic**
   (free hardware, CPU-only), keep the Space **Public**, and create it.
3. Create it blank. Hugging Face creates a root `README.md` with metadata like `sdk: docker` and
   `app_port: 7860`. Keep those fields when replacing it with the template below.

### 2.2 Push only the backend files to the Space

Run these commands from the FootVision repository root (PowerShell). They export **tracked files
only** from the latest commit, so ignored `.env` files, weights, clips, and outputs cannot leak.
Replace `<hf-user>` and `<space-name>` with your Space path.

```powershell
# Clone your blank Space next to the FootVision checkout
git clone https://huggingface.co/spaces/<hf-user>/<space-name> ..\hf-space

# Export only tracked backend build inputs from HEAD
git archive --format=zip -o ..\footvision-hf.zip HEAD -- Dockerfile .dockerignore BackEnd AI Data/processed/pitch_polygon.json

# Extract into the Space repo and use the Hugging Face metadata README
Expand-Archive -LiteralPath ..\footvision-hf.zip -DestinationPath ..\hf-space -Force
Copy-Item -LiteralPath deploy\hf-space\README.md -Destination ..\hf-space\README.md -Force
Remove-Item -LiteralPath ..\footvision-hf.zip

cd ..\hf-space
git status   # verify no .env, .pt, .mp4/.avi, BackEnd/Data or outputs
git add -A
git commit -m "Deploy FootVision API to Hugging Face Spaces"
git push
```

If `git status` shows anything sensitive, stop and remove it before pushing. The Docker build
downloads `yolov8n.pt` itself with `AI/models/setup_model.py`; do not upload local weights.

### 2.3 Set Space variables and secrets

In the Space **Settings -> Variables and secrets**:

- Add variable `FRONTEND_ORIGIN` = your deployed Vercel production origin, for example
  `https://<vercel-project>.vercel.app` (no trailing slash). You can set this after step 3, then
  restart the Space. For multiple origins use comma-separated values in `FRONTEND_ORIGIN` or
  `BACKEND_CORS_ORIGINS`. Do not use `*`.
- Optional overrides (only if you need to change defaults): `MAX_UPLOAD_SIZE_MB=20`,
  `MAX_VIDEO_DURATION_SECONDS=30`, `FRAME_STRIDE=3`, `JOB_TIMEOUT_SECONDS=180`,
  `RATE_LIMIT_MAX_REQUESTS=5`, `RATE_LIMIT_WINDOW_SECONDS=600`.
- Optional football data **Secrets** (video demo works without keys): `FOOTBALL_DATA_API_KEY`,
  `API_FOOTBALL_KEY`, `SPORTMONKS_API_TOKEN`, `APIFY_API_TOKEN` (names match
  `BackEnd/.env.example`). Never put keys in the Dockerfile, frontend, or repo.
- `PORT` and `app_port: 7860` are already configured in the image/README; do not change them.

After the build finishes, verify health:

```powershell
curl.exe https://<hf-user>-<space-name>.hf.space/api/v1/health
```

Expected JSON contains `"status":"online"`. The Space URL is
`https://<hf-user>-<space-name>.hf.space`; API base is that URL plus `/api/v1`.

**Build notes:** the image build installs CPU PyTorch + Ultralytics and downloads `yolov8n.pt`
(~6 MB) while building. The model is baked into that image layer, not committed to git. The image is
large because of PyTorch; the Space starts with a single uvicorn worker because jobs are in-memory
and the pipeline is a process-wide singleton.

## 3. Deploy the frontend to Vercel

1. Push this repository to GitHub (already done if you are reading the pushed `main` branch).
2. In Vercel: **Add New -> Project**, import the repository.
3. Configure the project:
   - **Root Directory:** `FrontEnd`
   - **Framework Preset:** Next.js (auto-detected)
   - **Build Command:** `npm run build` (default; runs `next build --webpack`)
   - **Install Command:** `npm install` (default, uses `package-lock.json`)
   - **Output Directory:** `.next` (default)
4. Add environment variables for **Production** (and Preview if you want preview deployments):

   ```dotenv
   NEXT_PUBLIC_API_URL=https://<hf-user>-<space-name>.hf.space/api/v1
   NEXT_PUBLIC_MAX_UPLOAD_SIZE_MB=20
   NEXT_PUBLIC_MAX_VIDEO_DURATION_SECONDS=30
   NEXT_PUBLIC_DEFAULT_FRAME_STRIDE=3
   ```

   `NEXT_PUBLIC_*` values are embedded at build time. Change them in Vercel and redeploy if you
   change the backend URL or limits.
5. Deploy. Copy the resulting production URL (for example `https://footvision-demo.vercel.app`).
6. Go back to the Hugging Face Space **Settings -> Variables** and set `FRONTEND_ORIGIN` to that
   Vercel production origin. If you use a custom domain, set that origin too (comma-separated).
   Restart/rebuild the Space so CORS picks up the new value.

Use the free Hobby plan with no paid add-ons. Avoid committing any `.env` file to either project.

## 4. Verify the deployed demo

1. Health check:

   ```powershell
   curl.exe https://<hf-user>-<space-name>.hf.space/api/v1/health
   ```

2. CORS check (replace origins):

   ```powershell
   curl.exe -i -H "Origin: https://<vercel-project>.vercel.app" https://<hf-user>-<space-name>.hf.space/api/v1/health
   ```

   The response should include `access-control-allow-origin: https://<vercel-project>.vercel.app`.

3. Open the Vercel URL -> **Video Pipeline**. Before uploading you should see the public limits:
   max 20 MB, max 30 s, YOLOv8n, default stride 3, one job at a time.
4. Upload a short 10-20 s, <=720p clip (H.264 MP4 is best). Confirm validation rejects an oversized
   file or a clip longer than 30 s in the UI/API, then confirm progress, annotated playback, original
   playback, telemetry, honest analytics, and download all work.
5. While a job is running, a second upload should show the busy `429` message. After 5 accepted jobs
   from the same client in 10 minutes, uploads should return the rate-limit `429` message.
6. Confirm analytics IDs and limitations match the local honest analytics semantics; do not present
   track IDs as verified players or image pixels as pitch coordinates.

## 5. Free tier behavior and operational limits

- **Sleep / cold start:** free CPU Spaces sleep after inactivity. The first request can take roughly
  30-90 seconds to wake, or briefly return `502`/`503`/`504`. The frontend shows a waking/retrying
  notice and upload errors explain how to retry. Wake the Space before a demo or use the local demo
  for a live presentation.
- **Ephemeral storage:** uploads, annotated videos, tracking JSON, and in-memory job status are lost
  whenever the Space restarts, sleeps, rebuilds, or is deleted. This demo does not attach persistent
  storage. Do not upload private or sensitive footage; use clips you have rights to share.
- **CPU speed:** the measured local 20 s clip took ~85 s on 8 GB CPU. A busy 30 s clip on free CPU
  hardware can approach the 180 s job timeout; shorter clips (10-20 s) and default stride 3 are the
  safe demo path. A timed-out job is marked failed with a clear timeout message and partial output
  is removed.
- **Single job:** one active video job at a time by design. The second request gets `429` with a
  clear busy message and `Retry-After: 30`; there is no queue.
- **Rate limit:** 5 accepted video jobs per client IP per 10 minutes (in-memory). The limiter uses
  `X-Forwarded-For` from the proxy and resets on restart; it is a demo guard, not DDoS protection.
- **Memory/disk:** the image includes CPU PyTorch and the model; the app itself measured ~383 MB peak
  RSS locally. No GPU is used. Generated files accumulate only for the lifetime of the container.
- **Saving quota / cleanup:** when not demoing, pause or delete the Hugging Face Space, delete or
  pause the Vercel project, and remove any optional API keys from provider settings. The local demo
  in [README.md](README.md) remains available with no hosting dependencies.

## 6. Local Docker check (optional)

If Docker is installed, you can verify the same backend image locally before pushing to Spaces:

```powershell
docker build -t footvision-api .
docker run --rm -p 7860:7860 -e FRONTEND_ORIGIN=http://localhost:3000 footvision-api
curl.exe http://127.0.0.1:7860/api/v1/health
```

The Dockerfile uses `yolov8n.pt` downloaded at build time, so the first build needs network access
to PyPI, the PyTorch CPU index, and the Ultralytics weight host. Model weights remain excluded from
git by `.gitignore` and `.dockerignore`.

## 7. Security and licence checklist

- No secrets in the repository, Dockerfile, frontend, Space files, or chat. Put API keys only in
  Hugging Face Space **Secrets** (runtime).
- Rotate any credentials that were ever stored in local `.env` files or old git history; they must
  be considered exposed.
- `FRONTEND_ORIGIN` / `BACKEND_CORS_ORIGINS` restrict browser CORS to your deployed frontend. CORS
  is not authentication; do not add sensitive data or paid keys to a public demo.
- This repo's own code is Apache-2.0; Ultralytics YOLO and `yolov8n.pt` weights are AGPL-3.0. The
  source is public in the Space/repository; review AGPL obligations before offering it as a network
  service or using it commercially.
- Football data providers have their own terms and rate limits. The video demo needs no football
  API keys.
