import os
from pathlib import Path
from dotenv import load_dotenv

# Explicitly load .env from BackEnd directory so the key is always found
_env_path = Path(__file__).resolve().parent.parent.parent / ".env"
load_dotenv(dotenv_path=_env_path, override=True)


class Settings:
    PROJECT_NAME: str = "FootVision AI Backend"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"

    # CORS Origins
    BACKEND_CORS_ORIGINS: list[str] = [
        "http://localhost",
        "http://localhost:3000",
        "http://localhost:8000",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:8000",
    ]

    # Storage Paths
    BASE_DIR: str = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    REPO_ROOT: str = os.path.dirname(BASE_DIR)
    UPLOAD_DIR: str = os.path.join(BASE_DIR, "Data", "uploads")
    PROCESSED_DIR: str = os.path.join(BASE_DIR, "Data", "processed")

    # Video upload safety limits (conservative local CPU demo defaults)
    MAX_UPLOAD_SIZE_MB: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "50"))
    MAX_VIDEO_DURATION_SECONDS: int = int(os.getenv("MAX_VIDEO_DURATION_SECONDS", "60"))
    UPLOAD_CHUNK_SIZE: int = 1024 * 1024

    # Computer vision defaults (CPU-friendly demo)
    DEFAULT_FRAME_STRIDE: int = int(os.getenv("FRAME_STRIDE", "2"))
    YOLO_MODEL_PATH: str = os.getenv(
        "YOLO_MODEL_PATH",
        os.path.join(REPO_ROOT, "AI", "models", "yolov8n.pt"),
    )

    # Football Data API Settings (football-data.org)
    # Loaded from BackEnd/.env - NEVER hardcoded here.
    FOOTBALL_DATA_API_KEY: str = os.getenv("FOOTBALL_DATA_API_KEY", "")
    FOOTBALL_DATA_BASE_URL: str = os.getenv("FOOTBALL_DATA_BASE_URL", "https://api.football-data.org/v4")

    # API-Football (API-Sports) Settings
    # Loaded from BackEnd/.env - NEVER hardcoded here.
    API_FOOTBALL_KEY: str = os.getenv("API_FOOTBALL_KEY", "")
    API_FOOTBALL_BASE_URL: str = os.getenv("API_FOOTBALL_BASE_URL", "https://v3.football.api-sports.io")

    # Sportmonks Football API v3 Settings
    # Loaded from BackEnd/.env - NEVER hardcoded here.
    SPORTMONKS_API_TOKEN: str = os.getenv("SPORTMONKS_API_TOKEN", "")
    SPORTMONKS_BASE_URL: str = os.getenv("SPORTMONKS_BASE_URL", "https://api.sportmonks.com/v3/football")

    # Apify FotMob Settings
    # Loaded from env / BackEnd/.env - NEVER hardcoded here.
    APIFY_API_TOKEN: str = os.getenv("APIFY_API_TOKEN", "")


settings = Settings()

# Ensure required directories exist
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
os.makedirs(settings.PROCESSED_DIR, exist_ok=True)
