# KPI pack: January 2024 (simulated)

Built from 297,733 clean trips. See [data_quality.md](data_quality.md) for what was excluded.

## Headline metrics

| metric           | January value   | definition                       | description                                                              |
|:-----------------|:----------------|:---------------------------------|:-------------------------------------------------------------------------|
| trips            | 297,733         | trips                            | Completed trips                                                          |
| revenue          | $10,545,890.21  | revenue                          |                                                                          |
| avg_fare         | $26.28          | fare / trips                     |                                                                          |
| revenue_per_mile | $11.83          | revenue / miles                  |                                                                          |
| avg_trip_minutes | 23.2            | trip_minutes / trips             |                                                                          |
| avg_speed_mph    | 7.7             | miles / (trip_minutes / 60)      |                                                                          |
| card_tip_rate    | 18.9%           | card_tips / NULLIF(card_fare, 0) | Tips as a share of fare, card payments only (cash tips are not recorded) |
| card_share       | 77.9%           | card_fare / fare                 |                                                                          |

## By pickup borough

| pickup_borough   |   trips |      revenue |   avg_fare |   card_tip_rate |   avg_speed_mph |
|:-----------------|--------:|-------------:|-----------:|----------------:|----------------:|
| Manhattan        |  243659 | 7,533,728.06 |      22.47 |            0.19 |            6.10 |
| Queens           |   31753 | 2,300,682.61 |      56.83 |            0.19 |           12.07 |
| Brooklyn         |   15330 |   490,729.61 |      24.53 |            0.15 |           11.21 |
| Bronx            |    5047 |   158,726.30 |      24.02 |            0.14 |           11.22 |
| Staten Island    |    1944 |    62,023.63 |      24.39 |            0.15 |           11.26 |

## Airport vs other pickups

| is_airport   |   trips |   avg_fare |   revenue_per_mile |   card_tip_rate |
|:-------------|--------:|-----------:|-------------------:|----------------:|
| False        |  278411 |      22.70 |              13.87 |            0.19 |
| True         |   19322 |      77.81 |               7.09 |            0.19 |

![Daily](figures/daily_trips_revenue.png)

![Speed](figures/speed_by_hour.png)

## Example compiled SQL

`revenue, card_tip_rate by pickup_borough, weekly, weekends only`

```sql
WITH base AS (
  SELECT date_trunc('week', pickup_ts) AS week, pu.Borough AS pickup_borough, sum(total_amount) AS revenue, sum(CASE WHEN payment_type = 1 THEN fare_amount ELSE 0 END) AS card_fare, sum(CASE WHEN payment_type = 1 THEN tip_amount ELSE 0 END) AS card_tips
  FROM trips_clean t
  LEFT JOIN zones pu ON t.PULocationID = pu.LocationID
  WHERE ((dayofweek(pickup_ts) IN (0, 6)))
  GROUP BY ALL
)
SELECT week, pickup_borough, revenue AS revenue, card_tips / NULLIF(card_fare, 0) AS card_tip_rate
FROM base
ORDER BY week, pickup_borough
```
