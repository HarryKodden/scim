"""SSF stream configuration create / update / replace helpers."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from events.config import load_event_config
from events.ssf.constants import (
    DELIVERY_METHOD_POLL,
    DELIVERY_METHOD_PUSH,
)
from events.ssf.metadata import events_supported, public_issuer, url_base
from events.ssf.store import new_stream_id


class StreamConfigError(ValueError):
    """Malformed or unsupported stream configuration."""


def _as_string_list(value: Any, field: str) -> List[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        raise StreamConfigError(f"{field} must be an array of strings")
    return list(value)


def _normalize_delivery(
    delivery: Optional[Dict[str, Any]],
    *,
    stream_id: str,
    issuer: str,
) -> Dict[str, Any]:
    cfg = load_event_config()
    if not delivery:
        method = DELIVERY_METHOD_POLL
        delivery = {"method": method}
    if not isinstance(delivery, dict):
        raise StreamConfigError("delivery must be an object")
    method = delivery.get("method")
    if method not in (DELIVERY_METHOD_PUSH, DELIVERY_METHOD_POLL):
        raise StreamConfigError("unsupported delivery method")

    if method == DELIVERY_METHOD_POLL:
        return {
            "method": DELIVERY_METHOD_POLL,
            "endpoint_url": f"{url_base(issuer)}/ssf/poll?stream_id={stream_id}",
        }

    endpoint = delivery.get("endpoint_url")
    if not isinstance(endpoint, str) or not endpoint:
        raise StreamConfigError("push delivery requires endpoint_url")
    if cfg.push_require_tls and endpoint.lower().startswith("http://"):
        raise StreamConfigError("push endpoint_url must use https")
    out = {
        "method": DELIVERY_METHOD_PUSH,
        "endpoint_url": endpoint,
    }
    auth = delivery.get("authorization_header")
    if auth is not None:
        if not isinstance(auth, str) or not auth:
            raise StreamConfigError("authorization_header must be a non-empty string")
        out["authorization_header"] = auth
    return out


def _events_delivered(events_requested: List[str]) -> List[str]:
    supported = set(events_supported())
    if not events_requested:
        return [uri for uri in events_supported() if uri in supported]
    delivered = []
    seen = set()
    for uri in events_requested:
        if uri in supported and uri not in seen:
            seen.add(uri)
            delivered.append(uri)
    return delivered


def build_stream(
    body: Dict[str, Any],
    *,
    receiver: str,
    request=None,
    existing: Optional[Dict[str, Any]] = None,
    replace: bool = False,
) -> Dict[str, Any]:
    if not isinstance(body, dict):
        raise StreamConfigError("stream configuration must be a JSON object")

    issuer = public_issuer(request)
    stream_id = (existing or {}).get("stream_id") or new_stream_id()
    supported = events_supported()

    if replace or existing is None:
        description = body.get("description")
        events_requested = _as_string_list(body.get("events_requested"), "events_requested")
        delivery_in = body.get("delivery")
    else:
        description = body["description"] if "description" in body else existing.get("description")
        if "events_requested" in body:
            events_requested = _as_string_list(body.get("events_requested"), "events_requested")
        else:
            events_requested = list(existing.get("events_requested") or [])
        delivery_in = body["delivery"] if "delivery" in body else existing.get("delivery")

    if description is not None and not isinstance(description, str):
        raise StreamConfigError("description must be a string")

    delivery = _normalize_delivery(delivery_in, stream_id=stream_id, issuer=issuer)
    audience = (existing or {}).get("aud") or load_event_config().audience or issuer

    stream: Dict[str, Any] = {
        "stream_id": stream_id,
        "iss": issuer,
        "aud": audience,
        "events_supported": supported,
        "events_requested": [uri for uri in events_requested if uri in set(supported)],
        "events_delivered": _events_delivered(events_requested),
        "delivery": delivery,
        "min_verification_interval": 0,
        "_receiver": receiver,
        "_status": (existing or {}).get("_status") or "enabled",
        "_reason": (existing or {}).get("_reason"),
        "_subjects": list((existing or {}).get("_subjects") or []),
    }
    if description:
        stream["description"] = description
    elif not replace and existing and existing.get("description") and "description" not in body:
        stream["description"] = existing["description"]
    return stream


def status_document(stream: Dict[str, Any]) -> Dict[str, Any]:
    doc = {
        "stream_id": stream["stream_id"],
        "status": stream.get("_status") or "enabled",
    }
    if stream.get("_reason"):
        doc["reason"] = stream["_reason"]
    return doc


def parse_json_object(raw: bytes) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    import json

    if not raw:
        return None, "request body is required"
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except Exception:
        return None, "request body cannot be parsed"
    if not isinstance(parsed, dict):
        return None, "request body must be a JSON object"
    return parsed, None
