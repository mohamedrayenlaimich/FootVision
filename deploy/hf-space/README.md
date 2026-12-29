---
title: FootVision API
emoji: ⚽
colorFrom: green
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---

# FootVision API (Hugging Face Space)

FastAPI backend for the FootVision CPU video-tracking demo. This README holds the Hugging Face
Spaces Docker metadata; keep it at the root of the Space repository. The full project README and
deployment instructions live in the main FootVision repository.

- Public demo defaults: upload <= 20 MB, duration <= 30 s, `yolov8n`, frame stride 3, 180 s job
  timeout, single active job, 5 accepted video jobs per client per 10 minutes.
- Container writes are ephemeral: jobs, uploads and processed videos are lost on restart/sleep.
- Set `FRONTEND_ORIGIN` to the deployed Vercel origin (comma-separate preview origins).
- Optional API keys belong in Space **Settings -> Secrets/Variables**, never in code.

Ultralytics YOLO and its pretrained weights are AGPL-3.0. Model weights are downloaded during the
Docker build and are not committed.
