# Data-quality report

- Rows received: 300,300
- Rows excluded by blocking rules: 2,567 (0.85%)
- Rows in `trips_clean`: 297,733

| rule                    | severity   |   rows | pct_of_rows   | description                                                      |
|:------------------------|:-----------|-------:|:--------------|:-----------------------------------------------------------------|
| duplicate_row           | block      |    300 | 0.1%          | Exact duplicate of an earlier record                             |
| negative_amounts        | block      |   1500 | 0.5%          | Negative fare or total (voids and disputes)                      |
| outside_month           | block      |    250 | 0.083%        | Pickup outside the reporting month                               |
| dropoff_before_pickup   | block      |    400 | 0.133%        | Dropoff time is not after pickup                                 |
| implausible_distance    | block      |    121 | 0.04%         | Trip longer than 200 miles                                       |
| zero_distance_with_fare | warn       |   1993 | 0.664%        | Zero miles but a metered fare (meter or GPS fault)               |
| null_passenger_count    | warn       |   9005 | 2.999%        | Passenger count missing (common for app-dispatched trips)        |
| total_mismatch          | warn       |   2296 | 0.765%        | Total differs from the sum of its components by more than 1 cent |

Blocking rules remove rows from every KPI. Warning rules keep the row but are tracked over time; a jump in any of them usually means an upstream change.
