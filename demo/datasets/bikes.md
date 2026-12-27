# Bike rides in Washington DC, by the hour, 2011 and 2012

17,544 hours, built by `scripts/build_bikes_dataset.py` on 2026-12-27 from the Bike Sharing Dataset.

> Fanaee-T, Hadi, and Gama, Joao, "Event labeling combining ensemble detectors and background knowledge",
> Progress in Artificial Intelligence (2013), doi:10.1007/s13748-013-0040-3.
> UCI Machine Learning Repository, doi:10.24432/C5W894. Licence: CC BY 4.0. We dropped and rescaled columns.

| Column | What it is |
|---|---|
| `rides` | Bikes rented in the hour |
| `temperature` | °C |
| `humidity` | % |
| `wind` | Wind speed, taken to be km/h: the source gives no unit |
| `workday` | 1 if neither a weekend nor a public holiday |
| `wet` | 1 for rain, snow or a thunderstorm |
| `days_open` | Days since the first day of the record |

165 hours are missing from the source and are blank. So is a humidity of 0%, which cannot be right: the
source has it all through 10 March 2011.

**The source gives two formulas for temperature.** The readme in the zip says to multiply by 41. The web page
says -8 to 39 °C. We use the web page's: over 2011 it is typically 1.9 °C from an independent weather record
(Open-Meteo), against 6.2 °C for the other.

**Nobody building this has looked at results after 1 May 2012**, the last third. That part is for the final
test. What was found in the first two thirds is in F35 and F36 of `studies/FINDINGS.md`.
