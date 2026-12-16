"""Admission failures that must never be reported as a complete municipal harvest."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from urban_mcp_case import sources


def population_response():
    # Synthetic values in a different order from the area codes.
    index = {f"0911{i:03d}000": 34 - i for i in range(1, 35)}
    index["0910000000"] = 34
    return {
        "id": ["Osa-alue", "Ikä", "Vuosi", "Tiedot"], "size": [35, 1, 1, 1],
        "dimension": {
            "Osa-alue": {"category": {"index": index}},
            "Ikä": {"category": {"index": {"ALL": 0}}},
            "Vuosi": {"category": {"index": {"2025": 0}}},
            "Tiedot": {"category": {"index": {"lkm": 0}}},
        },
        "value": list(range(34)) + [600],
    }


def population_metadata():
    return {"variables": [
        {"code": "Osa-alue", "values": ["0910000000"] + [f"0911{i:03d}000" for i in range(1, 35)],
         "valueTexts": ["Helsinki"] + ["peruspiiri"] * 34},
        {"code": "Ikä", "values": ["ALL", "0-6"]},
        {"code": "Vuosi", "values": ["2024", "2025"]},
        {"code": "Tiedot", "values": ["lkm"]},
    ]}


class PopulationTests(unittest.TestCase):
    def setUp(self):
        self.population = population_response()
        self.index = self.population["dimension"]["Osa-alue"]["category"]["index"]

    def test_published_zero_and_residual_are_preserved(self):
        total, districts = sources.population_counts(self.population, "2025")
        self.assertEqual((len(districts), districts["034"], districts["001"]), (34, 0, 33))
        self.assertEqual(total - sum(districts.values()), 39)

    def test_reject_invalid_municipal_and_district_counts(self):
        for code in ["0910000000", "0911001000"]:
            for invalid in [None, True, False, -1, 3.5, "0"]:
                with self.subTest(code=code, invalid=invalid):
                    values = self.population["value"].copy()
                    values[self.index[code]] = invalid
                    with self.assertRaisesRegex(ValueError, "2025 population for area " + code):
                        sources.population_counts({**self.population, "value": values}, "2025")

    def test_reject_wrong_year_and_repeated_position(self):
        with self.assertRaisesRegex(ValueError, "dimensions/year"):
            sources.population_counts(self.population, "2024")
        self.index["0910000000"] = 0
        with self.assertRaisesRegex(ValueError, "one population value"):
            sources.population_counts(self.population, "2025")

    def test_reject_wrong_age_measure_or_position_with_the_same_shape(self):
        for field, index in (("Ikä", {"0": 0}), ("Tiedot", {"other": 0}),
                             ("Vuosi", {"2025": 1}), ("Ikä", {"ALL": False})):
            dimension = {**self.population["dimension"], field: {"category": {"index": index}}}
            with self.subTest(field=field, index=index), self.assertRaisesRegex(ValueError, field):
                sources.population_counts({**self.population, "dimension": dimension}, "2025")

    def test_reject_missing_measure(self):
        del self.population["dimension"]["Tiedot"]
        with self.assertRaisesRegex(ValueError, "Tiedot"):
            sources.population_counts(self.population, "2025")


class ReceiptTests(unittest.TestCase):
    """Small synthetic fixture with a two-page collection and three population files."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, {"URBAN_MCP_DATA": tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.folder = Path(tmp.name) / "sources/test-snapshot"
        spec = sources.recipe()
        self.receipt = {
            "case": spec["id"], "snapshot": "test-snapshot",
            "complete": True, "failed": [], "sources": {}, "licenses": spec["licenses"],
        }
        for name in ("units", "districts", "services"):
            count = 2 if name == "units" else 1
            url = spec["sources"][name]
            pages = []
            for i in range(1, count + 1):
                following = f"{url}&page=2" if i < count else None
                page = self.write_page(f"{name}-{i:04d}.json", {
                    "count": count, "next": following, "results": [{"id": i}],
                })
                pages.append({**page, "url": url, "records": 1})
                url = following
            self.receipt["sources"][name] = {
                "obtained": count, "expected": count, "duplicates": 0,
                "complete_pagination": True, "pages": pages,
            }
        metadata = population_metadata()
        self.receipt["sources"]["population"] = {
            "url": spec["sources"]["population_metadata"], "query_file": "population-query.json",
            "pages": [self.write_page("population-metadata.json", metadata),
                      self.write_page("population-query.json", sources._population_query(metadata, "2025")),
                      self.write_page("population.json", population_response())],
        }
        sources.write_json(Path(tmp.name) / "active.json", {"snapshot": "test-snapshot"})
        self.units = self.receipt["sources"]["units"]

    def write_page(self, name, value):
        path = self.folder / name
        sources.write_json(path, value)
        return {"file": name, "bytes": path.stat().st_size, "sha256": sources.digest(path)}

    def verify(self):
        sources.write_json(self.folder / "harvest.json", self.receipt)
        return sources.active_folder()

    def rehash_population_file(self, index, data):
        page = self.receipt["sources"]["population"]["pages"][index]
        page.update(self.write_page(page["file"], data))

    def test_reject_rehashed_query_that_does_not_follow_recipe(self):
        for position, wrong in enumerate((["0910000000"], ["0-6"], ["2024"], ["other"])):
            query = sources._population_query(population_metadata(), "2025")
            query["query"][position]["selection"]["values"] = wrong
            self.rehash_population_file(1, query)
            with self.subTest(position=position), self.assertRaisesRegex(ValueError, "Saved population query"):
                self.verify()

    def test_reject_rehashed_inconsistent_metadata(self):
        for change in ("labels", "district collision", "age", "duplicate", "measure", "missing"):
            metadata = population_metadata()
            axes = metadata["variables"]
            if change == "labels":
                axes[0]["valueTexts"].pop()
            elif change == "district collision":
                axes[0]["values"][1] = "0912002000"
            elif change == "age":
                axes[1]["values"].remove("ALL")
            elif change == "duplicate":
                axes[1]["code"] = "Vuosi"
            elif change == "measure":
                axes[3]["values"] = ["other"]
            else:
                axes.pop()
            self.rehash_population_file(0, metadata)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "metadata"):
                self.verify()

    def test_reject_rehashed_response_with_same_district_key_but_different_area(self):
        response = population_response()
        index = response["dimension"]["Osa-alue"]["category"]["index"]
        index["0912001000"] = index.pop("0911001000")
        self.rehash_population_file(2, response)
        with self.assertRaisesRegex(ValueError, "response areas"):
            self.verify()

    def test_validate_rehashed_population_response_before_preparation(self):
        response = population_response()
        response["dimension"]["Vuosi"]["category"]["index"] = {"2024": 0}
        self.rehash_population_file(2, response)
        with self.assertRaisesRegex(ValueError, "Vuosi"):
            self.verify()
        response = population_response()
        del response["dimension"]["Osa-alue"]
        self.rehash_population_file(2, response)
        with self.assertRaisesRegex(ValueError, "Osa-alue"):
            self.verify()

    def test_preserve_license_and_attribution_across_terms_link_changes(self):
        licenses = self.receipt["licenses"]
        licenses[1]["terms"] = "https://stat.hel.fi/Resources/Images/PxWebAPI_Help_Helsinki_en.pdf"
        licenses.reverse()
        self.assertEqual(self.verify()[1], self.receipt)
        for field in ("source", "license", "attribution"):
            original = licenses[0].pop(field)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "licenses"):
                self.verify()
            licenses[0][field] = original
        licenses.pop()
        with self.assertRaisesRegex(ValueError, "licenses"):
            self.verify()

    def test_locked_receipt_digest_rejects_a_rewritten_manifest(self):
        self.verify()
        case = self.folder.parent.parent / "case"
        sources.write_json(case / "recipe.json", sources.recipe())
        sources.write_json(case / "snapshot.lock.json", {
            "snapshot": self.folder.name, "manifest_sha256": sources.digest(self.folder / "harvest.json"),
        })
        with patch.object(sources, "CASE", case):
            self.assertEqual(self.verify()[1], self.receipt)
            self.receipt["acquired_at"] = "2025-01-01T00:00:00Z"
            with self.assertRaisesRegex(ValueError, "locked snapshot manifest"):
                self.verify()

    def test_snapshot_tampering_is_detected(self):
        self.assertEqual(self.verify(), (self.folder, self.receipt))
        path = self.folder / "units-0001.json"
        data = path.read_bytes()
        path.write_bytes(data.replace(b'"id": 1', b'"id": 3'))
        with self.assertRaisesRegex(ValueError, "integrity mismatch"):
            self.verify()
        path.write_bytes(data)
        self.assertEqual(self.verify()[1], self.receipt)

    def test_reject_missing_collection_or_population_response(self):
        services = self.receipt["sources"].pop("services")
        with self.assertRaisesRegex(ValueError, "source set"):
            self.verify()
        self.receipt["sources"]["services"] = services
        self.receipt["sources"]["population"]["pages"].pop()
        with self.assertRaisesRegex(ValueError, "population"):
            self.verify()

    def test_snapshot_id_and_case_must_match(self):
        for field in ("snapshot", "case"):
            original = self.receipt[field]
            self.receipt[field] = "another"
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "requested snapshot"):
                self.verify()
            self.receipt[field] = original

    def test_reject_omitted_terminal_page_even_with_intact_files(self):
        self.units["pages"].pop()
        with self.assertRaisesRegex(ValueError, "inconsistent pagination"):
            self.verify()

    def test_reject_repeated_entry_and_inconsistent_pagination(self):
        first, second = self.units["pages"]
        self.units["pages"][1] = first
        with self.assertRaisesRegex(ValueError, "unexpected source entry"):
            self.verify()
        self.units["pages"][1] = {**second, "url": first["url"]}
        with self.assertRaisesRegex(ValueError, "broken pagination"):
            self.verify()
        self.units["pages"][1] = {**second, "records": 0}
        with self.assertRaisesRegex(ValueError, "page count mismatch"):
            self.verify()

    def test_reject_repeated_row_even_when_digest_matches(self):
        self.units["pages"][1].update(self.write_page("units-0002.json", {
            "count": 2, "next": None, "results": [{"id": 1}],
        }))
        with self.assertRaisesRegex(ValueError, "duplicate ID"):
            self.verify()

    def test_reject_inconsistent_totals_and_completion_flags(self):
        for field, value in (("duplicates", 1), ("obtained", 1), ("complete_pagination", False)):
            original = self.units[field]
            self.units[field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "inconsistent pagination"):
                self.verify()
            self.units[field] = original


class HarvestTests(unittest.TestCase):
    def test_duplicate_between_pages_is_rejected(self):
        pages = [(b"one", {"count": 2, "next": "https://api.hel.fi/page2", "results": [{"id": 1}]}, []), (b"two", {"count": 2, "next": None, "results": [{"id": 1}]}, [])]
        with tempfile.TemporaryDirectory() as tmp, patch.object(sources, "get_json", side_effect=pages):
            with self.assertRaisesRegex(ValueError, "duplicate ID"):
                sources.collect_pages("units", "https://api.hel.fi/page1", Path(tmp))

    def test_count_change_during_pagination_is_rejected(self):
        pages = [(b"one", {"count": 2, "next": "https://api.hel.fi/page2", "results": [{"id": 1}]}, []), (b"two", {"count": 3, "next": None, "results": [{"id": 2}]}, [])]
        with tempfile.TemporaryDirectory() as tmp, patch.object(sources, "get_json", side_effect=pages):
            with self.assertRaisesRegex(ValueError, "count changed"):
                sources.collect_pages("units", "https://api.hel.fi/page1", Path(tmp))

    def test_truncated_pagination_is_not_complete(self):
        page = (b"one", {"count": 2, "next": None, "results": [{"id": 1}]}, [])
        with tempfile.TemporaryDirectory() as tmp, patch.object(sources, "get_json", return_value=page):
            with self.assertRaisesRegex(ValueError, "expected 2 rows"):
                sources.collect_pages("units", "https://api.hel.fi/page1", Path(tmp))

    def test_unadmitted_network_target_is_rejected(self):
        for url in ("http://api.hel.fi/units", "https://example.org/data", "https://user:secret@api.hel.fi/data"):
            with self.assertRaisesRegex(ValueError, "outside the admitted HTTPS recipe"):
                sources.get_json(url)

    def test_snapshot_pointer_cannot_escape_workspace(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"URBAN_MCP_DATA": tmp}):
            sources.write_json(Path(tmp)/"active.json", {"snapshot": "../outside"})
            with self.assertRaisesRegex(ValueError, "Invalid snapshot identifier"):
                sources.active_folder()

    def test_failed_live_harvest_preserves_active_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"URBAN_MCP_DATA": tmp}), patch.object(sources, "collect_pages", side_effect=RuntimeError("source unavailable")):
            pointer=Path(tmp)/"active.json"
            sources.write_json(pointer, {"snapshot": "previous-good"})
            with self.assertRaisesRegex(RuntimeError, "source unavailable"):
                sources.harvest_live()
            self.assertEqual(json.loads(pointer.read_text())["snapshot"], "previous-good")
            receipt=next((Path(tmp)/"sources").glob("*/harvest.json"))
            self.assertFalse(json.loads(receipt.read_text())["complete"])

    def test_failed_final_receipt_check_preserves_active_snapshot(self):
        metadata = population_metadata()
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"URBAN_MCP_DATA": tmp}):
            pointer = Path(tmp) / "active.json"
            sources.write_json(pointer, {"snapshot": "previous-good"})
            with (patch.object(sources, "collect_pages", return_value=([], {"pages": []})),
                  patch.object(sources, "get_json", return_value=(b"{}", metadata, []))):
                with self.assertRaisesRegex(ValueError, "incomplete page list"):
                    sources.harvest_live()
            self.assertEqual(json.loads(pointer.read_bytes()), {"snapshot": "previous-good"})
            failed = json.loads(next(Path(tmp).glob("sources/*/harvest.json")).read_bytes())
            self.assertFalse(failed["complete"])
            self.assertIn("incomplete page list", failed["failed"][0]["message"])

    def test_invalid_snapshot_is_not_published_as_active(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);case=root/"case";case.mkdir();data=root/"data";data.mkdir()
            archive=data/"snapshot.zip"
            with zipfile.ZipFile(archive,"w") as z:
                z.writestr("harvest.json",json.dumps({"complete":False,"failed":["incomplete"],"sources":{}}))
            sources.write_json(case/"snapshot.lock.json",{"url":"https://github.com/polisplexity/urban-mcp/releases/download/test/snapshot.zip","snapshot":"new-invalid","bytes":archive.stat().st_size,"sha256":sources.digest(archive)})
            sources.write_json(data/"active.json",{"snapshot":"previous-good"})
            with patch.dict(os.environ,{"URBAN_MCP_DATA":str(data)}),patch.object(sources,"CASE",case):
                with self.assertRaisesRegex(ValueError,"acquisition failures"):
                    sources.harvest_snapshot()
            self.assertEqual(json.loads((data/"active.json").read_text())["snapshot"],"previous-good")


if __name__ == "__main__":
    unittest.main()
