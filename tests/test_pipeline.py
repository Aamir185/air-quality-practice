"""Tests for the steps after the tables are built: publish, record and serve."""

import json
import shutil
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import monitor
import publish

APP = str(Path("app.py").resolve())


def dbt_report(path: Path, *statuses: str, which: str = "build") -> None:
    results = [{"unique_id": f"test.air_quality.check_{s}.x", "status": s} for s in statuses]
    path.write_text(json.dumps({"args": {"which": which}, "results": results}))


@pytest.fixture
def results_file(tmp_path, monkeypatch):
    path = tmp_path / "run_results.json"
    monkeypatch.setattr(monitor.read_dbt_results, "__defaults__", (path,))
    monkeypatch.setattr(monitor, "RUNS_FILE", tmp_path / "runs.jsonl")
    monkeypatch.setattr(monitor, "WAREHOUSE", tmp_path / "missing.duckdb")
    monkeypatch.setattr(publish, "MARTS_DIR", tmp_path / "marts")
    return path


def test_failed_check_blocks_publishing(results_file, tmp_path):
    dbt_report(results_file, "pass", "fail")
    with pytest.raises(SystemExit, match="check_fail"):
        publish.publish()
    assert not (tmp_path / "marts").exists()


def test_publishing_needs_a_build(results_file):
    with pytest.raises(SystemExit, match="make transform"):
        publish.publish()
    dbt_report(results_file, "success", which="show")
    with pytest.raises(SystemExit, match="make transform"):
        publish.publish()


def test_failed_runs_are_recorded_with_the_stage(results_file):
    assert monitor.record("failure")["failed_stage"] == "extract"
    dbt_report(results_file, "pass", "warn", "fail")
    run = monitor.record("failure")
    assert run["failed_stage"] == "transform" and run["problems"] == ["check_fail"]
    assert (run["checks_passed"], run["checks_warned"], run["checks_total"]) == (1, 1, 3)
    dbt_report(results_file, "pass")
    assert monitor.record("success")["failed_stage"] is None
    assert len(monitor.RUNS_FILE.read_text().splitlines()) == 3


@pytest.fixture
def app_dir(tmp_path, monkeypatch):
    """A copy of the published data, moved so that its newest day is yesterday."""
    shutil.copytree("production/marts", tmp_path / "data/marts")
    monkeypatch.chdir(tmp_path)
    shift_newest_day_to(tmp_path, days_ago=1)
    return tmp_path


def shift_newest_day_to(folder: Path, days_ago: int) -> None:
    path = folder / "data/marts/fct_air_quality_daily.parquet"
    daily = pd.read_parquet(path)
    days = pd.to_datetime(daily["reading_date"])
    target = pd.Timestamp(date.today() - timedelta(days=days_ago))
    daily["reading_date"] = days + (target - days.max())
    daily.to_parquet(path)


def write_run(folder: Path, **changes) -> None:
    run = {
        "finished_at": "2026-01-01T01:20:00+00:00", "status": "success", "failed_stage": None,
        "checks_passed": 21, "checks_warned": 0, "checks_total": 21, "problems": [], "rows": 1,
        "newest_date": "2025-12-31", "log_url": None,
    } | changes  # fmt: skip
    (folder / "data/monitoring").mkdir(exist_ok=True)
    (folder / "data/monitoring/runs.jsonl").write_text(json.dumps(run) + "\n")


def test_dashboard_when_healthy(app_dir):
    write_run(app_dir)
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception and not app.warning and not app.error
    assert "every check passed" in app.success[0].value


def test_dashboard_says_when_data_is_old_or_a_run_failed(app_dir):
    shift_newest_day_to(app_dir, days_ago=6)
    write_run(app_dir, status="failure", failed_stage="extract", checks_passed=None, rows=None)
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception
    assert "6 days old" in app.warning[0].value
    assert "extract" in app.error[0].value


def test_dashboard_does_not_call_a_run_with_warnings_perfect(app_dir):
    write_run(app_dir, checks_passed=20, checks_warned=1)
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception and not app.success
    assert "1 warning" in app.warning[0].value


def test_dashboard_survives_an_empty_answer_and_missing_readings(app_dir):
    write_run(app_dir)
    marts = app_dir / "data/marts"
    pd.read_parquet(marts / "my_question.parquet").head(0).to_parquet(marts / "my_question.parquet")
    daily = pd.read_parquet(marts / "fct_air_quality_daily.parquet")
    daily.loc[daily["city_id"] == daily["city_id"].iloc[0], "avg_pm2_5"] = None
    daily.to_parquet(marts / "fct_air_quality_daily.parquet")
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception
    assert "no rows" in app.info[0].value


def test_dashboard_before_the_first_run(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert not app.exception and "make run" in app.info[0].value
