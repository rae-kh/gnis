"""
Run the full GNIS pipeline in the correct order.
Fetches articles, scrapes full text, then runs sentiment and frame analysis.

Usage:
    python run_pipeline.py            # standard run
    python run_pipeline.py --quick    # skip enrich step (faster, no full-text scraping)
"""

import subprocess
import sys
import os

PYTHON = sys.executable
HERE   = os.path.dirname(os.path.abspath(__file__))
QUICK  = "--quick" in sys.argv


def run(label, script, *args):
    print(f"\n{'='*60}")
    print(f"  {label}")
    print(f"{'='*60}")
    result = subprocess.run(
        [PYTHON, os.path.join(HERE, script), *args],
        cwd=HERE,
    )
    if result.returncode != 0:
        print(f"\n  WARNING: {script} exited with code {result.returncode}")
    return result.returncode == 0


# ── 1. Fetch articles ──────────────────────────────────────────────────────────
run("Fetching Guardian articles (full text included)",  "fetch_guardian.py")
run("Fetching NewsAPI articles",                        "fetch_news.py")
run("Fetching GDELT events",                            "fetch_gdelt.py", "--files", "4")

# ── 2. Extract entities & assign countries ────────────────────────────────────
run("Extracting named entities",                        "extract_entities.py")
run("Assigning country codes",                          "assign_countries.py")

# ── 3. Enrich: scrape full text, real titles, thumbnails ──────────────────────
if not QUICK:
    run("Scraping full article text & thumbnails (this takes a few minutes)",
        "enrich_images.py", "--limit", "300")
else:
    print("\n  [skipped] enrich_images.py  (--quick mode)")

# ── 4. Sentiment + frame analysis ─────────────────────────────────────────────
run("Running sentiment analysis (VADER)",               "tone_analysis.py")
run("Running frame classification",                     "analyze_frames.py")

print("\n" + "="*60)
print("  Pipeline complete — refresh the browser to see updates.")
print("="*60 + "\n")
