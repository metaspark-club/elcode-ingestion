from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ingestion.api.v1 import router
from ingestion.main import create_app
from ingestion.settings import Settings


@pytest.fixture
def probe_route() -> Iterator[None]:
    @router.get("/_probe")
    def probe() -> dict[str, str]:
        return {"status": "ok"}

    route = router.routes[-1]
    yield
    router.routes.remove(route)


@pytest.mark.parametrize(
    ("path", "secret", "header", "expected"),
    [
        pytest.param("/v1/_probe", "secret", None, 401, id="decision-15-missing"),
        pytest.param("/v1/_probe", "secret", "wrong", 401, id="decision-15-wrong"),
        pytest.param("/v1/_probe", "secret", "secret", 200, id="decision-15-correct"),
        pytest.param("/v1/_probe", None, "secret", 401, id="fail-closed"),
        pytest.param("/healthz", "secret", None, 200, id="health-stays-open"),
    ],
)
def test_service_authentication(
    probe_route: None, path: str, secret: str | None, header: str | None, expected: int
) -> None:
    """Protect decision #15, fail-closed authentication, and open health checks."""
    settings = Settings(service_secret=SecretStr(secret) if secret is not None else None)
    client = TestClient(create_app(settings))
    headers = {"X-Service-Secret": header} if header is not None else {}
    response = client.get(path, headers=headers)
    assert response.status_code == expected
    if expected == 401:
        assert response.json() == {
            "code": "unauthorized",
            "message": "unauthorized",
            "retryable": False,
        }
