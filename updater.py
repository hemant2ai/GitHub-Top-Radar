"""Update Repos.csv, data/radar.json, data/owner_regions.json, and README.md leaderboards."""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from sync_radar import sync_radar

ROOT = Path(__file__).resolve().parent
CSV_PATH = ROOT / "Repos.csv"
JSON_PATH = ROOT / "data" / "radar.json"
OWNER_REGIONS_PATH = ROOT / "data" / "owner_regions.json"
NOMINATIONS_PATH = ROOT / "nominations.json"
README_PATH = ROOT / "README.md"

CSV_FIELDS = [
    "Rank",
    "Rank Change",
    "Repository",
    "Topic",
    "Region",
    "Language",
    "Stars",
    "Forks",
    "Velocity (Stars/Day)",
    "Radar Score",
    "Tier",
    "Community Pick",
    "Updated At",
    "URL",
    "Description",
]

STATS_START = "<!-- RADAR_STATS:START -->"
STATS_END = "<!-- RADAR_STATS:END -->"
GLOBAL_START = "<!-- RADAR_GLOBAL:START -->"
GLOBAL_END = "<!-- RADAR_GLOBAL:END -->"
RISING_START = "<!-- RADAR_RISING:START -->"
RISING_END = "<!-- RADAR_RISING:END -->"


def _replace_block(text: str, start: str, end: str, body: str) -> str:
    pattern = re.compile(rf"{re.escape(start)}.*?{re.escape(end)}", re.DOTALL)
    return pattern.sub(f"{start}\n{body}\n{end}", text, count=1) if pattern.search(text) else text


def _esc(val: str) -> str:
    return val.replace("|", "\\|").replace("\n", " ").strip()


def load_previous_ranks(json_path: Path = JSON_PATH) -> dict[str, int]:
    """Return mapping of ``full_name.lower() -> previous_rank`` from existing radar.json."""
    if not json_path.exists():
        return {}
    try:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        return {
            str(r["full_name"]).strip().lower(): int(r["rank"])
            for r in payload.get("repos", [])
            if isinstance(r, dict) and r.get("full_name") and r.get("rank")
        }
    except (OSError, json.JSONDecodeError, ValueError, TypeError):
        return {}


def apply_rank_deltas(repos: list[dict[str, object]], previous_ranks: dict[str, int]) -> list[dict[str, object]]:
    """Annotate each repo with ``rank_delta`` (int | None) and ``is_new_entry`` (bool)."""
    has_history = bool(previous_ranks)
    for r in repos:
        key = str(r.get("full_name") or "").strip().lower()
        current_rank = int(r.get("rank") or 0)
        if not has_history:
            r["rank_delta"] = 0
            r["is_new_entry"] = False
        elif key in previous_ranks:
            r["rank_delta"] = previous_ranks[key] - current_rank
            r["is_new_entry"] = False
        else:
            r["rank_delta"] = None
            r["is_new_entry"] = True
    return repos


def format_rank_change(repo: dict[str, object]) -> str:
    if repo.get("is_new_entry"):
        return "NEW"
    delta = repo.get("rank_delta")
    if isinstance(delta, int):
        if delta > 0:
            return f"+{delta}"
        if delta < 0:
            return str(delta)
    return "—"


def write_csv(repos: list[dict[str, object]], csv_path: Path = CSV_PATH) -> None:
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for r in repos:
            writer.writerow(
                {
                    "Rank": r["rank"],
                    "Rank Change": format_rank_change(r),
                    "Repository": r["full_name"],
                    "Topic": r["topic"],
                    "Region": r["region"],
                    "Language": r["language"],
                    "Stars": r["stars"],
                    "Forks": r["forks"],
                    "Velocity (Stars/Day)": r["velocity"],
                    "Radar Score": r["radar_score"],
                    "Tier": r["tier"],
                    "Community Pick": "Yes" if r["community_pick"] else "No",
                    "Updated At": r["pushed_at"],
                    "URL": r["url"],
                    "Description": r["description"],
                }
            )


def _format_table(repos: list[dict[str, object]]) -> str:
    lines = [
        "| # | Move | Repository | Topic | Region | Stars | Velocity | Radar Score | Tier |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for idx, r in enumerate(repos, start=1):
        chg = format_rank_change(r)
        if chg == "NEW":
            move = "`NEW`"
        elif chg.startswith("+"):
            move = f"▲ {chg}"
        elif chg.startswith("-"):
            move = f"▼ {chg}"
        else:
            move = "—"
        lines.append(
            f"| {idx} | {move} | [{_esc(str(r['full_name']))}]({r['url']}) | {_esc(str(r['topic']))} | "
            f"{_esc(str(r['region']))} | {int(r['stars']):,} | "
            f"{r['velocity']}/day | **{r['radar_score']}** | `{r['tier']}` |"
        )
    return "\n".join(lines)


def update_readme(repos: list[dict[str, object]], readme_path: Path = README_PATH) -> None:
    if not readme_path.exists():
        return
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    by_topic = Counter(str(r["topic"]) for r in repos)
    by_region = Counter(str(r["region"]) for r in repos)
    rising = sorted(repos, key=lambda r: (float(r["velocity"]), int(r["stars"])), reverse=True)[:10]

    stats_md = (
        f"- **Last Synced:** {today} (UTC)\n"
        f"- **Tracked Top Repositories:** {len(repos)}\n"
        f"- **Regions Covered:** " + ", ".join(f"{k} (`{v}`)" for k, v in by_region.most_common()) + "\n"
        f"- **Top Topics:** " + ", ".join(f"{k} (`{v}`)" for k, v in by_topic.most_common(6))
    )

    content = readme_path.read_text(encoding="utf-8")
    content = _replace_block(content, STATS_START, STATS_END, stats_md)
    content = _replace_block(content, GLOBAL_START, GLOBAL_END, _format_table(repos[:15]))
    content = _replace_block(content, RISING_START, RISING_END, _format_table(rising))
    readme_path.write_text(content, encoding="utf-8")


def run_update(*, sleep_sec: float = 0.8, preserve_on_empty: bool = True) -> dict[str, object]:
    previous_ranks = load_previous_ranks(JSON_PATH)
    repos, owner_regions, warnings = sync_radar(
        nominations_path=NOMINATIONS_PATH,
        owner_regions_path=OWNER_REGIONS_PATH,
        sleep_sec=sleep_sec,
    )
    if not repos and preserve_on_empty and JSON_PATH.exists():
        existing = json.loads(JSON_PATH.read_text(encoding="utf-8"))
        repos = existing.get("repos", [])

    apply_rank_deltas(repos, previous_ranks)

    OWNER_REGIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
    OWNER_REGIONS_PATH.write_text(json.dumps(owner_regions, indent=2, sort_keys=True), encoding="utf-8")

    write_csv(repos, CSV_PATH)
    JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "as_of_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "total": len(repos),
        "repos": repos,
    }
    JSON_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    update_readme(repos, README_PATH)

    return {
        "total": len(repos),
        "warnings": warnings,
        "by_tier": dict(Counter(str(r["tier"]) for r in repos)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync live top GitHub repositories and update leaderboards.")
    parser.add_argument("--fast", action="store_true", help="Minimal delay between API requests.")
    args = parser.parse_args(argv)

    summary = run_update(sleep_sec=0.2 if args.fast else 0.8)
    print(f"Synced {summary['total']} top GitHub repositories.")
    print(f"Tiers: {summary['by_tier']}")
    for w in summary["warnings"]:
        print(f"Warning: {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
