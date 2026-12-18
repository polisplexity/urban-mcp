"""Compare project counts with both native Helsinki exports, without carrying over assignments."""
import argparse
import csv
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from launcher.urban_mcp_launcher.projects import Projects

EVIDENCE = ROOT / "cases/helsinki-service-inventory/evidence"
CREDIT = "City of Helsinki Service Map and Urban Research and Statistics / Statistics Finland"


def check(folder, category):
    expected = EVIDENCE / f"districts-{category}-20261216.csv"
    if expected.read_bytes() != (folder / "district_inventory.csv").read_bytes():
        raise ValueError("Native counts differ from the published regression table")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        db = Projects(root)
        pid = db.create("Public regression")["project_id"]

        def call(name, **kwargs):
            result = db.call(name, dict(project_id=pid, **kwargs))
            if result.get("isError"):
                raise ValueError(result["content"][0]["text"])
            return result["structuredContent"]

        call("select_project")
        ring = [[24, 59], [26, 59], [26, 61], [24, 61], [24, 59]]
        call("set_study_area", boundary=dict(name="Comparison envelope", source_id="Synthetic rectangle",
                                            crs="EPSG:4326", units="degree",
                                            geometry=dict(type="Polygon", coordinates=[ring])))
        stage = root / pid / "inputs/staging"
        stage.mkdir()
        for key, file, fields in (("sites", "selected_units", ["unit_id"]),
                                  ("zones", "district_inventory", ["district_id", "population_2025"])):
            doc = json.loads((folder / (file + ".geojson")).read_bytes())
            if doc.pop("crs")["properties"]["name"] != "urn:ogc:def:crs:OGC:1.3:CRS84":
                raise ValueError("Expected WGS 84 longitude and latitude")
            for item in doc["features"]:
                item["properties"] = {k: item["properties"][k] for k in fields}
                if key == "sites":
                    item["properties"]["kind"] = category
            filename = key + ".geojson"
            (stage / filename).write_bytes(json.dumps(doc).encode())
            call("import_dataset", dataset_id=key, filename=filename, source_id=CREDIT, license="CC-BY-4.0")
        result = call("service_inventory", dataset_id="sites", service_id_field="unit_id", category_field="kind",
                      category=category, districts_id="zones", district_id_field="district_id",
                      population_field="population_2025", export_csv=True)
        export = root / pid / result["report"]["export"]["directory"] / "results.csv"
        with expected.open(encoding="utf8", newline="") as stream:
            reference = list(csv.DictReader(stream))
        with export.open(encoding="utf8", newline="") as stream:
            actual = {row["district_id"]: row for row in csv.DictReader(stream)}
        if len(actual) != len(reference) or not actual:
            raise ValueError("District coverage mismatch")
        for row in reference:
            computed = actual[row["district_id"]]
            rate = f"{float(computed['per_10000']):.6f}" if computed["per_10000"] else ""
            if (computed["registered"] != row["registered_units"] or computed["population"] != row["population_2025"]
                    or rate != row["units_per_10000_residents"]):
                raise ValueError("District count, population or rate mismatch")
        print(category, len(actual), "districts", result["report"]["summary"]["assigned"], "assigned")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, help="Helsinki results directory with native-library and native-health")
    args = parser.parse_args()
    for kind in ("library", "health"):
        check(args.results / ("native-" + kind), kind)
