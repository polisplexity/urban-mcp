"""Offline identity checks for a single local walking package, separate from the reference snapshots."""
import hashlib
import json
import re

from . import data


ASSETS = ("network.graphml", "features.geojson")
IDENTITY = {"case", "city", "kind", "recipe_sha256"}
RIGHTS = {"license", "license_url", "attribution"}
RECIPE_FIELDS = RIGHTS | {"id", "kind", "source", "network_type", "simplify", "retain_all",
                          "core_radius_m", "network_buffer_m", "threshold_m", "max_snap_m",
                          "walking_speed_kph", "feature_tags", "cities", "limits"}
CITY_FIELDS = {"name", "country_code", "geographic_id", "center_lon", "center_lat", "analysis_crs"}


def _keys(value, fields, label):
    if not isinstance(value, dict) or set(value) != fields:
        raise ValueError(f"{label} must contain exactly {', '.join(sorted(fields))}")


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key in local walking package")
    return obj


def _file(folder, name):
    # The caller supplies only fixed filenames, never a path from a manifest.
    path = folder / name
    if path.is_symlink() or path.resolve() != path or not path.is_file():
        raise ValueError(f"Expected a regular local file: {name}")
    return path


def _metadata(folder, name, digest=None):
    path = _file(folder, name)
    if path.stat().st_size > 1_048_576:
        raise ValueError(f"Local metadata exceeds 1 MiB: {name}")
    raw = path.read_bytes()
    if digest is not None and hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"SHA-256 mismatch: {name}")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)


def load(city):
    """Return the verified files and descriptors. This never registers or harvests a city."""
    if (not isinstance(city, str) or len(city) > 48 or not re.fullmatch(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", city)
            or city in data.recipe()["cities"]):
        raise ValueError("Use a distinct local city key of up to 48 lowercase letters, digits and hyphens")
    folder = data.root() / "local-case"
    if folder.is_symlink() or folder.resolve() != folder or not folder.is_dir():
        raise ValueError("Mount one local-case directory inside the walking workspace")
    lock = _metadata(folder, "case.lock.json")
    _keys(lock, IDENTITY | {"manifest_sha256"}, "case.lock.json")
    if lock["city"] != city or lock["case"] != "local-" + city:
        raise ValueError("Local case and city must match the requested key")
    kind = lock["kind"]
    if kind not in ("synthetic", "municipal_candidate") or city.startswith("synthetic-") != (kind == "synthetic"):
        raise ValueError("Use synthetic-* keys only for synthetic cases and label all other cases municipal_candidate")
    for key in ("recipe_sha256", "manifest_sha256"):
        if not isinstance(lock[key], str) or not re.fullmatch(r"[0-9a-f]{64}", lock[key]):
            raise ValueError(f"Invalid SHA-256 in case.lock.json: {key}")
    recipe = _metadata(folder, "recipe.json", lock["recipe_sha256"])
    manifest = _metadata(folder, "manifest.json", lock["manifest_sha256"])
    _keys(recipe, RECIPE_FIELDS, "recipe.json")
    _keys(recipe["cities"], {city}, "recipe cities")
    _keys(recipe["cities"][city], CITY_FIELDS, "local city")
    fields = IDENTITY | RIGHTS | {"retrieved_at", "nodes", "edges", "features", "files"}
    # Existing identity-only packages remain readable. Preflight checks study declarations separately.
    if isinstance(manifest, dict):
        fields.update({"observation_period", "edge_length_unit"}.intersection(manifest))
    _keys(manifest, fields, "manifest.json")
    if recipe["id"] != lock["case"] or recipe["kind"] != kind or any(manifest[k] != lock[k] for k in IDENTITY):
        raise ValueError("Local case, city, kind or recipe identity mismatch")
    if any(not isinstance(recipe[k], str) or not recipe[k].strip() or recipe[k] != manifest[k] for k in RIGHTS):
        raise ValueError("Missing or inconsistent license or attribution")
    _keys(manifest["files"], set(ASSETS), "manifest files")
    for name in ASSETS:
        info = manifest["files"][name]
        _keys(info, {"bytes", "sha256"}, name)
        path = _file(folder, name)
        if type(info["bytes"]) is not int or info["bytes"] <= 0 or path.stat().st_size != info["bytes"]:
            raise ValueError(f"Byte count mismatch: {name}")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != info["sha256"]:
                raise ValueError(f"SHA-256 mismatch: {name}")
    return folder, recipe, manifest, lock


def verify(city):
    _, _, manifest, lock = load(city)
    return {**lock, "files": manifest["files"], "integrity_verified": True,
            "product_qualified": False, "scope": "Local package identity only. No municipal or field validation."}
