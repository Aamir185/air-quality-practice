# Air quality pipeline

Every morning this pipeline collects hourly air quality for the cities in `cities.csv`,
turns it into clean tables, tests them, and updates a dashboard. If something breaks, it
raises an alert and the dashboard keeps showing the last correct numbers.

![The dashboard: latest PM2.5 by city and a 30-day trend with the WHO guideline and India's limit](docs/dashboard.png)

**New here?** Follow [WORKSHOP.md](WORKSHOP.md) step by step.

```mermaid
flowchart LR
    api["Open-Meteo API"] -->|ingest.py| raw["Raw files<br/>raw/"]
    raw -->|dbt| tables["Tables<br/>DuckDB"]
    tables -->|dbt tests| gate{"All checks<br/>pass?"}
    gate -->|yes, publish.py| marts["Published tables<br/>marts/"]
    marts --> app["Dashboard<br/>Streamlit"]
    gate -->|no| alert["Alert<br/>GitHub issue"]
    gate -->|always, monitor.py| log["Run history<br/>monitoring/"]
    log --> app
```

## Run it

```bash
make setup   # once
make run     # extract, transform, publish, record
make app     # open the dashboard
make help    # everything else
```

Your runs write to `data/`, which Git ignores. The daily run on GitHub writes to `production/`, and
the live dashboard reads that.

To use dbt directly from this folder, first run `export DBT_PROJECT_DIR=transform DBT_PROFILES_DIR=transform`.
Codespaces sets these for you. Then, for example, `uv run dbt show -s my_question` previews a table.

## How it handles problems

| Concern | What happens here | Where |
|---|---|---|
| Source is briefly down | Retries with growing waits; does not retry a bad request | `ingest.py` |
| A run is repeated | Same files are overwritten, so nothing is duplicated | `ingest.py` |
| A day was missed, or a city or pollutant was added | The gap is found and filled on the next run (up to 90 days) | `ingest.py` |
| Source changes shape or units | The response is rejected before it is saved | `ingest.py` |
| Source corrects recent values | The last 3 days are fetched again each run | `ingest.py` |
| Modelling | Staging view, then a city dimension with hourly and daily facts | `transform/models` |
| Source answers with blanks | A newest day without readings stops the run; older gaps raise a warning | `transform/tests` |
| Data quality | 20 data tests and a unit test for the health bands | `transform/models/**/*.yml` |
| Bad data reaching users | Publishing happens only after every test passes | `publish.py`, `daily.yml` |
| Monitoring | Run history, freshness and missing hours on the dashboard's health tab | `monitor.py`, `app.py` |
| Alerts | A failed run opens a GitHub issue; the next good run closes it | `daily.yml` |
| The schedule itself stops | The dashboard warns when its data is more than 2 days old | `app.py` |
| Code changes | Lint, Python tests and a full table build on every pull request | `ci.yml` |
| Repeatable installs | Exact versions of everything in `uv.lock` | `uv.lock` |

## The tables

| Table | One row per | Use it for |
|---|---|---|
| `stg_air_quality` | city and hour | Cleaned raw data; not for reporting |
| `dim_city` | city | Names and coordinates |
| `fct_air_quality_hourly` | city and hour | Exploring, and questions about time of day |
| `fct_air_quality_daily` | city and day | The dashboard's daily averages; also has each day's worst hour and India's CPCB PM2.5 band |
| `agg_air_quality_by_hour` | city and hour of the day | The time-of-day chart, over the last 90 days |
| `my_question` | city and label | Your own question, built on the daily table |

Run `make docs` to browse them with their lineage graph.

## Alerts

Failures open an issue labelled `pipeline-alert`, and GitHub emails you about it. To see
one, go to **Actions → Daily pipeline → Run workflow** and tick *Fail on purpose*.

To get a chat message too, add a repository secret called `ALERT_WEBHOOK_URL` with a Slack
incoming webhook. For Discord, use the channel's webhook URL with `/slack` added to the end.

## Choices, and when they would change

- **Data is stored in this repo.** It is free, and every change is visible. With more data it
  would move to cloud storage (such as S3) and a warehouse (such as Snowflake or BigQuery).
- **Tables are rebuilt in full.** This takes about a second. With millions of rows, only new
  rows would be processed.
- **GitHub Actions is the scheduler.** One daily job does not need more. Many jobs that
  depend on each other would justify Airflow.
- **`main` is not protected.** That suits a one-person project. A team would only allow changes
  through pull requests, where the same checks must pass before merging.
- **Development and production are two folders.** `data/` is yours to break, and only the daily job
  writes to `production/`. A shared warehouse would have a separate database for each.
- **dbt 1.x.** dbt 2 is out, but this project is tested on 1.12, so the version is held below 2.

## Limits to know about

- The readings are model estimates for an area, not measurements from a street sensor.
- All times are India time.
- GitHub pauses scheduled jobs in a public repo after 60 days without activity. The daily
  commit should keep it active; if it stops, the dashboard warning will tell you.
- Streamlit's free apps sleep after 12 hours without visitors, and wake when someone opens them.

Data: [Open-Meteo](https://open-meteo.com/) (CC BY 4.0, free for non-commercial use), based
on the Copernicus Atmosphere Monitoring Service.
