#!/usr/bin/env python3
"""
Marketing KPI Tracker for Winning Benchmark Release
====================================================
Fetches daily metrics from GitHub, Hugging Face, and HF Blog,
appends a row to a CSV file (Google Sheets compatible).

Schedule: Run daily ~noon Europe/Skopje time.
Output:   marketing_kpis.csv (append mode)

Sources:
  - GitHub: NVIDIA/structured-data-models (stars, forks, issues)
  - PyPI: structured-data-models (cumulative pip install downloads)
  - HuggingFace Model: nvidia/Kumo-Tabular (likes, all-time and 30-day downloads)
  - HuggingFace Model: nvidia/Kumo-Relational (likes, all-time and 30-day downloads)
  - HuggingFace Blog: nvidia/kumo-tabular (upvotes from HTML scraping)

"""

import csv
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import URLError

SCRIPT_DIR = Path(__file__).parent
CSV_PATH = SCRIPT_DIR / "marketing_kpis.csv"

GITHUB_REPO = "NVIDIA/structured-data-models"
HF_TABULAR = "nvidia/Kumo-Tabular"
HF_RELATIONAL = "nvidia/Kumo-Relational"
HF_BLOG_URL = "https://huggingface.co/blog/nvidia/kumo-tabular"

HEADERS = [
    "date",
    "gh_stars",
    "gh_forks",
    "gh_watchers",
    "gh_open_issues",
    "pypi_downloads",
    "hf_tabular_likes",
    "hf_tabular_downloads",
    "hf_relational_likes",
    "hf_relational_downloads",
    "hf_blog_upvotes",
    "hf_tabular_downloads_30d",
    "hf_relational_downloads_30d",
]


GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")


def _get_json(url: str) -> dict:
    headers = {"Accept": "application/json", "User-Agent": "NVIDIA-KPI-Tracker/1.0"}
    if GITHUB_TOKEN and "github.com" in url:
        headers["Authorization"] = f"token {GITHUB_TOKEN}"
    req = Request(url, headers=headers)
    with urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def _get_html(url: str) -> str:
    req = Request(url, headers={"User-Agent": "NVIDIA-KPI-Tracker/1.0"})
    with urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_github_stats() -> dict:
    """Fetch repo-level stats from GitHub."""
    repo = _get_json(f"https://api.github.com/repos/{GITHUB_REPO}")
    stars = repo.get("stargazers_count", 0)
    forks = repo.get("forks_count", 0)
    watchers = repo.get("watchers_count", 0)
    open_issues = repo.get("open_issues_count", 0)

    return {
        "gh_stars": stars,
        "gh_forks": forks,
        "gh_watchers": watchers,
        "gh_open_issues": open_issues,
    }


PYPI_PACKAGE = "structured-data-models"


PYPI_CATEGORY = "with_mirrors"  # metric used since the tracker started


def fetch_pypi_daily() -> dict:
    """Return {date: downloads on that date} from PyPI Stats (~180 days kept).
    PyPI Stats publishes a day about one day later. Returns {} on failure."""
    import time
    url = f"https://pypistats.org/api/packages/{PYPI_PACKAGE}/overall"
    last_err = None
    for attempt in range(3):
        try:
            data = _get_json(url)
            daily = {r["date"]: int(r["downloads"]) for r in data.get("data", [])
                     if r.get("category") == PYPI_CATEGORY}
            if daily:
                return daily
            last_err = "empty response"
        except Exception as e:  # network error, 429 rate limit, bad JSON
            last_err = e
        time.sleep(5 * (attempt + 1))
    print(f"  [warn] PyPI stats failed after 3 tries: {last_err}", file=sys.stderr)
    return {}


def pypi_cumulative_by_date(daily: dict) -> dict:
    total, out = 0, {}
    for d in sorted(daily):
        total += daily[d]
        out[d] = total
    return out


def correct_pypi_history(rows: list, daily: dict) -> list:
    """Set each row's pypi_downloads to the PyPI Stats running total THROUGH that
    row's date. A row dated after PyPI's newest published day gets the newest
    available total (it is corrected on the next run). Rows dated before PyPI
    Stats' window keep their stored value. Returns a list of changes."""
    if not daily:
        return []
    cum = pypi_cumulative_by_date(daily)
    dates = sorted(cum)
    first = dates[0]
    changes = []
    for r in rows:
        d = r["date"]
        if d < first:
            continue
        earlier = [x for x in dates if x <= d]
        new = cum[earlier[-1]] if earlier else 0
        old = str(r.get("pypi_downloads", "")).strip()
        if old != str(new):
            changes.append((d, old or "missing", new, d > dates[-1]))
            r["pypi_downloads"] = new
    return changes


def fetch_hf_model(model_id: str) -> dict:
    """Use all-time totals for growth; retain the rolling count separately.

    HF's default `downloads` field covers only the last 30 days and can fall
    as older downloads leave the window. Never substitute it for all-time.
    """
    data = _get_json(
        f"https://huggingface.co/api/models/{model_id}"
        "?expand[]=likes&expand[]=downloads&expand[]=downloadsAllTime"
    )
    for field in ("likes", "downloads", "downloadsAllTime"):
        if type(data.get(field)) is not int or data[field] < 0:
            raise ValueError(f"{model_id}: missing or invalid {field}; no CSV written")
    if data["downloadsAllTime"] < data["downloads"]:
        raise ValueError(f"{model_id}: all-time downloads below 30-day count")
    return {
        "likes": data["likes"],
        "downloads": data["downloadsAllTime"],
        "downloads_30d": data["downloads"],
    }


def fetch_blog_upvotes() -> int:
    """Scrape upvote count from the HF blog page."""
    try:
        html = _get_html(HF_BLOG_URL)
        # Parse UpvoteControl data-props JSON
        m = re.search(r'data-target="UpvoteControl"\s+data-props="([^"]+)"', html)
        if m:
            raw = m.group(1).replace("&quot;", '"').replace("&amp;", "&")
            d = json.loads(raw)
            return int(d.get("upvotes", 0))
        # Fallback
        match = re.search(r'"upvotes"\s*:\s*(\d+)', html)
        if match:
            return int(match.group(1))
    except Exception as e:
        print(f"  [warn] Blog scrape failed: {e}", file=sys.stderr)
    return 0


def main():
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    print(f"📊 Fetching KPIs for {today} ...")

    # GitHub
    print("  → GitHub stats ...")
    gh = fetch_github_stats()

    # PyPI downloads (per-day history; today's value is filled in by
    # correct_pypi_history below, which also re-checks every earlier date)
    print("  → PyPI downloads (full per-day history) ...")
    pypi_daily = fetch_pypi_daily()
    if pypi_daily:
        print(f"    PyPI Stats has {len(pypi_daily)} days "
              f"({min(pypi_daily)} -> {max(pypi_daily)})")
    pypi_dl = 0

    # HuggingFace models
    print("  → HF Kumo-Tabular ...")
    hf_tab = fetch_hf_model(HF_TABULAR)

    print("  → HF Kumo-Relational ...")
    hf_rel = fetch_hf_model(HF_RELATIONAL)

    # Blog
    print("  → HF Blog upvotes ...")
    blog_upvotes = fetch_blog_upvotes()

    row = {
        "date": today,
        "gh_stars": gh["gh_stars"],
        "gh_forks": gh["gh_forks"],
        "gh_watchers": gh["gh_watchers"],
        "gh_open_issues": gh["gh_open_issues"],
        "pypi_downloads": pypi_dl,
        "hf_tabular_likes": hf_tab["likes"],
        "hf_tabular_downloads": hf_tab["downloads"],
        "hf_relational_likes": hf_rel["likes"],
        "hf_relational_downloads": hf_rel["downloads"],
        "hf_blog_upvotes": blog_upvotes,
        "hf_tabular_downloads_30d": hf_tab["downloads_30d"],
        "hf_relational_downloads_30d": hf_rel["downloads_30d"],
    }

    # Upsert: replace existing row for today, or append new
    existing_rows = []
    if CSV_PATH.exists():
        with open(CSV_PATH, newline="") as f:
            reader = csv.DictReader(f)
            existing_rows = [r for r in reader if r["date"] != today]

    all_rows = sorted(existing_rows + [row], key=lambda r: r["date"])

    # Daily check: make every row's PyPI value match PyPI Stats for that date
    if pypi_daily:
        changes = correct_pypi_history(all_rows, pypi_daily)
        fixed = [c for c in changes if not c[3]]
        provisional = [c for c in changes if c[3]]
        if fixed:
            print(f"  🔧 PyPI: corrected {len(fixed)} date(s) to match PyPI Stats (old -> new):")
            for d, old, new, _ in fixed:
                print(f"       {d}: {old} -> {new}")
        else:
            print("  ✅ PyPI: every stored date already matches PyPI Stats")
        for d, old, new, _ in provisional:
            print(f"  ⏳ PyPI: {d} not published yet - using total through "
                  f"{max(pypi_daily)} ({new}); corrected on the next run")
        pypi_dl = row["pypi_downloads"]
    else:
        # PyPI unreachable: carry the previous value instead of writing 0
        prev = [r for r in existing_rows if r["date"] < today]
        pypi_dl = row["pypi_downloads"] = prev[-1]["pypi_downloads"] if prev else 0
        print(f"  ⚠️  PyPI unreachable - kept previous value {pypi_dl}; "
              "history not re-checked this run", file=sys.stderr)

    with open(CSV_PATH, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HEADERS)
        writer.writeheader()
        writer.writerows(all_rows)

    print(f"\n✅ Appended row to {CSV_PATH}")
    print(f"   Stars={gh['gh_stars']}  Forks={gh['gh_forks']}  Issues={gh['gh_open_issues']}  "
          f"PyPI={pypi_dl}")
    print(f"   Tab♥={hf_tab['likes']}  TabDL={hf_tab['downloads']}  "
          f"Rel♥={hf_rel['likes']}  RelDL={hf_rel['downloads']}  BlogUp={blog_upvotes}")

    # Auto-regenerate Excel dashboard
    try:
        import subprocess
        gen_script = SCRIPT_DIR / "generate_dashboard.py"
        if gen_script.exists():
            print("\n📈 Regenerating Excel dashboard ...")
            env = os.environ.copy()
            pylibs = SCRIPT_DIR / ".pylibs"
            if pylibs.exists():
                env["PYTHONPATH"] = str(pylibs)
            subprocess.run([sys.executable, str(gen_script)], env=env, check=True)
    except Exception as e:
        print(f"  [warn] Excel dashboard generation failed: {e}", file=sys.stderr)

    # Auto-embed CSV into HTML dashboard
    try:
        import subprocess
        embed_script = SCRIPT_DIR / "embed_csv.py"
        if embed_script.exists():
            print("🌐 Updating HTML dashboard ...")
            subprocess.run([sys.executable, str(embed_script)], check=True)
    except Exception as e:
        print(f"  [warn] HTML embed failed: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
