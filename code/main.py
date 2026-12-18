# main.py

import os
import logging
import uvicorn
from typing import Optional

from fastapi import Request, FastAPI, status
from fastapi.responses import RedirectResponse
from schema import HealthCheck
from routers import BASE_PATH, async_results, bulk, config, feeds, resource, schema, ssf, users, groups
from scim_errors import register_scim_exception_handlers
from events.keys import load_signing_key, load_ssf_signing_key

LOGLEVEL = os.environ.get('LOGLEVEL', 'ERROR').upper()
logging.basicConfig(level=LOGLEVEL)
logger = logging.getLogger(__name__)


def resolve_app_version(
    release: Optional[str] = None,
    version: Optional[str] = None,
) -> str:
    """Version shown in Swagger/OpenAPI info.version."""
    raw = release if release is not None else os.environ.get("RELEASE")
    if not raw:
        raw = version if version is not None else os.environ.get("VERSION")
    return (raw or "dev").lstrip("v")


APP_VERSION = resolve_app_version()


app = FastAPI(
    title="SCIM",
    version=APP_VERSION,
    docs_url=BASE_PATH if BASE_PATH.startswith('/') else '/',
    redoc_url=None,
    openapi_url=BASE_PATH + '/openapi.json',
    responses={
        401: {"description": "Operation forbidden"},
        404: {"description": "Not found"},
        422: {"description": "Unprocessable input"},
    },
)


@app.middleware("http")
async def log_request_auth_headers(request: Request, call_next):
    # Log only presence/shape details; never log secret header values.
    auth_header = request.headers.get("authorization")
    api_key = request.headers.get("x-api-key")

    auth_scheme = "none"
    if auth_header:
        auth_scheme = auth_header.split(" ", 1)[0].lower()

    logger.debug(
        "[REQ] %s %s?%s auth_present=%s auth_scheme=%s x_api_key_present=%s",
        request.method,
        request.url.path,
        request.url.query,
        bool(auth_header),
        auth_scheme,
        bool(api_key),
    )

    return await call_next(request)


app.include_router(config.router)
app.include_router(resource.router)
app.include_router(schema.router)
app.include_router(users.router)
app.include_router(groups.router)
app.include_router(bulk.router)
app.include_router(feeds.router)
app.include_router(ssf.router)
app.include_router(async_results.router)

register_scim_exception_handlers(app, BASE_PATH)


@app.on_event("startup")
def warm_set_signing_key() -> None:
    """Load or generate RSA signing material before the first SET is pushed."""
    key = load_signing_key()
    if key is not None:
        logger.info("SET signing ready: alg=%s kid=%s", key.algorithm, key.key_id)
    ssf_key = load_ssf_signing_key()
    logger.info("SSF signing ready: alg=%s kid=%s", ssf_key.algorithm, ssf_key.key_id)


if len(BASE_PATH) > 1:
    @app.get("/")
    async def redirect():
        return RedirectResponse(url=BASE_PATH)


@app.get(
    "/health",
    tags=["healthcheck"],
    summary="Perform a Health Check",
    response_description="Return HTTP Status Code 200 (OK)",
    status_code=status.HTTP_200_OK,
    response_model=HealthCheck,
)
def get_health() -> HealthCheck:
    """
    ## Perform a Health Check
    Endpoint to perform a healthcheck on.
    Returns:
        HealthCheck: Returns a JSON response with the health status
    """
    return HealthCheck(status="OK")


def main() -> None:
    uvicorn.run(app, host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
