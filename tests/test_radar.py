"""Unit tests for GitHub-Top-Radar ranking, sync, filtering, and dataset integrity."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from filter import filter_repos
from ranker import classify_tier, compute_creator_score, compute_radar_score, infer_region_from_location, infer_topic
from stats import compute_stats
from sync_radar import sync_radar
from updater import apply_rank_deltas, format_rank_change

ROOT = Path(__file__).resolve().parents[1]


class TestRanker(unittest.TestCase):
    def test_radar_score_and_tiers(self) -> None:
        now = datetime(2026, 11, 28, tzinfo=timezone.utc)
        score_rising, vel_rising = compute_radar_score(
            stars=12000,
            forks=900,
            created_at="2026-06-01T00:00:00Z",
            pushed_at="2026-11-27T00:00:00Z",
            now=now,
        )
        self.assertGreater(vel_rising, 50.0)
        self.assertGreater(score_rising, 65.0)
        self.assertEqual(
            classify_tier(
                stars=12000,
                velocity=vel_rising,
                created_at="2026-06-01T00:00:00Z",
                pushed_at="2026-11-27T00:00:00Z",
                now=now,
            ),
            "Rising Rocket",
        )

        self.assertEqual(
            classify_tier(
                stars=120000,
                velocity=5.0,
                created_at="2015-01-01T00:00:00Z",
                pushed_at="2026-11-27T00:00:00Z",
                now=now,
            ),
            "Legendary",
        )

        c_score = compute_creator_score(
            stars=450,
            forks=60,
            created_at="2026-11-10T00:00:00Z",
            pushed_at="2026-11-27T00:00:00Z",
            now=now,
        )
        self.assertGreater(c_score, 65.0)

    def test_topic_and_region_inference(self) -> None:
        self.assertEqual(infer_topic("agent-kit", "Build autonomous LLM agents", "Python", ["llm"]), "AI & LLMs")
        self.assertEqual(infer_topic("rust-cli", "Fast terminal grep tool", "Rust", ["cli"]), "Systems & Rust")
        self.assertEqual(infer_region_from_location("Bengaluru, India"), "India")
        self.assertEqual(infer_region_from_location("Berlin, Germany"), "Europe")


class TestSyncAndFilters(unittest.TestCase):
    def test_sync_radar_ranks_and_merges_nominations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            noms = root / "nominations.json"
            regions = root / "owner_regions.json"
            noms.write_text(
                json.dumps([{"repo": "frappe/erpnext", "region": "India", "topic": "Web & Full-Stack"}]),
                encoding="utf-8",
            )
            regions.write_text(json.dumps({"openai": "USA"}), encoding="utf-8")

            def fake_fetch(url: str) -> dict[str, object]:
                if "search/repositories" in url:
                    return {
                        "items": [
                            {
                                "full_name": "openai/whisper",
                                "owner": {"login": "openai"},
                                "html_url": "https://github.com/openai/whisper",
                                "description": "Robust Speech Recognition",
                                "language": "Python",
                                "topics": ["ai", "speech"],
                                "stargazers_count": 75000,
                                "forks_count": 9000,
                                "open_issues_count": 120,
                                "created_at": "2022-09-16T00:00:00Z",
                                "pushed_at": "2026-11-25T00:00:00Z",
                                "license": {"spdx_id": "MIT"},
                            }
                        ]
                    }
                return {
                    "full_name": "frappe/erpnext",
                    "owner": {"login": "frappe"},
                    "html_url": "https://github.com/frappe/erpnext",
                    "description": "Open Source ERP",
                    "language": "Python",
                    "topics": ["erp"],
                    "stargazers_count": 22000,
                    "forks_count": 7500,
                    "open_issues_count": 500,
                    "created_at": "2014-01-01T00:00:00Z",
                    "pushed_at": "2026-11-27T00:00:00Z",
                    "license": {"spdx_id": "GPL-3.0"},
                }

            repos, _, warnings = sync_radar(
                nominations_path=noms,
                owner_regions_path=regions,
                fetch_fn=fake_fetch,
                sleep_sec=0.0,
            )
            self.assertEqual(warnings, [])
            self.assertEqual(len(repos), 2)
            self.assertEqual(repos[0]["rank"], 1)

            india = filter_repos(repos, region="India")
            self.assertEqual(len(india), 1)
            self.assertEqual(india[0]["full_name"], "frappe/erpnext")
            self.assertTrue(india[0]["community_pick"])

    def test_rank_deltas_computed_from_previous_snapshot(self) -> None:
        repos = [
            {"full_name": "a/one", "rank": 1},
            {"full_name": "b/two", "rank": 2},
            {"full_name": "c/new", "rank": 3},
        ]
        prev = {"a/one": 3, "b/two": 1}
        apply_rank_deltas(repos, prev)
        self.assertEqual(format_rank_change(repos[0]), "+2")
        self.assertEqual(format_rank_change(repos[1]), "-1")
        self.assertEqual(format_rank_change(repos[2]), "NEW")

    def test_generated_radar_json_if_present(self) -> None:
        json_path = ROOT / "data" / "radar.json"
        if json_path.exists():
            stats = compute_stats(json_path)
            self.assertGreater(stats["total"], 0)


if __name__ == "__main__":
    unittest.main()
