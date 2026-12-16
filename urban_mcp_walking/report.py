"""Plain Markdown walking evidence, with one row per mapped origin."""
from collections import defaultdict
import html
import re
import unicodedata


def _text(value):
    # Keep names, tags and IDs from the input in a single table cell.
    clean = html.escape(" ".join(str(value).split()), quote=False)
    return re.sub(r"([\\|`*_\[\]])", r"\\\1", clean)


def _metres(value):
    if value is None:
        return "—"
    return f"{value:.2f}" if abs(value) >= 0.005 else "0.00"


def repeated_names(rows):
    """Flag exact normalized name matches for review. They do not establish shared identity."""
    groups = defaultdict(list)
    for row in rows:
        key = " ".join(unicodedata.normalize("NFC", row["origin_name"]).casefold().split())
        if key and key != "unnamed mapped object":
            groups[key].append(row)
    return [groups[k] for k in sorted(groups) if len(groups[k]) > 1]


def _effects(change):
    schools = change["schools"]
    before = sum(r["within_before"] for r in schools)
    after = sum(r["within_after"] for r in schools)
    switches = sum(r["destination_changed"] and r["status_before"] == r["status_after"] == "routed"
                   for r in schools)
    detours = sum(r["extra_distance_m"] is not None and r["extra_distance_m"] > 1e-6 for r in schools)
    return [
        "## Change from the open network",
        "",
        f"**{before} of {len(schools)} → {after} of {len(schools)}** within the distance limit. "
        "The open network was solved again with the same inputs, connector rules, speed and distance limit.",
        "",
        "| Effect | School objects |", "| --- | ---: |",
        f"| Affected | {change['affected_count']} |",
        f"| Longer route | {detours} |",
        f"| Different library reached | {switches} |",
        f"| Route lost | {len(change['newly_unreachable_origin_ids'])} |",
        f"| Still routed but now beyond the limit | {len(change['crossed_threshold_origin_ids'])} |",
        f"| Coverage lost, including previously covered objects that lost a route | {len(change['left_threshold_coverage_origin_ids'])} |",
        "",
        "Effects can overlap. A lost route has no new destination or measurable detour. "
        "Only losses from inside the limit reduce coverage.",
    ]


def _ledger(rows, change, unknown):
    def library(key):
        if key is None:
            return "—"
        return _text(key) + (" ?" if key in unknown else "")

    lines = [
        "## School records", "",
        "Distances include the two straight connectors. Values are rounded to 0.01 m for display. "
        "Coverage uses unrounded distances. A dash means no value. A question mark flags unknown library access.", "",
    ]
    if change is None:
        lines.extend(["| School ID | Library ID | Total (m) | Status |", "| --- | --- | ---: | --- |"])
        for row in rows:
            state = row["status"].replace("_", " ")
            if state == "routed":
                state = "within" if row["within_threshold"] else "outside"
            lines.append(f"| {_text(row['origin_id'])} | {library(row['destination_id'])} | {_metres(row['total_m'])} | {state} |")
    else:
        lines.extend(["| School ID | Before (m) | After (m) | Extra (m) | Library before | Library after | Status |",
                      "| --- | ---: | ---: | ---: | --- | --- | --- |"])
        for row in sorted(change["schools"], key=lambda r: (not r["affected"], r["origin_id"])):
            transition = row["threshold_transition"].replace("_to_", " → ").replace("_", " ")
            lines.append(f"| {_text(row['origin_id'])} | {_metres(row['total_m_before'])} | {_metres(row['total_m_after'])} "
                         f"| {_metres(row['extra_distance_m'])} | {library(row['destination_id_before'])} "
                         f"| {library(row['destination_id_after'])} | {transition} |")
    return lines


def markdown(name, summary, rows, destinations, scenario, links, change):
    source = summary["source"]
    unknown = {d["feature_id"] for d in destinations if d["access"] == "unknown"}
    if len(unknown) != summary["quality"]["unknown_library_access"]:
        raise ValueError("Library access counts differ from the prepared destinations")
    lines = [f"# {_text(name)} · Walking from schools to libraries", "", scenario, ""]
    if "kind" in summary:
        lines.extend([f"**{summary['kind']}** · {summary['case']} · No municipal qualification.", ""])
    if links:
        lines.extend(["Closed links in both directions, including all parallel edges · " + ", ".join(links), ""])
    lines.extend([
        f"**{summary['within_threshold']} of {len(rows)}** mapped school objects within {summary['threshold_m']:g} m. "
        "The denominator includes every school object in the study core, including those without a usable route.", "",
        "| Current result | School objects |", "| --- | ---: |",
        f"| Within the limit | {summary['within_threshold']} |",
        f"| Routed beyond the limit | {summary['outside_threshold']} |",
        f"| Unreachable on this network | {summary['unreachable']} |",
        f"| Connector rejected | {summary['snap_rejected']} |", "",
    ])
    if change is not None:
        lines.extend([*_effects(change), ""])
    lines.extend([
        "## Checks before a decision", "",
        f"**Unknown public access** · {len(unknown)} of {len(destinations)} eligible library objects. "
        "Eligibility does not establish public admission. Check hours, entrances, crossings and barriers. "
        "This run includes no independent field verification.", "",
    ])
    groups = repeated_names(rows)
    if groups:
        lines.extend(["Possible duplicate school records share a name. Check campus identities before combining objects. "
                      "Every ID remains in the denominator.", ""])
        for group in groups:
            ids = ", ".join(_text(r["origin_id"]) for r in group)
            lines.append(f"- {_text(group[0]['origin_name'])} · {ids}")
    else:
        lines.append("No repeated school names were found among named objects. Different names can still refer to one campus.")
    lines.extend(["", *_ledger(rows, change, unknown), "",
                  "Match the school ID to `origin_id` in `accessibility.csv` and `routes.geojson`. "
                  "Only routed schools have a route geometry. See `summary.json` for input identity and connector counts.", "",
                  "## Scope and sources", ""])
    lines.extend("- " + _text(limit) for limit in summary["limits"])
    lines.extend(["", _text(source["attribution"]), "",
                  f"Data license · {_text(source['license'])} ({_text(source['license_url'])})", "",
                  f"Manifest SHA-256 · {source['manifest_sha256']}", ""])
    return "\n".join(lines)
