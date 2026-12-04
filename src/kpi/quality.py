"""Run YAML data-quality rules in DuckDB and build the clean view."""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd
import yaml


def load_rules(path: str | Path) -> list[dict]:
    return yaml.safe_load(Path(path).read_text())["rules"]


def run_quality(con: duckdb.DuckDBPyConnection, rules: list[dict], month: str) -> pd.DataFrame:
    start = pd.Timestamp(f"{month}-01")
    end = start + pd.offsets.MonthBegin(1)
    params = {"month_start": f"TIMESTAMP '{start}'", "month_end": f"TIMESTAMP '{end}'"}
    flags = ",\n  ".join(f"coalesce(({r['sql'].format(**params)}), false) AS dq_{r['name']}" for r in rules)
    con.execute(f"CREATE OR REPLACE TABLE trips_flagged AS SELECT *,\n  {flags}\nFROM trips_raw")
    block = " OR ".join(f"dq_{r['name']}" for r in rules if r["severity"] == "block") or "false"
    con.execute(f"""
        CREATE OR REPLACE VIEW trips_clean AS
        SELECT * EXCLUDE (tpep_pickup_datetime, tpep_dropoff_datetime),
               tpep_pickup_datetime AS pickup_ts, tpep_dropoff_datetime AS dropoff_ts
        FROM trips_flagged WHERE NOT ({block})""")
    con.execute(f"CREATE OR REPLACE VIEW trips_quarantine AS SELECT * FROM trips_flagged WHERE {block}")

    total = con.execute("SELECT count(*) FROM trips_flagged").fetchone()[0]
    counts = con.execute("SELECT " + ", ".join(f"sum(dq_{r['name']}::INT)" for r in rules) + " FROM trips_flagged").fetchone()
    rep = pd.DataFrame([{"rule": r["name"], "severity": r["severity"], "rows": int(c or 0),
                         "pct_of_rows": (c or 0) / total, "description": r["description"]}
                        for r, c in zip(rules, counts)])
    clean = con.execute("SELECT count(*) FROM trips_clean").fetchone()[0]
    rep.attrs.update(total_rows=total, clean_rows=clean)
    return rep


def quality_markdown(rep: pd.DataFrame) -> str:
    t, c = rep.attrs["total_rows"], rep.attrs["clean_rows"]
    show = rep.assign(pct_of_rows=(rep.pct_of_rows * 100).round(3).astype(str) + "%")
    return "\n".join([
        "# Data-quality report", "",
        f"- Rows received: {t:,}",
        f"- Rows excluded by blocking rules: {t - c:,} ({(t - c) / t:.2%})",
        f"- Rows in `trips_clean`: {c:,}", "",
        show.to_markdown(index=False), "",
        "Blocking rules remove rows from every KPI. Warning rules keep the row but are tracked over time; "
        "a jump in any of them usually means an upstream change.",
    ])
