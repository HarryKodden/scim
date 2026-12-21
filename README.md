![CI Workflow](https://github.com/harrykodden/scim-sample/actions/workflows/ci.yml/badge.svg) ![cov](https://raw.githubusercontent.com/HarryKodden/scim-sample/python-coverage-comment-action-data/badge.svg)

# SCIM

## Docker image

Public image available at:
<https://hub.docker.com/r/harrykodden/scim>

You do not need to build the docker image yourself. You can just pull the prepared image which is available for both **linux/amd** and **linux/arm** architectures.

```bash
docker pull harrykodden/scim
```

## Build the image

Alternatively, you can build the image yourself:

```bash
docker build -t scim .
```

## Starting the application

```bash
docker run -p 8000:8000 harrykodden/scim
```

or if you build it yourself:

```bash
docker run -p 8000:8000 scim
```

This will show like:

```log
INFO: Started server process [1]
INFO: Waiting for application startup.
INFO: Application startup complete.
INFO: Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
```

go to your browser and open window at:

```bash
http://localhost:8000
```

This will open the OpenAPI document interface. In this you can experiment and execute all the SCIM API Endpoints.

![OpenAPI Document](openapi.png)

## Data handling options

You have different options to handle the data. The simplest is the the flat files handling. You simply assign a (volume-) path to the location where you want to persist the data.
Other options include SQL and NoSQL database, JumpCloud and forwarding the data to an upstream SCIM Server.

![Data Handling Options](data.png)

The options can be activated by assiging environment variable values, see below.

The plugin methodology makes it very easy to add additional data backends, you simply have to subclass the **Plugin Class** (`code/data/plugins/__init__.py`) and provide logic for the base class methods.

```python
# code/data/plugins/__init__.py

from typing import Any
import uuid


class Plugin(object):
    """Base class that each plugin must inherit from. within this class
    you must define the methods that all of your plugins must implement
    """

    def __init__(self):
        self.description = 'UNKNOWN'

    def id(self) -> str:
        return str(uuid.uuid4())

    def __iter__(self) -> Any:
        raise NotImplementedError

    def __delete__(self, id: str) -> None:
        raise NotImplementedError

    def __getitem__(self, id: str) -> Any:
        raise NotImplementedError

    def __setitem__(self, id: str, details: Any) -> None:
        raise NotImplementedError

```

For inspiration on how to do that, please take a look at the provided implementation examples. If you do want to contribute with a nice additional backend, please do not hesitate to submit a Pull Request.

## Available Plugins...

At this moment the following Plugin Options are implementated:

* Flat Files (e.g. /tmp/Users/..., /tmp/Groups/...)
* Relational Database (SQL)
* MongoDB (No-SQL)
* JumpCloud
* SCIM (Proxy incomming SCIM requests to upstream SCIM Server)
* Evolveum MidPoint (Users→UserType, Groups→RoleType via MidPoint REST) — see [MidPoint plugin](#midpoint-plugin)
* LDAP
* iRODS (Integrated Rule-Oriented Data System)
* Headscale (Users→Headscale users, Groups→ACL policy groups) — see [Headscale plugin](#headscale-plugin)

The actual Plugin is selected by providing the corresponding envrionment variables, see below.

### MidPoint plugin

When `MIDPOINT_URL` is set, SCIM Users map to MidPoint `UserType` and Groups to `RoleType`. Identity fields (`userName` / `name`, memberships, …) are written to native MidPoint attributes; the remainder of each SCIM resource is stored as JSON in a **schema-extension** item (`extension/scimResource` by default), so MidPoint’s human-facing `description` stays clean.

**Your MidPoint instance must load that schema.** Ship the object from this repository as a MidPoint [post-initial object](https://docs.evolveum.com/midpoint/reference/support-4.8/deployment/post-initial-import/):

| File | Purpose |
| ---- | ------- |
| [`midpoint/post-initial-objects/105-schema-scim-extension.xml`](midpoint/post-initial-objects/105-schema-scim-extension.xml) | Defines hidden `scimResource` on `UserType` and `RoleType` (namespace `https://github.com/HarryKodden/scim/xml/ns/midpoint`) |

**New MidPoint (Docker / first start)** — mount the directory into MidPoint’s post-initial import path so it is applied once on startup, for example:

```yaml
services:
  midpoint:
    volumes:
      - ./midpoint/post-initial-objects:/opt/midpoint/var/post-initial-objects
```

(Exact mount path can vary by image; the Evolveum MidPoint container uses `post-initial-objects` under the MidPoint home/`var` tree.)

**Existing MidPoint** — import the same XML once (GUI: Configuration → Import object, or MidPoint REST). Re-importing the same `oid` updates the schema definition.

If you already use another extension attribute name or namespace, override `MIDPOINT_SCIM_EXTENSION_NS`, `MIDPOINT_SCIM_EXTENSION_ATTR`, and optionally `MIDPOINT_SCIM_DETAILS_PATH` to match your SchemaType — the item must exist on both UserType and RoleType. Prefer DisplayHint `HIDDEN` so operators do not edit the raw JSON in the GUI.

With `MIDPOINT_LEADING_GROUPS=true` (default), SCIM Group create binds to an existing MidPoint Role by `displayName`, and Group DELETE does not delete that Role (useful when MidPoint is system of record and another system echoes Group operations over SCIM).

### Headscale plugin

When `HEADSCALE_URL` is set, SCIM Users map to Headscale users and SCIM Groups sync into the Headscale ACL `groups` block. Headscale must run with `policy.mode: database` so the policy API can be updated. Full SCIM documents are cached under `DATA_PATH/headscale_scim_state`.

The Headscale username is the SCIM `userName` when Headscale accepts that name, including a single `@`. Deactivating (`active=false`) or deleting a SCIM user expires that user's nodes (or deletes them when `HEADSCALE_DELETE_NODES_ON_OFFBOARD=true`) and removes the Headscale user. The plugin talks to `/api/headscale/v0` when available and falls back to `/api/v1`. Headscale `0.29.8` can set `displayName` and `email` only at user creation.

## Environment variables

This image uses environment variables for configuration.

| Available variables | Description | Example | Default |
| ------------------- | ---------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- | ------------------------------- |
| `LOGLEVEL` | The application logging level | ERROR | INFO |
| `RELEASE` | Version shown in Swagger API docs (`info.version`). Set at image build from the Git tag; override at runtime if needed. Falls back to `VERSION`, then `dev`. | `1.2.0` | `dev` |
| `VERSION` | Alternate version source for API docs when `RELEASE` is unset | `1.2.0` | |
| `API_KEY` | The API key to authenticate with | mysecret | secret |
| `PAGE_SIZE` | The maximum number of resources returned in 1 response. | 10 | 100 |
| `BASE_PATH` | The base path of all API endpoints | /api/v2 | / |
| `SCHEMA_PATH` | File system path name that contains the SCHEMA files, structure should be similare as the schema folder in this repository | /mnt/schemas | code/.. |
| `DATA_PATH` | File system path name | /mnt/scim | /tmp |
| `MONGO_DB` | Mongo connection string | mongodb://user:password@mongo_host | |
| `DATABASE_URL` | SQL Database connection string | postgresql://user:password@postrgres_host:5432/mydb<br />**or**<br /> mysql+pymysql://user:password@mysql_host/mydb | |
| `JUMPCLOUD_URL` | The API endpoint for JumpCloud | <https://console.jumpcloud.com> | |
| `JUMPCLOUD_KEY` | The API Key for your JumpCloud tenant | **value** of API key obtained from JumpCloud\_<br /><br />**Mandatory when JUMPCLOUD_URL is set** | |
| `MIDPOINT_URL` | Evolveum MidPoint REST base URL. Enables the MidPoint plugin (Users→users, Groups→roles) | `http://midpoint:8080/midpoint/ws/rest` | |
| `MIDPOINT_USERNAME` | MidPoint username for basic auth | `administrator` | `administrator` |
| `MIDPOINT_PASSWORD` | MidPoint password<br /><br />**Mandatory when MIDPOINT_URL is set** | | |
| `MIDPOINT_HOST_HEADER` | Optional HTTP Host override (needed when the MidPoint hostname contains underscores) | `localhost` | |
| `MIDPOINT_LEADING_GROUPS` | When true, SCIM Groups match existing MidPoint Roles by name; Group DELETE does not delete the Role | `true` | `true` |
| `MIDPOINT_SCIM_EXTENSION_NS` | Namespace of the MidPoint schema-extension item that stores the raw SCIM JSON | `https://github.com/HarryKodden/scim/xml/ns/midpoint` | |
| `MIDPOINT_SCIM_EXTENSION_ATTR` | Local name of that extension item (must exist on UserType and RoleType; prefer DisplayHint HIDDEN) | `scimResource` | |
| `MIDPOINT_SCIM_DETAILS_PATH` | Optional full Prism path override for PATCH (default `extension/<attr>`) | `extension/scimResource` | |
| `FORWARD_SCIM_URL` | Forward SCIM request to upstream SCIM server | <https://example.com/v2/api> | |
| `FORWARD_SCIM_KEY` | API KEY for **FORWARD_SCIM_URL** scim server. if not provided, **API_KEY** will be used | my-secret-password | |
| `LDAP_HOSTNAME` | Hostname or IP address of LDAP host | ldap.example.org | |
| `LDAP_BASENAME` | Base name of tree in which the SCIM tree will be created | dc=example,dc=org | dc=example, + LDAP_BASENAME |
| `LDAP_USERNAME` | bind user name | cn=admin,dc=example,dc=org | cn=admin,dc=example,dc=org |
| `LDAP_PASSWORD` | bind password | | |
| `IRODS_HOST` | iRODS server hostname or IP address | irods.example.org | |
| `IRODS_PORT` | iRODS server port | 1247 | 1247 |
| `IRODS_ZONE` | iRODS zone name | tempZone | |
| `IRODS_ADMIN_USERNAME` | iRODS service username for authentication | rods | |
| `IRODS_ADMIN_PASSWORD` | iRODS service password for authentication | | |
| `HEADSCALE_URL` | Headscale base URL. Enables the Headscale plugin | `https://headscale.example.com` | |
| `HEADSCALE_API_KEY` | Headscale API key<br /><br />**Mandatory when HEADSCALE_URL is set** | | |
| `HEADSCALE_SYNC_GROUPS_TO_POLICY` | When true, SCIM Groups are written into the Headscale ACL `groups` block | `true` | `true` |
| `HEADSCALE_DELETE_NODES_ON_OFFBOARD` | When true, offboarding deletes the user's nodes instead of expiring them | `false` | `false` |
| `HEADSCALE_API_VERSION` | Headscale API to use: `auto`, `v0`, or `v1` | `auto` | `auto` |
| `HEADSCALE_VERIFY_SSL` | Verify TLS certificates when calling Headscale | `true` | `true` |
| `HEADSCALE_TIMEOUT` | HTTP timeout in seconds for Headscale API calls | `10` | `10` |
| `USER_MAPPING` | A JSON string that specify how attribute values should be mapped to different attributes | '{"userName": "sram_user_extension.eduPersonUniqueId"} | |
| `GROUP_MAPPING` | A JSON string that specify how attribute values should be mapped to different attributes | '{"id": "displanNameuser_extension.eduPersonUniqueId"} | |
| `USER_MODEL_NAME` | User model name | myUsers | Users |
| `GROUP_MODEL_NAME` | Group model name | myGroups | Groups |
| `SET_ISSUER` | JWT `iss` claim for Security Event Tokens (RFC 9967) | `https://scim.example.com` | `scim` |
| `SET_AUDIENCE` | Default JWT `aud` for SET delivery | `https://receiver.example.com` | |
| `SET_PUSH_URL` | RFC 8935 push receiver URL for SET delivery | `https://receiver.example.com/scim/events` | |
| `SET_PUSH_TOKEN` | Bearer token for SET push delivery | | |
| `EVENT_MODE` | Provisioning event payload mode: `notice` or `full` | `notice` | `notice` |
| `ASYNC_REQUEST` | Async SCIM requests (RFC 9967 §2.5.1): `none`, `request`, or `long` — see [Async SCIM requests](#async-scim-requests). Default `request` only enables async when the client sends `Prefer: respond-async`. | `request` | `request` |
| `ASYNC_INLINE` | Run async jobs inline before returning 202 (dev/tests only) | `1` | unset |
| `SET_SIGNING_SECRET` | HMAC secret for JWS-signed SET push (`application/secevent+jwt`) | | |
| `SET_SIGNING_ALGORITHM` | JWS algorithm when signing is enabled | `HS256` or `RS256` | `HS256` (RSA keys force `RS256`) |
| `SET_SIGNING_PRIVATE_KEY` | PEM-encoded RSA private key for RS256 SET signing (use with OpenID SSF receivers such as easyssf) | | |
| `SET_SIGNING_PRIVATE_KEY_FILE` | Path to a PEM RSA private key (alternative to `SET_SIGNING_PRIVATE_KEY`) | `/keys/set.pem` | |
| `SET_SIGNING_GENERATE_RSA` | Generate an ephemeral RSA key on startup when no private key is configured (demo only) | `true` | `false` |
| `SET_SIGNING_KEY_ID` | `kid` advertised in JWKS and JWS headers | `scim-set-1` | `scim-set-1` |
| `SET_PUSH_REQUIRE_TLS` | Reject `http://` push URLs when `true` | `true` | `false` |
| `SET_FEEDS` | Feed definitions (JSON array or comma-separated ids) | `[{"id":"default","displayName":"Default"}]` | `default` |
| `SET_FEEDS_ENABLED` | Emit `feed:add` / `feed:remove` on membership changes | `true` | `true` |
| `SET_GROUP_AS_FEED` | Map each Group to feed `/Events/Feeds/{groupId}` | `true` | `true` |
| `SET_POLL_ENABLED` | Enable RFC 8936 poll at `/Events/Feeds/{id}/Stream` | `true` | `true` |
| `SET_POLL_MAX_EVENTS` | Max SETs retained per feed stream (in-memory) | `10000` | `10000` |


## Handling data

The data that is received by this SCIM server can be handled in different ways. Below is an example on how to pick up specific attributes from the received data.

### Example on MySQL

Suppose you have configured a MySQL database via the SQL Plugin configuration. Then your data will be persisted in 2 MySQL database tables **Users** and **Groups**.
The structure of both tables are alike and have only 2 columnns

| id | details |
| ---------------------------- | -------------------------------------------------------------------- |
| unique uuid of this resource | this is a JSON datatype holding the data attributes of this resource |

For example after a provisiong the data for **Users** contains:

| id | details  |
| ------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 613277a6-aa52-440e-b604-9bbd14343558 | {\"userName\": \"hkodden5\", \"active\": true, \"externalId\": \"<44cb3ba1-7a58-49af-961d-9a1253a26181@sram.surf.nl>\", \"name\": {\"familyName\": \"Kodden\", \"givenName\": \"Harry\"}, \"displayName\": \"Harry Kodden\", \"emails\": [{\"primary\": true, \"value\": \"harry.kodden@surf.nl\"}] ...} |

Then you would like to retrieve specific values out of the JSON data.
For example, we want to lookup the userName.

```sql
select id, details->'$.userName' as userName from Users where id = '613277a6-aa52-440e-b604-9bbd14343558';
```

will result in:

| id | userName |
| ------------------------------------ | ---------- |
| 613277a6-aa52-440e-b604-9bbd14343558 | "hkodden5" |

# Security events (RFC 9967)

SCIM resource changes are published as [Security Event Tokens (SETs)](https://www.rfc-editor.org/rfc/rfc9967.html) instead of the legacy AMQP `{operation, resource}` format.

Configure `SET_PUSH_URL` on the server and point your receiver at that endpoint (RFC 8935 push). See `TODO.md` for the full roadmap.

Example SET shape (provisioning delete):

```json
{
  "iss": "https://scim.example.com",
  "iat": 1715000000,
  "jti": "6164f3bbf6ff41a88dc94f18cb0620e8",
  "sub_id": {
    "format": "scim",
    "uri": "/Groups/e3e7f74e-fa90-46c9-995f-567494761128",
    "externalId": "9946ca40-2a53-40a8-bc63-fb0758e716e3@sram.surf.nl"
  },
  "events": {
    "urn:ietf:params:scim:event:prov:delete": {}
  }
}
```

### Async SCIM requests

When `ASYNC_REQUEST` is not `none`, the server can accept mutating operations (POST, PUT, PATCH, DELETE) asynchronously per [RFC 9967 §2.5.1](https://www.rfc-editor.org/rfc/rfc9967.html#section-2.5.1).

| `ASYNC_REQUEST` | Meaning |
| --------------- | ------- |
| `none` | Async disabled; all mutations run synchronously. |
| `request` | Default. Async only when the client sends `Prefer: respond-async`; without that header, mutations stay synchronous. |
| `long` | If the operation does not finish within `wait=N` seconds (from `Prefer: wait=N`), the server switches to async and returns 202. |

Under `long`, **`Prefer: wait=0`** means “return **202 immediately**” (the server does not wait for the handler). Omitting `wait` entirely does **not** trigger async under `long`—only `wait=N` with N ≥ 0 does.

`ServiceProviderConfig` exposes the active mode in `securityEvents.asyncRequest` and lists `urn:ietf:params:scim:event:misc:asyncresp` in `eventUris` when async is enabled (`request` or `long`).

#### Client: start an async mutation

Send the usual SCIM request with an extra header:

```http
POST /Users HTTP/1.1
Content-Type: application/scim+json
Prefer: respond-async
Authorization: Bearer <API_KEY>
```

Authentication: the API accepts **`Authorization: Bearer <API_KEY>`** (same value as the `API_KEY` environment variable) or the **`X-API-Key: <API_KEY>`** header. Both appear in the OpenAPI schema.

Optional wait hint (used with `ASYNC_REQUEST=long`):

```http
Prefer: respond-async, wait=5
```

The server responds immediately with **202 Accepted** and an empty body:

| Header | Value |
| ------ | ----- |
| `Set-Txn` | Transaction id (UUID) for this operation |
| `Preference-Applied` | `respond-async` |
| `Location` | URL to fetch the result, e.g. `/Async/{txn}` (prefixed by `BASE_PATH` if set) |

Example:

```http
HTTP/1.1 202 Accepted
Set-Txn: 3bbc08f4-7575-40fc-aa65-5438f91ae866
Preference-Applied: respond-async
Location: /Async/3bbc08f4-7575-40fc-aa65-5438f91ae866
```

The mutation continues in the background. Provisioning SETs (`prov:create`, `prov:patch`, and so on) are still emitted when the operation completes, as for synchronous requests.

#### Client: poll the result

Authenticated GET on the `Location` from the 202 response:

```http
GET /Async/3bbc08f4-7575-40fc-aa65-5438f91ae866 HTTP/1.1
Authorization: Bearer <API_KEY>
```

Response body (SCIM JSON) describes the finished operation:

```json
{
  "method": "POST",
  "status": "201",
  "location": "/Users/7e1bcf2e-8d0e-45e1-8003-0e460350c5e5",
  "response": {
    "id": "7e1bcf2e-8d0e-45e1-8003-0e460350c5e5",
    "userName": "async-user",
    "meta": { "location": "/Users/7e1bcf2e-8d0e-45e1-8003-0e460350c5e5", "resourceType": "User" },
    "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"]
  }
}
```

On failure, `status` reflects the HTTP status and `response` contains a SCIM error object.

#### Receiver: completion SET (`misc:asyncresp`)

When `SET_PUSH_URL` is configured, a completion SET is pushed with the same `txn` as `Set-Txn`:

```json
{
  "iss": "https://scim.example.com",
  "iat": 1715000000,
  "jti": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "txn": "3bbc08f4-7575-40fc-aa65-5438f91ae866",
  "sub_id": {
    "format": "scim",
    "uri": "/Users/7e1bcf2e-8d0e-45e1-8003-0e460350c5e5",
    "id": "7e1bcf2e-8d0e-45e1-8003-0e460350c5e5"
  },
  "events": {
    "urn:ietf:params:scim:event:misc:asyncresp": {
      "method": "POST",
      "status": "201",
      "location": "/Users/7e1bcf2e-8d0e-45e1-8003-0e460350c5e5",
      "response": { }
    }
  }
}
```

Event subscribers can correlate `txn` with the original 202 response instead of polling `GET /Async/{txn}`.

#### Deployment example

```bash
export ASYNC_REQUEST=request
export SET_PUSH_URL=https://receiver.example.com/scim/events
export SET_ISSUER=https://scim.example.com
```

Without `Prefer: respond-async`, behavior is unchanged (synchronous 201/200/204 responses).

#### Multi-worker and scaling

Async poll results (`GET /Async/{txn}`), feed poll streams (`GET /Events/Feeds/{id}/Stream`), and in-memory feed membership are **per process**. They are not shared across workers or preserved across restarts.

| Setting | Use |
| ------- | --- |
| Default (no `ASYNC_INLINE`) | Production: use completion SETs (`misc:asyncresp`) and/or poll; requires **sticky sessions** to the same worker when using `GET /Async/{txn}`, or accept that poll may 404 on another worker |
| `ASYNC_INLINE=1` | Single-worker dev/tests only — runs the async job before returning 202 |
| Shared store (not included) | Optional follow-up: Redis (or similar) for `_async_results` and poll streams for horizontal scale |

For HA deployments, prefer **push** (`SET_PUSH_URL`) and correlate via `txn` / `jti` rather than relying on in-memory poll alone.

### ETag and resource versions

Resources include `meta.version` (and matching `ETag` response headers) on every write. Clients may send `If-Match` on PUT/PATCH; a mismatch returns **412 Precondition Failed**. `ServiceProviderConfig.etag.supported` is `true`.

Provisioning SETs in notice mode include a `version` field when present. Use `EVENT_MODE=full` to receive full resource bodies in `prov:*:full` events (listed in `securityEvents.eventUris`).

### User activate / deactivate events

When `User.active` changes on PUT or PATCH, additional SETs are emitted:

- `urn:ietf:params:scim:event:prov:activate`
- `urn:ietf:params:scim:event:prov:deactivate`

These are advertised in `securityEvents.eventUris` alongside standard provisioning events.

### SET signing (optional)

Set `SET_SIGNING_SECRET` for HMAC (`HS256`) compact JWS SETs, or configure an RSA private key
(`SET_SIGNING_PRIVATE_KEY` / `SET_SIGNING_PRIVATE_KEY_FILE`, algorithm `RS256`) for OpenID SSF
receivers such as [easyssf](https://github.com/easyssf/easyssf). Without signing, SETs are posted as
JSON for simpler receiver development.

The service is an OpenID Shared Signals Framework 1.0 transmitter. Discovery and
stream management are independent of RFC 9967 feed delivery:

- `GET /.well-known/ssf-configuration` — transmitter metadata (`issuer`, JWKS, stream endpoints)
- `GET /.well-known/jwks.json` — RSA public JWK Set (an ephemeral key is generated when none is configured)
- `POST/GET/PATCH/PUT/DELETE /ssf/streams` — stream configuration (`?stream_id=` on read/delete)
- `GET/POST /ssf/status` — stream status (`enabled`, `paused`, `disabled`)
- `POST /ssf/verify` — request a verification SET (`204`)
- `POST /ssf/subjects:add` / `POST /ssf/subjects:remove` — subject control
- `POST /ssf/poll?stream_id=` — RFC 8936 poll

Stream management and poll require `Authorization: Bearer` with the API key.
Access tokens in the URI query are rejected. Push streams deliver
`application/secevent+jwt` to the receiver `endpoint_url`.

Set `SET_ISSUER` to the public `https://` URL of the service so metadata and SET
`iss` match discovery. For local demos, `SET_SIGNING_GENERATE_RSA=true` also
enables RSA signing of RFC 9967 SETs.

In production, set `SET_PUSH_REQUIRE_TLS=true` so only `https://` push URLs are accepted.

### Event feeds (RFC 9967 §2.3 + RFC 8936 poll)

Feeds are listed at `GET /Events/Feeds`. Each feed has metadata at `GET /Events/Feeds/{id}` including member resource URIs.

When `SET_GROUP_AS_FEED=true` (default), each Group is an event feed. Adding or removing group members emits:

- `urn:ietf:params:scim:event:feed:add`
- `urn:ietf:params:scim:event:feed:remove`

The SET `aud` claim targets the feed URL (e.g. `https://scim.example.com/Events/Feeds/{groupId}`). When poll is enabled and feeds are configured, `ServiceProviderConfig.securityEvents.feeds` lists feed URIs for discovery.

**Poll delivery** (`SET_POLL_ENABLED=true` by default):

```http
GET /Events/Feeds/default/Stream?after={jti}&limit=100
Authorization: Bearer <API_KEY>
```

Returns stored SETs for receivers without a push webhook. All published SETs (provisioning and feed) are appended to the matching feed stream(s).

Each stream item includes top-level **`jti`**, **`txn`** (when present on the SET), **`iat`**, and **`set`** (full SET object). The `events` array is the preferred shape for correlation; `sets` repeats the SET bodies for backward compatibility.

```json
{
  "schemas": ["urn:ietf:params:scim:api:messages:2.0:FeedStream"],
  "feed": "default",
  "moreAvailable": false,
  "events": [
    {
      "jti": "6164f3bbf6ff41a88dc94f18cb0620e8",
      "txn": "3bbc08f4-7575-40fc-aa65-5438f91ae866",
      "iat": 1715000000,
      "set": { "iss": "https://scim.example.com", "events": { } }
    }
  ],
  "sets": [ { "iss": "https://scim.example.com", "events": { } } ]
}
```

### Bulk operations (RFC 7644 §3.7)

`POST /Bulk` runs multiple operations in one request. `ServiceProviderConfig.bulk.supported` is `true` (up to 1000 operations).

```http
POST /Bulk HTTP/1.1
Content-Type: application/scim+json

{
  "schemas": ["urn:ietf:params:scim:api:messages:2.0:BulkRequest"],
  "failOnErrors": 1,
  "Operations": [
    {
      "method": "POST",
      "path": "/Users",
      "bulkId": "newuser",
      "data": { "userName": "alice", "active": true }
    },
    {
      "method": "PATCH",
      "path": "/Users/bulkId:newuser",
      "data": {
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
        "Operations": [{ "op": "replace", "path": "active", "value": false }]
      }
    }
  ]
}
```

The response uses `BulkResponse` with per-operation `status`, `location`, and optional `response`.

With `ASYNC_REQUEST=request` and `Prefer: respond-async`, bulk returns **202** and one `misc:asyncresp` SET per operation with `txn` values `{Set-Txn}:0`, `{Set-Txn}:1`, … The full bulk result is available at `GET /Async/{Set-Txn}` when processing completes.

## CI/CD

Pushes to `main` run tests (`.github/workflows/ci.yml`) and publish `harrykodden/scim:latest` (`.github/workflows/image.yml`).

### Releases

Versioned images are published when you create a **GitHub release** (`.github/workflows/release.yml`).

**Prerequisites**

- [GitHub CLI](https://cli.github.com/) (`gh auth login`)
- Repository secrets `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN` (already used for `main` builds)

**Publish a release**

```bash
# From a clean main branch after CI is green:
make release
```

`make release` bumps the **minor** version from the latest tag (e.g. `v1.2.3` → `v1.3.0`; first release → `v1.0.0`). Use `make version` to preview the next version. Override with `make release VERSION=2.0.0` when needed.

This creates the tag and a GitHub release. CI then runs tests and pushes:

| Docker tag | Example |
| ---------- | ------- |
| Exact version | `harrykodden/scim:1.0.0` |
| Minor series | `harrykodden/scim:1.0` |
| Major series | `harrykodden/scim:1` |
| Latest release | `harrykodden/scim:latest` |

Use `make release-draft` to prepare a draft release and publish it from the GitHub UI when ready.

For CD the **argo** is supported to automatacally refresh the application in your kubernetes cluster.
Assuming you have **argo** running in your cluster, just apply thius manifest:

```
kubectl apply -f argocd/application.yaml
```

Or without cloning this repository, you can even do:

```
https://raw.githubusercontent.com/HarryKodden/scim/refs/heads/main/argocd/application.yaml
```

## Filter examples

Below are a few practical SCIM filter examples demonstrating complex expressions supported by this project.

- Basic equality with list-subfilter: find users with username `bjensen` and a work email

```text
userName eq "bjensen" and emails[type eq "work"]
```

- Nested sub-attribute lookup: match groups where an extension urn contains a value

```text
urn:mace:surf.nl:sram:scim:extension:Group.urn co "surf_demo:test30"
```

- Bracketed list sub-filter: check items in an array for a sub-attribute match

```text
urn:mace:surf.nl:sram:scim:extension:Group.links[name eq "logo"]
```

- Combined logical operators: OR within a parenthesised list-filter combined with another attribute

```text
(emails[type eq "work"] or emails[type eq "home"]) and active eq true
```

- Presence operator on lists: ensure a resource contains the `members` attribute

```text
members pr
```

These examples match the semantics tested in the project's unit tests (`test/test_filter.py`).
