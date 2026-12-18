# tools/operation_receipts.py
from __future__ import annotations
import hashlib, json, platform, threading
from pathlib import Path
import re

_NAME_RE = re.compile(r"[A-Za-z0-9_.\-]{1,100}")
_SCHEME_RE = re.compile(r"[a-z][a-z0-9+\-.]*")
_TARGET = {"tools/list", "tools/call", "prompts/get", "resources/read"}
_SCHEMA = 1


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _wheel_hash(wheel: Path) -> str:
    h = hashlib.sha256()
    with wheel.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _valid_name(s: object) -> str:
    if not isinstance(s, str):
        raise ValueError("name must be str")
    if not _NAME_RE.fullmatch(s):
        raise ValueError("invalid name")
    return s


def _extract_name(method: str, msg: dict) -> str:
    params = msg.get("params") or {}
    if method in ("tools/call", "prompts/get"):
        return _valid_name(params.get("name"))
    if method == "resources/read":
        uri = params.get("uri", "")
        if not isinstance(uri, str):
            raise ValueError("uri must be str")
        parts = uri.split(":", 1)
        if len(parts) < 2 or not parts[1]:
            raise ValueError("URI must have nonempty suffix after scheme")
        scheme = parts[0]
        if not isinstance(scheme, str) or not _SCHEME_RE.fullmatch(scheme):
            raise ValueError("invalid URI scheme")
        return scheme  # store ONLY scheme
    raise ValueError(f"unexpected method {method}")


def _parse_response(method: str, raw: bytes, request_msg: dict, status: int) -> bool:
    """Return True=ok, False=rejected. Raise ValueError on malformed."""
    if not isinstance(raw, bytes):
        raise ValueError("raw must be bytes")
    if 400 <= status <= 499:
        return False  # 4xx rejection, not failure; empty bytes allowed
    if status != 200:
        raise ValueError(f"unexpected status {status}")
    try:
        body = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise ValueError("response not JSON") from exc
    if not isinstance(body, dict) or body.get("jsonrpc") != "2.0":
        raise ValueError("not JSON-RPC 2.0")
    # id: same type and value, nonbool str or int
    req_id = request_msg.get("id")
    resp_id = body.get("id")
    if isinstance(req_id, bool) or not isinstance(req_id, (str, int)):
        raise ValueError("request id must be non-bool str or int")
    if type(resp_id) is not type(req_id) or resp_id != req_id:
        raise ValueError("id mismatch")
    has_result = "result" in body
    has_error = "error" in body
    if has_result == has_error:
        raise ValueError("must have exactly one of result/error")
    if has_error:
        err = body["error"]
        if not isinstance(err, dict):
            raise ValueError("error must be dict")
        if not isinstance(err.get("code"), int) or isinstance(err.get("code"), bool):
            raise ValueError("error.code must be int")
        if not isinstance(err.get("message"), str):
            raise ValueError("error.message must be str")
        return False
    result = body["result"]
    if not isinstance(result, dict):
        raise ValueError("result must be dict")
    is_err = result.get("isError")
    if "isError" in result and not isinstance(is_err, bool):
        raise ValueError("isError must be bool")
    if is_err is True:
        return False
    if method == "tools/list":
        tools = result.get("tools")
        if not isinstance(tools, list) or not tools:
            raise ValueError("tools/list result must be nonempty list")
        names = []
        for t in tools:
            if not isinstance(t, dict):
                raise ValueError(f"tools/list entry is not a dict: {type(t)}")
            if "name" not in t:
                raise ValueError("tools/list entry missing 'name'")
            names.append(_valid_name(t["name"]))
        if len(names) != len(set(names)):
            raise ValueError("duplicate tool names")
        return True
    if method == "tools/call":
        c = result.get("content")
        sc = result.get("structuredContent")
        content_ok = isinstance(c, list) and len(c) > 0 and all(isinstance(x, dict) for x in c)
        sc_ok = isinstance(sc, dict) and len(sc) > 0
        if not content_ok and not sc_ok:
            raise ValueError("tools/call needs nonempty content list of dicts or nonempty structuredContent dict")
        return True
    if method == "resources/read":
        contents = result.get("contents")
        if not isinstance(contents, list) or not contents or not all(isinstance(x, dict) for x in contents):
            raise ValueError("resources/read needs nonempty list of dicts in contents")
        return True
    if method == "prompts/get":
        messages = result.get("messages")
        if not isinstance(messages, list) or not messages or not all(isinstance(x, dict) for x in messages):
            raise ValueError("prompts/get needs nonempty list of dicts in messages")
        return True
    raise ValueError(f"unhandled method {method}")


def _list_names(raw: bytes) -> list[str]:
    body = json.loads(raw.decode("utf-8"))
    validated = []
    for t in body["result"]["tools"]:
        if not isinstance(t, dict):
            raise ValueError(f"tools/list result entry is not a dict: {type(t)}")
        if "name" not in t:
            raise ValueError("tools/list result entry missing 'name'")
        validated.append(_valid_name(t["name"]))
    return validated


class Recorder:
    def __init__(self, wheel: Path) -> None:
        self._wheel = Path(wheel).resolve()
        self._wheel_sha = _wheel_hash(self._wheel)
        self._lock = threading.Lock()
        # {profile: {(method,name): {"ok":int,"rejected":int,"recovered":int,
        #            "ok_sha256":str|None,"rejected_sha256":str|None}}}
        self._ops: dict[str, dict[tuple, dict]] = {}
        # {profile: set[str]}  advertised tool names
        self._advertised: dict[str, set[str]] = {}
        # {(profile,method,name,session): bool}  pending rejection tracker
        self._pending: dict[tuple, bool] = {}

    def observe(self, profile: str, session: object, message: dict,
                status: int, raw: bytes | None) -> None:
        method = (message or {}).get("method")
        if method not in _TARGET:
            return
        _valid_name(profile)
        # Non-target methods and HTTP probes (message=None) already handled above.
        # For target methods, missing raw raises.
        if raw is None:
            raise ValueError("raw is required for target methods")
        with self._lock:
            try:
                ok = _parse_response(method, raw, message, status)
            except ValueError:
                raise
            sha = _sha(raw)
            if method == "tools/list":
                if ok:
                    names = _list_names(raw)
                    if profile in self._advertised:
                        if set(names) != self._advertised[profile]:
                            raise ValueError(
                                f"tools/list drift for profile {profile!r}")
                    else:
                        self._advertised[profile] = set(names)
                    # Reject list-only profiles at save: initialize empty _ops entry
                    if profile not in self._ops:
                        self._ops[profile] = {}
                return  # never count tools/list as an operation
            name = _extract_name(method, message)
            self._ops.setdefault(profile, {})
            key = (method, name)
            if key not in self._ops[profile]:
                self._ops[profile][key] = {
                    "ok": 0, "rejected": 0, "recovered": 0,
                    "ok_sha256": None, "rejected_sha256": None,
                }
            rec = self._ops[profile][key]
            # Use actual session object or string as-is (never id) for pending key
            pkey = (profile, method, name, session)
            if ok:
                rec["ok"] += 1
                if rec["ok_sha256"] is None:
                    rec["ok_sha256"] = sha
                if self._pending.get(pkey):
                    rec["recovered"] += 1
                    del self._pending[pkey]
            else:
                rec["rejected"] += 1
                if rec["rejected_sha256"] is None:
                    rec["rejected_sha256"] = sha
                if session is not None:
                    self._pending[pkey] = True

    def save(self, path: Path) -> None:
        if _wheel_hash(self._wheel) != self._wheel_sha:
            raise ValueError("wheel hash changed since construction")
        with self._lock:
            if not self._ops:
                raise ValueError("no profiles recorded")
            profiles_out = {}
            for profile, ops in self._ops.items():
                if profile not in self._advertised:
                    raise ValueError(f"no tools/list for profile {profile!r}")
                # Reject list-only profiles: ops must be nonempty
                if not ops:
                    raise ValueError(f"profile {profile!r} has only tools/list, no operations")
                adv = self._advertised[profile]
                for (method, name), rec in ops.items():
                    if method == "tools/call" and rec["ok"] > 0:
                        if name not in adv:
                            raise ValueError(
                                f"successful unadvertised tool {name!r}")
                rows = sorted(
                    ({"method": m, "name": n, **v}
                     for (m, n), v in ops.items()),
                    key=lambda r: (r["method"], r["name"]),
                )
                profiles_out[profile] = {
                    "advertised": sorted(adv),
                    "operations": rows,
                }
            doc = {
                "schema_version": _SCHEMA,
                "wheel_sha256": self._wheel_sha,
                "python": platform.python_version(),
                "system": platform.system(),
                "machine": platform.machine(),
                "profiles": profiles_out,
            }
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "x", encoding="utf-8") as fh:
            json.dump(doc, fh, sort_keys=True, indent=2)
