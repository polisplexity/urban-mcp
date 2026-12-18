"""Opaque bearer grants for the isolated loopback test issuer. No network or credential store."""
from dataclasses import dataclass, field
from hashlib import sha256
import json
import re
import secrets
import time
from uuid import UUID, uuid4

from .storage import unique_fields


ISSUER = "https://issuer.urban-mcp.invalid"
MAX_CONFIG = 65536
DISCOVER = "discovery"
READ = "projects:read"
WRITE = "projects:write"
RUN = "jobs:run"
SCOPES = {DISCOVER, READ, WRITE, RUN}
TOOL_SCOPE = {
    "submit_load_job": RUN,
    "load_job_status": READ,
    "cancel_load_job": RUN,
    "load_job_result": READ,
    "urban_catalog": DISCOVER,
    "list_projects": READ,
    "select_project": READ,
    "create_project": WRITE,
    "run_load_calculation": RUN,
    "get_run_artifact": READ,
    "delete_run_artifact": WRITE,
    "starter_load_summary": RUN,
}
DISCOVERY_METHODS = {
    "initialize", "ping", "notifications/initialized", "notifications/cancelled",
    "tools/list", "resources/list", "resources/templates/list", "prompts/list",
}


class Denied(Exception):
    """Only fixed challenge fields can reach the client."""

    def __init__(self, status, error=None, scope=None):
        super().__init__(status)
        self.status = status
        self.challenge = 'Bearer realm="urban-mcp"'
        if error:
            self.challenge += f', error="{error}"'
        if scope:
            self.challenge += f', scope="{scope}"'


@dataclass(frozen=True)
class Grant:
    digest: str = field(repr=False)
    subject: str
    client_id: str
    scopes: frozenset
    expires: int
    audience: str
    issuer: str
    active: bool

    def authorize(self, msg):
        # Session control requires the exact original grant, checked separately.
        required = DISCOVER
        if msg is not None:
            method = msg["method"]
            if method == "tools/call":
                name = msg.get("params", {}).get("name")
                if name in ("run_load_calculation", "submit_load_job", "cancel_load_job") and WRITE not in self.scopes:
                    raise Denied(403, "insufficient_scope", WRITE)
                required = TOOL_SCOPE.get(name) if isinstance(name, str) else None
            elif method in ("resources/read", "prompts/get"):
                required = READ
            elif method not in DISCOVERY_METHODS:
                return False
        if required not in self.scopes:
            raise Denied(403, "insufficient_scope", required)
        return True


def valid_label(value):
    return isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9._:-]{1,96}", value)


def parse_grant(item):
    if (not isinstance(item, dict) or item.keys() != {
            "sha256", "iss", "aud", "sub", "client_id", "exp", "active", "scope"}
            or not all(valid_label(item[k]) for k in ("sub", "client_id"))
            or not isinstance(item["aud"], str) or not isinstance(item["iss"], str)
            or type(item["active"]) is not bool or type(item["exp"]) is not int
            or not isinstance(item["sha256"], str) or not re.fullmatch("[0-9a-f]{64}", item["sha256"])
            or not isinstance(item["scope"], str)):
        raise ValueError
    scopes = item["scope"].split(" ")
    if len(scopes) != len(set(scopes)) or not set(scopes) <= SCOPES:
        raise ValueError
    return Grant(item["sha256"], item["sub"], item["client_id"], frozenset(scopes),
                 item["exp"], item["aud"], item["iss"], item["active"])


class Grants:
    """Load a trusted, single-launch snapshot. Never parse claims from the bearer itself."""

    def __init__(self, data):
        try:
            if not isinstance(data, bytes) or len(data) > MAX_CONFIG:
                raise ValueError
            doc = json.loads(data.decode("utf8"), object_pairs_hook=unique_fields)
            if (not isinstance(doc, dict) or doc.keys() != {"audience", "grants"}
                    or not isinstance(doc["audience"], str) or not isinstance(doc["grants"], list)
                    or not 1 <= len(doc["grants"]) <= 64):
                raise ValueError
            audience = UUID(doc["audience"])
            if audience.version != 4 or audience.urn != doc["audience"]:
                raise ValueError
            self.audience = audience.urn
            self._items = {}
            for item in doc["grants"]:
                grant = parse_grant(item)
                if grant.digest in self._items or grant.expires > time.time() + 3600:
                    raise ValueError
                self._items[grant.digest] = grant
        except (ValueError, TypeError, RecursionError):
            raise ValueError("Invalid local issuer configuration. Supply a fresh grant snapshot.") from None

    def authenticate(self, headers):
        value = headers.get("authorization")
        if value is None:
            raise Denied(401)
        match = re.fullmatch(r"Bearer +([A-Za-z0-9_-]{43})", value, re.IGNORECASE | re.ASCII)
        grant = self._items.get(sha256(match[1].encode("ascii")).hexdigest()) if match else None
        if (not grant or not grant.active or grant.issuer != ISSUER or grant.audience != self.audience
                or grant.expires <= time.time()):
            raise Denied(401, "invalid_token")
        return grant


class LocalIssuer:
    """One disposable test audience per launch. Keep tokens in the calling process."""

    def __init__(self):
        self.audience = uuid4().urn
        self._records = []

    def issue(self, subject, client_id, scopes, *, lifetime=300):
        if (not valid_label(subject) or not valid_label(client_id)
                or not isinstance(scopes, (list, tuple, set, frozenset)) or not scopes
                or not all(isinstance(s, str) and s in SCOPES for s in scopes)
                or len(set(scopes)) != len(scopes) or len(self._records) >= 64
                or type(lifetime) is not int or not 1 <= lifetime <= 3600):
            raise ValueError("Check the local identity, scopes and grant lifetime.")
        token = secrets.token_urlsafe(32)
        self._records.append(dict(sha256=sha256(token.encode("ascii")).hexdigest(), active=True,
                                  iss=ISSUER, aud=self.audience, sub=subject, client_id=client_id,
                                  scope=" ".join(sorted(scopes)), exp=int(time.time()) + lifetime))
        return token

    def snapshot(self):
        data = json.dumps(dict(audience=self.audience, grants=self._records)).encode("ascii")
        Grants(data)
        return data
