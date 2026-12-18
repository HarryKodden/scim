"""SSF / CAEP event type URIs and delivery method identifiers."""

DELIVERY_METHOD_PUSH = "urn:ietf:rfc:8935"
DELIVERY_METHOD_POLL = "urn:ietf:rfc:8936"

SSF_VERIFICATION_EVENT = (
    "https://schemas.openid.net/secevent/ssf/event-type/verification"
)
SSF_STREAM_UPDATED_EVENT = (
    "https://schemas.openid.net/secevent/ssf/event-type/stream-updated"
)

CAEP_SESSION_REVOKED = (
    "https://schemas.openid.net/secevent/caep/event-type/session-revoked"
)
CAEP_CREDENTIAL_CHANGE = (
    "https://schemas.openid.net/secevent/caep/event-type/credential-change"
)
CAEP_DEVICE_COMPLIANCE_CHANGE = (
    "https://schemas.openid.net/secevent/caep/event-type/device-compliance-change"
)
CAEP_RISK_LEVEL_CHANGE = (
    "https://schemas.openid.net/secevent/caep/event-type/risk-level-change"
)

CAEP_EVENT_TYPES = (
    CAEP_SESSION_REVOKED,
    CAEP_CREDENTIAL_CHANGE,
    CAEP_DEVICE_COMPLIANCE_CHANGE,
    CAEP_RISK_LEVEL_CHANGE,
)

STREAM_STATUSES = ("enabled", "paused", "disabled")
