"""Query metrics from the command line.

    python -m kpi.cli --db data/taxi.duckdb --metrics trips,revenue --by pickup_borough --grain week
    python -m kpi.cli --db data/taxi.duckdb --metrics card_tip_rate --by hour_of_day --where "payment = 'card'" --show-sql
"""
import argparse
from pathlib import Path

import duckdb

from .semantic import SemanticLayer

ROOT = Path(__file__).resolve().parents[2]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "data" / "taxi.duckdb"))
    ap.add_argument("--model", default=str(ROOT / "semantic" / "model.yml"))
    ap.add_argument("--metrics", required=True)
    ap.add_argument("--by", default="")
    ap.add_argument("--grain", default=None)
    ap.add_argument("--where", action="append", default=[])
    ap.add_argument("--show-sql", action="store_true")
    a = ap.parse_args(argv)
    sl = SemanticLayer(a.model)
    metrics = a.metrics.split(",")
    dims = [d for d in a.by.split(",") if d]
    if a.show_sql:
        print(sl.sql(metrics, dims, a.grain, a.where), "\n")
    con = duckdb.connect(a.db, read_only=True)
    print(sl.query(con, metrics, dims, a.grain, a.where).to_string(index=False))


if __name__ == "__main__":
    main()
