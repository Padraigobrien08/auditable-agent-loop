# Is there anything deeper to find in the bike-sharing data?

No model was used. 2026-12-27. Only the first two thirds of the days (2011-01-01 to 2012-05-01) were read, so
the rest is still unseen by the agent and by whoever built the tool.

Data: Fanaee-T, Hadi, and Gama, Joao, "Event labeling combining ensemble detectors and background knowledge",
Progress in Artificial Intelligence (2013), doi:10.1007/s13748-013-0040-3. Bike Sharing Dataset, UCI, CC BY 4.0.
The table used since is `demo/datasets/bikes.csv`. SHA-256 of the zip: `b70182d0d0508e9abbb79306ce5c0cec34869000f8220175ac83d11dbe845401`.

- `daily.txt`: the daily rows, from a throwaway script. Little to find.
- `total.txt`, `casual.txt`, `registered.txt`: the hourly rows, from the first version of the check (commit
  4f2e839). Plenty to find. It had two faults, described in F36.
- `total-corrected.txt`: all rides again with both fixed, from
  `python3 -m studies.supporting.anything_to_find_in_bikes`.

Expected before looking: warmth helps until it is too hot; weather matters more at weekends, above all for
casual riders; humidity, wind and rain cut rides; rides grow with time. On the daily rows the first was not
seen and the second only just, for casual riders.
