"""Compare protocol coverage and annual numerical results across solver hosts."""
import json
from pathlib import Path
import sys

from .engine import require

RECEIPT = Path(__file__).resolve().parents[1] / "cases/building-energy/evidence/stdio.json"


def review(actual, expected):
    for key in ("engine", "weather_sha256", "mcp_sdk", "protocol", "native_matches",
                "calls_including_rejections", "expected_rejections", "recovery",
                "monthly_peak_days_compared", "hours_each"):
        require(actual[key] == expected[key], f"Changed {key}")
    for a, b in zip(actual["simulations"], expected["simulations"], strict=True):
        for key in ("weekday_percent", "model_sha256", "lighting_hours_changed"):
            require(a[key] == b[key], f"Changed {key}")
        for meter, value in b["scenario"].items():
            require(abs(a["scenario"][meter] - value) <= 0.1, f"Changed annual {meter}")
        for key in ("month", "day", "hour_end"):
            require(a["scenario_peak"][key] == b["scenario_peak"][key], f"Changed peak {key}")
        require(abs(a["scenario_peak"]["hourly_average_kw"] -
                    b["scenario_peak"]["hourly_average_kw"]) <= 0.01, "Changed peak demand")
        print(a["weekday_percent"], "percent, native warning count", a["native_warnings"],
              "recorded", b["native_warnings"])


if __name__ == "__main__":
    review(json.loads(Path(sys.argv[1]).read_bytes()), json.loads(RECEIPT.read_bytes()))
