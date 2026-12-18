"""Build and sign SSF Security Event Tokens."""

from __future__ import annotations

import time
from typing import Any, Dict, Optional

import jwt

from events.builder import new_jti, new_txn
from events.keys import load_ssf_signing_key
from events.signing import SET_TYPE_HEADER
from events.ssf.constants import SSF_STREAM_UPDATED_EVENT, SSF_VERIFICATION_EVENT
from events.ssf.metadata import public_issuer


def ensure_ssf_signing_key():
    """Return the RSA key used for SSF SET signatures."""
    return load_ssf_signing_key()


def build_ssf_set(
    *,
    event_type: str,
    event_payload: Dict[str, Any],
    audience: Any,
    stream_id: str,
    request=None,
    sub_id: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    token: Dict[str, Any] = {
        "iss": public_issuer(request),
        "iat": int(time.time()),
        "jti": new_jti(),
        "aud": audience,
        "txn": new_txn(),
        "events": {event_type: event_payload},
    }
    if sub_id is not None:
        token["sub_id"] = sub_id
    elif event_type in (SSF_VERIFICATION_EVENT, SSF_STREAM_UPDATED_EVENT):
        token["sub_id"] = {"format": "opaque", "id": stream_id}
    return token


def sign_ssf_set(set_token: Dict[str, Any]) -> str:
    key = load_ssf_signing_key()
    headers = {
        "typ": SET_TYPE_HEADER,
        "kid": key.key_id,
    }
    return jwt.encode(
        set_token,
        key.private_key_pem,
        algorithm=key.algorithm,
        headers=headers,
    )
