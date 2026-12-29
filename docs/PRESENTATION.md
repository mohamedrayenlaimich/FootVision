# FootVision 2-Minute Demo Script & Honest Q&A

**Scope:** local CPU demo on short clips. Do not present this as production analytics, player
identity tracking, or physical pitch metrics.

## Before you present (do this once)

1. Follow [../DEMO.md](../DEMO.md): start the backend on `127.0.0.1:8000` and frontend on
   `http://localhost:3000/#video`. For the free hosted demo (Render Free + Vercel), follow
   [../DEPLOY.md](../DEPLOY.md); wake the Render service first because it can take 30-90 s to
   cold-start.
2. Upload the 20 s clip with the default **CPU Default (Every 3rd Frame - Recommended)** and
   **Complete Video (Full Duration)**. Wait for `AI Video Tracking Analysis Complete!` — measured
   ~85 s on the 8 GB CPU host, so do not start this during a 2-minute talk.
3. Keep the backend and browser tab open. The frontend does not restore the current job after a
   page reload, and restarting the backend loses in-memory job status. On the hosted Render
   service, only one job runs at a time and outputs are ephemeral.
4. Have [../DEMO.md](../DEMO.md) and this file open as backup. If the live demo fails, show the
   measured numbers below and explain the architecture; never invent results.

Measured backup numbers: 20.0 s / 600-frame clip processed in 84.39 s (85.23 s wall), 600/600
frames, 3.3 inference FPS, 97 unique track IDs, majority team labels Team A 56 / Team B 38 /
REFEREE 3, ball detected on 31/200 sampled frames (15.5%), backend peak RSS 382.6 MB, annotated MP4
decoded 600/600 frames.

## Script (120 seconds)

### 0:00-0:15 — Open honestly

**On screen:** README "Limitations (read first)" or empty dashboard.

**Say:**
"FootVision is a local CPU demo that tracks players and the ball in short football clips and shows
only the analytics the input can honestly support. It is not a production system and it does not
compute distance, speed, heatmap, or possession without camera calibration."

### 0:15-0:35 — Architecture and what is real

**On screen:** README architecture diagram.

**Say:**
"Video upload goes through FastAPI validation and a background pipeline using YOLOv8 and ByteTrack
from the AI folder. It writes an annotated MP4 and sampled tracking telemetry. The analytics
endpoint reads that saved telemetry only — no inference rerun — and returns image-space numbers
with explicit limitations. The Next.js frontend handles upload, polling, playback, telemetry, and
the analytics panel."

### 0:35-1:05 — Show the working video tab

**On screen:** already-completed `/#video` tab: side-by-side player, summary cards.

**Say:**
"Here is the completed 20-second, 720p clip: 600 processed frames in about 84 seconds on CPU-only
PyTorch — roughly a quarter of real time. The annotated video plays beside the original. These
cards show 97 unique ByteTrack IDs, 56 Team A tracks, 38 Team B tracks, and 3 majority-referee
tracks. Those are tracking IDs with majority labels, not squad sizes. Twelve tracks changed team
label between samples."

### 1:05-1:35 — Honest analytics and limitations

**On screen:** scroll to **Honest Telemetry Analytics**, limitations box, and per-track table.

**Say:**
"Every number here comes from the saved telemetry. For example, the ball was detected on 31 of 200
sampled frames — 15.5 percent — because COCO 'sports ball' misses small or occluded balls at 720p.
For each track we show samples, first-last observed span, and average bounding-box center in image
pixels: origin top-left, X right, Y down. That is image space, not pitch coordinates. The amber box
lists the three big limits: ID switching, low COCO ball visibility, and no homography or
calibration."

### 1:35-1:50 — Telemetry and playback proof

**On screen:** expand telemetry log or show annotated playback/download.

**Say:**
"Telemetry is sampled per frame with boxes, team labels, and ball state, and the annotated MP4 was
decoded end-to-end during validation. Public-demo defaults cap uploads at 20 megabytes and 30
seconds with one active job and a 180-second timeout to keep this usable on free CPU hosting."

### 1:50-2:00 — Close

**Say:**
"FootVision is demo-finished for short local clips with honest, image-space analytics. Next steps
are calibration/homography, re-identification, jersey OCR, and persistent job storage. Questions?"

## Honest Q&A

**Q: Is this ready for production or live broadcast?**
A: No. It is a local CPU demo for short clips. Jobs are in memory, there is no auth/database/queue,
and throughput is ~0.24× real time on this 8 GB CPU host.

**Q: Why 97 unique tracks for a football match?**
A: That is ByteTrack IDs, not 97 players. Detections fragment and IDs can switch, merge, or split.
Without player Re-ID or jersey OCR we cannot merge identities. We state that directly in the UI and
API notes.

**Q: Why do team counts differ from 11 players per side or from the status cards?**
A: The honest analytics counts each track ID by its majority team label across sampled frames
(ties resolved alphabetically): 56 Team A, 38 Team B, 3 REFEREE = 97. The pipeline's older status
counts 60/45 per-frame label sets can overlap when a track switches label. Neither is a squad count.

**Q: Why is ball visibility 15.5%, and why did I see 5.2% elsewhere?**
A: They use different denominators. Telemetry analytics reports 31 detections out of 200
telemetry-sampled frames = 15.5%. The pipeline status field reports 31 / 600 processed frames =
5.2%. Both are low because the ball is small at 720p and COCO's `sports ball` class misses
occlusions; neither is a continuous tracking guarantee.

**Q: Can you calculate speed, distance, sprints, heatmaps, or possession?**
A: Not from image pixels alone. Those require a pitch homography or camera calibration and a
reliable ball/possession model. We deliberately do not fabricate them, and the API returns no
speed/distance/heatmap/possession keys.

**Q: What is real machine learning versus heuristics?**
A: YOLOv8 detection and ByteTrack association are real model/tracking components. Pitch filtering,
team color clustering, referee detection, ball smoothing, and the Poisson prediction endpoint use
heuristics or placeholder inputs; the prediction demo is not fed by live team form.

**Q: How fast and how much memory?**
A: The measured 20 s / 720p clip took 84.39 s processing (85.23 s wall) with stride 3 and
`yolov8n.pt`; backend process-tree peak RSS was 382.6 MB. Use 20-30 s clips (10-20 s on Render
Free's 512 MB instance) and the default stride 3 on 8 GB.

**Q: What about licences and secrets?**
A: This repo's code is Apache-2.0, but Ultralytics YOLO and `yolov8n.pt` weights are AGPL-3.0;
review obligations before network-service or commercial use. API keys and `.env` files are never
committed; rotate any credentials previously exposed in local history. The free hosted path keeps
optional keys only in Render/Vercel environment settings and never in the frontend.

**Q: What are the next concrete steps?**
A: Pitch calibration/homography for physical metrics, player Re-ID and jersey OCR, a larger
labelled evaluation set, and persistent job storage/queueing for production workflows.
