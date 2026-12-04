import sys
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kpi.quality import load_rules, run_quality  # noqa: E402
from kpi.semantic import SemanticLayer  # noqa: E402
from kpi.simulate import simulate  # noqa: E402


@pytest.fixture(scope="module")
def env():
    trips, zones, truth = simulate(n=40_000, seed=11)
    con = duckdb.connect()
    con.register("t_df", trips); con.register("z_df", zones)
    con.execute("CREATE TABLE trips_raw AS SELECT * FROM t_df")
    con.execute("CREATE TABLE zones AS SELECT * FROM z_df")
    rep = run_quality(con, load_rules(ROOT / "semantic" / "quality.yml"), "2024-01")
    return con, rep, truth, SemanticLayer(ROOT / "semantic" / "model.yml")


def test_rules_find_injected_defects(env):
    _, rep, truth, _ = env
    got = rep.set_index("rule").rows
    assert got["duplicate_row"] == truth["duplicate_rows"]
    # counts can differ by a few rows: duplicates copy defective rows, and injections can overlap
    for rule in ["outside_month", "implausible_distance", "negative_amounts", "dropoff_before_pickup", "zero_distance_with_fare", "null_passenger_count"]:
        assert abs(got[rule] - truth[rule]) <= 0.06 * truth[rule] + 3, rule


def test_clean_view_has_no_blocked_rows(env):
    con, rep, _, _ = env
    bad = con.execute("""SELECT count(*) FROM trips_clean
                         WHERE fare_amount < 0 OR dropoff_ts <= pickup_ts OR trip_distance > 200""").fetchone()[0]
    assert bad == 0
    assert rep.attrs["clean_rows"] < rep.attrs["total_rows"]


def test_metrics_match_direct_sql(env):
    con, _, _, sl = env
    got = sl.query(con, ["trips", "avg_fare", "card_tip_rate"]).iloc[0]
    exp = con.execute("""SELECT count(*), sum(fare_amount)/count(*),
                                sum(CASE WHEN payment_type=1 THEN tip_amount END)/sum(CASE WHEN payment_type=1 THEN fare_amount END)
                         FROM trips_clean""").fetchone()
    assert got.trips == exp[0]
    assert got.avg_fare == pytest.approx(exp[1])
    assert got.card_tip_rate == pytest.approx(exp[2])


def test_dimensions_partition_the_total(env):
    con, _, _, sl = env
    total = sl.query(con, ["trips", "revenue"]).iloc[0]
    by = sl.query(con, ["trips", "revenue"], ["pickup_borough"])
    assert by.trips.sum() == total.trips
    assert by.revenue.sum() == pytest.approx(total.revenue)


def test_filters_use_dimension_names(env):
    con, _, _, sl = env
    card = sl.query(con, ["trips"], filters=["payment = 'card'"]).iloc[0].trips
    direct = con.execute("SELECT count(*) FROM trips_clean WHERE payment_type = 1").fetchone()[0]
    assert card == direct
    sql = sl.sql(["revenue"], grain="week", filters=["is_airport"])
    assert "JOIN zones pu" in sql and "date_trunc('week'" in sql


def test_unknown_names_raise_helpful_errors(env):
    *_, sl = env
    with pytest.raises(KeyError, match="Available"):
        sl.sql(["profit"])
    with pytest.raises(KeyError, match="dimension"):
        sl.sql(["trips"], ["colour"])
