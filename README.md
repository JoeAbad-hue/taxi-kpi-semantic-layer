# kpi-semantic-layer

Operations KPIs for a taxi fleet, defined once in YAML and compiled to SQL on demand, with a data-quality layer that decides which rows are allowed into the numbers.

The problem it solves: "average fare" or "tip rate" ends up meaning three different things across three dashboards. Here each metric has one definition in [`semantic/model.yml`](semantic/model.yml), and every number in every report comes from the same compiler. Data-quality rules live in [`semantic/quality.yml`](semantic/quality.yml), so changing what counts as a bad row means editing a reviewed config file, not hunting through SQL.

> **About the data.** `src/kpi/simulate.py` generates the data. It is one month (January 2024) of trips with the same columns as the NYC TLC yellow taxi trip records, plus a zone lookup table. The patterns are realistic (rush-hour slowdowns, airport flat fares, weekend dips, card vs cash tipping). The defects found in real TLC files are injected at known rates and recorded in `data/injected_defects.json`.

## What you get from one run

**A data-quality report** ([`reports/data_quality.md`](reports/data_quality.md)):

| rule | severity | rows |
|---|---|---|
| duplicate_row | block | 300 |
| negative_amounts | block | 1,500 |
| outside_month | block | 250 |
| dropoff_before_pickup | block | 400 |
| implausible_distance | block | 121 |
| zero_distance_with_fare | warn | 1,993 |
| null_passenger_count | warn | 9,005 |
| total_mismatch | warn | 2,296 |

Blocking rules remove 0.85% of rows. `total_mismatch` flags about three times the 800 injected rows because voided trips (negative amounts) also fail the components-sum check. Catching the same root cause from two directions is exactly why you report both rules.

**A KPI pack** ([`reports/kpi_report.md`](reports/kpi_report.md)) with headline metrics, borough and airport breakdowns, and charts:

| metric | January |
|---|---|
| trips | 297,733 |
| avg_fare | $26.28 |
| card_tip_rate | 18.9% |
| avg_speed_mph | 7.7 |

![Speed by hour](reports/figures/speed_by_hour.png)

## Querying

```bash
python -m kpi.cli --metrics trips,revenue,card_tip_rate --by pickup_borough --grain week
python -m kpi.cli --metrics avg_speed_mph --by hour_of_day,is_weekend --show-sql
python -m kpi.cli --metrics avg_fare --where "is_airport" --where "payment = 'card'"
```

Run from `src/`, or after `pip install -e .`. Filters use dimension names, not column names. The compiler adds only the joins a request needs, aggregates measures in a CTE, then computes ratio metrics *after* aggregation. That way `card_tip_rate` is total tips ÷ total fare, never an average of per-trip ratios.

```sql
WITH base AS (
  SELECT date_trunc('week', pickup_ts) AS week, pu.Borough AS pickup_borough,
         sum(total_amount) AS revenue,
         sum(CASE WHEN payment_type = 1 THEN fare_amount ELSE 0 END) AS card_fare,
         sum(CASE WHEN payment_type = 1 THEN tip_amount ELSE 0 END) AS card_tips
  FROM trips_clean t
  LEFT JOIN zones pu ON t.PULocationID = pu.LocationID
  WHERE ((dayofweek(pickup_ts) IN (0, 6)))
  GROUP BY ALL
)
SELECT week, pickup_borough, revenue AS revenue, card_tips / NULLIF(card_fare, 0) AS card_tip_rate
FROM base
ORDER BY week, pickup_borough
```

## Tests

`python -m pytest -q` checks that:

- every injected defect is caught at the expected rate
- blocked rows never reach `trips_clean`
- compiled metrics equal hand-written SQL
- borough slices add up to the total
- filters resolve dimension names
- unknown metrics or dimensions fail with a message that lists the valid options

## Run it

```bash
pip install -r requirements.txt
python scripts/run_analysis.py   # builds data/taxi.duckdb, runs the rules, writes reports/
python -m pytest -q
```

## Layout

```
semantic/model.yml     dimensions, joins, measures, metrics
semantic/quality.yml   data-quality rules (block / warn)
src/kpi/semantic.py    YAML → SQL compiler
src/kpi/quality.py     rule runner, trips_clean and trips_quarantine views, report
src/kpi/cli.py         command-line queries
src/kpi/simulate.py    TLC-schema trip generator with injected defects
```
