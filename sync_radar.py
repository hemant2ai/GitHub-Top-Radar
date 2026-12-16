"""Sync live top GitHub repositories across global, topic, rising, and regional feeds."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ranker import (
    classify_tier,
    compute_creator_score,
    compute_radar_score,
    infer_region_from_location,
    infer_topic,
)

USER_AGENT = "GitHub-Top-Radar/1.0 (+https://github.com/hemant2ai/GitHub-Top-Radar)"

SEARCH_QUERIES: tuple[tuple[str, str, int], ...] = (
    ("Global", "stars:>50000", 35),
    ("AI & LLMs", "topic:llm stars:>2000", 30),
    ("Rising 2026", "created:>2026-01-01 stars:>1000", 35),
    ("Python & Data", "language:python stars:>15000", 25),
    ("Web & Full-Stack", "language:typescript stars:>20000", 25),
    ("Systems & Rust", "language:rust stars:>15000", 25),
    ("Security", "topic:security stars:>6000", 20),
    ("Hidden Gems", "stars:2000..15000 pushed:>2026-10-01", 25),
    ("Breakout AI (<2.5k)", "topic:ai stars:80..2500 pushed:>2026-11-01", 25),
    ("New Rockets (<2k)", "created:>2026-10-01 stars:50..2000", 25),
)


def _github_headers() -> dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github+json",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _fetch_json(url: str, timeout: int = 12) -> Any:
    req = urllib.request.Request(url, headers=_github_headers())
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def normalize_repo_item(
    item: dict[str, Any],
    *,
    owner_regions: dict[str, str],
    forced_region: str = "",
    forced_topic: str = "",
    community_pick: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    full_name = str(item.get("full_name") or "").strip()
    owner_obj = item.get("owner") or {}
    owner = str(owner_obj.get("login") or (full_name.split("/")[0] if "/" in full_name else "")).strip()
    description = str(item.get("description") or "").strip()
    language = str(item.get("language") or "Multi").strip()
    topics = [str(t) for t in (item.get("topics") or [])[:6]]
    stars = int(item.get("stargazers_count") or 0)
    forks = int(item.get("forks_count") or 0)
    open_issues = int(item.get("open_issues_count") or 0)
    created_at = str(item.get("created_at") or "")
    pushed_at = str(item.get("pushed_at") or "")
    license_obj = item.get("license") or {}
    license_name = str(license_obj.get("spdx_id") or "Other") if isinstance(license_obj, dict) else "Other"
    if license_name in {"NOASSERTION", ""}:
        license_name = "Other"

    radar_score, velocity = compute_radar_score(
        stars=stars,
        forks=forks,
        created_at=created_at,
        pushed_at=pushed_at,
        now=now,
    )
    creator_score = compute_creator_score(
        stars=stars,
        forks=forks,
        created_at=created_at,
        pushed_at=pushed_at,
        now=now,
    )
    tier = classify_tier(
        stars=stars,
        velocity=velocity,
        created_at=created_at,
        pushed_at=pushed_at,
        now=now,
    )
    topic = forced_topic or infer_topic(full_name, description, language, topics)
    region = forced_region or owner_regions.get(owner.lower(), "Global")

    return {
        "rank": 0,
        "full_name": full_name,
        "owner": owner,
        "url": str(item.get("html_url") or f"https://github.com/{full_name}"),
        "description": description[:220],
        "topic": topic,
        "region": region,
        "language": language,
        "stars": stars,
        "forks": forks,
        "open_issues": open_issues,
        "velocity": velocity,
        "radar_score": radar_score,
        "creator_score": creator_score,
        "tier": tier,
        "license": license_name,
        "topics": topics,
        "created_at": created_at[:10],
        "pushed_at": pushed_at[:10],
        "community_pick": community_pick,
    }


def resolve_owner_region(owner: str, owner_regions: dict[str, str], fetch_fn: Any = _fetch_json) -> str:
    key = owner.strip().lower()
    if not key:
        return "Global"
    if key in owner_regions:
        return owner_regions[key]
    # Only query user profiles automatically when authenticated to avoid unauthenticated rate limits.
    if not (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")):
        return "Global"
    try:
        profile = fetch_fn(f"https://api.github.com/users/{urllib.parse.quote(owner)}")
        region = infer_region_from_location(profile.get("location"))
        owner_regions[key] = region
        return region
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError):
        return "Global"


def sync_radar(
    *,
    nominations_path: Path,
    owner_regions_path: Path,
    fetch_fn: Any = _fetch_json,
    sleep_sec: float = 0.8,
) -> tuple[list[dict[str, Any]], dict[str, str], list[str]]:
    """Fetch top & rising GitHub repos plus community nominations and rank them."""
    owner_regions: dict[str, str] = {}
    if owner_regions_path.exists():
        raw_regions = json.loads(owner_regions_path.read_text(encoding="utf-8"))
        if isinstance(raw_regions, dict):
            owner_regions = {str(k).lower(): str(v) for k, v in raw_regions.items()}

    nominations: list[dict[str, str]] = []
    if nominations_path.exists():
        loaded = json.loads(nominations_path.read_text(encoding="utf-8"))
        if isinstance(loaded, list):
            nominations = loaded

    by_name: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    now = datetime.now(timezone.utc)

    for label, query, per_page in SEARCH_QUERIES:
        encoded = urllib.parse.quote(query, safe="")
        url = f"https://api.github.com/search/repositories?q={encoded}&sort=stars&order=desc&per_page={per_page}"
        try:
            payload = fetch_fn(url)
            for item in payload.get("items", []):
                full_name = str(item.get("full_name") or "").strip()
                if not full_name:
                    continue
                owner = str((item.get("owner") or {}).get("login") or "")
                region = resolve_owner_region(owner, owner_regions, fetch_fn=fetch_fn)
                normalized = normalize_repo_item(item, owner_regions=owner_regions, forced_region=region, now=now)
                by_name[full_name.lower()] = normalized
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
            warnings.append(f"Search ({label}): {exc}")
        if sleep_sec > 0:
            time.sleep(sleep_sec)

    # Merge & refresh community-nominated / regional showcase repos
    for idx, nom in enumerate(nominations):
        slug = str(nom.get("repo") or "").strip()
        if "/" not in slug:
            continue
        key = slug.lower()
        forced_region = str(nom.get("region") or "")
        forced_topic = str(nom.get("topic") or "")
        if key in by_name:
            if forced_region:
                by_name[key]["region"] = forced_region
            if forced_topic:
                by_name[key]["topic"] = forced_topic
            by_name[key]["community_pick"] = True
            continue
        # Fetch directly only for nominated entries missing from search results (respecting unauth cap)
        if idx >= 8 and not (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")):
            continue
        try:
            item = fetch_fn(f"https://api.github.com/repos/{slug}")
            normalized = normalize_repo_item(
                item,
                owner_regions=owner_regions,
                forced_region=forced_region,
                forced_topic=forced_topic,
                community_pick=True,
                now=now,
            )
            by_name[key] = normalized
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
            warnings.append(f"Nomination ({slug}): {exc}")

    ranked = sorted(
        by_name.values(),
        key=lambda r: (r["radar_score"], r["stars"], r["velocity"]),
        reverse=True,
    )
    for pos, repo in enumerate(ranked, start=1):
        repo["rank"] = pos

    return ranked, owner_regions, warnings
