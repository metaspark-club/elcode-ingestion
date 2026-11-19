from fastapi.testclient import TestClient

from ingestion.main import app


def test_health_check() -> None:
    """API contract: health check."""
    response = TestClient(app).get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
