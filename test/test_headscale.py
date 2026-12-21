import json
from urllib.parse import parse_qs, urlparse

import pytest
import requests

from data.plugins.headscale import HeadscaleError, HeadscalePlugin, parse_hujson


class FakeResponse:
    def __init__(self, status_code, payload=None, headers=None, text=None):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        if text is not None:
            self.text = text
        elif payload is None:
            self.text = ""
        else:
            self.text = json.dumps(payload)
        self.content = self.text.encode()
        self.ok = 200 <= status_code < 300

    def json(self):
        if self._payload is None:
            return json.loads(self.text or "{}")
        return self._payload

    def raise_for_status(self):
        if not self.ok:
            raise requests.HTTPError(self.text)


class FakeHeadscale:
    def __init__(self, api="v1"):
        self.api = api
        self.users = {}
        self.nodes = {}
        self.next_user_id = 1
        self.next_node_id = 1
        self.policy = {
            "groups": {},
            "acls": [{"action": "accept", "src": ["*"], "dst": ["*:*"]}],
        }
        self.policy_mode = "database"
        self.etag = '"1"'
        self.headers = {}
        self.verify = True
        self.calls = []

    def get(self, url, params=None, timeout=None):
        return self.request("GET", url, params=params, timeout=timeout)

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        parsed = urlparse(url)
        path = parsed.path
        params = kwargs.get("params") or {}
        if parsed.query and not params:
            params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        body = kwargs.get("json")

        if self.api == "v0" and path.startswith("/api/v1"):
            return FakeResponse(404, {"detail": "not found"})
        if self.api == "v1" and path.startswith("/api/headscale/v0"):
            return FakeResponse(404, {"detail": "not found"})

        if path in {"/api/v1/user", "/api/headscale/v0/users"} and method == "GET":
            users = list(self.users.values())
            name = params.get("name")
            if name:
                users = [user for user in users if user["name"] == name]
            payload = {"users": users}
            if path.endswith("/users"):
                payload["users"] = users
            return FakeResponse(200, payload)

        if path in {"/api/v1/user", "/api/headscale/v0/users"} and method == "POST":
            if any(user["name"] == body["name"] for user in self.users.values()):
                return FakeResponse(409, {"message": "user already exists"})
            user = {
                "id": str(self.next_user_id) if self.api == "v0" else self.next_user_id,
                "name": body["name"],
                "displayName": body.get("displayName", ""),
                "email": body.get("email", ""),
            }
            self.next_user_id += 1
            self.users[str(user["id"])] = user
            if self.api == "v0":
                return FakeResponse(201, user)
            return FakeResponse(200, {"user": user})

        if path.startswith("/api/headscale/v0/users/") and method == "GET":
            user_id = path.rsplit("/", 1)[-1]
            user = self.users.get(user_id)
            if not user:
                return FakeResponse(404, {"detail": "not found"})
            return FakeResponse(200, user)

        if path.startswith("/api/headscale/v0/users/") and method == "PATCH":
            user_id = path.rsplit("/", 1)[-1]
            user = self.users.get(user_id)
            if not user:
                return FakeResponse(404, {"detail": "not found"})
            user.update({k: v for k, v in (body or {}).items() if v is not None})
            return FakeResponse(200, user)

        if "/rename/" in path and method == "POST":
            parts = path.strip("/").split("/")
            user_id, new_name = parts[3], parts[5]
            user = self.users.get(str(user_id))
            if not user:
                return FakeResponse(404, {"detail": "not found"})
            user["name"] = new_name
            return FakeResponse(200, {"user": user})

        if (
            path.startswith("/api/v1/user/") or path.startswith("/api/headscale/v0/users/")
        ) and method == "DELETE":
            user_id = path.rsplit("/", 1)[-1]
            if user_id not in self.users:
                return FakeResponse(404, {"detail": "not found"})
            del self.users[user_id]
            if params.get("withNodes") in {"true", True}:
                self.nodes = {
                    nid: node
                    for nid, node in self.nodes.items()
                    if str(node["user_id"]) != str(user_id)
                }
            return FakeResponse(200, {})

        if path in {"/api/v1/node", "/api/headscale/v0/nodes"} and method == "GET":
            nodes = list(self.nodes.values())
            user = params.get("user")
            if user:
                if self.api == "v0":
                    nodes = [node for node in nodes if str(node["user_id"]) == str(user)]
                else:
                    nodes = [node for node in nodes if node["user"] == user]
            return FakeResponse(200, {"nodes": nodes})

        if path.endswith("/expire") and method == "POST":
            node_id = path.strip("/").split("/")[-2]
            node = self.nodes.get(str(node_id))
            if not node:
                return FakeResponse(404, {"detail": "not found"})
            node["expired"] = True
            return FakeResponse(200, {"node": node})

        if (
            path.startswith("/api/v1/node/") or path.startswith("/api/headscale/v0/nodes/")
        ) and method == "DELETE":
            node_id = path.rsplit("/", 1)[-1]
            if node_id not in self.nodes:
                return FakeResponse(404, {"detail": "not found"})
            del self.nodes[node_id]
            return FakeResponse(200, {})

        if path in {"/api/v1/policy", "/api/headscale/v0/policy"} and method == "GET":
            payload = {
                "policy": json.dumps(self.policy),
                "mode": self.policy_mode,
            }
            return FakeResponse(200, payload, headers={"ETag": self.etag})

        if path in {"/api/v1/policy", "/api/headscale/v0/policy"} and method == "PUT":
            if self.policy_mode != "database":
                return FakeResponse(400, {"message": "update is disabled for file mode"})
            self.policy = json.loads(body["policy"])
            self.etag = '"2"'
            return FakeResponse(200, {"policy": json.dumps(self.policy)})

        return FakeResponse(404, {"detail": f"unhandled {method} {path}"})

    def add_node(self, user):
        node_id = str(self.next_node_id)
        self.next_node_id += 1
        self.nodes[node_id] = {
            "id": node_id,
            "user": user["name"],
            "user_id": str(user["id"]),
        }
        return node_id


@pytest.fixture
def headscale_env(tmp_path, monkeypatch):
    monkeypatch.setenv("HEADSCALE_URL", "https://headscale.test")
    monkeypatch.setenv("HEADSCALE_API_KEY", "test-key")
    monkeypatch.setenv("DATA_PATH", str(tmp_path))
    monkeypatch.setenv("HEADSCALE_API_VERSION", "v1")
    return tmp_path


def make_plugin(resource_type, fake):
    return HeadscalePlugin(resource_type, session=fake)


def test_parse_hujson_comments_and_trailing_commas():
    parsed = parse_hujson(
        """
        {
          // tailnet groups
          "groups": {
            "group:eng": ["alice@"],
          },
        }
        """
    )
    assert parsed["groups"]["group:eng"] == ["alice@"]


def test_create_user_provisions_headscale_and_keeps_mapping(headscale_env):
    fake = FakeHeadscale()
    users = make_plugin("Users", fake)

    users["u1"] = json.dumps(
        {
            "userName": "alice@example.com",
            "displayName": "Alice",
            "emails": [{"value": "alice@example.com", "primary": True}],
            "active": True,
            "meta": {"resourceType": "User", "location": "/Users/u1"},
        }
    )

    stored = users["u1"]
    assert stored["userName"] == "alice@example.com"
    assert stored["meta"]["location"] == "/Users/u1"
    assert fake.users["1"]["name"] == "alice@example.com"
    mapping = json.loads((headscale_env / "headscale_scim_state" / "users_index.json").read_text())
    assert mapping["u1"]["name"] == "alice@example.com"

    # SCIM PUT dumps drop unknown meta; mapping must still find the same user.
    users["u1"] = json.dumps(
        {
            "userName": "alice@example.com",
            "displayName": "Alice A",
            "active": True,
            "meta": {"resourceType": "User", "location": "/Users/u1"},
        }
    )
    assert len(fake.users) == 1


def test_username_collision_gets_unique_headscale_name(headscale_env):
    fake = FakeHeadscale()
    users = make_plugin("Users", fake)
    users["u1"] = {
        "userName": "alice@example.com",
        "active": True,
        "meta": {"resourceType": "User", "location": "/Users/u1"},
    }
    users["u2"] = {
        "userName": "alice@other.com",
        "active": True,
        "meta": {"resourceType": "User", "location": "/Users/u2"},
    }
    names = sorted(user["name"] for user in fake.users.values())
    assert names == ["alice@example.com", "alice@other.com"]


def test_rename_user_renames_headscale_identity(headscale_env):
    fake = FakeHeadscale()
    users = make_plugin("Users", fake)
    users["u1"] = {
        "userName": "alice",
        "active": True,
        "meta": {"resourceType": "User", "location": "/Users/u1"},
    }
    users["u1"] = {
        "userName": "alice2",
        "active": True,
        "meta": {"resourceType": "User", "location": "/Users/u1"},
    }
    assert list(fake.users.values())[0]["name"] == "alice2"


def test_deactivate_expires_nodes_and_deletes_user(headscale_env):
    fake = FakeHeadscale()
    users = make_plugin("Users", fake)
    users["u1"] = {
        "userName": "alice",
        "active": True,
        "meta": {"resourceType": "User", "location": "/Users/u1"},
    }
    node_id = fake.add_node(fake.users["1"])

    users["u1"] = {
        "userName": "alice",
        "active": False,
        "meta": {"resourceType": "User", "location": "/Users/u1"},
    }

    assert fake.nodes[node_id]["expired"] is True
    assert fake.users == {}
    assert users["u1"]["active"] is False


def test_reconcile_does_not_import_unknown_headscale_users(headscale_env):
    fake = FakeHeadscale()
    fake.users["9"] = {
        "id": 9,
        "name": "bob",
        "displayName": "Bob",
        "email": "bob@example.com",
    }
    users = make_plugin("Users", fake)
    assert list(users) == []


def test_reconcile_prefers_oidc_user_with_matching_username(headscale_env):
    fake = FakeHeadscale()
    users = make_plugin("Users", fake)
    users["u1"] = {
        "userName": "alice@example.com",
        "active": True,
        "meta": {"resourceType": "User", "location": "/Users/u1"},
    }
    fake.users["2"] = {
        "id": 2,
        "name": "alice@example.com",
        "displayName": "Alice",
        "email": "other@example.net",
        "provider": "oidc",
        "providerId": "https://idp.example/sub-1",
    }
    list(users)
    mapping = json.loads((headscale_env / "headscale_scim_state" / "users_index.json").read_text())
    assert mapping["u1"]["id"] == "2"


def test_group_policy_keeps_email_username(headscale_env):
    fake = FakeHeadscale()
    users = make_plugin("Users", fake)
    groups = make_plugin("Groups", fake)
    users["u1"] = {
        "userName": "alice@example.com",
        "active": True,
        "meta": {"resourceType": "User", "location": "/Users/u1"},
    }
    groups["g1"] = {
        "displayName": "Engineering",
        "members": [{"value": "u1"}],
        "meta": {"resourceType": "Group", "location": "/Groups/g1"},
    }
    assert fake.policy["groups"]["group:Engineering"] == ["alice@example.com"]


def test_group_sync_and_rename_updates_policy(headscale_env):
    fake = FakeHeadscale()
    users = make_plugin("Users", fake)
    groups = make_plugin("Groups", fake)
    users["u1"] = {
        "userName": "alice",
        "active": True,
        "meta": {"resourceType": "User", "location": "/Users/u1"},
    }
    groups["g1"] = {
        "displayName": "Engineering",
        "members": [{"value": "u1"}],
        "meta": {"resourceType": "Group", "location": "/Groups/g1"},
    }
    assert fake.policy["groups"]["group:Engineering"] == ["alice@"]

    groups["g1"] = {
        "displayName": "Platform",
        "members": [{"value": "u1"}],
        "meta": {"resourceType": "Group", "location": "/Groups/g1"},
    }
    assert "group:Engineering" not in fake.policy["groups"]
    assert fake.policy["groups"]["group:Platform"] == ["alice@"]


def test_group_sync_requires_database_policy_mode(headscale_env):
    fake = FakeHeadscale()
    fake.policy_mode = "file"
    groups = make_plugin("Groups", fake)
    with pytest.raises(HeadscaleError, match="policy.mode: database"):
        groups["g1"] = {
            "displayName": "Engineering",
            "members": [],
            "meta": {"resourceType": "Group", "location": "/Groups/g1"},
        }


def test_missing_resource_returns_none(headscale_env):
    users = make_plugin("Users", FakeHeadscale())
    assert users["missing"] is None


def test_v0_api_create_and_update(headscale_env, monkeypatch):
    monkeypatch.setenv("HEADSCALE_API_VERSION", "v0")
    fake = FakeHeadscale(api="v0")
    users = make_plugin("Users", fake)
    users["u1"] = {
        "userName": "alice",
        "displayName": "Alice",
        "emails": [{"value": "alice@example.com", "primary": True}],
        "active": True,
        "meta": {"resourceType": "User", "location": "/Users/u1"},
    }
    users["u1"] = {
        "userName": "alice",
        "displayName": "Alice Updated",
        "emails": [{"value": "alice@example.com", "primary": True}],
        "active": True,
        "meta": {"resourceType": "User", "location": "/Users/u1"},
    }
    assert fake.users["1"]["displayName"] == "Alice Updated"
