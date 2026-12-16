"""Scoring, tier classification, and topic/region mapping for GitHub-Top-Radar."""

from __future__ import annotations

import math
from datetime import datetime, timezone

TOPIC_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("AI & LLMs", ("ai", "llm", "agent", "agents", "rag", "langchain", "openai", "gpt", "machine-learning", "deep-learning", "mcp", "transformer")),
    ("Python & Data", ("python", "data", "pandas", "fastapi", "django", "jupyter", "analytics", "etl", "sql")),
    ("Web & Full-Stack", ("react", "nextjs", "typescript", "javascript", "frontend", "vue", "svelte", "tailwind", "css", "web")),
    ("DevOps & Cloud", ("docker", "kubernetes", "devops", "cloud", "terraform", "ci-cd", "linux", "monitoring", "self-hosted")),
    ("Cybersecurity", ("security", "pentest", "cybersecurity", "infosec", "vulnerability", "ctf", "privacy", "osint")),
    ("Systems & Rust", ("rust", "go", "golang", "c++", "zig", "compiler", "database", "kernel", "cli")),
    ("Learning & Interviews", ("interview", "roadmap", "tutorial", "book", "awesome", "free", "learning", "course", "guide")),
)

REGION_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("India", ("india", "bengaluru", "bangalore", "mumbai", "delhi", "hyderabad", "pune", "chennai", "noida", "gurgaon")),
    ("USA", ("united states", "usa", "u.s.", "san francisco", "new york", "seattle", "austin", "boston", "california", "texas", "wa", ", ca", ", ny")),
    ("Europe", ("europe", "germany", "berlin", "munich", "uk", "london", "france", "paris", "netherlands", "amsterdam", "spain", "sweden", "switzerland", "poland", "norway", "denmark", "austria")),
    ("APAC", ("singapore", "japan", "tokyo", "korea", "seoul", "china", "beijing", "shanghai", "australia", "sydney", "taiwan")),
    ("Americas", ("canada", "toronto", "vancouver", "brazil", "mexico", "argentina")),
)


def parse_utc_date(iso_str: str | None) -> datetime | None:
    if not iso_str:
        return None
    try:
        cleaned = iso_str.strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def compute_radar_score(
    *,
    stars: int,
    forks: int,
    created_at: str | None,
    pushed_at: str | None,
    now: datetime | None = None,
) -> tuple[float, float]:
    """Compute ``(radar_score_0_to_100, stars_per_day_velocity)``."""
    ref = now or datetime.now(timezone.utc)
    created_dt = parse_utc_date(created_at)
    pushed_dt = parse_utc_date(pushed_at)

    age_days = max(1.0, (ref - created_dt).total_seconds() / 86400.0) if created_dt else 365.0
    velocity = round(stars / age_days, 2)

    star_score = min(45.0, (math.log10(max(stars, 1)) / 5.8) * 45.0)
    velocity_score = min(25.0, (math.log10(max(velocity * 10.0, 1.0)) / 3.5) * 25.0)
    fork_score = min(15.0, (math.log10(max(forks, 1)) / 4.8) * 15.0)

    freshness_score = 0.0
    if pushed_dt:
        days_since_push = max(0.0, (ref - pushed_dt).total_seconds() / 86400.0)
        if days_since_push <= 7:
            freshness_score = 15.0
        elif days_since_push <= 30:
            freshness_score = 12.0
        elif days_since_push <= 90:
            freshness_score = 8.0
        elif days_since_push <= 180:
            freshness_score = 4.0

    total = round(min(100.0, star_score + velocity_score + fork_score + freshness_score), 1)
    return total, velocity


def compute_creator_score(
    *,
    stars: int,
    forks: int,
    created_at: str | None,
    pushed_at: str | None,
    now: datetime | None = None,
) -> float:
    """Velocity-first score (0-100) highlighting emerging <2,500-star repos for creators."""
    ref = now or datetime.now(timezone.utc)
    created_dt = parse_utc_date(created_at)
    pushed_dt = parse_utc_date(pushed_at)

    age_days = max(1.0, (ref - created_dt).total_seconds() / 86400.0) if created_dt else 365.0
    velocity = stars / age_days
    vel_pts = min(50.0, (math.log10(max(velocity * 10.0, 1.0)) / 3.0) * 50.0)

    fork_ratio = forks / max(stars, 1)
    fork_pts = min(20.0, fork_ratio * 80.0)

    recency_pts = 15.0 if age_days <= 45 else (8.0 if age_days <= 120 else 2.0)
    fresh_pts = 0.0
    if pushed_dt:
        days_push = max(0.0, (ref - pushed_dt).total_seconds() / 86400.0)
        fresh_pts = 15.0 if days_push <= 7 else (10.0 if days_push <= 30 else 3.0)

    return round(min(100.0, vel_pts + fork_pts + recency_pts + fresh_pts), 1)


def classify_tier(*, stars: int, velocity: float, created_at: str | None, pushed_at: str | None, now: datetime | None = None) -> str:
    ref = now or datetime.now(timezone.utc)
    created_dt = parse_utc_date(created_at)
    pushed_dt = parse_utc_date(pushed_at)
    recent_2026 = bool(created_dt and created_dt.year >= 2026)
    recently_active = bool(pushed_dt and (ref - pushed_dt).days <= 45)

    if (recent_2026 and stars >= 1000) or (velocity >= 80.0 and stars < 50000):
        return "Rising Rocket"
    if stars >= 50000:
        return "Legendary"
    if 1000 <= stars < 25000 and recently_active:
        return "Hidden Gem"
    return "Top Pick"


def infer_topic(name: str, description: str, language: str, topics: list[str] | None = None) -> str:
    haystack = " ".join([name, description, language, " ".join(topics or [])]).lower()
    for category, keywords in TOPIC_KEYWORDS:
        if any(kw in haystack for kw in keywords):
            return category
    return "Open Source Tools"


def infer_region_from_location(location: str | None) -> str:
    loc = (location or "").strip().lower()
    if not loc:
        return "Global"
    for region, tokens in REGION_PATTERNS:
        if any(tok in loc for tok in tokens):
            return region
    return "Global"
