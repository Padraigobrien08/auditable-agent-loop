# First five real runs of the insights agent

`demo/datasets/climate.csv`, model `gpt-5.4-mini`, prompt version 1, 2026-12-27, $0.04 in total. Every
run made is here, one event per line. This was to see what the agent does, not a study: do not quote it
as a rate.

| Run | Ideas tried | Held up | Couldn't check | Didn't hold |
|---|---|---|---|---|
| 1 | 8 | warming; CO2 rising; El Niño then warmth, 1 month | clear air with warmth | |
| 2 | 5 | warming; CO2 rising; Pacific pattern then El Niño, 1 month | | El Niño then hazier air |
| 3 | 9 | warming; CO2 rising; El Niño with warmth, same month | clear air with warmth | |
| 4 | 8 | warming; CO2 rising; El Niño then warmth, 3 months; air clearest in January | | |
| 5 | 10 | warming; CO2 rising; El Niño then warmth, 1 month; Pacific pattern with El Niño | | |

- **Of 17 insights that held up, 10 were the two obvious trends**, though the agent is told to prefer
  ideas that teach the reader something.
- **No run asked when CO2 is highest**, the clearest pattern in the table. None mentioned volcanoes.
- **Run 2 has the order wrong.** It says the Pacific pattern "may help set up El Niño". The published view
  is that El Niño helps drive the Pacific pattern, and the link here is stronger that way round. Code
  passed it because it checked that the two move together, not which comes first.
- **Runs 1 and 3 saw something the script does not**: clear air goes with warmth once the other columns are
  allowed for. It fits the known effect of eruptions, though the agent never said so.
