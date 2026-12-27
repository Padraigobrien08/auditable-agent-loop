# What NOAA recorded in Washington DC, by the day, 2011 and 2012

731 days, built by `scripts/build_bikes_records.py` on 2026-12-27. Agents look days up in it. It is not part of the
regression: 13 columns, from these records and similar ones, were tested, and none helped (F52 in
`studies/FINDINGS.md`).

| Column | What it is |
|---|---|
| `rain` | mm in the day, melted snow included |
| `snow` | mm of new snow |
| `high`, `low` | °C |
| `gust` | Strongest five-second wind, km/h |
| `reports` | Official reports of severe weather that day, if any |

- **Readings**: Global Historical Climatology Network Daily, station USW00013743, Reagan National Airport. From NOAA's
  National Centers for Environmental Information (NCEI).
- **Reports**: NCEI Storm Events Database, District of Columbia only. Each kind of event is given once a day, with the
  first sentence of the account of the episode and of the event. Units are as written there.

NCEI's policy is that its archive is in the public domain in the United States. We found no separate licence for Storm
Events. The station is an airport across the river, so the city may have had somewhat different weather. On 29 October
2011 it recorded no snow, only 30 mm of rain and a high of 6 °C.

NOAA corrects these files, so building again may change a few words.
