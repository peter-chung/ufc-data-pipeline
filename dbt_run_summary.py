"""Summarize the night's dbt build and source-freshness check as the JSON body
the pipeline posts to mma-scrape's /sync, which saves it for fyte-center's
status page.

    python dbt_run_summary.py dbt/target/build_results.json dbt/target/sources.json

build_results.json is `dbt build`'s run_results.json, copied aside before
`dbt source freshness` overwrites it; sources.json is written by the
freshness check. Never fails: a missing or unreadable file just leaves its
part out, so the sync still runs.
"""

import json
import os
import sys

# Worst first, so a mix of results reports the worst one.
FRESHNESS_SEVERITY = ["runtime error", "error", "warn", "pass"]


def summarize_build(run_results: dict) -> dict:
    """Models built and tests by outcome; skipped nodes aren't counted."""
    summary = {"models": 0, "tests_passed": 0, "tests_warned": 0, "tests_failed": 0}

    for result in run_results.get("results", []):
        kind = result.get("unique_id", "").split(".", 1)[0]
        status = result.get("status")
        if kind == "model" and status == "success":
            summary["models"] += 1
        elif kind == "test" and status == "pass":
            summary["tests_passed"] += 1
        elif kind == "test" and status == "warn":
            summary["tests_warned"] += 1
        elif kind == "test" and status in ("fail", "error"):
            summary["tests_failed"] += 1

    if isinstance(run_results.get("elapsed_time"), (int, float)):
        summary["elapsed_seconds"] = round(run_results["elapsed_time"], 1)
    return summary


def summarize_freshness(sources: dict) -> dict:
    """The worst freshness status across sources, and the latest load time."""
    results = sources.get("results", [])
    statuses = [r.get("status") for r in results if r.get("status") in FRESHNESS_SEVERITY]
    loaded = [r["max_loaded_at"] for r in results if r.get("max_loaded_at")]

    summary = {}
    if statuses:
        summary["freshness"] = min(statuses, key=FRESHNESS_SEVERITY.index)
    if loaded:
        summary["latest_scrape_at"] = max(loaded)
    return summary


def read_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def sync_body(build_path: str, sources_path: str, github_run_id: str | None) -> dict:
    dbt = {**summarize_build(read_json(build_path)), **summarize_freshness(read_json(sources_path))}
    body = {"trigger": "pipeline", "dbt": dbt}
    if github_run_id and github_run_id.isdigit():
        body["github_run_id"] = int(github_run_id)
    return body


if __name__ == "__main__":
    build_path, sources_path = sys.argv[1], sys.argv[2]
    print(json.dumps(sync_body(build_path, sources_path, os.environ.get("GITHUB_RUN_ID"))))
