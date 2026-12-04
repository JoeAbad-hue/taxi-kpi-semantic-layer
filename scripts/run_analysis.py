"""Build the DuckDB database, run data-quality rules and produce the KPI pack.

Usage: python scripts/run_analysis.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kpi.quality import load_rules, quality_markdown, run_quality  # noqa: E402
from kpi.semantic import SemanticLayer  # noqa: E402
from kpi.simulate import simulate  # noqa: E402

MONTH = "2024-01"
FIG = ROOT / "reports" / "figures"
FIG.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({"figure.dpi": 130, "axes.spines.top": False, "axes.spines.right": False})


def build_db(path: Path):
    trips, zones, truth = simulate(month=MONTH)
    (ROOT / "data").mkdir(exist_ok=True)
    trips.to_parquet(ROOT / "data" / f"yellow_tripdata_{MONTH}_simulated.parquet", index=False)
    zones.to_csv(ROOT / "data" / "taxi_zone_lookup_simulated.csv", index=False)
    (ROOT / "data" / "injected_defects.json").write_text(json.dumps(truth, indent=2))
    if path.exists():
        path.unlink()
    con = duckdb.connect(str(path))
    con.execute(f"CREATE TABLE trips_raw AS SELECT * FROM read_parquet('{ROOT / 'data' / f'yellow_tripdata_{MONTH}_simulated.parquet'}')")
    con.execute(f"CREATE TABLE zones AS SELECT * FROM read_csv_auto('{ROOT / 'data' / 'taxi_zone_lookup_simulated.csv'}')")
    return con, truth


def fmt(v, kind):
    return {"int": f"{v:,.0f}", "usd": f"${v:,.2f}", "pct": f"{v:.1%}", "float": f"{v:,.1f}"}.get(kind, str(v))


def main():
    con, truth = build_db(ROOT / "data" / "taxi.duckdb")
    rep = run_quality(con, load_rules(ROOT / "semantic" / "quality.yml"), MONTH)
    (ROOT / "reports" / "data_quality.md").write_text(quality_markdown(rep) + "\n")

    sl = SemanticLayer(ROOT / "semantic" / "model.yml")
    all_metrics = list(sl.metrics)
    head = sl.query(con, all_metrics).iloc[0]
    by_boro = sl.query(con, ["trips", "revenue", "avg_fare", "card_tip_rate", "avg_speed_mph"], ["pickup_borough"])
    by_boro = by_boro.sort_values("trips", ascending=False)
    airport = sl.query(con, ["trips", "avg_fare", "revenue_per_mile", "card_tip_rate"], ["is_airport"])
    daily = sl.query(con, ["trips", "revenue"], grain="day")
    hourly = sl.query(con, ["avg_speed_mph", "card_tip_rate"], ["hour_of_day", "is_weekend"])

    # Figures
    fig, ax1 = plt.subplots(figsize=(6.8, 3.6))
    ax1.bar(daily.day, daily.trips / 1000, color="#3b6ea5", label="Trips (thousands)")
    ax2 = ax1.twinx()
    ax2.plot(daily.day, daily.revenue / 1e6, color="#d1495b", marker="o", ms=3, label="Revenue ($m)")
    ax1.set_ylabel("Trips (thousands)"); ax2.set_ylabel("Revenue ($m)")
    ax2.set_ylim(0, daily.revenue.max() / 1e6 * 1.15); ax1.set_ylim(0, daily.trips.max() / 1000 * 1.15)
    ax1.set_title("Daily trips and revenue (clean rows only)")
    fig.autofmt_xdate(); fig.tight_layout(); fig.savefig(FIG / "daily_trips_revenue.png"); plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    for wk, lab, c in [(False, "Weekday", "#3b6ea5"), (True, "Weekend", "#e09f3e")]:
        h = hourly[hourly.is_weekend == wk]
        ax.plot(h.hour_of_day, h.avg_speed_mph, marker="o", ms=3, color=c, label=lab)
    ax.set_xlabel("Hour of pickup"); ax.set_ylabel("Average speed (mph)")
    ax.set_title("Weekday rush hours slow the fleet most"); ax.set_xticks(range(0, 24, 3))
    ax.legend(frameon=False)
    fig.tight_layout(); fig.savefig(FIG / "speed_by_hour.png"); plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    r = rep.sort_values("rows")
    ax.barh(r.rule, r.rows, color=["#d1495b" if s == "block" else "#e09f3e" for s in r.severity])
    ax.set_xscale("log"); ax.set_xlabel("Rows flagged (log scale)")
    ax.set_title("Data-quality flags: red blocks the row, amber warns")
    fig.tight_layout(); fig.savefig(FIG / "dq_flags.png"); plt.close(fig)

    cat = sl.catalog()
    cat["January value"] = [fmt(head[m], sl.metrics[m].get("format")) for m in cat.metric]
    example_sql = sl.sql(["revenue", "card_tip_rate"], ["pickup_borough"], grain="week", filters=["is_weekend"])
    md = ["# KPI pack: January 2024 (simulated)", "",
          f"Built from {rep.attrs['clean_rows']:,} clean trips. See [data_quality.md](data_quality.md) for what was excluded.", "",
          "## Headline metrics", "", cat[["metric", "January value", "definition", "description"]].to_markdown(index=False), "",
          "## By pickup borough", "", by_boro.to_markdown(index=False, floatfmt=",.2f"), "",
          "## Airport vs other pickups", "", airport.to_markdown(index=False, floatfmt=",.2f"), "",
          "![Daily](figures/daily_trips_revenue.png)", "", "![Speed](figures/speed_by_hour.png)", "",
          "## Example compiled SQL", "", "`revenue, card_tip_rate by pickup_borough, weekly, weekends only`", "",
          "```sql", example_sql, "```"]
    (ROOT / "reports" / "kpi_report.md").write_text("\n".join(md) + "\n")
    # Raw vs clean comparison, to show what the rules change
    raw_rev = con.execute("SELECT sum(total_amount), count(*) FROM trips_raw").fetchone()
    out = {"raw_rows": rep.attrs["total_rows"], "clean_rows": rep.attrs["clean_rows"],
           "raw_revenue": raw_rev[0], "clean_revenue": float(head["revenue"]),
           "dq": rep[["rule", "rows"]].set_index("rule").rows.to_dict(), "truth": truth,
           "headline": {m: float(head[m]) for m in all_metrics}}
    (ROOT / "reports" / "summary.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2)); print(by_boro.to_string()); print(airport.to_string())
    con.close()


if __name__ == "__main__":
    main()
