from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_fake_sample_analytics_endpoint_removed():
    response = client.get("/api/v1/analytics/sample")
    assert response.status_code == 404


def test_analytics_unknown_video_returns_404():
    response = client.get("/api/v1/analytics/match/does-not-exist")
    assert response.status_code == 404
