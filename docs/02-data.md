# 02 · The fuel price data

What the supplied file holds, how it is cleaned, and how a station without coordinates is placed on a map. Figures come from profiling `data/fuel-prices.csv` on Dec 13, 2026.

## Summary

| Fact | Value | Consequence |
| --- | --- | --- |
| Rows | 8,151 | Small enough to hold in memory per process |
| Canadian rows (AB, BC, MB, NB, NS, ON, QC, SK, YT) | 620 | Dropped at import |
| US rows | 7,531 | |
| Unique US stations (OPIS ID) | 6,626 | One truck stop each |
| US station IDs listed more than once | 568, always the same address and rack | Collapsed to one station |
| ...of which with different prices | 487; spread $0.10 median, $0.90 max | Price is the average (A8) |
| Exact duplicate rows | 26 | Dropped |
| Unique US city and state pairs | 3,808 after trimming and case folding | Geocode per city, not per station |
| Cities with exactly one station | 2,244 | |
| City names with stray spaces | 976 rows | Trimmed at import |
| Coordinates | None | Stations take their city's point |
| Price range | $2.687 to $6.399 per gallon | Stored to 6 decimals, shown to 3 |
| Prices with 8 decimals | 2,134, such as 3.00733333 | Look like averages already; kept as given |
| DC rows | 0 | |

## Columns

| Column | Example | Meaning | Used for |
| --- | --- | --- | --- |
| `OPIS Truckstop ID` | `105` | The station's ID from OPIS, a fuel price data company. It repeats when a station is listed more than once | Primary key |
| `Truckstop Name` | `TA SAGINAW I 75 TRAVEL CENTER` | Brand and store. Most common: Love's (695), Pilot (644), Circle K (401), Kwik Trip (372), Speedway, TA, Flying J, Casey's | Display |
| `Address` | `I-44, EXIT 283 & US-69` | Where the station is on the highway network, not a street address: here, Interstate 44 at exit 283, where it meets US-69 | Display; possible exit geocoding later |
| `City` | `Big Cabin` | The town the station is listed under | Geocoding |
| `State` | `OK` | Two-letter code; includes Canadian provinces | Filter, geocoding |
| `Rack ID` | `307` | OPIS wholesale pricing region, the fuel terminal that supplies the station. 304 distinct values | Stored, not used |
| `Retail Price` | `3.00733333` | USD per gallon, retail. Almost certainly diesel given truck stops, though the file does not say | Optimizer |

## Address formats (US rows)

| Format | Share | Examples |
| --- | --- | --- |
| Highway and exit number | 58.3% | `I-80, EXIT 73` · `I-55/I-74/US-51, EXIT 160 & US-150/SR-9` |
| Highway only | 38.3% | `US-46` · `SR-8 & SR-13` · `US-87/US-277` |
| Free text | 3.2% | `ST 37 11 MI E OF MASSENA` · `US HWY 151` |
| Street address | 0.1% (7 rows) | `1323 E MAIN ST` |

Street geocoders cannot place these, which is why stations are placed by city.

## Duplicates: an example

Station 105, TA at I-75 exit 144-B in Bridgeport, MI, appears 6 times with the same address and rack and prices of $3.269, $3.289, $3.299, $3.339, $3.399 and $3.429. It becomes one station priced at their average, with `price_observations = 6`.

## Cleaning rules

1. Trim and collapse whitespace in every field; fold case for matching city names.
2. Drop rows outside the 50 states and DC.
3. Drop exact duplicate rows.
4. Group by OPIS ID; average the prices; keep the first name, address and rack.
5. Reject prices that are not positive numbers.

## Placing stations: city points

The second data file is the US Census Gazetteer places file: one row per US city, town or census-designated place, with state, name, land area and one "internal point" latitude and longitude. The internal point is Census's choice of a spot inside the place's boundary, roughly its center. It is not where the truck stops are. Exact columns are confirmed when the file is added in Phase 2.

```text
                    actual truck stop, at the exit, on the highway
                          ★
   ═══════════════════════╪═══════════ I-44, the route ═══════════
                          ┆  real detour: about 0 to 1 mile, the exit ramp
                          ┆
                          ┆  measured: city point to nearest route point,
                          ┆  reported as off_route_miles
                          ●  Big Cabin, OK: Census internal point
```

- Each station is placed at its city's point, the only location available.
- "Off the route" is measured from that point, so it measures the city, not the station.
- Most stations sit at an exit on the highway itself, so the real detour is close to zero. The 5-mile corridor absorbs the error of the city point; it does not mean the truck drives 5 miles out.
- Small towns are a mile or two across, so the error is small.
- Large cities are the risk. The point for Phoenix or San Antonio can sit more than 10 miles from a station on the ring road, so the station may miss the corridor or match the wrong stretch of route. The Phase 2 coverage check measures this before anything builds on it.
- Stations in one city share a point, so only the cheapest of them can ever be chosen; the index keeps that one.

## Possible upgrade: exit coordinates

58% of addresses carry an exit number, and OpenStreetMap tags interstate exits with their number and exact position. A one-time offline lookup could place about 4,400 stations at their real exit instead of their city's point, at no cost per request. Optional in Phase 2 if time allows; otherwise listed as a next step.
