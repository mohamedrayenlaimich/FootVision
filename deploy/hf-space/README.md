---
title: FootVision API
emoji: ⚽
colorFrom: green
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---

# FootVision API (Hugging Face Space — optional paid)

FastAPI backend for the FootVision CPU video-tracking demo. This README holds the Hugging Face
Spaces Docker metadata; keep it at the root of the Space repository. Hugging Face Docker Spaces are
not part of the $0 deployment path (check current pricing; a paid plan may be required); the primary
free path is Render Free + Vercel in the main repository's `DEPLOY.md`.

- Public demo defaults: upload <= 20 MB, duration <= 30 s, `yolov8n`, frame stride 3, 180 s job
  timeout, single active job, 5 accepted video jobs per client per 10 minutes.
- Container writes are ephemeral: jobs, uploads and processed videos are lost on restart/sleep.
- Set `FRONTEND_ORIGIN` to the deployed Vercel origin (comma-separate preview origins).
- Optional API keys belong in Space **Settings -> Secrets/Variables**, never in code.

Ultralytics YOLO and its pretrained weights are AGPL-3.0. Model weights are downloaded during the
Docker build and are not committed.
