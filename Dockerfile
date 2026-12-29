# FootVision FastAPI backend - Hugging Face Spaces (Docker SDK) / any Docker host
# CPU-only image: pinned PyTorch CPU wheels, yolov8n, single worker.
# Note: Ultralytics YOLO and its pretrained weights are AGPL-3.0. Review before commercial use.

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/user \
    PATH="/home/user/.local/bin:${PATH}" \
    PORT=7860 \
    RELOAD=false \
    MAX_UPLOAD_SIZE_MB=20 \
    MAX_VIDEO_DURATION_SECONDS=30 \
    FRAME_STRIDE=3 \
    JOB_TIMEOUT_SECONDS=180 \
    RATE_LIMIT_MAX_REQUESTS=5 \
    RATE_LIMIT_WINDOW_SECONDS=600

# HF Spaces Docker containers run with UID 1000.
RUN useradd -m -u 1000 user

# OpenCV runtime libraries (libGL / glib / fonts / X11 shims) + OpenMP for PyTorch.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libgl1 \
        libglib2.0-0 \
        libgomp1 \
        libsm6 \
        libxext6 \
        libxrender1 \
    && rm -rf /var/lib/apt/lists/*

USER user
WORKDIR /home/user/app

# Install pinned CPU-only dependencies first for better Docker layer caching.
COPY --chown=user:user BackEnd/requirements-deploy.txt BackEnd/requirements-deploy.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r BackEnd/requirements-deploy.txt

# Download yolov8n.pt during the image build (weights are not committed to git).
COPY --chown=user:user AI/ AI/
RUN python AI/models/setup_model.py

COPY --chown=user:user BackEnd/ BackEnd/
COPY --chown=user:user Data/processed/pitch_polygon.json Data/processed/pitch_polygon.json

EXPOSE 7860

# One uvicorn worker: job state and the pipeline singleton are in-memory.
CMD ["sh", "-c", "if [ ! -f AI/models/yolov8n.pt ]; then python AI/models/setup_model.py; fi && cd BackEnd && exec uvicorn main:app --host 0.0.0.0 --port \"${PORT:-7860}\" --workers 1"]
