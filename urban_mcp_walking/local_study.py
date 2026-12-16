"""One offline study per workspace. Local runs never activate a historical city."""
import json
from pathlib import Path
from threading import Lock

from . import data, diagnostics, engine, local_case, preflight


_RUN_LOCK = Lock()
_FILES = ("accessibility.csv", "routes.geojson", "report.md")
_SCOPE = ("Exploratory local study. No municipal qualification, calibration or field verification. "
          "Straight connectors and representative points are unverified. Check access and entrances.")


def _folder(city, run_id):
    # The city has already been checked against the mounted package.
    folder = data.root() / "local-results" / city / engine.token(run_id)
    if folder.resolve() != folder or folder.is_symlink():
        raise ValueError("Local results must stay in regular workspace directories")
    return folder


def analyze(city, run_id, closures=None):
    """Always use the mounted recipe's own threshold, speed, geometry and connector limit."""
    engine.token(run_id)
    links = diagnostics.normalize_links([] if closures is None else closures)
    with _RUN_LOCK:
        report, (graph, origins, destinations) = preflight.prepare(city)
        study = report["study"]
        source = {k: study[k] for k in ("source", "attribution", "license", "license_url",
                                        "retrieved_at", "observation_period")}
        source.update(manifest_sha256=report["manifest_sha256"], recipe_sha256=report["recipe_sha256"],
                      preflight_sha256=data.sha(Path(preflight.__file__)), local_study_sha256=data.sha(Path(__file__)))
        details = {"city": city, "nodes": len(graph), "edges": graph.number_of_edges(), "crs": str(graph.graph["crs"]),
                   "model": graph.graph["snapshot_model"], "edge_length_unit": study["edge_length_unit"]}
        return engine.run_study(city, run_id, graph, (origins, destinations, report["connectors"]), links,
                                study["threshold_m"], study["walking_speed_kph"], recipe=study, name=study["name"],
                                graph_details=details, source=source, out=_folder(city, run_id),
                                local={**report, "scope": _SCOPE})


def _saved(lock, recipe, run_id):
    folder = _folder(lock["city"], run_id)
    summary = json.loads(local_case._file(folder, "summary.json").read_text(encoding="utf-8"),
                         object_pairs_hook=local_case._unique)
    expected = {**lock, "run_id": run_id, "threshold_m": recipe["threshold_m"],
                "walking_speed_kph": recipe["walking_speed_kph"]}
    provenance = {k: recipe[k] for k in ("source", "attribution", "license", "license_url")}
    provenance.update({k: lock[k] for k in ("manifest_sha256", "recipe_sha256")})
    if (not isinstance(summary, dict) or summary.get("product_qualified") is not False
            or any(summary.get(k) != v for k, v in expected.items())
            or not isinstance(summary.get("source"), dict)
            or any(summary["source"].get(k) != v for k, v in provenance.items())):
        raise ValueError("Saved run identity or assumptions differ from the mounted local package")
    digests = summary.get("artifact_sha256")
    for name in _FILES:
        if not isinstance(digests, dict) or digests.get(name) != data.sha(local_case._file(folder, name)):
            raise ValueError(f"Saved artifact differs from its local run: {name}")
    return folder


def compare(city, baseline_id, scenario_id):
    """Check both complete runs against the same mounted package before joining rows."""
    _, recipe, _, lock = local_case.load(city)
    baseline = _saved(lock, recipe, baseline_id)
    scenario = _saved(lock, recipe, scenario_id)
    result = engine.compare_runs(city, baseline, scenario)
    return {**lock, "product_qualified": False, "scope": _SCOPE, "walking_speed_kph": recipe["walking_speed_kph"],
            **{k: recipe[k] for k in ("source", "attribution", "license", "license_url")}, **result}


def artifact(city, run_id, name="summary.json", offset=0, limit=20000):
    if name not in ("summary.json", *_FILES):
        raise ValueError("Local artifact name is not allowed")
    _, recipe, _, lock = local_case.load(city)
    folder = _saved(lock, recipe, run_id)
    return {**lock, "run_id": run_id, "product_qualified": False,
            **engine.read_page(folder / name, offset, limit)}
