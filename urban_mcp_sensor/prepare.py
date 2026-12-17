"""Verify the two downloaded API documents before projecting a compact table."""
import csv
import hashlib
import io
import json
from pathlib import Path
import sys

STREAM_SHA = "1a5cc868bf4661885f33458c924eef477416b350005b166b8dc232b5ccef3474"
PAGE_SHA = "a1a1da641db43452f144e5a66361ed831ce3d8635664e4ecb69f7a152d9e7458"
COLUMNS = ("@iot.id", "phenomenonTime", "resultTime", "result")
IDENTITY = dict(stream=26417, thing=12144, station="0006910", sensor=5669, property_id=5671)


def validate(stream, page):
    identity = dict(stream=stream["@iot.id"], thing=stream["Thing"]["@iot.id"],
                    station=stream["Thing"]["properties"]["assetID"],
                    sensor=stream["Sensor"]["@iot.id"],
                    property_id=stream["ObservedProperty"]["@iot.id"])
    props = stream["properties"]
    if (identity != IDENTITY or props["layerName"] != "Anzahl_Fahrraeder_Zaehlstelle_15-Min"
            or props["serviceName"] != "HH_STA_Verkehrsdaten_Rad_Infrarotdetektoren"
            or stream["unitOfMeasurement"]["name"] != "Anzahl"
            or stream["observationType"] != "http://www.opengis.net/def/ogc-om/OM_CountObservation"
            or props["aggregationMethod"] != "count" or props["resultNature"] != "processed"):
        raise ValueError("Unexpected station, sensor, property or unit")
    if "@iot.nextLink" in page or page["@iot.count"] != len(page["value"]):
        raise ValueError("Incomplete observation page")
    if any(set(r) != set(COLUMNS) for r in page["value"]):
        raise ValueError("Review changed fields or quality metadata")


def extract(stream_bytes, page_bytes):
    for raw, expected in ((stream_bytes, STREAM_SHA), (page_bytes, PAGE_SHA)):
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Source revision changed. Review rights, coverage, schema and values.")
    stream, page = json.loads(stream_bytes), json.loads(page_bytes)
    validate(stream, page)
    text = io.StringIO()
    writer = csv.DictWriter(text, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(page["value"])
    return text.getvalue().encode("ascii")


if __name__ == "__main__":
    stream_file, page_file, output = map(Path, sys.argv[1:])
    table = extract(stream_file.read_bytes(), page_file.read_bytes())
    with output.open("xb") as dest:
        dest.write(table)
    print(hashlib.sha256(table).hexdigest())
