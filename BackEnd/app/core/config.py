import os
from pathlib import Path
from dotenv import load_dotenv

# Explicitly load .env from BackEnd directory so the key is always found
_env_path = Path(__file__).resolve().parent.parent.parent / ".env"
load_dotenv(dotenv_path=_env_path, override=True)

_DEFAULT_CORS_ORIGINS = [
    "http://localhost",
    "http://localhost:3000",
    "http://localhost:8000",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:8000",
]


def _load_cors_origins() -> list[str]:
    """Load comma-separated origins from FRONTEND_ORIGIN / BACKEND_CORS_ORIGINS."""
    origins: list[str] = []
    for env_name in ("FRONTEND_ORIGIN", "BACKEND_CORS_ORIGINS"):
        raw = os.getenv(env_name, "")
        for value in raw.split(","):
            origin = value.strip().rstrip("/")
            if origin and origin not in origins:
                origins.append(origin)
    return origins or list(_DEFAULT_CORS_ORIGINS)


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    try:
        return max(minimum, int(os.getenv(name, str(default))))
    except ValueError:
        return default


def _env_clamped_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        value = default
    return max(minimum, min(maximum, value))


class Settings:
    PROJECT_NAME: str = "FootVision AI Backend"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"

    # Server port (override with PORT on Render / container hosts)
    PORT: int = _env_int("PORT", 8000)

    # CORS Origins (override in production with FRONTEND_ORIGIN or comma-separated list)
    BACKEND_CORS_ORIGINS: list[str] = _load_cors_origins()

    # Storage Paths
    BASE_DIR: str = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    REPO_ROOT: str = os.path.dirname(BASE_DIR)
    UPLOAD_DIR: str = os.path.join(BASE_DIR, "Data", "uploads")
    PROCESSED_DIR: str = os.path.join(BASE_DIR, "Data", "processed")

    # Public free-demo safety limits (override via environment variables)
    MAX_UPLOAD_SIZE_MB: int = _env_int("MAX_UPLOAD_SIZE_MB", 20)
    MAX_VIDEO_DURATION_SECONDS: int = _env_int("MAX_VIDEO_DURATION_SECONDS", 30)
    UPLOAD_CHUNK_SIZE: int = 1024 * 1024

    # Public demo abuse / resource safeguards
    RATE_LIMIT_MAX_REQUESTS: int = _env_int("RATE_LIMIT_MAX_REQUESTS", 5)
    RATE_LIMIT_WINDOW_SECONDS: int = _env_int("RATE_LIMIT_WINDOW_SECONDS", 600)
    JOB_TIMEOUT_SECONDS: int = _env_int("JOB_TIMEOUT_SECONDS", 180)

    # Finished job/artifact retention for ephemeral low-storage deployments
    JOB_RETENTION_SECONDS: int = _env_int("JOB_RETENTION_SECONDS", 1800)
    MAX_STORED_JOBS: int = _env_int("MAX_STORED_JOBS", 8)

    # Computer vision defaults (CPU-friendly demo, tuned for Render Free 512 MB)
    DEFAULT_FRAME_STRIDE: int = _env_int("FRAME_STRIDE", 3)
    TORCH_NUM_THREADS: int = _env_clamped_int("TORCH_NUM_THREADS", 1, 1, 8)
    OPENCV_NUM_THREADS: int = _env_clamped_int("OPENCV_NUM_THREADS", 1, 1, 8)
    YOLO_IMG_SIZE: int = _env_clamped_int("YOLO_IMG_SIZE", 640, 320, 640)
    YOLO_MODEL_PATH: str = os.getenv(
        "YOLO_MODEL_PATH",
        os.path.join(REPO_ROOT, "AI", "models", "yolov8n.pt"),
    )

    # 5DollarFootballAPI Settings (primary match provider)
    # Loaded from env / BackEnd/.env - NEVER hardcoded here.
    FIVE_DOLLAR_FOOTBALL_API_KEY: str = os.getenv("FIVE_DOLLAR_FOOTBALL_API_KEY", "")
    FIVE_DOLLAR_FOOTBALL_BASE_URL: str = os.getenv(
        "FIVE_DOLLAR_FOOTBALL_BASE_URL", "https://api.5dollarfootballapi.com/v1"
    )

    # Highlightly Football API Settings (fallback match provider)
    # Loaded from env / BackEnd/.env - NEVER hardcoded here.
    HIGHLIGHTLY_API_KEY: str = os.getenv("HIGHLIGHTLY_API_KEY", "")
    HIGHLIGHTLY_BASE_URL: str = os.getenv("HIGHLIGHTLY_BASE_URL", "https://soccer.highlightly.net")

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
