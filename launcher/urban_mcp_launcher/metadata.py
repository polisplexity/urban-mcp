"""Version 1 project identity contract shared by creation and reopen."""
from datetime import datetime
import re

FIELDS = {"schema_version", "project_id", "name", "created_utc"}
ID_PATTERN = r"[0-9a-f]{32}"
UTC_PATTERN = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"


def valid_id(value):
    return type(value) is str and re.fullmatch(ID_PATTERN, value) is not None


def validate_metadata(record, expected_id):
    if type(record) is not dict or set(record) != FIELDS:
        raise ValueError("Unexpected project metadata fields.")
    if type(record["schema_version"]) is not int or record["schema_version"] != 1:
        raise ValueError("Unsupported project metadata version.")
    if not valid_id(expected_id) or not valid_id(record["project_id"]) or record["project_id"] != expected_id:
        raise ValueError("Project identity mismatch.")
    name = record["name"]
    if type(name) is not str or not 1 <= len(name) <= 80 or name != name.strip() or not name.isprintable():
        raise ValueError("Use 1 to 80 printable characters without surrounding whitespace.")
    timestamp = record["created_utc"]
    if type(timestamp) is not str or not re.fullmatch(UTC_PATTERN, timestamp):
        raise ValueError("Invalid UTC timestamp format.")
    try:
        datetime.fromisoformat(timestamp)
    except ValueError:
        raise ValueError("Invalid UTC date or time.") from None
    return record.copy()
