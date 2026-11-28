"""CLI to query and rank top GitHub repositories from data/radar.json."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

DEFAULT_JSON = Path(__file__).resolve().parent / "data" / "radar.json"


def filter_repos(
    repos: list[dict[str, object]],
    *,
    keyword: str | None = None,
    topic: str | None = None,
    region: str | None = None,
    language: str | None = None,
    tier: str | None = None,
) -> list[dict[str, object]]:
    out = repos
    if topic:
        t = topic.strip().lower()
        out = [r for r in out if t in str(r.get("topic", "")).lower()]
    if region:
        reg = region.strip().lower()
        out = [r for r in out if reg in str(r.get("region", "")).lower()]
    if language:
        lang = language.strip().lower()
        out = [r for r in out if lang == str(r.get("language", "")).lower()]
    if tier:
        tr = tier.strip().lower()
        out = [r for r in out if tr in str(r.get("tier", "")).lower()]
    if keyword:
        q = keyword.strip().lower()
        out = [
            r
            for r in out
            if q in str(r.get("full_name", "")).lower()
            or q in str(r.get("description", "")).lower()
            or any(q in str(tag).lower() for tag in (r.get("topics") or []))  # type: ignore[union-attr]
        ]
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Search & rank repositories in GitHub Top Radar.")
    parser.add_argument("--data", type=Path, default=DEFAULT_JSON)
    parser.add_argument("-k", "--keyword")
    parser.add_argument("-t", "--topic")
    parser.add_argument("-r", "--region")
    parser.add_argument("-l", "--language")
    parser.add_argument("--tier")
    parser.add_argument("--sort", choices=["score", "stars", "velocity"], default="score")
    parser.add_argument("--limit", type=int, default=15)
    parser.add_argument("--json", action="store_true", dest="json_output")
    args = parser.parse_args(argv)

    payload = json.loads(args.data.read_text(encoding="utf-8"))
    results = filter_repos(
        payload.get("repos", []),
        keyword=args.keyword,
        topic=args.topic,
        region=args.region,
        language=args.language,
        tier=args.tier,
    )
    key_map = {"score": "radar_score", "stars": "stars", "velocity": "velocity"}
    sort_field = key_map[args.sort]
    results = sorted(results, key=lambda r: float(r.get(sort_field) or 0), reverse=True)[: args.limit]

    if args.json_output:
        print(json.dumps(results, indent=2))
        return 0

    print(f"\nTop {len(results)} GitHub repositories:\n")
    for idx, r in enumerate(results, start=1):
        print(
            f"{idx:>2}. {r['full_name']} [{r['topic']} | {r['region']} | {r['tier']}] "
            f"— ★ {int(r['stars']):,} | {r['velocity']}/day | Score {r['radar_score']}"
        )
        print(f"    {r['url']}")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
