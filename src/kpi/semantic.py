"""Compile metric requests from semantic/model.yml into DuckDB SQL."""
from __future__ import annotations

import re
from pathlib import Path

import duckdb
import pandas as pd
import yaml

GRAINS = {"hour", "day", "week", "month"}
AGG = {"count": "count({})", "sum": "sum({})", "avg": "avg({})", "count_distinct": "count(DISTINCT {})"}


class SemanticLayer:
    def __init__(self, path: str | Path):
        self.spec = yaml.safe_load(Path(path).read_text())
        self.measures = self.spec["measures"]
        self.metrics = self.spec["metrics"]
        self.dimensions = self.spec["dimensions"]

    # ---- helpers -------------------------------------------------------
    def _measures_in(self, expr: str) -> list[str]:
        tokens = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", expr))
        return [m for m in self.measures if m in tokens]

    def _sub_dims(self, text: str) -> tuple[str, set]:
        joins = set()
        for name, d in sorted(self.dimensions.items(), key=lambda kv: -len(kv[0])):
            pat = rf"\b{name}\b"
            if re.search(pat, text):
                text = re.sub(pat, f"({d['sql']})", text)
                if "join" in d:
                    joins.add(d["join"])
        return text, joins

    # ---- public API ----------------------------------------------------
    def sql(self, metrics: list[str], dimensions: list[str] | None = None, grain: str | None = None,
            filters: list[str] | None = None) -> str:
        dimensions = dimensions or []
        filters = filters or []
        unknown = [m for m in metrics if m not in self.metrics]
        if unknown:
            raise KeyError(f"Unknown metric(s) {unknown}. Available: {sorted(self.metrics)}")
        bad_dims = [d for d in dimensions if d not in self.dimensions]
        if bad_dims:
            raise KeyError(f"Unknown dimension(s) {bad_dims}. Available: {sorted(self.dimensions)}")
        if grain and grain not in GRAINS:
            raise ValueError(f"grain must be one of {sorted(GRAINS)}")

        needed = []
        for m in metrics:
            for ms in self._measures_in(self.metrics[m]["expr"]):
                if ms not in needed:
                    needed.append(ms)

        select, groups, joins = [], [], set()
        if grain:
            select.append(f"date_trunc('{grain}', {self.spec['time_dimension']}) AS {grain}")
            groups.append(grain)
        for d in dimensions:
            spec = self.dimensions[d]
            select.append(f"{spec['sql']} AS {d}")
            groups.append(d)
            if "join" in spec:
                joins.add(spec["join"])
        for ms in needed:
            m = self.measures[ms]
            select.append(f"{AGG[m['agg']].format(m['sql'])} AS {ms}")

        where = []
        for f in filters:
            f2, j = self._sub_dims(f)
            where.append(f"({f2})")
            joins |= j

        join_sql = "\n  ".join(self.spec["joins"][j] for j in sorted(joins))
        inner = f"SELECT {', '.join(select)}\n  FROM {self.spec['source']} t\n  {join_sql}"
        if where:
            inner += "\n  WHERE " + " AND ".join(where)
        if groups:
            inner += "\n  GROUP BY ALL"
        outer = groups + [f"{self.metrics[m]['expr']} AS {m}" for m in metrics]
        sql = f"WITH base AS (\n  {inner}\n)\nSELECT {', '.join(outer)}\nFROM base"
        if groups:
            sql += f"\nORDER BY {', '.join(groups)}"
        return sql

    def query(self, con: duckdb.DuckDBPyConnection, metrics, dimensions=None, grain=None, filters=None) -> pd.DataFrame:
        return con.execute(self.sql(metrics, dimensions, grain, filters)).df()

    def catalog(self) -> pd.DataFrame:
        return pd.DataFrame([{"metric": k, "definition": v["expr"], "format": v.get("format", ""),
                              "description": v.get("description", "")} for k, v in self.metrics.items()])
