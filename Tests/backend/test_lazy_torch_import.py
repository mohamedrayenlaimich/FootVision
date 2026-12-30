import subprocess
import sys
import textwrap
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2] / "BackEnd"


def test_app_starts_without_torch_or_ultralytics():
    script = textwrap.dedent(
        """
        import os
        import sys
        import tempfile

        class BlockHeavyImports:
            def find_spec(self, fullname, path=None, target=None):
                root = fullname.split(".", 1)[0]
                if root in {"torch", "ultralytics"}:
                    raise ImportError(f"blocked import: {fullname}")
                return None

        sys.meta_path.insert(0, BlockHeavyImports())

        from fastapi.testclient import TestClient
        import main
        from app.services import video_analysis_service as vas
        from app.services.matches_aggregator import matches_service
        from app.services.sportmonks.calendar import sportmonks_calendar_service

        assert "torch" not in sys.modules
        assert "ultralytics" not in sys.modules

        async def fake_live():
            return {
                "timezone": "Africa/Tunis",
                "count": 0,
                "provider": "offline-test",
                "matches": [],
            }

        async def fake_matches_calendar(*args, **kwargs):
            return {
                "timezone": "Africa/Tunis",
                "count": 0,
                "provider": "offline-test",
                "matches": [],
            }

        async def fake_calendar(*args, **kwargs):
            return []

        matches_service.get_live = fake_live
        matches_service.get_calendar = fake_matches_calendar
        sportmonks_calendar_service.get_calendar = fake_calendar

        client = TestClient(main.app)
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/matches/live").status_code == 200
        assert client.get(
            "/api/v1/matches/calendar",
            params={"from": "2026-12-01", "to": "2026-12-07"},
        ).status_code == 200
        assert client.get("/api/v1/calendar/matches").status_code == 200
        assert "torch" not in sys.modules
        assert "ultralytics" not in sys.modules

        fd, model_path = tempfile.mkstemp(suffix=".pt")
        os.close(fd)
        try:
            try:
                vas.VideoAnalysisPipeline(model_path=model_path)
            except ImportError as exc:
                assert "blocked import: torch" in str(exc)
            else:
                raise AssertionError("pipeline initialization should import torch lazily")
        finally:
            os.unlink(model_path)
        """
    )

    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(BACKEND_DIR),
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stdout + result.stderr
