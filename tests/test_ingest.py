"""Tests for the extract step. No network: the API is faked."""

import json
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest
import requests

import ingest

CITY = {"city_id": "pune", "latitude": 18.52, "longitude": 73.86}
YESTERDAY = date(2026, 1, 31)


def payload(start: date, end: date) -> dict:
    days = [start + timedelta(days=n) for n in range((end - start).days + 1)]
    times = [f"{d}T{h:02d}:00" for d in days for h in range(24)]
    return {
        "hourly_units": {p: ingest.EXPECTED_UNIT for p in ingest.POLLUTANTS},
        "hourly": {"time": times, **{p: [10.0] * len(times) for p in ingest.POLLUTANTS}},
    }


@pytest.fixture
def raw_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "RAW_DIR", tmp_path)
    monkeypatch.setattr(ingest, "fetch", lambda session, city, start, end: payload(start, end))
    return tmp_path


def test_first_run_fills_history_and_rerun_adds_nothing(raw_dir):
    assert ingest.ingest_city(None, CITY, YESTERDAY) == ingest.HISTORY_DAYS * 24
    before = sorted(raw_dir.rglob("*"))
    assert ingest.ingest_city(None, CITY, YESTERDAY) == ingest.REFRESH_DAYS * 24
    assert sorted(raw_dir.rglob("*")) == before


def test_gap_is_filled_on_the_next_run(raw_dir):
    ingest.ingest_city(None, CITY, YESTERDAY)
    gap = YESTERDAY - timedelta(days=40)
    ingest.raw_path("pune", gap).unlink()
    assert gap in ingest.days_to_fetch(CITY, YESTERDAY)
    ingest.ingest_city(None, CITY, YESTERDAY)
    assert ingest.raw_path("pune", gap).exists()


def test_changed_city_new_pollutant_or_damaged_file_refetches(raw_dir, monkeypatch):
    ingest.ingest_city(None, CITY, YESTERDAY)
    assert len(ingest.days_to_fetch({**CITY, "latitude": 1.0}, YESTERDAY)) == ingest.HISTORY_DAYS
    damaged = YESTERDAY - timedelta(days=10)
    ingest.raw_path("pune", damaged).write_text("{oops")
    assert damaged in ingest.days_to_fetch(CITY, YESTERDAY)
    monkeypatch.setattr(ingest, "POLLUTANTS", [*ingest.POLLUTANTS, "ozone"])
    assert len(ingest.days_to_fetch(CITY, YESTERDAY)) == ingest.HISTORY_DAYS


def test_raw_rows_keep_source_values(raw_dir):
    ingest.ingest_city(None, CITY, YESTERDAY)
    lines = ingest.raw_path("pune", YESTERDAY).read_text().splitlines()
    first = json.loads(lines[0])
    assert len(lines) == 24
    assert first["observed_at"] == "2026-01-31T00:00" and first["pm2_5"] == 10.0


def _drop_column(p):
    del p["hourly"]["pm10"]


def _shorten_column(p):
    p["hourly"]["pm10"].pop()


def _change_unit(p):
    p["hourly_units"]["pm2_5"] = "ppm"


@pytest.mark.parametrize("damage", [_drop_column, _shorten_column, _change_unit])
def test_unexpected_response_is_rejected(damage):
    broken = payload(YESTERDAY, YESTERDAY)
    damage(broken)
    with pytest.raises(ValueError):
        ingest.parse(broken, CITY, "2026-02-01T00:00:00+00:00")


@pytest.mark.parametrize(
    "line, message",
    [
        ("Navi Mumbai,Navi Mumbai,19.03,73.03", "city_id"),
        ("../etc,Bad,19.03,73.03", "city_id"),
        ("pune,Pune,north,73.86", "numbers"),
        ("pune,Pune,185.2,73.86", "out of range"),
        ("pune,Pune,18.52,73.86\npune,Pune,18.52,73.86", "twice"),
        ("", "no cities"),
    ],
)
def test_typos_in_cities_file_get_a_clear_message(tmp_path, line, message):
    path = tmp_path / "cities.csv"
    path.write_text(f"city_id,city_name,latitude,longitude\n{line}\n")
    with pytest.raises(ValueError, match=message):
        ingest.load_cities(path)


@pytest.mark.parametrize(
    "statuses, calls, succeeds", [([503, 503, 200], 3, True), ([400], 1, False)]
)
def test_retries_outages_but_not_bad_requests(monkeypatch, statuses, calls, succeeds):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status = statuses[min(len(seen), len(statuses) - 1)]
            seen.append(status)
            self.send_response(status)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    session = ingest.build_session()
    adapter = session.get_adapter("https://")
    adapter.max_retries.backoff_factor = 0
    session.mount("http://", adapter)
    monkeypatch.setattr(ingest, "API_URL", f"http://127.0.0.1:{server.server_port}")
    try:
        if succeeds:
            assert ingest.fetch(session, CITY, YESTERDAY, YESTERDAY) == {}
        else:
            with pytest.raises(requests.HTTPError):
                ingest.fetch(session, CITY, YESTERDAY, YESTERDAY)
    finally:
        server.shutdown()
    assert len(seen) == calls
