"""Bearer authentication for SSF management endpoints (RFC 6750)."""

from __future__ import annotations

import os
from typing import Optional

from fastapi import Request
from fastapi.responses import JSONResponse


def _api_keys() -> set[str]:
    return {os.environ.get("API_KEY", "secret")}


def unauthorized(detail: str, *, invalid_token: bool) -> JSONResponse:
    if invalid_token:
        challenge = 'Bearer error="invalid_token"'
    else:
        challenge = "Bearer"
    return JSONResponse(
        status_code=401,
        content={"error": "unauthorized", "error_description": detail},
        headers={"WWW-Authenticate": challenge},
    )


def authenticate_ssf_request(request: Request) -> tuple[Optional[str], Optional[JSONResponse]]:
    """Return (token, error_response). Query-string tokens are rejected."""
    if "access_token" in request.query_params:
        return None, unauthorized(
            "Access tokens must not be sent in the URI query",
            invalid_token=False,
        )

    header = request.headers.get("authorization") or ""
    if not header:
        return None, unauthorized("Authorization required", invalid_token=False)

    scheme, _, value = header.partition(" ")
    token = value.strip()
    if scheme.lower() != "bearer" or not token:
        return None, unauthorized("Bearer token required", invalid_token=True)
    if token not in _api_keys():
        return None, unauthorized("Invalid access token", invalid_token=True)
    return token, None
