"""OpenID Shared Signals Framework 1.0 transmitter endpoints."""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response

from events.keys import jwks_document, load_ssf_signing_key
from events.ssf.auth import authenticate_ssf_request
from events.ssf.constants import (
    DELIVERY_METHOD_PUSH,
    SSF_STREAM_UPDATED_EVENT,
    SSF_VERIFICATION_EVENT,
    STREAM_STATUSES,
)
from events.ssf.delivery import _push_stream, enqueue_and_dispatch, poll_stream
from events.ssf.metadata import transmitter_metadata
from events.ssf.store import (
    delete_stream,
    drop_queued,
    get_stream_for_receiver,
    hold_queued,
    public_stream,
    release_held,
    save_stream,
    streams_for_receiver,
)
from events.ssf.streams import StreamConfigError, build_stream, parse_json_object, status_document
from events.ssf.tokens import build_ssf_set

router = APIRouter(tags=["SSF"])

_LONG_POLL_SECONDS = 25.0
_LONG_POLL_INTERVAL = 0.2


def _error(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"error": detail})


def _auth(request: Request):
    return authenticate_ssf_request(request)


def _stream_id(request: Request, body: Optional[Dict[str, Any]] = None) -> Optional[str]:
    query_id = request.query_params.get("stream_id")
    if query_id:
        return query_id
    if body and isinstance(body.get("stream_id"), str) and body.get("stream_id"):
        return body["stream_id"]
    return None


def _emit(stream: Dict[str, Any], event_type: str, payload: Dict[str, Any], request: Request) -> None:
    token = build_ssf_set(
        event_type=event_type,
        event_payload=payload,
        audience=stream.get("aud"),
        stream_id=stream["stream_id"],
        request=request,
    )
    enqueue_and_dispatch(stream, token)


@router.get("/.well-known/jwks.json", include_in_schema=False)
@router.get("/jwks", include_in_schema=True)
def jwks():
    load_ssf_signing_key()
    return JSONResponse(jwks_document())


@router.get("/.well-known/ssf-configuration", include_in_schema=True)
def ssf_configuration(request: Request):
    """Transmitter Configuration Metadata (SSF 1.0 §7)."""
    return transmitter_metadata(request)


@router.api_route(
    "/ssf/streams",
    methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    include_in_schema=False,
)
async def streams(request: Request, stream_id: Optional[str] = Query(default=None)):
    receiver, auth_error = _auth(request)
    if auth_error:
        return auth_error

    if request.method == "GET":
        if stream_id:
            stream = get_stream_for_receiver(stream_id, receiver)
            if not stream:
                return _error(404, "unknown stream")
            return public_stream(stream)
        return streams_for_receiver(receiver)

    if request.method == "DELETE":
        if not stream_id:
            return _error(400, "stream_id is required")
        stream = get_stream_for_receiver(stream_id, receiver)
        if not stream:
            return _error(404, "unknown stream")
        delete_stream(stream_id)
        return Response(status_code=204)

    raw = await request.body()
    body, parse_error = parse_json_object(raw)
    if parse_error:
        return _error(400, parse_error)

    if request.method == "POST":
        try:
            stream = build_stream(body, receiver=receiver, request=request)
        except StreamConfigError as exc:
            return _error(400, str(exc))
        save_stream(stream)
        return JSONResponse(status_code=201, content=public_stream(stream))

    target_id = _stream_id(request, body)
    if not target_id:
        return _error(400, "stream_id is required")
    existing = get_stream_for_receiver(target_id, receiver)
    if not existing:
        return _error(404, "unknown stream")
    try:
        updated = build_stream(
            body,
            receiver=receiver,
            request=request,
            existing=existing,
            replace=request.method == "PUT",
        )
    except StreamConfigError as exc:
        return _error(400, str(exc))
    save_stream(updated)
    return public_stream(updated)


@router.api_route("/ssf/status", methods=["GET", "POST"], include_in_schema=False)
async def stream_status(request: Request, stream_id: Optional[str] = Query(default=None)):
    receiver, auth_error = _auth(request)
    if auth_error:
        return auth_error

    body: Dict[str, Any] = {}
    if request.method == "POST":
        raw = await request.body()
        parsed, parse_error = parse_json_object(raw)
        if parse_error:
            return _error(400, parse_error)
        body = parsed

    target_id = stream_id or _stream_id(request, body)
    if not target_id:
        return _error(400, "stream_id is required")
    stream = get_stream_for_receiver(target_id, receiver)
    if not stream:
        return _error(404, "unknown stream")

    if request.method == "GET":
        return status_document(stream)

    new_status = body.get("status")
    if new_status not in STREAM_STATUSES:
        return _error(400, "status must be enabled, paused, or disabled")
    reason = body.get("reason")
    if reason is not None and not isinstance(reason, str):
        return _error(400, "reason must be a string")

    previous = stream.get("_status") or "enabled"
    stream["_status"] = new_status
    stream["_reason"] = reason
    save_stream(stream)

    if new_status == "paused":
        hold_queued(stream["stream_id"])
    elif new_status == "disabled":
        drop_queued(stream["stream_id"])
    elif new_status == "enabled" and previous == "paused":
        release_held(stream["stream_id"])
        if (stream.get("delivery") or {}).get("method") == DELIVERY_METHOD_PUSH:
            threading.Thread(
                target=_push_stream,
                args=(stream["stream_id"],),
                daemon=True,
            ).start()

    payload: Dict[str, Any] = {"status": new_status}
    if reason:
        payload["reason"] = reason
    current = get_stream_for_receiver(target_id, receiver) or stream
    _emit(current, SSF_STREAM_UPDATED_EVENT, payload, request)
    return status_document(current)


@router.post("/ssf/verify", include_in_schema=False)
async def verify_stream(request: Request):
    receiver, auth_error = _auth(request)
    if auth_error:
        return auth_error

    raw = await request.body()
    body, parse_error = parse_json_object(raw)
    if parse_error:
        return _error(400, parse_error)

    stream_id = body.get("stream_id")
    if not isinstance(stream_id, str) or not stream_id:
        return _error(400, "stream_id is required")
    stream = get_stream_for_receiver(stream_id, receiver)
    if not stream:
        return _error(404, "unknown stream")

    payload: Dict[str, Any] = {}
    if "state" in body:
        if not isinstance(body["state"], str):
            return _error(400, "state must be a string")
        payload["state"] = body["state"]
    _emit(stream, SSF_VERIFICATION_EVENT, payload, request)
    return Response(status_code=204)


@router.post("/ssf/subjects:add", include_in_schema=False)
async def add_subject(request: Request):
    return await _subject_change(request, add=True)


@router.post("/ssf/subjects:remove", include_in_schema=False)
async def remove_subject(request: Request):
    return await _subject_change(request, add=False)


async def _subject_change(request: Request, *, add: bool):
    receiver, auth_error = _auth(request)
    if auth_error:
        return auth_error
    raw = await request.body()
    body, parse_error = parse_json_object(raw)
    if parse_error:
        return _error(400, parse_error)
    stream_id = body.get("stream_id")
    subject = body.get("subject")
    if not isinstance(stream_id, str) or not stream_id:
        return _error(400, "stream_id is required")
    if not isinstance(subject, dict):
        return _error(400, "subject is required")
    stream = get_stream_for_receiver(stream_id, receiver)
    if not stream:
        return _error(404, "unknown stream")

    subjects: List[Dict[str, Any]] = list(stream.get("_subjects") or [])
    if add:
        if subject not in subjects:
            subjects.append(subject)
        stream["_subjects"] = subjects
        save_stream(stream)
        return Response(status_code=200)
    stream["_subjects"] = [item for item in subjects if item != subject]
    save_stream(stream)
    return Response(status_code=204)


@router.post("/ssf/poll", include_in_schema=False)
async def poll(request: Request, stream_id: Optional[str] = Query(default=None)):
    receiver, auth_error = _auth(request)
    if auth_error:
        return auth_error

    raw = await request.body()
    body: Dict[str, Any] = {}
    if raw:
        parsed, parse_error = parse_json_object(raw)
        if parse_error:
            return _error(400, parse_error)
        body = parsed

    target_id = stream_id or _stream_id(request, body)
    if not target_id:
        return _error(400, "stream_id is required")
    stream = get_stream_for_receiver(target_id, receiver)
    if not stream:
        return _error(404, "unknown stream")

    max_events = body.get("maxEvents", 10)
    if not isinstance(max_events, int) or isinstance(max_events, bool) or max_events < 0:
        return _error(400, "maxEvents must be a non-negative integer")

    ack = body.get("ack") or []
    if ack and (
        not isinstance(ack, list) or any(not isinstance(item, str) for item in ack)
    ):
        return _error(400, "ack must be an array of jti strings")

    set_errs = body.get("setErrs") or {}
    if set_errs:
        if not isinstance(set_errs, dict):
            return _error(400, "setErrs must be an object")
        ack = list(ack) + [jti for jti in set_errs if isinstance(jti, str)]

    return_immediately = body.get("returnImmediately", False)
    if not isinstance(return_immediately, bool):
        return _error(400, "returnImmediately must be a boolean")

    if (stream.get("_status") or "enabled") != "enabled":
        return JSONResponse({"sets": {}, "moreAvailable": False})

    result = poll_stream(target_id, max_events=max_events, ack=ack)
    if result["sets"] or return_immediately or max_events == 0:
        return JSONResponse(result)

    deadline = time.monotonic() + _LONG_POLL_SECONDS
    while time.monotonic() < deadline:
        await asyncio.sleep(_LONG_POLL_INTERVAL)
        current = get_stream_for_receiver(target_id, receiver)
        if not current or (current.get("_status") or "enabled") != "enabled":
            break
        result = poll_stream(target_id, max_events=max_events, ack=None)
        if result["sets"]:
            return JSONResponse(result)
    return JSONResponse(result)
