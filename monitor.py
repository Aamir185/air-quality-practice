"""RECORD: add one line per pipeline run to data/monitoring/runs.jsonl.

The dashboard's health tab reads this file, so failed runs are visible to
everyone and not only to whoever checks the logs.
"""

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import duckdb

RUNS_FILE = Path("data/monitoring/runs.jsonl")
DBT_RESULTS = Path("transform/target/run_results.json")
WAREHOUSE = Path("warehouse.duckdb")
KEEP_RUNS = 365


def read_dbt_results(path: Path = DBT_RESULTS) -> dict | None:
    """Summarise the last `dbt build`, or None if there has not been one."""
    if not path.exists():
        return None
    report = json.loads(path.read_text(encoding="utf-8"))
    if report["args"].get("which") != "build":
        return None
    results = report["results"]
    return {
        "checks_passed": sum(r["status"] == "pass" for r in results),
        "checks_warned": sum(r["status"] == "warn" for r in results),
        # Counts checks that never ran, because an earlier one stopped the build.
        "checks_total": sum(r["unique_id"].startswith(("test.", "unit_test.")) for r in results),
        "problems": [
            r["unique_id"].split(".")[2] for r in results if r["status"] in ("error", "fail")
        ],
    }


def failed_stage(dbt: dict | None) -> str:
    if dbt is None:
        return "extract"
    return "transform" if dbt["problems"] else "publish"


def warehouse_facts() -> dict:
    try:
        with duckdb.connect(str(WAREHOUSE), read_only=True) as db:
            [(rows, newest)] = db.sql(
                "select count(*), max(reading_date) from fct_air_quality_hourly"
            ).fetchall()
        return {"rows": rows, "newest_date": newest.isoformat() if newest else None}
    except duckdb.Error:  # the run stopped before the table was built
        return {"rows": None, "newest_date": None}


def record(status: str) -> dict:
    dbt = read_dbt_results()
    run = {
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "status": status,
        "failed_stage": None if status == "success" else failed_stage(dbt),
        **(
            dbt
            or {"checks_passed": None, "checks_warned": None, "checks_total": None, "problems": []}
        ),
        **warehouse_facts(),
        "log_url": None,
    }
    if run_id := os.getenv("GITHUB_RUN_ID"):
        repository = f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}"
        run["log_url"] = f"{repository}/actions/runs/{run_id}"

    RUNS_FILE.parent.mkdir(parents=True, exist_ok=True)
    lines = RUNS_FILE.read_text(encoding="utf-8").splitlines() if RUNS_FILE.exists() else []
    lines = [*lines, json.dumps(run)][-KEEP_RUNS:]
    RUNS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return run


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("success", "failure", "cancelled"):
        sys.exit("usage: python monitor.py success|failure|cancelled")
    print(json.dumps(record(sys.argv[1]), indent=2))
