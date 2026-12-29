"""PUBLISH: copy the finished tables to data/marts, where the dashboard reads them.

This runs only after every test has passed. If a test fails, the dashboard keeps
showing yesterday's correct numbers instead of today's wrong ones.
"""

import os
import sys
from pathlib import Path

import duckdb

from monitor import WAREHOUSE, read_dbt_results

MARTS_DIR = Path("data/marts")
TABLES = ["fct_air_quality_daily", "agg_air_quality_by_hour", "my_question"]


def publish() -> None:
    results = read_dbt_results()
    if results is None:
        sys.exit("Nothing to publish yet. Run 'make transform' first.")
    if results["problems"]:
        sys.exit(f"Not publishing, these checks failed: {', '.join(results['problems'])}")

    MARTS_DIR.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(WAREHOUSE), read_only=True) as db:
        for table in TABLES:
            target = MARTS_DIR / f"{table}.parquet"
            temporary = target.with_suffix(".tmp")
            db.table(table).write_parquet(str(temporary))
            os.replace(temporary, target)
            print(f"published {target}")


if __name__ == "__main__":
    publish()
