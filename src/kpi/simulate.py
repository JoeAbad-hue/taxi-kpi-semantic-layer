"""Simulated yellow-taxi trip records for one month.

Columns follow the NYC TLC yellow taxi trip record schema. Defects that
appear in the real files are injected at known rates and recorded, so the
data-quality rules can be tested against a known answer.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

BOROUGHS = ["Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island", "EWR"]
ZONES_PER_BOROUGH = {"Manhattan": 69, "Brooklyn": 61, "Queens": 69, "Bronx": 43, "Staten Island": 20, "EWR": 1}


def zones() -> pd.DataFrame:
    rows, i = [], 1
    for b, k in ZONES_PER_BOROUGH.items():
        for j in range(k):
            rows.append({"LocationID": i, "Borough": b, "Zone": f"{b} zone {j + 1:02d}",
                         "service_zone": "Yellow Zone" if b == "Manhattan" else ("EWR" if b == "EWR" else "Boro Zone")})
            i += 1
    z = pd.DataFrame(rows)
    z.loc[z.Zone == "Queens zone 01", ["Zone", "service_zone"]] = ["JFK Airport", "Airports"]
    z.loc[z.Zone == "Queens zone 02", ["Zone", "service_zone"]] = ["LaGuardia Airport", "Airports"]
    return z


def simulate(n: int = 300_000, seed: int = 2024, month: str = "2024-01") -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    rng = np.random.default_rng(seed)
    z = zones()
    start = pd.Timestamp(f"{month}-01")
    days = start.days_in_month
    # hour-of-day profile with commute peaks and an evening high
    hour_w = np.array([3, 2, 1.5, 1, 1, 1.5, 3, 5, 6, 5.5, 5, 5.5, 6, 6, 6, 6.5, 7, 7.5, 8, 7.5, 7, 6.5, 5.5, 4.5])
    day = rng.integers(0, days, n)
    dow = (start + pd.to_timedelta(day, unit="D")).dayofweek
    keep = rng.random(n) < np.where(dow >= 5, 0.8, 1.0)
    day = np.where(keep, day, rng.integers(0, days, n))
    hour = rng.choice(24, n, p=hour_w / hour_w.sum())
    pickup = start + pd.to_timedelta(day * 86_400 + hour * 3_600 + rng.integers(0, 3_600, n), unit="s")

    ids = {b: z[(z.Borough == b) & (z.service_zone != "Airports")].LocationID.values for b in BOROUGHS}
    jfk, lga = z.loc[z.Zone == "JFK Airport", "LocationID"].item(), z.loc[z.Zone == "LaGuardia Airport", "LocationID"].item()
    manh = ids["Manhattan"]
    pu_boro = rng.choice(BOROUGHS[:5], n, p=[0.875, 0.055, 0.045, 0.018, 0.007])
    pu = np.empty(n, dtype=int)
    for b in BOROUGHS[:5]:
        m = pu_boro == b
        pu[m] = rng.choice(ids[b], m.sum())
    airport = rng.random(n) < 0.065
    pu = np.where(airport, rng.choice([jfk, lga], n, p=[0.6, 0.4]), pu)
    outer = np.concatenate([ids[b] for b in ["Brooklyn", "Queens", "Bronx", "Staten Island", "EWR"]])
    do = np.where(rng.random(n) < 0.85, rng.choice(manh, n), rng.choice(outer, n))
    in_manh = np.isin(pu, manh)

    dist = np.round(np.where(airport, rng.normal(14, 3, n),
                             np.exp(rng.normal(0.45 + 0.5 * ~in_manh, 0.75, n))).clip(0.1, 60), 2)
    # weekday congestion by hour (mph lost); weekends get a milder midday slowdown
    rush = np.array([0, 0, 0, 0, 0, 0, 0.5, 2, 3.2, 2.8, 1.6, 1.4, 1.5, 1.5, 1.8, 2.4, 3, 3.3, 2.8, 1.8, 1, 0.5, 0.2, 0])
    wknd = np.array([0, 0, 0, 0, 0, 0, 0, 0, 0.2, 0.5, 0.9, 1.3, 1.6, 1.7, 1.7, 1.6, 1.5, 1.4, 1.2, 1, 0.8, 0.6, 0.4, 0.2])
    weekend = (pickup.dayofweek >= 5)
    slow = np.where(weekend, wknd[hour], rush[hour])
    speed = np.clip(rng.normal(np.where(in_manh, 10, 15.5), 2.5, n) - 1.4 * slow, 3, 40)
    minutes = dist / speed * 60 + rng.exponential(2, n)
    dropoff = pickup + pd.to_timedelta(np.round(minutes * 60), unit="s")

    ratecode = np.where(airport & (pu == jfk) & np.isin(do, manh), 2, 1)
    fare = np.round(np.where(ratecode == 2, 70.0, 3.0 + 2.5 * dist + 0.7 * minutes), 2)
    payment = rng.choice([1, 2, 3, 4], n, p=[0.78, 0.19, 0.02, 0.01])  # 1 card, 2 cash
    tip_pct = rng.choice([0, 0.15, 0.2, 0.25, 0.3], n, p=[0.08, 0.2, 0.42, 0.2, 0.1])
    tip_pct = np.where(~in_manh & ~airport & (rng.random(n) < 0.25), 0, tip_pct)  # outer-borough riders tip less often
    tip = np.round(np.where(payment == 1, fare * tip_pct, 0), 2)
    extra = np.where(np.isin(hour, [16, 17, 18, 19]) | (hour >= 20) | (hour < 6), np.where(hour >= 20, 1.0, 2.5), 0.0)
    tolls = np.where(airport & (rng.random(n) < 0.4), 6.94, 0.0)
    congestion = np.where(np.isin(do, manh) | np.isin(pu, manh), 2.5, 0.0)
    airport_fee = np.where(airport, 1.75, 0.0)
    total = np.round(fare + extra + 0.5 + tip + tolls + 1.0 + congestion + airport_fee, 2)

    df = pd.DataFrame({
        "VendorID": rng.choice([1, 2], n, p=[0.27, 0.73]),
        "tpep_pickup_datetime": pickup, "tpep_dropoff_datetime": dropoff,
        "passenger_count": rng.choice([1, 2, 3, 4, 5, 6], n, p=[0.72, 0.15, 0.04, 0.02, 0.04, 0.03]).astype(float),
        "trip_distance": dist, "RatecodeID": ratecode.astype(float),
        "store_and_fwd_flag": np.where(rng.random(n) < 0.005, "Y", "N"),
        "PULocationID": pu, "DOLocationID": do, "payment_type": payment,
        "fare_amount": fare, "extra": extra, "mta_tax": 0.5, "tip_amount": tip, "tolls_amount": tolls,
        "improvement_surcharge": 1.0, "total_amount": total, "congestion_surcharge": congestion,
        "Airport_fee": airport_fee,
    })

    truth = {}

    def pick(k):
        return rng.choice(len(df), k, replace=False)

    i = pick(1_500); df.loc[i, ["fare_amount", "total_amount"]] *= -1; df.loc[i, "payment_type"] = 4
    truth["negative_amounts"] = 1_500
    i = pick(2_000); df.loc[i, "trip_distance"] = 0.0
    truth["zero_distance_with_fare"] = 2_000
    i = pick(400); df.loc[i, "tpep_dropoff_datetime"] = df.loc[i, "tpep_pickup_datetime"] - pd.Timedelta(minutes=5)
    truth["dropoff_before_pickup"] = 400
    i = pick(250); df.loc[i, "tpep_pickup_datetime"] = df.loc[i, "tpep_pickup_datetime"] - pd.DateOffset(years=15)
    df.loc[i, "tpep_dropoff_datetime"] = df.loc[i, "tpep_pickup_datetime"] + pd.Timedelta(minutes=12)
    truth["outside_month"] = 250
    i = pick(9_000); df.loc[i, ["passenger_count", "RatecodeID"]] = np.nan
    truth["null_passenger_count"] = 9_000
    i = pick(120); df.loc[i, "trip_distance"] = rng.uniform(300, 90_000, 120).round(2)
    truth["implausible_distance"] = 120
    i = pick(800); df.loc[i, "total_amount"] = df.loc[i, "total_amount"] + rng.choice([-5, 5, 10], 800)
    truth["total_mismatch"] = 800
    dups = df.sample(300, random_state=seed)
    df = pd.concat([df, dups], ignore_index=True)
    truth["duplicate_rows"] = 300
    return df, z, truth
