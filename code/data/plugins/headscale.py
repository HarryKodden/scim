import fcntl
import json
import logging
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import quote

import requests

from data.plugins import Plugin

logger = logging.getLogger(__name__)

_USERNAME_SAFE = re.compile(r"[^a-z0-9._-]+")
_GROUP_SAFE = re.compile(r"[^A-Za-z0-9._-]+")
_HEADSCALE_USERNAME = re.compile(
    r"^[a-z](?:[a-z0-9._-]*[a-z0-9])?(?:@[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?)?$"
)


def parse_hujson(text: str) -> Any:
    """Parse Headscale HuJSON (comments and trailing commas) into Python data."""
    if not text or not str(text).strip():
        return {}
    return json.loads(_strip_hujson(str(text)))


def _strip_hujson(text: str) -> str:
    out: list[str] = []
    i = 0
    in_string = False
    escape = False
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if in_string:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            i += 2
            while i < len(text) and text[i] not in "\r\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < len(text) and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i = min(i + 2, len(text))
            continue
        out.append(ch)
        i += 1
    stripped = "".join(out)
    return re.sub(r",(\s*[}\]])", r"\1", stripped)


class HeadscaleError(RuntimeError):
    """Raised when a Headscale API call fails."""


class HeadscalePlugin(Plugin):
    """
    SCIM storage backend for Headscale.

    - Users map to Headscale users. Deactivating (active=False) or deleting a
      user expires/deletes their nodes and removes the Headscale user.
    - SCIM is the allowlist. Unknown Headscale users are not imported as SCIM
      users. When an OIDC login creates a second Headscale user with the same
      username, the plugin keeps the OIDC user and drops the local duplicate.
    - Groups sync into the `groups` block of Headscale's ACL policy when
      `policy.mode: database` is enabled.
    - Full SCIM payloads are cached locally. Headscale IDs live in a sidecar
      index so they survive SCIM round-trips (Pydantic drops unknown meta keys).
    """

    def __init__(
        self,
        resource_type: str = "Users",
        session: requests.Session | None = None,
    ):
        super().__init__()
        self.description = f"Headscale ({resource_type})"
        self.resource_type = resource_type
        self.is_users = resource_type in {self.USERS, "Users"}
        self.is_groups = resource_type in {self.GROUPS, "Groups"}

        self.base_url = os.environ["HEADSCALE_URL"].rstrip("/")
        self.api_key = os.environ.get("HEADSCALE_API_KEY")
        if not self.api_key:
            raise HeadscaleError("HEADSCALE_API_KEY is required for the Headscale plugin")

        self.sync_groups = (
            os.getenv("HEADSCALE_SYNC_GROUPS_TO_POLICY", "true").lower() == "true"
        )
        self.delete_nodes_on_offboard = (
            os.getenv("HEADSCALE_DELETE_NODES_ON_OFFBOARD", "false").lower() == "true"
        )
        self.timeout = float(os.getenv("HEADSCALE_TIMEOUT", "10"))
        self.api_preference = os.getenv("HEADSCALE_API_VERSION", "auto").lower()

        self.state_root = Path(os.getenv("DATA_PATH", "/tmp")) / "headscale_scim_state"
        self.state_dir = self.state_root / self.resource_type
        self.users_state_dir = self.state_root / self.USERS
        self.groups_state_dir = self.state_root / self.GROUPS
        self.users_index_path = self.state_root / "users_index.json"
        self.groups_index_path = self.state_root / "groups_index.json"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.users_state_dir.mkdir(parents=True, exist_ok=True)
        self.groups_state_dir.mkdir(parents=True, exist_ok=True)

        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )
        verify = os.getenv("HEADSCALE_VERIFY_SSL", "true").lower()
        self.session.verify = verify not in {"0", "false", "no", "off"}
        self._api_version: str | None = None if self.api_preference == "auto" else self.api_preference

    # ------------------------------------------------------------------
    # Plugin Interface
    # ------------------------------------------------------------------

    def id(self, details: dict | None = None) -> str:
        return super().id(details or {})

    def __iter__(self) -> Iterator[str]:
        logger.debug("[__iter__]: %s", self.description)
        if self.is_users:
            self._reconcile_users_from_headscale()
        elif self.is_groups:
            self._reconcile_groups_from_policy()
        for path in sorted(self.state_dir.glob("*.json")):
            yield path.stem

    def __getitem__(self, id: str) -> Any:
        logger.debug("[__getitem__]: %s, id=%s", self.description, id)
        data = self._read_state(self.state_dir, id)
        if not data:
            return None
        return self._ensure_scim_meta(id, data)

    def __setitem__(self, id: str, details: Any) -> None:
        logger.debug("[__setitem__]: %s, id=%s", self.description, id)
        details = self._as_dict(details)
        details["id"] = id
        details = self._ensure_scim_meta(id, details)

        if self.is_users:
            previous = self._read_state(self.state_dir, id)
            self._upsert_user(id, details, previous)
        elif self.is_groups:
            previous = self._read_state(self.state_dir, id)
            self._upsert_group(id, details, previous)
        else:
            raise ValueError(f"Unsupported resource type: {self.resource_type}")

        self._write_state(self.state_dir, id, details)

    def __delitem__(self, id: str) -> None:
        logger.debug("[__delitem__]: %s, id=%s", self.description, id)
        existing = self._read_state(self.state_dir, id)
        if not existing:
            raise KeyError(id)

        if self.is_users:
            self._delete_user(id, existing)
        elif self.is_groups:
            self._delete_group(id, existing)

        (self.state_dir / f"{id}.json").unlink(missing_ok=True)

    def __delete__(self, id: str) -> None:
        self.__delitem__(id)

    # ------------------------------------------------------------------
    # User operations
    # ------------------------------------------------------------------

    def _upsert_user(
        self,
        scim_id: str,
        scim_user: dict[str, Any],
        previous: dict[str, Any] | None,
    ) -> None:
        mapping = self._user_mapping(scim_id)
        desired_name = self._allocate_username(scim_user.get("userName", scim_id), scim_id)
        display_name = scim_user.get("displayName") or self._format_display_name(scim_user)
        email = self._extract_primary_email(scim_user)
        active = scim_user.get("active", True)

        hs_user = self._resolve_hs_user(mapping, previous, desired_name)

        if not active:
            self._offboard_username(desired_name, hs_user)
            self._drop_user_mapping(scim_id)
            return

        if hs_user is None:
            hs_user = self._create_hs_user(desired_name, display_name, email)
        else:
            hs_user = self._update_hs_user(hs_user, desired_name, display_name, email)

        old_acl = None
        if mapping and mapping.get("name") and mapping.get("name") != hs_user.get("name"):
            old_acl = mapping["name"]
        elif previous:
            prev_name = self._mapped_or_normalized_name(scim_id, previous)
            if prev_name and prev_name != hs_user.get("name"):
                old_acl = prev_name

        self._save_user_mapping(
            scim_id,
            {
                "id": str(hs_user.get("id", "")),
                "name": hs_user.get("name") or desired_name,
                "email": hs_user.get("email") or email or "",
            },
        )
        if old_acl:
            self._rewrite_user_in_policy(old_acl, hs_user.get("name") or desired_name)
        self._refresh_groups_for_user(scim_id)

    def _delete_user(self, scim_id: str, scim_user: dict[str, Any]) -> None:
        mapping = self._user_mapping(scim_id)
        hs_user = self._resolve_hs_user(
            mapping, scim_user, self._mapped_or_normalized_name(scim_id, scim_user)
        )
        self._offboard_username(
            self._mapped_or_normalized_name(scim_id, scim_user), hs_user
        )
        self._drop_user_mapping(scim_id)

    def _create_hs_user(
        self, name: str, display_name: str | None, email: str | None
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"name": name}
        if display_name:
            payload["displayName"] = display_name
        if email:
            payload["email"] = email

        if self._use_v0():
            resp = self._request("POST", "/users", json=payload)
            if resp.status_code == 409:
                existing = self._find_hs_user(name)
                if existing:
                    return existing
            self._raise_for_status(resp, "creating Headscale user")
            return self._user_from_body(resp.json())

        resp = self._request("POST", "/user", json=payload)
        if resp.status_code == 409:
            existing = self._find_hs_user(name)
            if existing:
                return existing
        self._raise_for_status(resp, "creating Headscale user")
        return self._user_from_body(resp.json())

    def _update_hs_user(
        self,
        hs_user: dict[str, Any],
        name: str,
        display_name: str | None,
        email: str | None,
    ) -> dict[str, Any]:
        hs_id = str(hs_user.get("id", ""))
        current_name = hs_user.get("name") or ""

        if self._use_v0():
            patch: dict[str, Any] = {}
            if name and name != current_name:
                patch["name"] = name
            if display_name is not None and display_name != (hs_user.get("displayName") or ""):
                patch["displayName"] = display_name
            if email is not None and email != (hs_user.get("email") or ""):
                patch["email"] = email
            if not patch:
                return hs_user
            resp = self._request(
                "PATCH",
                f"/users/{quote(hs_id, safe='')}",
                json=patch,
                headers={"Content-Type": "application/merge-patch+json"},
            )
            if resp.status_code in {400, 403, 409}:
                logger.warning(
                    "Headscale refused user update for %s: %s",
                    hs_id,
                    resp.text,
                )
                return self._find_hs_user_by_id(hs_id) or hs_user
            self._raise_for_status(resp, "updating Headscale user")
            return self._user_from_body(resp.json()) or hs_user

        if self._is_oidc_user(hs_user):
            if name and current_name and name != current_name:
                logger.warning(
                    "Headscale OIDC user %s keeps username %s; the identity provider owns it",
                    hs_id,
                    current_name,
                )
            return hs_user

        if name and current_name and name != current_name and hs_id:
            resp = self._request(
                "POST",
                f"/user/{quote(hs_id, safe='')}/rename/{quote(name, safe='')}",
            )
            if resp.status_code in {400, 403, 409}:
                logger.warning(
                    "Headscale refused rename for %s: %s",
                    hs_id,
                    resp.text,
                )
                return self._find_hs_user_by_id(hs_id) or hs_user
            self._raise_for_status(resp, "renaming Headscale user")
            renamed = self._user_from_body(resp.json())
            if renamed:
                hs_user = renamed
        # Headscale 0.29.8 v1 can set displayName and email only at creation.
        return hs_user

    def _offboard_hs_user(self, hs_user: dict[str, Any]) -> None:
        hs_user_id = str(hs_user["id"])
        hs_user_name = hs_user.get("name") or ""

        for node in self._list_nodes_for_user(hs_user_id, hs_user_name):
            node_id = node["id"]
            if self.delete_nodes_on_offboard:
                path = (
                    f"/nodes/{quote(str(node_id), safe='')}"
                    if self._use_v0()
                    else f"/node/{quote(str(node_id), safe='')}"
                )
                resp = self._request("DELETE", path)
                if resp.status_code not in (200, 204, 404):
                    self._raise_for_status(resp, f"deleting Headscale node {node_id}")
            else:
                path = (
                    f"/nodes/{quote(str(node_id), safe='')}/expire"
                    if self._use_v0()
                    else f"/node/{quote(str(node_id), safe='')}/expire"
                )
                resp = self._request("POST", path)
                if resp.status_code not in (200, 204, 404):
                    self._raise_for_status(resp, f"expiring Headscale node {node_id}")

        if self._use_v0():
            params = {"withNodes": "true"} if self.delete_nodes_on_offboard else None
            resp = self._request(
                "DELETE", f"/users/{quote(hs_user_id, safe='')}", params=params
            )
        else:
            resp = self._request("DELETE", f"/user/{quote(hs_user_id, safe='')}")
            if resp.status_code == 500 and "node" in (resp.text or "").lower():
                for node in self._list_nodes_for_user(hs_user_id, hs_user_name):
                    node_id = node["id"]
                    delete = self._request("DELETE", f"/node/{quote(str(node_id), safe='')}")
                    if delete.status_code not in (200, 204, 404):
                        self._raise_for_status(delete, f"deleting Headscale node {node_id}")
                resp = self._request("DELETE", f"/user/{quote(hs_user_id, safe='')}")
        if resp.status_code not in (200, 204, 404):
            self._raise_for_status(resp, f"deleting Headscale user {hs_user_id}")

    def _offboard_username(
        self, username: str, known_user: dict[str, Any] | None = None
    ) -> None:
        seen: set[str] = set()
        candidates = []
        if known_user:
            candidates.append(known_user)
        candidates.extend(self._find_hs_users(username))
        for hs_user in candidates:
            hs_id = str(hs_user.get("id", ""))
            if not hs_id or hs_id in seen:
                continue
            seen.add(hs_id)
            self._offboard_hs_user(hs_user)
            self._purge_user_from_policy(self._hs_acl_name(hs_user))

    def _resolve_hs_user(
        self,
        mapping: dict[str, Any] | None,
        previous: dict[str, Any] | None,
        desired_name: str,
    ) -> dict[str, Any] | None:
        if mapping and mapping.get("id"):
            found = self._find_hs_user_by_id(str(mapping["id"]))
            if found:
                return found
        if mapping and mapping.get("name"):
            found = self._find_hs_user(mapping["name"])
            if found:
                return found
        if previous:
            prev_name = (previous.get("meta") or {}).get("headscaleUserName")
            if prev_name:
                found = self._find_hs_user(prev_name)
                if found:
                    return found
        return self._find_hs_user(desired_name)

    def _find_hs_users(self, hs_name: str) -> list[dict[str, Any]]:
        if not hs_name:
            return []
        matched = [
            user
            for user in self._list_hs_users(name=hs_name)
            if user.get("name") == hs_name
        ]
        if matched:
            return matched
        return [
            user
            for user in self._list_hs_users()
            if user.get("name") == hs_name
        ]

    def _find_hs_user(self, hs_name: str) -> dict[str, Any] | None:
        users = self._find_hs_users(hs_name)
        if not users:
            return None
        oidc_users = [user for user in users if self._is_oidc_user(user)]
        return (oidc_users or users)[0]

    def _find_hs_user_by_id(self, hs_id: str) -> dict[str, Any] | None:
        if not hs_id:
            return None
        if self._use_v0():
            resp = self._request("GET", f"/users/{quote(hs_id, safe='')}")
            if resp.status_code == 404:
                return None
            if not resp.ok:
                return None
            return self._user_from_body(resp.json())
        for user in self._list_hs_users():
            if str(user.get("id")) == str(hs_id):
                return user
        return None

    def _list_hs_users(self, name: str | None = None) -> list[dict[str, Any]]:
        if self._use_v0():
            users: list[dict[str, Any]] = []
            token = None
            while True:
                params: dict[str, Any] = {"pageSize": 1000}
                if name:
                    params["name"] = name
                if token:
                    params["pageToken"] = token
                resp = self._request("GET", "/users", params=params)
                self._raise_for_status(resp, "listing Headscale users")
                body = resp.json() if resp.content else {}
                users.extend(body.get("users") or [])
                token = body.get("nextPageToken")
                if not token:
                    return users

        params = {"name": name} if name else None
        resp = self._request("GET", "/user", params=params)
        self._raise_for_status(resp, "listing Headscale users")
        return list((resp.json() or {}).get("users") or [])

    def _list_nodes_for_user(self, user_id: str, user_name: str) -> list[dict[str, Any]]:
        if self._use_v0():
            nodes: list[dict[str, Any]] = []
            token = None
            while True:
                params: dict[str, Any] = {"pageSize": 1000, "user": user_id}
                if token:
                    params["pageToken"] = token
                resp = self._request("GET", "/nodes", params=params)
                self._raise_for_status(resp, "listing Headscale nodes")
                body = resp.json() if resp.content else {}
                nodes.extend(body.get("nodes") or [])
                token = body.get("nextPageToken")
                if not token:
                    return nodes

        resp = self._request("GET", "/node")
        self._raise_for_status(resp, "listing Headscale nodes")
        nodes = list((resp.json() or {}).get("nodes") or [])
        matched = []
        for node in nodes:
            user = node.get("user") if isinstance(node.get("user"), dict) else {}
            node_user_id = str(user.get("id") or node.get("user_id") or "")
            node_user_name = user.get("name") or node.get("user") or ""
            if user_id and node_user_id and node_user_id == str(user_id):
                matched.append(node)
            elif user_name and node_user_name == user_name and not node_user_id:
                matched.append(node)
        return matched

    def _reconcile_users_from_headscale(self) -> None:
        """Attach SCIM users to the matching Headscale account.

        SCIM is the allowlist, so Headscale users that are not already present
        as SCIM resources are left alone here. The integration gate removes
        Headscale accounts whose username is not an active SCIM user.
        """
        try:
            hs_users = self._list_hs_users()
        except HeadscaleError as exc:
            logger.warning("Skipping Headscale user reconcile: %s", exc)
            return

        by_name: dict[str, list[dict[str, Any]]] = {}
        for hs_user in hs_users:
            name = hs_user.get("name") or ""
            if name:
                by_name.setdefault(name, []).append(hs_user)

        index = self._load_index(self.users_index_path)
        for path in self.users_state_dir.glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            if not data.get("active", True):
                continue
            scim_id = path.stem
            desired_name = self._mapped_or_normalized_name(scim_id, data)
            candidates = by_name.get(desired_name) or []
            if not candidates:
                continue
            preferred = self._find_hs_user(desired_name)
            if not preferred:
                continue
            mapping = index.get(scim_id) or {}
            if str(mapping.get("id") or "") == str(preferred.get("id") or "") and mapping.get(
                "name"
            ) == preferred.get("name"):
                continue
            self._save_user_mapping(
                scim_id,
                {
                    "id": str(preferred.get("id", "")),
                    "name": preferred.get("name") or desired_name,
                    "email": preferred.get("email") or mapping.get("email") or "",
                },
            )

    # ------------------------------------------------------------------
    # Group operations
    # ------------------------------------------------------------------

    def _upsert_group(
        self,
        scim_id: str,
        scim_group: dict[str, Any],
        previous: dict[str, Any] | None,
    ) -> None:
        if not self.sync_groups:
            return

        group_key = self._normalize_group_name(scim_group.get("displayName", scim_id))
        previous_key = (self._group_mapping(scim_id) or {}).get("key")
        if not previous_key and previous:
            previous_key = self._normalize_group_name(
                previous.get("displayName", previous.get("id", scim_id))
            )
        member_idents = self._resolve_group_member_identifiers(
            scim_group.get("members", [])
        )

        def mutate(policy: dict[str, Any]) -> bool:
            groups = policy.setdefault("groups", {})
            if previous_key and previous_key != group_key and previous_key in groups:
                del groups[previous_key]
                self._rewrite_group_refs(policy, previous_key, group_key)
            groups[group_key] = member_idents
            return True

        self._mutate_policy(mutate)
        self._save_group_mapping(scim_id, {"key": group_key})

    def _delete_group(self, scim_id: str, scim_group: dict[str, Any]) -> None:
        if not self.sync_groups:
            self._drop_group_mapping(scim_id)
            return

        group_key = (self._group_mapping(scim_id) or {}).get("key") or self._normalize_group_name(
            scim_group.get("displayName", scim_group.get("id", scim_id))
        )

        def mutate(policy: dict[str, Any]) -> bool:
            groups = policy.get("groups", {})
            changed = False
            if group_key in groups:
                del groups[group_key]
                changed = True
            if self._rewrite_group_refs(policy, group_key, None):
                changed = True
            return changed

        self._mutate_policy(mutate)
        self._drop_group_mapping(scim_id)

    def _resolve_group_member_identifiers(
        self, members: list[dict[str, Any]]
    ) -> list[str]:
        identifiers: list[str] = []
        for member in members or []:
            member_id = member.get("value")
            if not member_id:
                continue
            user_data = self._read_state(self.users_state_dir, member_id)
            if not user_data or not user_data.get("active", True):
                continue
            mapping = self._user_mapping(member_id)
            hs_name = (mapping or {}).get("name") or self._mapped_or_normalized_name(
                member_id, user_data
            )
            if not hs_name:
                continue
            ident = self._policy_ident(hs_name)
            if ident not in identifiers:
                identifiers.append(ident)
        return sorted(identifiers)

    def _refresh_groups_for_user(self, user_id: str) -> None:
        if not self.sync_groups:
            return
        groups_plugin_dir = self.groups_state_dir
        for path in groups_plugin_dir.glob("*.json"):
            group = json.loads(path.read_text(encoding="utf-8"))
            members = group.get("members") or []
            if any(member.get("value") == user_id for member in members):
                previous = dict(group)
                self._upsert_group(path.stem, group, previous)

    def _reconcile_groups_from_policy(self) -> None:
        if not self.sync_groups:
            return
        try:
            policy, _, _ = self._get_policy()
        except HeadscaleError as exc:
            logger.warning("Skipping Headscale group reconcile: %s", exc)
            return

        index = self._load_index(self.groups_index_path)
        known_keys = {item.get("key") for item in index.values() if item.get("key")}
        name_to_user_id = self._username_to_scim_id()

        for group_key, members in (policy.get("groups") or {}).items():
            if group_key in known_keys:
                continue
            new_id = self.id()
            display = group_key.split(":", 1)[-1]
            scim_members = []
            for ident in members or []:
                scim_user_id = name_to_user_id.get(str(ident)) or name_to_user_id.get(
                    self._username_from_policy_ident(str(ident))
                )
                if scim_user_id:
                    scim_members.append({"value": scim_user_id})
            scim_obj = {
                "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
                "id": new_id,
                "displayName": display,
                "members": scim_members,
                "meta": {
                    "resourceType": "Group",
                    "location": f"/Groups/{new_id}",
                },
            }
            self._write_state(self.groups_state_dir, new_id, scim_obj)
            self._save_group_mapping(new_id, {"key": group_key})

    # ------------------------------------------------------------------
    # Policy
    # ------------------------------------------------------------------

    def _get_policy(self) -> tuple[dict[str, Any], str | None, str | None]:
        path = "/policy"
        resp = self._request("GET", path)
        if resp.status_code == 404:
            return self._default_policy(), None, "database"
        self._raise_for_status(resp, "reading Headscale policy")
        body = resp.json() if resp.content else {}
        etag = resp.headers.get("ETag") or resp.headers.get("Etag")
        mode = body.get("mode") if isinstance(body, dict) else None
        raw = body.get("policy", body) if isinstance(body, dict) else body
        if isinstance(raw, dict):
            policy = raw
        elif isinstance(raw, str):
            policy = parse_hujson(raw) if raw.strip() else self._default_policy()
        else:
            policy = self._default_policy()
        if not isinstance(policy, dict):
            policy = self._default_policy()
        return policy, etag, mode

    def _put_policy(self, policy: dict[str, Any], etag: str | None = None) -> requests.Response:
        headers = {}
        if etag:
            headers["If-Match"] = etag
        resp = self._request(
            "PUT",
            "/policy",
            json={"policy": json.dumps(policy, indent=2)},
            headers=headers or None,
        )
        if resp.status_code in {400, 409}:
            detail = resp.text
            if "file" in detail.lower() or "read_only" in detail.lower() or "disabled" in detail.lower():
                raise HeadscaleError(
                    "Headscale policy updates require policy.mode: database"
                )
        if resp.status_code != 412:
            self._raise_for_status(resp, "writing Headscale policy")
        return resp

    def _mutate_policy(self, mutator) -> None:
        last_error = None
        for _ in range(3):
            with self._locked("policy"):
                policy, etag, mode = self._get_policy()
                self._require_writable_policy(mode)
                if not mutator(policy):
                    return
                resp = self._put_policy(policy, etag)
                if resp.status_code != 412:
                    return
                last_error = resp
        raise HeadscaleError(
            "Headscale policy changed during update; retry the SCIM write"
            + (f" ({last_error.status_code})" if last_error is not None else "")
        )

    def _purge_user_from_policy(self, hs_name: str) -> None:
        if not self.sync_groups or not hs_name:
            return
        ident = self._policy_ident(hs_name)

        def mutate(policy: dict[str, Any]) -> bool:
            changed = False
            groups = policy.get("groups") or {}
            for key, members in list(groups.items()):
                filtered = [item for item in members or [] if item not in {ident, hs_name}]
                if filtered != list(members or []):
                    groups[key] = filtered
                    changed = True
            if self._replace_policy_value(policy, ident, None) or self._replace_policy_value(
                policy, hs_name, None
            ):
                changed = True
            return changed

        try:
            _, _, mode = self._get_policy()
            if mode == "file":
                return
            self._mutate_policy(mutate)
        except HeadscaleError as exc:
            logger.warning("Could not purge %s from Headscale policy: %s", hs_name, exc)

    def _rewrite_user_in_policy(self, old_name: str, new_name: str) -> None:
        if not self.sync_groups or not old_name or not new_name or old_name == new_name:
            return
        old_ident = self._policy_ident(old_name)
        new_ident = self._policy_ident(new_name)

        def mutate(policy: dict[str, Any]) -> bool:
            changed = self._replace_policy_value(policy, old_ident, new_ident)
            changed = self._replace_policy_value(policy, old_name, new_name) or changed
            return changed

        self._mutate_policy(mutate)

    def _rewrite_group_refs(
        self, policy: dict[str, Any], old_key: str, new_key: str | None
    ) -> bool:
        return self._replace_policy_value(policy, old_key, new_key)

    def _replace_policy_value(self, node: Any, old: str, new: str | None) -> bool:
        changed = False
        if isinstance(node, dict):
            for key, value in list(node.items()):
                if value == old:
                    if new is None:
                        del node[key]
                    else:
                        node[key] = new
                    changed = True
                else:
                    changed = self._replace_policy_value(value, old, new) or changed
        elif isinstance(node, list):
            kept = []
            for item in node:
                if item == old:
                    changed = True
                    if new is not None:
                        kept.append(new)
                    continue
                changed = self._replace_policy_value(item, old, new) or changed
                kept.append(item)
            node[:] = kept
        return changed

    def _require_writable_policy(self, mode: str | None) -> None:
        if mode == "file":
            raise HeadscaleError(
                "Headscale policy updates require policy.mode: database"
            )

    def _default_policy(self) -> dict[str, Any]:
        return {
            "groups": {},
            "hosts": {},
            "acls": [{"action": "accept", "src": ["*"], "dst": ["*:*"]}],
        }

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------

    def _use_v0(self) -> bool:
        return self._detect_api() == "v0"

    def _detect_api(self) -> str:
        if self._api_version in {"v0", "v1"}:
            return self._api_version
        try:
            resp = self.session.get(
                f"{self.base_url}/api/headscale/v0/users",
                params={"pageSize": 1},
                timeout=self.timeout,
            )
        except requests.RequestException:
            self._api_version = "v1"
            return self._api_version
        if resp.status_code == 404:
            self._api_version = "v1"
        else:
            self._api_version = "v0"
        logger.info("Headscale plugin using API %s", self._api_version)
        return self._api_version

    def _api_prefix(self) -> str:
        return "/api/headscale/v0" if self._use_v0() else "/api/v1"

    def _request(self, method: str, path: str, **kwargs: Any) -> requests.Response:
        url = f"{self.base_url}{self._api_prefix()}{path}"
        kwargs.setdefault("timeout", self.timeout)
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                resp = self.session.request(method, url, **kwargs)
            except requests.RequestException as exc:
                last_error = exc
                time.sleep(0.2 * (attempt + 1))
                continue
            if resp.status_code == 429 and attempt < 2:
                retry_after = resp.headers.get("Retry-After", "1")
                try:
                    delay = float(retry_after)
                except ValueError:
                    delay = 1.0
                time.sleep(min(delay, 5.0))
                continue
            return resp
        raise HeadscaleError(f"Headscale request failed: {last_error}")

    def _raise_for_status(self, resp: requests.Response, action: str) -> None:
        if resp.ok:
            return
        detail = (resp.text or "").strip()
        if len(detail) > 300:
            detail = detail[:297] + "..."
        raise HeadscaleError(f"{action} failed ({resp.status_code}): {detail}")

    def _user_from_body(self, body: Any) -> dict[str, Any]:
        if not isinstance(body, dict):
            return {}
        if isinstance(body.get("user"), dict):
            return body["user"]
        if "id" in body or "name" in body:
            return body
        return {}

    # ------------------------------------------------------------------
    # State, indexes, helpers
    # ------------------------------------------------------------------

    def _as_dict(self, details: Any) -> dict[str, Any]:
        if isinstance(details, str):
            return json.loads(details)
        return dict(details)

    def _read_state(self, directory: Path, id: str) -> dict[str, Any] | None:
        path = directory / f"{id}.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def _write_state(self, directory: Path, id: str, details: dict[str, Any]) -> None:
        path = directory / f"{id}.json"
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(details, indent=2), encoding="utf-8")
        tmp.replace(path)

    def _ensure_scim_meta(self, id: str, data: dict[str, Any]) -> dict[str, Any]:
        meta = dict(data.get("meta") or {})
        resource = "User" if self.is_users else "Group"
        location_root = "Users" if self.is_users else "Groups"
        meta.setdefault("resourceType", resource)
        meta.setdefault("location", f"/{location_root}/{id}")
        data["meta"] = meta
        data.setdefault("id", id)
        return data

    def _load_index(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}

    def _save_index(self, path: Path, data: dict[str, Any]) -> None:
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(path)

    def _user_mapping(self, scim_id: str) -> dict[str, Any] | None:
        return self._load_index(self.users_index_path).get(scim_id)

    def _save_user_mapping(self, scim_id: str, mapping: dict[str, Any]) -> None:
        with self._locked("users_index"):
            index = self._load_index(self.users_index_path)
            index[scim_id] = mapping
            self._save_index(self.users_index_path, index)

    def _drop_user_mapping(self, scim_id: str) -> None:
        with self._locked("users_index"):
            index = self._load_index(self.users_index_path)
            if scim_id in index:
                del index[scim_id]
                self._save_index(self.users_index_path, index)

    def _group_mapping(self, scim_id: str) -> dict[str, Any] | None:
        return self._load_index(self.groups_index_path).get(scim_id)

    def _save_group_mapping(self, scim_id: str, mapping: dict[str, Any]) -> None:
        with self._locked("groups_index"):
            index = self._load_index(self.groups_index_path)
            index[scim_id] = mapping
            self._save_index(self.groups_index_path, index)

    def _drop_group_mapping(self, scim_id: str) -> None:
        with self._locked("groups_index"):
            index = self._load_index(self.groups_index_path)
            if scim_id in index:
                del index[scim_id]
                self._save_index(self.groups_index_path, index)

    def _username_to_scim_id(self) -> dict[str, str]:
        mapping: dict[str, str] = {}
        for scim_id, item in self._load_index(self.users_index_path).items():
            name = item.get("name")
            if name:
                mapping[name] = scim_id
                mapping[self._policy_ident(name)] = scim_id
        for path in self.users_state_dir.glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            name = self._normalize_username(data.get("userName", ""))
            mapping.setdefault(name, path.stem)
            mapping.setdefault(self._policy_ident(name), path.stem)
        return mapping

    def _mapped_or_normalized_name(
        self, scim_id: str, user_data: dict[str, Any]
    ) -> str:
        mapping = self._user_mapping(scim_id)
        if mapping and mapping.get("name"):
            return mapping["name"]
        return self._normalize_username(user_data.get("userName", scim_id))

    def _allocate_username(self, username: str, scim_id: str) -> str:
        base = self._normalize_username(username)
        index = self._load_index(self.users_index_path)
        taken = {
            item.get("name")
            for sid, item in index.items()
            if sid != scim_id and item.get("name")
        }
        if base not in taken:
            return base
        suffix = re.sub(r"[^a-z0-9]", "", scim_id.lower())[:8] or "user"
        candidate = f"{base}-{suffix}"
        n = 2
        while candidate in taken:
            candidate = f"{base}-{suffix}-{n}"
            n += 1
        return candidate

    def _normalize_username(self, username: str) -> str:
        value = (username or "").strip().lower()
        if self._valid_headscale_username(value):
            return value
        if value.count("@") == 1:
            local, domain = value.split("@", 1)
            local = _USERNAME_SAFE.sub("-", local).strip(".-")
            domain = _USERNAME_SAFE.sub("-", domain).strip(".-")
            candidate = f"{local}@{domain}" if local and domain else local or domain
        else:
            candidate = value.replace("@", ".")
            candidate = _USERNAME_SAFE.sub("-", candidate).strip(".-")
        if candidate and candidate[0].isdigit():
            candidate = f"u{candidate}"
        if not self._valid_headscale_username(candidate):
            candidate = _USERNAME_SAFE.sub("-", candidate.replace("@", ".")).strip(".-")
        if candidate and candidate[0].isdigit():
            candidate = f"u{candidate}"
        return candidate if self._valid_headscale_username(candidate) else "user"

    def _valid_headscale_username(self, username: str) -> bool:
        return bool(username) and len(username) >= 2 and bool(_HEADSCALE_USERNAME.match(username))

    def _policy_ident(self, hs_name: str) -> str:
        if not hs_name:
            return ""
        return hs_name if "@" in hs_name else f"{hs_name}@"

    def _username_from_policy_ident(self, ident: str) -> str:
        if ident.endswith("@") and ident.count("@") == 1:
            return ident[:-1]
        return ident

    def _is_oidc_user(self, hs_user: dict[str, Any] | None) -> bool:
        if not hs_user:
            return False
        provider = str(hs_user.get("provider") or "").lower()
        return provider == "oidc" or bool(hs_user.get("providerId"))

    def _normalize_group_name(self, name: str) -> str:
        value = (name or "").strip()
        if value.lower().startswith("group:"):
            value = value.split(":", 1)[1]
        value = _GROUP_SAFE.sub("-", value).strip("-")
        return f"group:{value or 'unnamed'}"

    def _format_display_name(self, scim_user: dict[str, Any]) -> str:
        name = scim_user.get("name") or {}
        given = name.get("givenName") or ""
        family = name.get("familyName") or ""
        formatted = f"{given} {family}".strip()
        return formatted or scim_user.get("userName", "")

    def _extract_primary_email(self, scim_user: dict[str, Any]) -> str | None:
        emails = scim_user.get("emails") or []
        for email in emails:
            if email.get("primary") and email.get("value"):
                return email["value"]
        if emails and emails[0].get("value"):
            return emails[0]["value"]
        return None

    def _hs_acl_name(self, hs_user: dict[str, Any]) -> str:
        return hs_user.get("name") or hs_user.get("email") or hs_user.get("loginName") or ""

    @contextmanager
    def _locked(self, name: str):
        lock_path = self.state_root / f"{name}.lock"
        lock_path.touch(exist_ok=True)
        with open(lock_path, "a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
