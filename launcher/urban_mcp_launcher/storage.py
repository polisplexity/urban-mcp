"""Local storage checks for an operator-controlled project root."""
import json
import stat


def directory(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Expected an ordinary project directory.")
    return path


def unique_fields(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("Repeated project metadata field.")
    return record


def read_bytes(path, limit):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Expected a bounded, unlinked project file.")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) != info.st_size:
        raise ValueError("Project file size changed.")
    return data


def read_record(path, limit):
    return json.loads(read_bytes(path, limit).decode("utf-8"), object_pairs_hook=unique_fields)
