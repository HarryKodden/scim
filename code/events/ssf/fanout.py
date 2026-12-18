"""Fan RFC 9967 / operator SETs out to enabled SSF streams."""

from __future__ import annotations

import copy
from typing import Any, Dict

from events.ssf.constants import SSF_STREAM_UPDATED_EVENT, SSF_VERIFICATION_EVENT
from events.ssf.delivery import enqueue_and_dispatch
from events.ssf.store import all_streams

_ALWAYS_DELIVER = {SSF_VERIFICATION_EVENT, SSF_STREAM_UPDATED_EVENT}


def fanout_set(set_token: Dict[str, Any]) -> None:
    """Deliver a copy of ``set_token`` to each stream that requested its event type."""
    events = set_token.get("events") or {}
    event_types = set(events)
    if not event_types:
        return

    for stream in all_streams():
        delivered = set(stream.get("events_delivered") or [])
        interesting = event_types & (delivered | _ALWAYS_DELIVER)
        if not interesting:
            continue
        token = copy.deepcopy(set_token)
        token["iss"] = stream.get("iss") or token.get("iss")
        token["aud"] = stream.get("aud")
        token.pop("sub", None)
        token.pop("exp", None)
        enqueue_and_dispatch(stream, token)
