"""Consultation response modes. Avoid person-level conclusions from survey counts."""
import csv
from fractions import Fraction
from functools import lru_cache
import hashlib
import io
from pathlib import Path

from .prepare import FIELDS

FILE = Path(__file__).resolve().parents[1] / "cases/participation/surveys.csv"
DIGEST = "19b4e66d402319aa7968376c255af5c0061d6732119066324c093c64b691efa4"
SOURCE = dict(source="https://datos.madrid.es/dataset/205908-0-consultas-ciudadanas",
              credit="Ayuntamiento de Madrid. Selected consultation totals, normalized dates "
                     "and corrected the Centro mobile channel per publisher note.",
              license="https://creativecommons.org/licenses/by/4.0/", snapshot=DIGEST,
              scope="Survey responses only. No population denominator, unique respondent count, "
                    "preference, individual consent or representativeness established.")


def percent(ratio):
    return float(round(ratio * 100, 3)) if ratio is not None else None


def parse(raw):
    data = raw.replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("Madrid survey extract digest mismatch")
    rows = csv.DictReader(io.StringIO(data.decode("utf-8")), strict=True)
    if tuple(rows.fieldnames) != FIELDS:
        raise ValueError("Unexpected survey fields")
    records = {}
    for row in rows:
        key = row["month"]
        if key in records or not row["label"] or None in row:
            raise ValueError("Invalid consultation key")
        for field in FIELDS[2:]:
            row[field] = int(row[field]) if row[field] else None
        values = [row[k] for k in FIELDS[3:] if row[k] is not None]
        if not values or min(values) < 0 or sum(values) != row["responses"] or not row["responses"]:
            raise ValueError("Survey count reconciliation failed")
        if row["mobile"] is not None:
            row["excluded"] = "mobile_in_source_online_column"
        elif row["online"] is None or row["in_person"] is None:
            row["excluded"] = "channel_not_reported"
        else:
            row["excluded"] = None
        row["online_percent"] = percent(ratio(row))
        records[key] = row
    if len(records) != 19:
        raise ValueError("Unexpected consultation count")
    return records


def ratio(row):
    return None if row["excluded"] else Fraction(row["online"], row["responses"])


@lru_cache(maxsize=1)
def reference():
    return parse(FILE.read_bytes())


def channels(first_year=2004, last_year=2013):
    if type(first_year) is not int or type(last_year) is not int or not 2004 <= first_year <= last_year <= 2013:
        raise ValueError("Choose an inclusive year range within 2004 to 2013")
    rows = [r for month, r in reference().items() if first_year <= int(month[:4]) <= last_year]
    paired = [r for r in rows if not r["excluded"]]
    total = sum(r["responses"] for r in rows)
    covered = sum(r["responses"] for r in paired)
    online = sum(r["online"] for r in paired)
    return dict(SOURCE, first_year=first_year, last_year=last_year,
                consultations=len(rows), comparable_consultations=len(paired),
                responses=total, comparable_responses=covered, excluded_responses=total - covered,
                response_coverage_percent=percent(Fraction(covered, total)) if total else None,
                online_comparable=online if paired else None,
                in_person_comparable=covered - online if paired else None,
                pooled_online_percent=percent(Fraction(online, covered)) if covered else None,
                mean_consultation_percent=percent(sum(map(ratio, paired)) / len(paired)) if paired else None,
                years_without_records=[y for y in range(first_year, last_year + 1)
                                       if not any(r["month"].startswith(str(y)) for r in rows)],
                rows=rows)


def compare(left, right):
    lookup = reference()
    if left not in lookup or right not in lookup or left == right:
        raise ValueError("Use two different YYYY-MM labels listed by consultation_channels")
    a, b = lookup[left], lookup[right]
    eligible = not (a["excluded"] or b["excluded"])
    return dict(SOURCE, left=a, right=b, comparable=eligible,
                right_minus_left_pp=percent(ratio(b) - ratio(a)) if eligible else None,
                interpretation="Difference in online share in percentage points. "
                               "Dates, district labels, recruitment and access may differ.")


def audit(responses, online, in_person, other, invited=None, unique_respondents=None):
    values = [responses, online, in_person, other]
    if any(type(x) is not int or not 0 <= x <= 1000000000 for x in values):
        raise ValueError("Use integer response counts from 0 to one billion")
    unclassified = responses - online - in_person - other
    if unclassified < 0:
        raise ValueError("Channel counts exceed responses")
    if (invited is None) != (unique_respondents is None):
        raise ValueError("Provide both invitation counts or omit both")
    reach = None
    if invited is not None:
        if (type(invited) is not int or type(unique_respondents) is not int
                or not 1 <= invited <= 1000000000 or not 0 <= unique_respondents <= min(invited, responses)
                or (responses > 0 and unique_respondents == 0)):
            raise ValueError("Inconsistent counts for a closed invitation group")
        reach = percent(Fraction(unique_respondents, invited))

    def share(n):
        return percent(Fraction(n, responses)) if responses else None

    return dict(source="operator supplied aggregate counts", responses=responses, online=online,
                in_person=in_person, other=other, unclassified=unclassified,
                channel_coverage_percent=share(responses - unclassified),
                online_percent=None if unclassified else share(online),
                online_lower_percent=share(online), online_upper_percent=share(online + unclassified),
                invited=invited, unique_respondents=unique_respondents, invitation_response_percent=reach,
                scope="Bounds allocate unknown modes to non-online or online. No sampling uncertainty estimate. "
                      "Invitation counts require one closed group and deduplicated people. "
                      "No inference of consent, preference or representativeness.")
