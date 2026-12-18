"""In-memory SSF stream registry (single-replica lab transmitter)."""

from __future__ import annotations

import threading
import uuid
from collections import deque
from copy import deepcopy
from typing import Any, Deque, Dict, List, Optional

_LOCK = threading.RLock()
_STREAMS: Dict[str, Dict[str, Any]] = {}
_QUEUES: Dict[str, Deque[Dict[str, Any]]] = {}
_HELD: Dict[str, Deque[Dict[str, Any]]] = {}
_MAX_QUEUE = 10000


def clear_ssf_state() -> None:
    with _LOCK:
        _STREAMS.clear()
        _QUEUES.clear()
        _HELD.clear()


def new_stream_id() -> str:
    return str(uuid.uuid4())


def streams_for_receiver(receiver: str) -> List[Dict[str, Any]]:
    with _LOCK:
        return [
            public_stream(stream)
            for stream in _STREAMS.values()
            if stream.get("_receiver") == receiver
        ]


def get_stream(stream_id: str) -> Optional[Dict[str, Any]]:
    with _LOCK:
        stream = _STREAMS.get(stream_id)
        return deepcopy(stream) if stream else None


def get_stream_for_receiver(stream_id: str, receiver: str) -> Optional[Dict[str, Any]]:
    stream = get_stream(stream_id)
    if not stream or stream.get("_receiver") != receiver:
        return None
    return stream


def receiver_has_stream(receiver: str) -> bool:
    with _LOCK:
        return any(s.get("_receiver") == receiver for s in _STREAMS.values())


def save_stream(stream: Dict[str, Any]) -> Dict[str, Any]:
    stream_id = stream["stream_id"]
    with _LOCK:
        _STREAMS[stream_id] = deepcopy(stream)
        _QUEUES.setdefault(stream_id, deque(maxlen=_MAX_QUEUE))
        _HELD.setdefault(stream_id, deque(maxlen=_MAX_QUEUE))
        return deepcopy(_STREAMS[stream_id])


def delete_stream(stream_id: str) -> bool:
    with _LOCK:
        existed = stream_id in _STREAMS
        _STREAMS.pop(stream_id, None)
        _QUEUES.pop(stream_id, None)
        _HELD.pop(stream_id, None)
        return existed


def public_stream(stream: Dict[str, Any]) -> Dict[str, Any]:
    out = {
        key: deepcopy(value)
        for key, value in stream.items()
        if not str(key).startswith("_")
    }
    delivery = dict(out.get("delivery") or {})
    delivery.pop("authorization_header", None)
    out["delivery"] = delivery
    return out


def enqueue_set(stream_id: str, set_token: Dict[str, Any], compact: str) -> None:
    item = {"jti": set_token["jti"], "token": set_token, "compact": compact}
    with _LOCK:
        stream = _STREAMS.get(stream_id)
        if not stream:
            return
        status = stream.get("_status") or "enabled"
        if status == "disabled":
            return
        if status == "paused":
            _HELD.setdefault(stream_id, deque(maxlen=_MAX_QUEUE)).append(item)
            return
        _QUEUES.setdefault(stream_id, deque(maxlen=_MAX_QUEUE)).append(item)


def release_held(stream_id: str) -> List[Dict[str, Any]]:
    with _LOCK:
        held = list(_HELD.get(stream_id) or [])
        _HELD[stream_id] = deque(maxlen=_MAX_QUEUE)
        queue = _QUEUES.setdefault(stream_id, deque(maxlen=_MAX_QUEUE))
        for item in held:
            queue.append(item)
        return held


def drop_held(stream_id: str) -> None:
    with _LOCK:
        _HELD[stream_id] = deque(maxlen=_MAX_QUEUE)


def peek_queue(stream_id: str, max_events: int) -> List[Dict[str, Any]]:
    with _LOCK:
        queue = list(_QUEUES.get(stream_id) or [])
        if max_events < 0:
            max_events = 0
        return queue[:max_events]


def ack_queue(stream_id: str, jtis: List[str]) -> None:
    wanted = set(jtis or [])
    if not wanted:
        return
    with _LOCK:
        queue = _QUEUES.get(stream_id)
        if not queue:
            return
        _QUEUES[stream_id] = deque(
            (item for item in queue if item.get("jti") not in wanted),
            maxlen=_MAX_QUEUE,
        )


def hold_queued(stream_id: str) -> None:
    """Move outstanding SETs to the held buffer (paused stream)."""
    with _LOCK:
        queue = list(_QUEUES.get(stream_id) or [])
        _QUEUES[stream_id] = deque(maxlen=_MAX_QUEUE)
        held = _HELD.setdefault(stream_id, deque(maxlen=_MAX_QUEUE))
        for item in queue:
            held.append(item)


def drop_queued(stream_id: str) -> None:
    """Drop outstanding and held SETs (disabled stream)."""
    with _LOCK:
        _QUEUES[stream_id] = deque(maxlen=_MAX_QUEUE)
        _HELD[stream_id] = deque(maxlen=_MAX_QUEUE)


def pop_push_batch(stream_id: str) -> List[Dict[str, Any]]:
    with _LOCK:
        queue = _QUEUES.get(stream_id)
        if not queue:
            return []
        items = list(queue)
        queue.clear()
        return items


def requeue_front(stream_id: str, items: List[Dict[str, Any]]) -> None:
    if not items:
        return
    with _LOCK:
        queue = _QUEUES.setdefault(stream_id, deque(maxlen=_MAX_QUEUE))
        for item in reversed(items):
            queue.appendleft(item)


def all_streams() -> List[Dict[str, Any]]:
    with _LOCK:
        return [deepcopy(stream) for stream in _STREAMS.values()]
