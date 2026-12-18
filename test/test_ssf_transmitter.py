"""OpenID SSF 1.0 transmitter: metadata, streams, verification, poll."""

import jwt
from cryptography.hazmat.primitives import serialization

from events.keys import load_ssf_signing_key, reset_signing_key_cache
from events.ssf.constants import (
    CAEP_SESSION_REVOKED,
    DELIVERY_METHOD_POLL,
    DELIVERY_METHOD_PUSH,
    SSF_VERIFICATION_EVENT,
)


AUTH = {"Authorization": "Bearer secret"}
ISSUER = "https://scim.test"


def _setup(monkeypatch):
    reset_signing_key_cache()
    monkeypatch.setenv("SET_ISSUER", ISSUER)
    monkeypatch.delenv("SET_AUDIENCE", raising=False)


def _create_stream(test_app, **extra):
    body = {
        "description": "suite stream",
        "events_requested": [CAEP_SESSION_REVOKED],
        "delivery": {"method": DELIVERY_METHOD_POLL},
    }
    body.update(extra)
    response = test_app.post("/ssf/streams", json=body, headers=AUTH)
    assert response.status_code == 201, response.text
    return response.json()


def test_metadata_advertises_ssf_transmitter(test_app, monkeypatch):
    _setup(monkeypatch)
    meta = test_app.get("/.well-known/ssf-configuration")
    assert meta.status_code == 200
    body = meta.json()
    assert body["issuer"] == ISSUER
    assert body["spec_version"] == "1_0"
    assert body["jwks_uri"] == f"{ISSUER}/.well-known/jwks.json"
    assert body["configuration_endpoint"] == f"{ISSUER}/ssf/streams"
    assert body["status_endpoint"] == f"{ISSUER}/ssf/status"
    assert body["verification_endpoint"] == f"{ISSUER}/ssf/verify"
    assert DELIVERY_METHOD_PUSH in body["delivery_methods_supported"]
    assert DELIVERY_METHOD_POLL in body["delivery_methods_supported"]
    assert body["authorization_schemes"] == [{"spec_urn": "urn:ietf:rfc:6749"}]
    assert SSF_VERIFICATION_EVENT in body["events_supported"]
    assert CAEP_SESSION_REVOKED in body["events_supported"]

    jwks = test_app.get("/.well-known/jwks.json")
    assert jwks.status_code == 200
    assert jwks.json()["keys"]
    assert jwks.json()["keys"][0]["kty"] == "RSA"


def test_bare_issuer_resolves_from_request_host(test_app, monkeypatch):
    reset_signing_key_cache()
    monkeypatch.setenv("SET_ISSUER", "scim")
    meta = test_app.get(
        "/.well-known/ssf-configuration",
        headers={"host": "scim.e-tunity.net", "x-forwarded-proto": "https"},
    )
    assert meta.status_code == 200
    assert meta.json()["issuer"] == "https://scim.e-tunity.net"
    assert meta.json()["jwks_uri"].startswith("https://scim.e-tunity.net/")


def test_stream_crud_and_default_poll(test_app, monkeypatch):
    _setup(monkeypatch)

    created = test_app.post(
        "/ssf/streams",
        json={"description": "no delivery"},
        headers=AUTH,
    )
    assert created.status_code == 201
    stream = created.json()
    stream_id = stream["stream_id"]
    assert stream["iss"] == ISSUER
    assert stream["aud"]
    assert stream["delivery"]["method"] == DELIVERY_METHOD_POLL
    assert stream["delivery"]["endpoint_url"].startswith("https://")
    assert "stream_id=" in stream["delivery"]["endpoint_url"]
    assert "authorization_header" not in stream["delivery"]

    listed = test_app.get("/ssf/streams", headers=AUTH)
    assert listed.status_code == 200
    assert any(item["stream_id"] == stream_id for item in listed.json())

    read = test_app.get(f"/ssf/streams?stream_id={stream_id}", headers=AUTH)
    assert read.status_code == 200
    assert read.json()["stream_id"] == stream_id

    patched = test_app.patch(
        "/ssf/streams",
        json={"stream_id": stream_id, "description": "updated"},
        headers=AUTH,
    )
    assert patched.status_code == 200
    assert patched.json()["description"] == "updated"
    assert patched.json()["delivery"]["method"] == DELIVERY_METHOD_POLL

    replaced = test_app.put(
        "/ssf/streams",
        json={
            "stream_id": stream_id,
            "events_requested": [CAEP_SESSION_REVOKED],
            "delivery": {"method": DELIVERY_METHOD_POLL},
        },
        headers=AUTH,
    )
    assert replaced.status_code == 200
    assert "description" not in replaced.json()
    assert replaced.json()["events_delivered"] == [CAEP_SESSION_REVOKED]

    status = test_app.get(f"/ssf/status?stream_id={stream_id}", headers=AUTH)
    assert status.status_code == 200
    assert status.json() == {"stream_id": stream_id, "status": "enabled"}

    paused = test_app.post(
        f"/ssf/status?stream_id={stream_id}",
        json={"stream_id": stream_id, "status": "paused", "reason": "hold"},
        headers=AUTH,
    )
    assert paused.status_code == 200
    assert paused.json()["status"] == "paused"

    deleted = test_app.delete(f"/ssf/streams?stream_id={stream_id}", headers=AUTH)
    assert deleted.status_code == 204
    missing = test_app.get(f"/ssf/streams?stream_id={stream_id}", headers=AUTH)
    assert missing.status_code == 404


def test_stream_auth_and_query_token_rejected(test_app, monkeypatch):
    _setup(monkeypatch)
    missing = test_app.get("/ssf/streams")
    assert missing.status_code == 401
    assert missing.headers["www-authenticate"] == "Bearer"

    invalid = test_app.get(
        "/ssf/streams",
        headers={"Authorization": "Bearer wrong"},
    )
    assert invalid.status_code == 401
    assert 'error="invalid_token"' in invalid.headers["www-authenticate"]

    query = test_app.get("/ssf/streams?access_token=secret")
    assert query.status_code in (400, 401)


def test_broken_json_is_400(test_app, monkeypatch):
    _setup(monkeypatch)
    response = test_app.post(
        "/ssf/streams",
        content=b'{"description": ',
        headers={**AUTH, "Content-Type": "application/json"},
    )
    assert response.status_code == 400


def test_unknown_requested_event_is_ignored(test_app, monkeypatch):
    _setup(monkeypatch)
    stream = _create_stream(
        test_app,
        events_requested=[
            CAEP_SESSION_REVOKED,
            "https://example.com/event-type/made-up",
        ],
    )
    assert stream["events_requested"] == [CAEP_SESSION_REVOKED]
    assert "https://example.com/event-type/made-up" not in stream["events_delivered"]
    assert set(stream["events_delivered"]).issubset(set(stream["events_requested"]))


def test_verification_poll_round_trip(test_app, monkeypatch):
    _setup(monkeypatch)
    stream = _create_stream(test_app)
    stream_id = stream["stream_id"]

    verify = test_app.post(
        "/ssf/verify",
        json={"stream_id": stream_id, "state": "state-1"},
        headers=AUTH,
    )
    assert verify.status_code == 204

    unknown = test_app.post(
        "/ssf/verify",
        json={"stream_id": "missing", "state": "x"},
        headers=AUTH,
    )
    assert unknown.status_code == 404

    broken = test_app.post(
        "/ssf/verify",
        content=b'{"stream_id": ',
        headers={**AUTH, "Content-Type": "application/json"},
    )
    assert broken.status_code == 400

    poll = test_app.post(
        f"/ssf/poll?stream_id={stream_id}",
        json={"maxEvents": 10, "returnImmediately": True},
        headers=AUTH,
    )
    assert poll.status_code == 200
    sets = poll.json()["sets"]
    assert sets
    compact = next(iter(sets.values()))
    header = jwt.get_unverified_header(compact)
    assert header["typ"] == "secevent+jwt"
    assert header["alg"] == "RS256"

    key = load_ssf_signing_key()
    public_key = serialization.load_pem_private_key(
        key.private_key_pem.encode("utf-8"),
        password=None,
    ).public_key()
    claims = jwt.decode(
        compact,
        public_key,
        algorithms=["RS256"],
        audience=stream["aud"],
        options={"require": ["iss", "iat", "jti", "aud"]},
    )
    assert claims["iss"] == stream["iss"]
    assert "sub" not in claims
    assert "exp" not in claims
    assert claims["sub_id"] == {"format": "opaque", "id": stream_id}
    event = claims["events"][SSF_VERIFICATION_EVENT]
    assert event["state"] == "state-1"

    jti = next(iter(sets))
    ack = test_app.post(
        f"/ssf/poll?stream_id={stream_id}",
        json={"maxEvents": 10, "returnImmediately": True, "ack": [jti]},
        headers=AUTH,
    )
    assert ack.status_code == 200
    assert jti not in ack.json()["sets"]


def test_paused_stream_holds_verification(test_app, monkeypatch):
    _setup(monkeypatch)
    stream = _create_stream(test_app)
    stream_id = stream["stream_id"]
    test_app.post(
        f"/ssf/status?stream_id={stream_id}",
        json={"stream_id": stream_id, "status": "paused"},
        headers=AUTH,
    )
    verify = test_app.post(
        "/ssf/verify",
        json={"stream_id": stream_id, "state": "held"},
        headers=AUTH,
    )
    assert verify.status_code == 204
    paused_poll = test_app.post(
        f"/ssf/poll?stream_id={stream_id}",
        json={"returnImmediately": True},
        headers=AUTH,
    )
    assert paused_poll.json()["sets"] == {}

    test_app.post(
        f"/ssf/status?stream_id={stream_id}",
        json={"stream_id": stream_id, "status": "enabled"},
        headers=AUTH,
    )
    poll = test_app.post(
        f"/ssf/poll?stream_id={stream_id}",
        json={"returnImmediately": True, "maxEvents": 10},
        headers=AUTH,
    )
    assert poll.json()["sets"]


def test_disabled_stream_drops_verification(test_app, monkeypatch):
    _setup(monkeypatch)
    stream = _create_stream(test_app)
    stream_id = stream["stream_id"]
    test_app.post(
        f"/ssf/status?stream_id={stream_id}",
        json={"stream_id": stream_id, "status": "disabled"},
        headers=AUTH,
    )
    test_app.post(
        "/ssf/verify",
        json={"stream_id": stream_id, "state": "dropped"},
        headers=AUTH,
    )
    test_app.post(
        f"/ssf/status?stream_id={stream_id}",
        json={"stream_id": stream_id, "status": "enabled"},
        headers=AUTH,
    )
    poll = test_app.post(
        f"/ssf/poll?stream_id={stream_id}",
        json={"returnImmediately": True, "maxEvents": 10},
        headers=AUTH,
    )
    # Enabling emits stream-updated, but the dropped verification must not reappear.
    for compact in poll.json()["sets"].values():
        claims = jwt.decode(compact, options={"verify_signature": False})
        event = (claims.get("events") or {}).get(SSF_VERIFICATION_EVENT) or {}
        assert event.get("state") != "dropped"


def test_subject_add_and_remove(test_app, monkeypatch):
    _setup(monkeypatch)
    stream = _create_stream(test_app)
    added = test_app.post(
        "/ssf/subjects:add",
        json={
            "stream_id": stream["stream_id"],
            "subject": {"format": "email", "email": "example.user@example.com"},
            "verified": True,
        },
        headers=AUTH,
    )
    assert added.status_code == 200
    removed = test_app.post(
        "/ssf/subjects:remove",
        json={
            "stream_id": stream["stream_id"],
            "subject": {"format": "email", "email": "example.user@example.com"},
        },
        headers=AUTH,
    )
    assert removed.status_code == 204


def test_push_sends_secevent_and_authorization_header(test_app, monkeypatch):
    _setup(monkeypatch)
    captured = {}

    class _Response:
        status_code = 202

    class _Client:
        def __init__(self, timeout=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, content=None, headers=None):
            captured["url"] = url
            captured["content"] = content
            captured["headers"] = headers
            return _Response()

    monkeypatch.setattr("events.ssf.delivery.httpx.Client", _Client)
    stream = test_app.post(
        "/ssf/streams",
        json={
            "delivery": {
                "method": DELIVERY_METHOD_PUSH,
                "endpoint_url": "https://receiver.test/ssf-push",
                "authorization_header": "Bearer push-secret",
            }
        },
        headers=AUTH,
    )
    assert stream.status_code == 201
    verify = test_app.post(
        "/ssf/verify",
        json={"stream_id": stream.json()["stream_id"], "state": "push-state"},
        headers=AUTH,
    )
    assert verify.status_code == 204

    import time

    for _ in range(50):
        if captured:
            break
        time.sleep(0.05)
    assert captured["url"] == "https://receiver.test/ssf-push"
    assert captured["headers"]["Content-Type"] == "application/secevent+jwt"
    assert captured["headers"]["Accept"] == "application/json"
    assert captured["headers"]["Authorization"] == "Bearer push-secret"
    header = jwt.get_unverified_header(captured["content"])
    assert header["typ"] == "secevent+jwt"


def test_poll_requires_bearer(test_app, monkeypatch):
    _setup(monkeypatch)
    stream = _create_stream(test_app)
    response = test_app.post(
        f"/ssf/poll?stream_id={stream['stream_id']}",
        json={"returnImmediately": True},
    )
    assert response.status_code == 401
    assert "Bearer" in response.headers["www-authenticate"]
