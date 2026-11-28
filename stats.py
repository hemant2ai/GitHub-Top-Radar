"""Analytics summary for GitHub Top Radar."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

DEFAULT_JSON = Path(__file__).resolve().parent / "data" / "radar.json"


def compute_stats(data_path: Path = DEFAULT_JSON) -> dict[str, object]:
    payload = json.loads(data_path.read_text(encoding="utf-8"))
    repos = payload.get("repos", [])
    return {
        "total": len(repos),
        "by_topic": dict(Counter(str(r.get("topic")) for r in repos).most_common()),
        "by_region": dict(Counter(str(r.get("region")) for r in repos).most_common()),
        "by_tier": dict(Counter(str(r.get("tier")) for r in repos).most_common()),
        "top_languages": dict(Counter(str(r.get("language")) for r in repos).most_common(10)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Show GitHub Top Radar statistics.")
    parser.add_argument("--json", action="store_true", dest="json_output")
    args = parser.parse_args(argv)

    summary = compute_stats()
    if args.json_output:
        print(json.dumps(summary, indent=2))
        return 0

    print(f"\n=== GitHub Top Radar Stats ({summary['total']} repos) ===\n")
    for label, key in (("Tiers", "by_tier"), ("Topics", "by_topic"), ("Regions", "by_region"), ("Top Languages", "top_languages")):
        print(f"{label}:")
        for k, v in summary[key].items():  # type: ignore[union-attr]
            print(f"  {k:<24} {v}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
