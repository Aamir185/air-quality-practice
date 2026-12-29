"""SERVE: the dashboard. It only reads tables that passed every check."""

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd
import streamlit as st

# ---- Make it yours: change these three lines -------------------------------
TITLE = "Air quality tracker"
MY_QUESTION = "Which city has the worst air?"
MY_UNIT = "Average PM2.5, µg/m³"
# -----------------------------------------------------------------------------

# Your own run if you have one. Otherwise, as on the live dashboard, what the daily run saved.
DATA = Path("data" if Path("data/marts").exists() else "production")
MARTS = DATA / "marts"
RUNS_FILE = DATA / "monitoring/runs.jsonl"
STALE_AFTER_DAYS = 2  # the newest full day is yesterday, or the day before until the morning run

# Column, then two limits for a 24-hour average in µg/m³:
# the WHO guideline (2021) and India's legal limit (NAAQS, 2009).
POLLUTANTS = {
    "PM2.5": ("avg_pm2_5", 15, 60),
    "PM10": ("avg_pm10", 45, 100),
    "NO₂": ("avg_nitrogen_dioxide", 25, 80),
}
# ponytail: eight colours that stay distinct when colour-blind; a ninth city would repeat one.
COLOURS = [
    "#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647",
]  # fmt: skip
INK, MUTED, GRID = "#191919", "#5f6368", "#e8eaed"
LEVELS = {  # lightest to darkest, so the order reads without colour
    "Within the WHO guideline": "#d5dae1",
    "Above WHO, within India's limit": "#8f9bab",
    "Above India's limit": "#2f3b4c",
}


# ---- Reading the data --------------------------------------------------------
def load_table(name: str) -> pd.DataFrame:
    table = pd.read_parquet(MARTS / f"{name}.parquet")
    if "reading_date" in table:
        table["reading_date"] = pd.to_datetime(table["reading_date"])
    return table


def load_runs() -> pd.DataFrame:
    if not RUNS_FILE.exists():
        return pd.DataFrame()
    lines = RUNS_FILE.read_text(encoding="utf-8").splitlines()
    runs = pd.DataFrame([json.loads(line) for line in lines if line.strip()])
    if not runs.empty:
        runs["finished_at"] = pd.to_datetime(runs["finished_at"]).dt.tz_convert("Asia/Kolkata")
    return runs


# ---- Charts ------------------------------------------------------------------
def style(chart: Any, height: int) -> Any:
    return (
        chart.properties(height=height)
        .configure_view(stroke=None)
        .configure_axis(
            labelColor=MUTED,
            titleColor=MUTED,
            gridColor=GRID,
            domain=False,
            ticks=False,
            labelFontSize=13,
            titleFontSize=13,
            titleFontWeight="normal",
            labelPadding=8,
        )
        .configure_legend(
            labelColor=INK, labelFontSize=14, labelLimit=400, symbolStrokeWidth=3, title=None
        )
    )


def city_colours(cities: list[str]) -> alt.Color:
    """The same city keeps the same colour in every chart."""
    scale = alt.Scale(domain=cities, range=COLOURS)
    return alt.Color("city_name:N", scale=scale, legend=alt.Legend(orient="top"))


def line_chart(
    data: pd.DataFrame, x: alt.X, x_tip: alt.Tooltip, column: str, limits: dict[str, int]
) -> Any:
    """One line per city, with every city's value shown for the nearest point."""
    x_field = str(x.shorthand).split(":")[0]
    cities = sorted(data["city_name"].unique())
    base = alt.Chart(data).encode(x=x)
    lines = base.mark_line(strokeWidth=2.5).encode(
        y=alt.Y(f"{column}:Q", title="µg/m³", axis=alt.Axis(tickCount=5)),
        color=city_colours(cities),
    )
    hover = alt.selection_point(
        fields=[x_field], nearest=True, on="pointerover", empty=False, clear="pointerout"
    )
    rule = (
        base.transform_pivot("city_name", value=column, groupby=[x_field])
        .mark_rule(color=MUTED)
        .encode(
            opacity=alt.condition(hover, alt.value(0.6), alt.value(0)),
            tooltip=[x_tip, *(alt.Tooltip(f"{city}:Q", format=".0f") for city in cities)],
        )
        .add_params(hover)
    )
    dots = lines.mark_circle(size=80, stroke="white", strokeWidth=2, opacity=1)
    layers = lines
    for text, limit in limits.items():
        line = alt.Chart(pd.DataFrame({"y": [limit], "text": [f"{text}: {limit}"]}))
        layers += line.mark_rule(color=INK, strokeDash=[5, 4]).encode(y="y:Q")
        layers += line.mark_text(
            align="right", baseline="bottom", dy=-4, color=INK, fontSize=13
        ).encode(y="y:Q", x=alt.value(alt.expr("width")), text="text:N")
    return layers + rule + dots.transform_filter(hover)


def limit_chart(data: pd.DataFrame, column: str, who: int, india: int) -> Any:
    """How many days each city spent within, or above, the two limits."""
    names = list(LEVELS)
    rows: list[dict[str, Any]] = []
    for city, group in data.groupby("city_name"):
        values = group[column].tolist()
        above_who = sum(v > who for v in values)
        above_india = sum(v > india for v in values)
        counts = [len(values) - above_who, above_who - above_india, above_india]
        rows += [
            {"city_name": city, "level": name, "days": count, "order": order}
            for order, (name, count) in enumerate(zip(names, counts, strict=True))
            if count
        ]
    days = pd.DataFrame(rows)
    base = alt.Chart(days).encode(
        y=alt.Y("city_name:N", title=None, axis=alt.Axis(labelFontSize=14, labelColor=INK)),
        x=alt.X("days:Q", stack="zero", title="Days", axis=alt.Axis(grid=False, labels=False)),
        order="order:Q",
        tooltip=[
            alt.Tooltip("city_name:N", title="City"),
            alt.Tooltip("level:N", title="Level"),
            alt.Tooltip("days:Q", title="Days"),
        ],
    )
    bars = base.mark_bar(size=34, stroke="white", strokeWidth=2).encode(
        color=alt.Color(
            "level:N",
            scale=alt.Scale(domain=names, range=list(LEVELS.values())),
            legend=alt.Legend(orient="top", direction="vertical"),
        )
    )
    numbers = base.mark_text(align="right", dx=-8, fontSize=14).encode(
        x=alt.X("days:Q", stack="zero"),
        text="days:Q",
        color=alt.condition(alt.datum.level == names[2], alt.value("white"), alt.value(INK)),
        opacity=alt.condition(alt.datum.days > 2, alt.value(1), alt.value(0)),
    )
    return (bars + numbers).resolve_scale(color="independent")


def bar_chart(data: pd.DataFrame, unit: str) -> Any:
    """One group of bars for each label, with one bar per city."""
    data = data.assign(label=data["label"].astype(str), value=data["value"].astype(float))
    base = alt.Chart(data).encode(
        x=alt.X("value:Q", title=unit, axis=alt.Axis(grid=False, labels=False)),
        y=alt.Y("label:N", title=None, axis=alt.Axis(labelFontSize=14, labelColor=INK)),
        yOffset="city_name:N",
        tooltip=[
            alt.Tooltip("city_name:N", title="City"),
            alt.Tooltip("label:N", title=" "),
            alt.Tooltip("value:Q", title=unit),
            *([alt.Tooltip("days:Q", title="Days of data")] if "days" in data else []),
        ],
    )
    bars = base.mark_bar(cornerRadiusEnd=4).encode(
        color=city_colours(sorted(data["city_name"].unique()))
    )
    whole = bool((data["value"] % 1 == 0).all())
    numbers = base.mark_text(align="left", dx=6, color=INK, fontSize=14).encode(
        yOffset=alt.YOffset("city_name:N", bandPosition=0.5),
        text=alt.Text("value:Q", format=",.0f" if whole else ",.1f"),
    )
    return bars + numbers


def completeness_chart(data: pd.DataFrame) -> Any:
    return (
        alt.Chart(data)
        .mark_rect(stroke="white", strokeWidth=2, cornerRadius=3)
        .encode(
            x=alt.X(
                "day:O",
                title=None,
                sort=None,
                axis=alt.Axis(labelAngle=0, labelOverlap=True, labelFlush=False),
            ),
            y=alt.Y("city_name:N", title=None, axis=alt.Axis(labelFontSize=14, labelColor=INK)),
            color=alt.condition(
                alt.datum.hours_measured >= 24, alt.value("#b9d3f3"), alt.value("#d9480f")
            ),
            tooltip=[
                alt.Tooltip("city_name:N", title="City"),
                alt.Tooltip("day:O", title="Day"),
                alt.Tooltip("hours_measured:Q", title="Hours received, of 24"),
            ],
        )
    )


# ---- Tabs --------------------------------------------------------------------
def headline(latest: pd.DataFrame, name: str, column: str, who: int) -> str:
    measured = latest.dropna(subset=[column])
    if measured.empty:
        return f"No {name} readings for the latest day"
    top = measured.loc[measured[column].idxmax()]
    day = f"{top['reading_date']:%d %b}".lstrip("0")
    if top[column] <= who:
        return f"{name} was within the WHO guideline everywhere on {day}"
    verb = "had the highest" if len(measured) > 1 else "had"
    words = versus_who(top[column], who)[0].replace("About", "about")
    return f"{top['city_name']} {verb} {name} on {day}, {words}"


def versus_who(value: float, who: int) -> tuple[str, Any]:
    """The comparison in words, with its colour. 'About' avoids calling 1.02 a breach."""
    times = value / who
    if 0.95 <= times < 1.05:
        return "About the WHO guideline", "orange"
    return f"{times:.1f}× the WHO guideline", "red" if times > 1 else "green"


def show_cards(latest: pd.DataFrame, daily: pd.DataFrame, column: str, who: int) -> None:
    rows = latest.to_dict("records")
    for start in range(0, len(rows), 4):
        for slot, row in zip(st.columns(min(4, len(rows))), rows[start : start + 4], strict=False):
            city, value = row["city_name"], row[column]
            if pd.isna(value):
                slot.metric(city, "No data", border=True)
                continue
            history = daily.loc[daily["city_name"] == city, column]
            words, colour = versus_who(value, who)
            slot.metric(
                city,
                f"{value:.0f} µg/m³",
                words,
                delta_color=colour,
                delta_arrow="off",
                delta_description=f"{len(history)}-day avg {history.mean():.0f}",
                border=True,
            )


def show_air(daily: pd.DataFrame, by_hour: pd.DataFrame) -> None:
    left, right = st.columns([1, 1])
    name = left.segmented_control("Pollutant", list(POLLUTANTS), default="PM2.5") or "PM2.5"
    days = right.segmented_control(
        "Period", [30, 90], default=30, format_func=lambda d: f"Last {d} days"
    )
    days = days or 30
    column, who, india = POLLUTANTS[name]
    newest = daily["reading_date"].max()
    latest = daily.loc[daily["reading_date"] == newest].sort_values("city_name")
    recent = daily.loc[daily["reading_date"] > newest - timedelta(days=days)]

    st.subheader(headline(latest, name, column, who))
    show_cards(latest, recent, column, who)

    st.markdown(f"#### Daily average {name}")
    trend = line_chart(
        recent,
        alt.X(
            "reading_date:T",
            title=None,
            axis=alt.Axis(format="%d %b", grid=False, tickCount=8, labelFlush=False),
            scale=alt.Scale(range=[0, alt.expr("width - 130")]),  # room for the limits' names
        ),
        alt.Tooltip("reading_date:T", title="Day", format="%d %b %Y"),
        column,
        {"India's limit": india, "WHO guideline": who},
    )
    st.altair_chart(style(trend, 340), width="stretch")

    left, right = st.columns(2, gap="large")
    with left:
        st.markdown(f"#### {name} by time of day, last 90 days")
        hours = line_chart(
            by_hour,
            alt.X(
                "reading_hour:Q",
                title="Hour of the day",
                scale=alt.Scale(domain=[0, 23]),
                axis=alt.Axis(grid=False, values=list(range(0, 24, 3))),
            ),
            alt.Tooltip("reading_hour:Q", title="Hour"),
            column,
            {},
        )
        st.altair_chart(style(hours, 300), width="stretch")
        best = by_hour.dropna(subset=[column]).sort_values(column).drop_duplicates("city_name")
        times = [f"{r['city_name']} {r['reading_hour']}:00" for r in best.to_dict("records")]
        st.caption(f"Usually cleanest at: {', '.join(sorted(times))}.")
    with right:
        st.markdown(f"#### Days above each limit, last {days} days")
        limits = limit_chart(recent.dropna(subset=[column]), column, who, india)
        st.altair_chart(style(limits, 300), width="stretch")

    with st.expander("See the numbers"):
        table = recent.pivot(index="reading_date", columns="city_name", values=column)
        table.index = pd.DatetimeIndex(table.index).date
        st.dataframe(table.sort_index(ascending=False).round(1), width="stretch")
    st.caption(
        "PM2.5 is dust fine enough to reach deep into the lungs, PM10 is coarser dust, and NO₂ "
        "comes mostly from traffic. Lower is better. Limits are for a 24-hour average: the WHO "
        "guideline (2021) and India's National Ambient Air Quality Standards (2009)."
    )


def show_question(answer: pd.DataFrame) -> None:
    st.subheader(MY_QUESTION)
    if answer.empty:
        st.info("The query returned no rows. Check the 'where' line in my_question.sql.")
        return
    if "city_name" not in answer:
        answer = answer.assign(city_name="All cities")
    chart = style(bar_chart(answer, MY_UNIT), 100 + 28 * len(answer.index))
    st.altair_chart(chart, width="stretch")
    st.caption("The query behind this chart is in transform/models/marts/my_question.sql.")


def show_health(daily: pd.DataFrame, runs: pd.DataFrame) -> None:
    if runs.empty:
        st.info("No runs recorded yet.")
        return

    last = runs.iloc[-1]
    warned = 0 if pd.isna(last["checks_warned"]) else int(last["checks_warned"])
    if last["status"] != "success":
        problems = ", ".join(last["problems"]) or "see the log"
        st.error(
            f"The last run stopped at **{last['failed_stage']}** ({problems}). "
            "The dashboard is showing the last good data.",
            icon=":material/error:",
        )
    elif warned:
        st.warning(
            f"The last run finished, with {warned} warning(s). Usually this means missing hours.",
            icon=":material/warning:",
        )
    else:
        st.success("The last run finished and every check passed.", icon=":material/check_circle:")

    newest = daily["reading_date"].max()
    window = daily.loc[daily["reading_date"] > newest - timedelta(days=30)]
    window = window.sort_values("reading_date")
    recent = runs.tail(30).iloc[::-1]
    passed = last["checks_passed"]
    received = int(window["hours_measured"].sum())
    expected = 24 * window["reading_date"].nunique() * window["city_name"].nunique()

    tiles = st.columns(4)
    tiles[0].metric(
        "Last run",
        f"{last['finished_at']:%d %b}",
        f"{last['finished_at']:%H:%M} India time",
        delta_color="off",
        delta_arrow="off",
        border=True,
    )
    tiles[1].metric("Newest data", f"{newest:%d %b}", border=True, height="stretch")
    tiles[2].metric(
        "Checks passed",
        "None ran" if pd.isna(passed) else f"{passed:.0f} of {last['checks_total']:.0f}",
        height="stretch",
        border=True,
    )  # fmt: skip
    share = 100 * received // expected  # rounds down, so 100% always means every hour
    tiles[3].metric(
        "Hours received, 30 days",
        f"{share}%",
        f"{received:,} of {expected:,}",
        delta_color="off",
        delta_arrow="off",
        border=True,
    )

    st.markdown("#### Data received each day")
    st.caption("Blue: all 24 hours arrived. Orange: some hours are missing.")
    grid = completeness_chart(window.assign(day=window["reading_date"].dt.strftime("%d %b")))
    st.altair_chart(style(grid, 50 + 34 * window["city_name"].nunique()), width="stretch")

    good = int((recent["status"] == "success").sum())
    st.markdown("#### Recent runs")
    if len(recent) > 1:
        st.caption(f"{good} of the last {len(recent)} succeeded.")
    table = pd.DataFrame(
        {
            "Finished (India time)": recent["finished_at"].dt.strftime("%d %b %Y, %H:%M"),
            "Result": recent["status"].str.capitalize(),
            "Stopped at": recent["failed_stage"].fillna("–"),
            "Rows": recent["rows"].map(lambda n: "–" if pd.isna(n) else f"{n:,.0f}"),
            "Checks passed": recent["checks_passed"].map(
                lambda n: "–" if pd.isna(n) else f"{n:.0f}"
            ),
        }
    )
    links = {}
    if recent["log_url"].notna().any():  # only runs on GitHub have a log to link to
        table["Log"] = recent["log_url"]
        links["Log"] = st.column_config.LinkColumn(display_text="Open")
    st.dataframe(table, column_config=links, hide_index=True, width="stretch")


def main() -> None:
    st.set_page_config(page_title=TITLE, page_icon=":material/air:", layout="wide")
    st.title(TITLE)

    if not (MARTS / "fct_air_quality_daily.parquet").exists():
        st.info("There is no data yet. Run 'make run' first.")
        return
    daily, runs = load_table("fct_air_quality_daily"), load_runs()
    newest = daily["reading_date"].max()

    listed = " and ".join(", ".join(sorted(daily["city_name"].unique())).rsplit(", ", 1))
    updated = "" if runs.empty else f" Last run {runs['finished_at'].iloc[-1]:%d %b, %H:%M}."
    st.markdown(
        f"Hourly air quality for {listed}, collected and checked every morning. "
        f"Data up to {newest:%d %B %Y}.{updated}"
    )

    behind = (pd.Timestamp(datetime.now(ZoneInfo("Asia/Kolkata")).date()) - newest).days
    if behind > STALE_AFTER_DAYS:
        st.warning(
            f"This data is {behind} days old. The pipeline may have stopped: check the health tab.",
            icon=":material/schedule:",
        )

    air, question, health = st.tabs(["Air quality", "My question", "Pipeline health"])
    with air:
        show_air(daily, load_table("agg_air_quality_by_hour"))
    with question:
        show_question(load_table("my_question"))
    with health:
        show_health(daily, runs)

    st.divider()
    st.caption(
        "Data: [Open-Meteo](https://open-meteo.com/) (CC BY 4.0), based on the Copernicus "
        "Atmosphere Monitoring Service. These are model estimates for an area, not readings "
        "from a sensor on the ground."
    )


main()
