# Contributing to GitHub Top Radar

Want to nominate a rising open-source repository or regional gem?

## Option 1: Nominate via GitHub Issue (No Git Needed)

Use the **[Nominate a Repository Form](https://github.com/hemant2ai/GitHub-Top-Radar/issues/new/choose)** with `owner/repo`, topic, and region.

## Option 2: Pull Request (`nominations.json`)

1. Add an entry to `nominations.json`:
   ```json
   { "repo": "owner/repo", "region": "India", "topic": "AI & LLMs" }
   ```
2. Run tests before opening your PR:
   ```bash
   python -m unittest discover -s tests -v
   ```
