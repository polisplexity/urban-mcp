"""Offline comparison of a SUMO publisher configuration with one proposed case.

Reads a reviewed local tree. Never runs SUMO, follows URLs or registers a city.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET


RECIPE = Path(__file__).resolve().parents[1] / "cases/two-city-sumo/recipe.json"
MAX_METADATA = 1024 * 1024


def unique(items):
    result = {}
    for name, value in items:
        if name in result:
            raise ValueError(f"Duplicate entry: {name}")
        result[name] = value
    return result


def relative(name):
    """Accept only canonical slash-separated names within a single asset tree."""
    if (not isinstance(name, str) or not name.strip() or name != name.strip()
            or any(c in name for c in (":", "\\", "\0"))
            or any(part in {"", ".", ".."} for part in name.split("/"))):
        raise ValueError(f"Invalid relative asset name: {name!r}")
    return PurePosixPath(name)


def asset_path(root, name):
    path = root
    for part in relative(name).parts:
        path = path / part
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            raise ValueError(f"Linked asset path: {name}")
    if not path.resolve().is_relative_to(root) or not path.is_file():
        raise ValueError(f"Missing local asset: {name}")
    return path


def metadata(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_METADATA + 1)
    if len(raw) > MAX_METADATA:
        raise ValueError("Recipe or SUMO configuration exceeds 1 MiB")
    return raw


def publisher_options(raw):
    text = raw.decode("utf-8-sig")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError("DTD and entity declarations are unsupported")
    root = ET.fromstring(text)
    if root.tag not in {"configuration", "sumoConfiguration"}:
        raise ValueError("Expected a SUMO configuration")
    if any(node.tag.rsplit("}", 1)[-1] == "include" for node in root.iter()):
        raise ValueError("Configuration includes require separate review")
    sections = unique((node.tag, node) for node in root)
    unknown = set(sections) - {"input", "time", "processing", "gui_only", "output", "report"}
    if unknown:
        raise ValueError(f"Review unsupported configuration sections: {sorted(unknown)}")
    options = {}
    for section in ("input", "time", "processing", "gui_only"):
        for node in sections.get(section, ()):
            if len(node) or set(node.attrib) != {"value"} or not node.attrib["value"].strip():
                raise ValueError(f"Expected one explicit value for {node.tag}")
        options[section] = unique((node.tag, node.attrib["value"].strip()) for node in sections.get(section, ()))
    inputs = options["input"]
    gui = options["gui_only"]
    if set(gui) - {"gui-settings-file"} or ("gui-settings-file" in inputs and gui):
        raise ValueError("Review unsupported or duplicate GUI settings")
    if set(inputs) - {"net-file", "route-files", "additional-files", "gui-settings-file"}:
        raise ValueError("Review unsupported SUMO input options")
    if not {"net-file", "route-files"} <= inputs.keys():
        raise ValueError("Both net-file and route-files are required")
    return options


def check_files(cfg, options, assets):
    parent = relative(cfg["config"]).parent
    inputs = options["input"]
    for key in ("routes", "additional", "excluded_optional_files"):
        if not isinstance(cfg[key], list) or not all(isinstance(name, str) for name in cfg[key]):
            raise ValueError(f"Expected a list of names for {key}")

    def names(key):
        if key not in inputs:
            return []
        return [str(parent / relative(item.strip())) for item in inputs[key].split(",")]

    excluded = set()
    gui = inputs.get("gui-settings-file") or options["gui_only"].get("gui-settings-file")
    if gui:
        excluded.add(str(relative(gui)))
    additional = []
    for name in names("additional-files"):
        local = str(PurePosixPath(name).relative_to(parent))
        if local in cfg["excluded_optional_files"] and local.endswith((".poly.xml", ".poly.xml.gz")):
            excluded.add(local)
        else:
            additional.append(name)
    if sorted(excluded) != sorted(cfg["excluded_optional_files"]):
        raise ValueError("Only referenced GUI settings and explicit polygon overlays can be excluded")
    if str(parent / relative(inputs["net-file"])) != cfg["network"]:
        raise ValueError("Network differs from the publisher configuration")
    if not cfg["routes"] or names("route-files") != cfg["routes"]:
        raise ValueError("Route files or their order differ from the publisher configuration")
    if additional != cfg["additional"]:
        raise ValueError("Additional files or their order differ from the publisher configuration")
    required = [cfg["network"], *cfg["routes"], *additional]
    if len(set(required)) != len(required) or not set(required) <= assets.keys():
        raise ValueError("Repeated or undeclared traffic input")


def check_clock(cfg, options):
    time = options["time"]
    processing = options["processing"].copy()
    if set(time) - {"begin", "end", "step-length"}:
        raise ValueError("Review unsupported SUMO time options")
    if "step-length" in processing and "step-length" in time:
        raise ValueError("Conflicting step-length declarations")
    step = processing.pop("step-length", time.get("step-length"))
    if processing != cfg["processing"]:
        raise ValueError("Publisher processing parameters differ from the recipe")
    fields = ("begin", "cohort_begin", "cohort_end", "depart_end", "end", "step_length")
    for key in fields:
        if type(cfg[key]) not in (int, float) or not math.isfinite(cfg[key]):
            raise ValueError(f"Expected finite seconds for {key}")
    if not (0 <= cfg["begin"] <= cfg["cohort_begin"] < cfg["cohort_end"]
            <= cfg["depart_end"] <= cfg["end"] and cfg["step_length"] > 0):
        raise ValueError("Invalid experiment or scheduled departure window")
    if step is not None and float(step) != cfg["step_length"]:
        raise ValueError("Publisher step-length differs from the recipe")
    for key in ("begin", "end"):
        if key not in time:
            continue
        bound = float(time[key])
        outside = cfg[key] < bound if key == "begin" else cfg[key] > bound
        if not math.isfinite(bound) or outside:
            raise ValueError(f"Experiment exceeds publisher {key} bound")
    return {key: cfg[key] for key in fields}, step


def check_binding(recipe_path, city, inputs):
    raw = metadata(recipe_path)
    recipe = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    cfg = recipe["cities"][city]
    if not isinstance(cfg, dict) or not isinstance(cfg["assets"], list):
        raise ValueError("Expected a city entry with an asset list")
    if type(recipe["seed"]) is not int or recipe["seed"] < 0:
        raise ValueError("Declare a nonnegative integer experiment seed")
    for key in ("publisher_repository", "publisher_commit", "license", "attribution", "model_date"):
        if not isinstance(cfg[key], str) or not cfg[key].strip():
            raise ValueError(f"Missing publisher declaration: {key}")
    assets = unique((item["file"], item) for item in cfg["assets"])
    if cfg["config"] not in assets:
        raise ValueError("Undeclared publisher configuration")
    root = inputs.resolve(strict=True)
    for name, asset in assets.items():
        path = asset_path(root, name)
        if not isinstance(asset["url"], str) or not asset["url"].strip():
            raise ValueError(f"Missing source reference: {name}")
        if name == cfg["config"]:
            config = metadata(path)
            digest = hashlib.sha256(config).hexdigest()
        else:
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if (type(asset["bytes"]) is not int or asset["bytes"] <= 0
                or path.stat().st_size != asset["bytes"] or digest != asset["sha256"]):
            raise ValueError(f"Asset size or SHA-256 mismatch: {name}")
    options = publisher_options(config)
    check_files(cfg, options, assets)
    clock, source_step = check_clock(cfg, options)
    return {
        "city": city, "source_binding_checked": True, "asset_count": len(assets),
        "recipe_sha256": hashlib.sha256(raw).hexdigest(),
        "configuration_sha256": assets[cfg["config"]]["sha256"],
        "network": cfg["network"], "routes": cfg["routes"], "additional": cfg["additional"],
        "excluded_optional_files": cfg["excluded_optional_files"], "experiment_seconds": clock,
        "publisher_time": options["time"], "publisher_step_length": source_step,
        "processing": cfg["processing"], "experiment_seed": recipe["seed"],
        "declared_license": cfg["license"],
        "rights_reviewed": False, "simulation_executed": False, "calibration_revalidated": False,
        "forecast_admitted": False, "product_qualified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recipe", type=Path, default=RECIPE)
    parser.add_argument("--city", required=True)
    parser.add_argument("--inputs", type=Path, required=True, help="One reviewed local asset directory")
    args = parser.parse_args()
    try:
        result = check_binding(args.recipe, args.city, args.inputs)
    except (KeyError, TypeError, OSError, ValueError, OverflowError, ET.ParseError) as error:
        print(json.dumps({"source_binding_checked": False, "error": str(error)}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
