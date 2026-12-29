"""EXTRACT: fetch hourly air quality readings and land them in data/raw, values unchanged.

One file per city per day. Re-running overwrites the same files, so a retry can
never create duplicates. Missing days are fetched automatically, which means a
newly added city, or a day the pipeline was down, fills itself in.
"""

import csv
import json
import logging
import os
import re
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

API_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
POLLUTANTS = ["pm2_5", "pm10", "nitrogen_dioxide"]
EXPECTED_UNIT = "μg/m³"
# ponytail: one timezone for every city; add a timezone column to cities.csv if you track abroad.
TIMEZONE = "Asia/Kolkata"
HISTORY_DAYS = 90  # how far back a new city is filled in
REFRESH_DAYS = 3  # recent days are fetched again, because the source revises them

CITIES_FILE = Path("transform/seeds/cities.csv")
RAW_DIR = Path("data/raw")

log = logging.getLogger("ingest")


def load_cities(path: Path = CITIES_FILE) -> list[dict]:
    """Read cities.csv and reject typos before they reach the API or a file path."""
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError(f"{path} has no cities in it")

    cities, seen = [], set()
    for line, row in enumerate(rows, start=2):
        city_id = (row.get("city_id") or "").strip()
        if not re.fullmatch(r"[a-z0-9_]+", city_id):
            raise ValueError(
                f"{path} line {line}: city_id {city_id!r} must be lowercase letters, "
                "numbers and underscores, e.g. navi_mumbai"
            )
        if city_id in seen:
            raise ValueError(f"{path} line {line}: city_id {city_id!r} is used twice")
        try:
            latitude, longitude = float(row["latitude"]), float(row["longitude"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(
                f"{path} line {line}: latitude and longitude must be numbers"
            ) from None
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError(f"{path} line {line}: latitude or longitude is out of range")
        seen.add(city_id)
        cities.append({"city_id": city_id, "latitude": latitude, "longitude": longitude})
    return cities


def build_session() -> requests.Session:
    """A session that waits and retries when the API is busy or briefly down."""
    retry = Retry(
        total=4,
        backoff_factor=1,  # tries again at once, then after 2, 4 and 8 seconds
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
        raise_on_status=False,  # let raise_for_status() report the real status code
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def raw_path(city_id: str, day: date) -> Path:
    return RAW_DIR / f"city_id={city_id}" / f"{day.isoformat()}.json"


def is_landed(city: dict, day: date) -> bool:
    """True if this day is on disk, for these coordinates and with every pollutant.

    So moving a city, or adding a pollutant, fetches the history again by itself.
    """
    path = raw_path(city["city_id"], day)
    if not path.exists():
        return False
    try:
        with path.open(encoding="utf-8") as f:
            first = json.loads(f.readline())
        same_place = (first["latitude"], first["longitude"]) == (
            city["latitude"],
            city["longitude"],
        )
        return same_place and all(p in first for p in POLLUTANTS)
    except (json.JSONDecodeError, KeyError):
        return False  # damaged file: fetch it again


def days_to_fetch(city: dict, yesterday: date) -> list[date]:
    """Every missing day in the history window, plus the last few days again."""
    window = [yesterday - timedelta(days=n) for n in range(HISTORY_DAYS)]
    refresh_from = yesterday - timedelta(days=REFRESH_DAYS - 1)
    return sorted(d for d in window if d >= refresh_from or not is_landed(city, d))


def fetch(session: requests.Session, city: dict, start: date, end: date) -> dict:
    response = session.get(
        API_URL,
        params={
            "latitude": city["latitude"],
            "longitude": city["longitude"],
            "hourly": ",".join(POLLUTANTS),
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "timezone": TIMEZONE,
        },
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def parse(payload: dict, city: dict, ingested_at: str) -> dict[date, list[dict]]:
    """Check the response has the shape we agreed on, then split it into days."""
    hourly = payload.get("hourly") or {}
    missing = [c for c in ["time", *POLLUTANTS] if c not in hourly]
    if missing:
        raise ValueError(f"response is missing {missing}")
    if len({len(hourly[c]) for c in ["time", *POLLUTANTS]}) != 1:
        raise ValueError("response columns have different lengths")
    units = payload.get("hourly_units") or {}
    wrong = {p: units.get(p) for p in POLLUTANTS if units.get(p) != EXPECTED_UNIT}
    if wrong:
        raise ValueError(f"units changed, expected {EXPECTED_UNIT}: {wrong}")

    days: dict[date, list[dict]] = {}
    for i, observed_at in enumerate(hourly["time"]):
        row = {**city, "observed_at": observed_at}
        row |= {p: hourly[p][i] for p in POLLUTANTS}
        row["ingested_at"] = ingested_at
        days.setdefault(datetime.fromisoformat(observed_at).date(), []).append(row)
    return days


def write_day(city_id: str, day: date, rows: list[dict]) -> None:
    """Write to a temporary file, then swap it in, so nobody reads a half-written file."""
    path = raw_path(city_id, day)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    os.replace(temporary, path)


def ingest_city(session: requests.Session, city: dict, yesterday: date) -> int:
    days = days_to_fetch(city, yesterday)
    payload = fetch(session, city, days[0], days[-1])
    by_day = parse(payload, city, datetime.now(UTC).isoformat(timespec="seconds"))

    absent = [d.isoformat() for d in days if d not in by_day]
    if absent:
        raise ValueError(f"API returned no rows for {absent}")
    for day in days:
        write_day(city["city_id"], day, by_day[day])
    return sum(len(by_day[d]) for d in days)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # Today is only partly measured (the rest is a forecast), so stop at yesterday.
    yesterday = datetime.now(ZoneInfo(TIMEZONE)).date() - timedelta(days=1)

    try:
        cities = load_cities()
    except ValueError as error:
        log.error("%s", error)
        return 1

    session, failed = build_session(), []
    for city in cities:
        try:
            rows = ingest_city(session, city, yesterday)
            log.info("%s: landed %d rows up to %s", city["city_id"], rows, yesterday)
        except (requests.RequestException, ValueError) as error:
            # Keep going, so one bad city does not hide problems with the others.
            log.error("%s: %s", city["city_id"], error)
            failed.append(city["city_id"])

    if failed:
        log.error("failed cities: %s", ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
