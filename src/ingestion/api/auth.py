import hmac

from fastapi import Header, HTTPException, Request

SECRET_HEADER = "X-Service-Secret"


def require_service_secret(
    request: Request, x_service_secret: str | None = Header(default=None)
) -> None:
    secret = request.app.state.settings.service_secret
    if (
        secret is None
        or x_service_secret is None
        or not hmac.compare_digest(
            x_service_secret.encode("utf-8"), secret.get_secret_value().encode("utf-8")
        )
    ):
        raise HTTPException(status_code=401, detail="unauthorized")
