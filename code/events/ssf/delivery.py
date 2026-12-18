"""Deliver queued SETs over SSF PUSH or POLL."""

from __future__ import annotations

import logging
import threading
from typing import Any, Dict, List, Optional

import httpx

from events.ssf.constants import DELIVERY_METHOD_PUSH
from events.ssf.store import pop_push_batch, requeue_front
from events.ssf.tokens import sign_ssf_set

logger = logging.getLogger(__name__)


def enqueue_and_dispatch(stream: Dict[str, Any], set_token: Dict[str, Any]) -> None:
    from events.ssf.store import enqueue_set

    compact = sign_ssf_set(set_token)
    enqueue_set(stream["stream_id"], set_token, compact)
    delivery = stream.get("delivery") or {}
    if delivery.get("method") == DELIVERY_METHOD_PUSH:
        threading.Thread(
            target=_push_stream,
            args=(stream["stream_id"],),
            daemon=True,
            name=f"ssf-push-{stream['stream_id'][:8]}",
        ).start()


def _push_stream(stream_id: str) -> None:
    from events.ssf.store import get_stream

    stream = get_stream(stream_id)
    if not stream:
        return
    if (stream.get("_status") or "enabled") != "enabled":
        return
    delivery = stream.get("delivery") or {}
    endpoint = delivery.get("endpoint_url")
    if not endpoint:
        return

    batch = pop_push_batch(stream_id)
    if not batch:
        return

    headers = {
        "Content-Type": "application/secevent+jwt",
        "Accept": "application/json",
    }
    auth = delivery.get("authorization_header")
    if auth:
        headers["Authorization"] = auth

    failed: List[Dict[str, Any]] = []
    for item in batch:
        try:
            with httpx.Client(timeout=15.0) as client:
                response = client.post(
                    endpoint,
                    content=item["compact"],
                    headers=headers,
                )
            if response.status_code >= 400:
                logger.warning(
                    "SSF push rejected: stream=%s status=%s jti=%s",
                    stream_id,
                    response.status_code,
                    item.get("jti"),
                )
                failed.append(item)
        except Exception:
            logger.exception(
                "SSF push failed: stream=%s jti=%s",
                stream_id,
                item.get("jti"),
            )
            failed.append(item)
    if failed:
        requeue_front(stream_id, failed)


def poll_stream(
    stream_id: str,
    *,
    max_events: int = 10,
    ack: Optional[List[str]] = None,
) -> Dict[str, Any]:
    from events.ssf.store import ack_queue, peek_queue

    if ack:
        ack_queue(stream_id, ack)
    items = peek_queue(stream_id, max_events if max_events is not None else 10)
    sets = {item["jti"]: item["compact"] for item in items}
    remaining = peek_queue(stream_id, 10_000)
    return {
        "sets": sets,
        "moreAvailable": len(remaining) > len(items),
    }
