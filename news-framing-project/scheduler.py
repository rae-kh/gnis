import schedule
import time
import subprocess
import sys

PYTHON = sys.executable

# How often to run the full pipeline (change to suit your needs)
INTERVAL_HOURS = 3


def run_step(label, script, args=None):
    cmd = [PYTHON, script] + (args or [])
    print(f"\n  >> {label}...")
    result = subprocess.run(cmd, cwd=__file__.rsplit("\\", 1)[0])
    if result.returncode != 0:
        print(f"  FAILED: {label} exited with code {result.returncode}")
    else:
        print(f"  OK: {label} done")


def run_pipeline():
    print("\n--- GNIS Pipeline Starting -------------------------------------------")

    run_step("Fetch GDELT events",    "fetch_gdelt.py",     ["--files", "8"])
    run_step("NER extraction",        "extract_entities.py")
    run_step("Enrich images/titles",  "enrich_images.py",   ["--limit", "200"])
    run_step("Graph analysis",        "graph_analysis.py")

    print(f"\n--- Pipeline complete. Next run in {INTERVAL_HOURS}h ----------------\n")


# Run immediately on start, then every INTERVAL_HOURS hours
run_pipeline()
schedule.every(INTERVAL_HOURS).hours.do(run_pipeline)

print(f"Scheduler running -- pipeline repeats every {INTERVAL_HOURS} hours. Ctrl+C to stop.")
while True:
    schedule.run_pending()
    time.sleep(60)
