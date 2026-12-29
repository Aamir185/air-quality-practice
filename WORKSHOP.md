# Build your first data pipeline

You will edit three files. Everything else already works.

| Step | File you change |
|---|---|
| Collect | `transform/seeds/cities.csv` |
| Transform | `transform/models/marts/my_question.sql` |
| Publish | `app.py` (the first few lines) |

Type commands in the **terminal** at the bottom of the screen. Files save themselves.

## 0. Get your own copy

1. On the project's GitHub page, choose **Use this template → Create a new repository**. Make it **Public**.
2. On your new page, choose **Code → Codespaces → Create codespace on main**. The first start takes a few minutes.
3. Run the pipeline, then open the dashboard:

   ```bash
   make run
   ```
   ```bash
   make app
   ```

   Press `Ctrl+C` in the terminal to stop the dashboard.

## 1. Collect (data engineers say *extract*)

An API is a web address that answers with data instead of a page. Open these in your browser:

- [Where is Pune?](https://geocoding-api.open-meteo.com/v1/search?name=Pune&count=1) Change `Pune` in the address to find any city's latitude and longitude.
- [What is the air like there?](https://air-quality-api.open-meteo.com/v1/air-quality?latitude=18.52&longitude=73.86&hourly=pm2_5&forecast_days=1)

Now collect your own cities:

1. Open `transform/seeds/cities.csv` and replace the cities with yours. `city_id` is lowercase with no spaces, like `navi_mumbai`.
2. Run `make extract`.
3. Open any new file inside `data/raw`. How many lines does it have, and why?

## 2. Transform

To transform data is to turn it into something useful. That includes cleaning it, reshaping it and working out averages.

Build the tables with your cities in them:

```bash
make transform
```

**Start with a table that already works.** This one turns 24 hourly readings into one row per day. Preview it, then open `transform/models/marts/fct_air_quality_daily.sql` and find the lines that do it:

```bash
uv run dbt show -s fct_air_quality_daily
```

**Now build on top of it.** `transform/models/marts/my_question.sql` takes those daily rows and gives one average per city:

```bash
uv run dbt show -s my_question --limit 20
```

1. **Together, make it monthly.** Replace the `label` line with this one, then preview it again. Look at the `days` column: would you trust every month?

   ```sql
   strftime(reading_date, '%Y-%m') as label,
   ```

2. **On your own, compare weekdays with weekends.** Only the `label` line changes again. `isodow(reading_date)` gives the day as a number, from 1 (Monday) to 7 (Sunday), and the health bands in the daily table show you how `case when` works.
3. **Keep the version you like best.** In `app.py`, change `TITLE` and `MY_QUESTION` to match it. Run `make run`, then `make app`, and open the **My question** tab.

Your query is now a table in the pipeline. It is rebuilt and checked on every run.

## 3. Check (*test*)

```bash
make chaos
```
```bash
make run
```

The run fails. Find out why:

1. Which check failed, and how many problems did it count?
2. Run `uv run dbt show -s find_duplicates`. Which file should not be there?
3. Run `make app` and open the **Pipeline health** tab. What does it say?
4. Delete that file and run `make run` again.

## 4. Publish (*serve*)

1. See what you changed, record it, and send it to GitHub:

   ```bash
   git status
   ```
   ```bash
   git add .
   ```
   ```bash
   git commit -m "Track my cities"
   ```
   ```bash
   git push
   ```

   Read the list from `git status` before you add. Your `data` folder isn't in it, because `.gitignore` leaves it out: only the daily run on GitHub saves data, in `production`.

   **Push rejected?** The daily run has saved new data since you made your copy. Get it with `git pull --rebase`, then `git push` again.

2. On GitHub, open **Actions → Daily pipeline → Run workflow**. Watch each step run. From now on this happens by itself every morning.
3. Go to [share.streamlit.io](https://share.streamlit.io), choose **Create app**, pick your repository and set the main file to `app.py`.
4. Send the link to someone.

## 5. Explain it in four sentences

> Every morning my pipeline collects ____. It transforms that into ____. It checks that ____. It publishes ____.

---

## Homework: make it yours (2-3 hours)

Until you do these, most of the code is someone else's, and an interviewer will notice.

Work the way a team does. Run `git pull`, then start a branch with `git switch -c add-sulphur-dioxide`. Commit as you go, send it with `git push -u origin add-sulphur-dioxide`, and open a **pull request** on GitHub. Merge it once its checks pass, then run the **Daily pipeline** workflow so the live dashboard gets the new column.

1. **Collect one more thing.** Add `sulphur_dioxide` everywhere `nitrogen_dioxide` appears, starting in `ingest.py`. Its daily limits, for `app.py`, are 40 (WHO) and 80 (India). Searching the project for `nitrogen_dioxide` shows you every place. The next run notices the new column and collects the old days again.
2. **Add two checks** in `transform/models/marts/_marts.yml`. For example, sulphur dioxide should never be negative.
3. **Rewrite `README.md` in your own words**: the question you asked, what you found, and one choice you would change.

Then you can honestly write this on your resume, with your own numbers:

> Built an automated daily pipeline in Python, SQL and dbt that collects, tests and visualises air quality data for X cities.

## Words you will hear

| Word | Meaning |
|---|---|
| Pipeline | Steps that run in order to turn raw data into something useful |
| API | A web address that answers with data |
| PM2.5 | Dust fine enough to reach deep into the lungs. Lower is better |
| Raw data | Data exactly as it arrived, kept so you can always start again |
| Transform | Turning raw data into useful tables. Cleaning is one part of it |
| Table | Rows and columns, like a sheet with strict rules |
| SQL | The language for asking questions of tables |
| Warehouse | A database built for questions across lots of data. Ours is DuckDB |
| dbt | A tool that builds tables from SQL files, in the right order, and tests them |
| Test | A rule the data must obey, such as "no reading appears twice" |
| Orchestration | Running steps on a schedule and dealing with failures. Airflow is a well-known tool |
| CI | Automatic checks on every code change |

**Next, in this order:** more SQL, then Python, then Airflow, then a cloud warehouse such as Snowflake or BigQuery.
