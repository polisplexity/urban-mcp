"""Reduce the recorded 3DBAG page to three CityJSONFeatures and their header."""
from hashlib import sha256
import json
from pathlib import Path
import sys

RAW = "7902690d683b8b98c188bed44265822c4bf850701dc9576650e9fafe6ad53913"
IDS = ("NL.IMBAG.Pand.0503100000002194", "NL.IMBAG.Pand.0503100000014163",
       "NL.IMBAG.Pand.0503100000014167")


def extract(raw):
    if sha256(raw).hexdigest() != RAW:
        raise ValueError("Review changed 3DBAG page")
    page = json.loads(raw)
    features = {f["id"]: f for f in page["features"]}
    lines = [page["metadata"]]
    for key in IDS:
        item = features[key]
        parent = item["CityObjects"][key]
        parent["attributes"] = {k: v for k, v in parent["attributes"].items()
                                if k.startswith(("b3_volume_lod", "b3_val3dity_lod"))
                                or k in ("b3_pw_bron", "b3_pw_datum")}
        lines.append(item)
    return "".join(json.dumps(line, sort_keys=True, separators=(",", ":")) + "\n" for line in lines)


if __name__ == "__main__":
    sys.stdout.buffer.write(extract(Path(sys.argv[1]).read_bytes()).encode("ascii"))
