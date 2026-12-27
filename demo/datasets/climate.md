# Climate, 1960 to 2025

792 months of public NASA and NOAA records, built by `scripts/build_climate_dataset.py` on 2026-12-27.
Months a source has no value for are blank. Nothing is filled in here.

| Column | What it is | Source |
|---|---|---|
| `temperature` | Global land and sea temperature, °C above the 1951 to 1980 average | NASA GISS, GISTEMP v4 |
| `co2` | Carbon dioxide at Mauna Loa, parts per million | NOAA GML (Scripps before 1974) |
| `el_nino` | Oceanic Niño Index, °C above normal, three-month average | NOAA CPC |
| `pacific_pattern` | Pacific Decadal Oscillation index | NOAA NCEI, ERSST v5 |
| `air_clarity` | Share of sunlight that gets through clean air above Mauna Loa | NOAA GML |

## Known answers, written down before any agent saw this data

An insight counts as confirmed by science only if it is on this list. Written 2026-12-27.

| Known pattern | Source | In this data |
|---|---|---|
| El Niño warms the world 2 to 5 months later | Foster and Rahmstorf 2011, as summarised by Skeptical Science and Harvard's ClimaTea | Clear in both halves |
| CO2 is highest in May and lowest in September | NOAA; the low month from Wikipedia | Clear in both halves |
| CO2 is rising, and faster than it used to | NOAA | Clear |
| The world is warming | NASA GISS | Clear |
| El Niño helps drive the Pacific pattern | Newman and others 2016 | Clear in both halves |
| Big eruptions dim sunlight, then cool the world about 5 to 7 months later | Foster and Rahmstorf 2011, as above | Not clear, even in the early years. It is stronger when El Niño is allowed for. **There was no eruption on that scale after 2003, so the later years cannot check it** |
| CO2 warms the world | IPCC | **Cannot be shown here.** Both rise so smoothly that anything with a trend would match |

These checks were made with `analyst/patterns.py` while building it, on both halves of the data. So the
later years are unseen by the agents, but not by whoever built the tool. The agents are not told about this
list. The regression in `analyst/explain.py` was also built with both halves in view.
