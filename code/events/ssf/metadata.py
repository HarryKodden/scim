"""Transmitter Configuration Metadata (SSF 1.0 §7)."""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from fastapi import Request

from events.config import load_event_config
from events.mapping import (
    DEFAULT_NOTICE_EVENT_URIS,
    FEED_ADD,
    FEED_REMOVE,
    PROV_ACTIVATE,
    PROV_DEACTIVATE,
    PROV_DELETE,
)
from events.ssf.constants import (
    CAEP_EVENT_TYPES,
    DELIVERY_METHOD_POLL,
    DELIVERY_METHOD_PUSH,
    SSF_STREAM_UPDATED_EVENT,
    SSF_VERIFICATION_EVENT,
)
from routers import BASE_PATH


def _is_url(value: str) -> bool:
    return value.startswith("http://") or value.startswith("https://")


def _issuer_from_request(request: Optional[Request]) -> Optional[str]:
    if request is None:
        return None
    proto = (
        request.headers.get("x-forwarded-proto")
        or request.url.scheme
        or "https"
    ).split(",")[0].strip()
    host = (
        request.headers.get("x-forwarded-host")
        or request.headers.get("host")
        or request.url.netloc
    )
    if not host:
        return None
    host = host.split(",")[0].strip()
    return f"{proto}://{host}".rstrip("/")


def url_base(issuer: str) -> str:
    """Issuer plus optional BASE_PATH, without a trailing slash."""
    path = (BASE_PATH or "").rstrip("/")
    return f"{issuer}{path}".rstrip("/")


def public_issuer(request: Optional[Request] = None) -> str:
    """Issuer identifier as an absolute URL (SSF 1.0 §7.1)."""
    cfg = load_event_config()
    issuer = (cfg.issuer or "").rstrip("/")
    if _is_url(issuer):
        return issuer
    public = (
        os.environ.get("SET_PUBLIC_URL")
        or os.environ.get("PUBLIC_URL")
        or ""
    ).rstrip("/")
    if _is_url(public):
        return public
    from_request = _issuer_from_request(request)
    if from_request:
        return from_request
    return url_base("http://localhost:8000")


def events_supported() -> list[str]:
    events = [
        SSF_VERIFICATION_EVENT,
        SSF_STREAM_UPDATED_EVENT,
        *CAEP_EVENT_TYPES,
        *DEFAULT_NOTICE_EVENT_URIS,
        PROV_DELETE,
        PROV_ACTIVATE,
        PROV_DEACTIVATE,
        FEED_ADD,
        FEED_REMOVE,
    ]
    # Preserve order, drop duplicates.
    seen = set()
    ordered = []
    for uri in events:
        if uri not in seen:
            seen.add(uri)
            ordered.append(uri)
    return ordered


def transmitter_metadata(request: Optional[Request] = None) -> Dict[str, Any]:
    issuer = public_issuer(request)
    base = url_base(issuer)
    return {
        "spec_version": "1_0",
        "issuer": issuer,
        "jwks_uri": f"{base}/.well-known/jwks.json",
        "delivery_methods_supported": [
            DELIVERY_METHOD_PUSH,
            DELIVERY_METHOD_POLL,
        ],
        "configuration_endpoint": f"{base}/ssf/streams",
        "status_endpoint": f"{base}/ssf/status",
        "verification_endpoint": f"{base}/ssf/verify",
        "add_subject_endpoint": f"{base}/ssf/subjects:add",
        "remove_subject_endpoint": f"{base}/ssf/subjects:remove",
        "authorization_schemes": [
            {"spec_urn": "urn:ietf:rfc:6749"},
        ],
        "default_subjects": "ALL",
        "events_supported": events_supported(),
    }
