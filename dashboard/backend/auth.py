"""Controller authentication dependency for mutating dashboard endpoints."""

import hmac
from fastapi import Header, HTTPException, Request, status


def require_controller_token(
    request: Request,
    x_controller_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> None:
    """Validates controller Bearer or X-Controller-Token in constant time."""
    settings = request.app.state.settings
    if settings.mode != "controller":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not available")

    expected = (settings.dashboard_controller_token or "").strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Controller token not configured in DASHBOARD_CONTROLLER_TOKEN",
        )

    provided = (x_controller_token or "").strip()
    if not provided and authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()

    if not provided or not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing controller token",
        )
