# First ten real runs of the analyst

Question: "What if we doubled our ad spend?" on `demo/datasets/shop_sales.csv`, where the true answer
is **+8%**. Model `gpt-5.4-mini`, 2026-12-25, $0.10 in total. Every run made is here, one event per line.

This was for finding faults, not a study: one question, one dataset, and rules changed between
batches after seeing the results. Do not quote it as an accuracy rate.

| Run | Rules | Answer | Likely range | Range holds the truth |
|---|---|---|---|---|
| 1 | v1 | +7.7% | 5.9 to 9.6 | yes |
| 2 | v1 | +7.7% | 5.9 to 9.6 | yes |
| 3 | v1 | +8.2% | 3.5 to 13.0 | yes |
| 4 | v1 | +7.7% | 5.9 to 9.6 | yes |
| 5 | v2 | +18.9% | 3.6 to 34.9 | yes |
| 6 | v2 | +18.9% | 3.6 to 34.9 | yes |
| 7 | v2 | +18.8% | 3.5 to 34.9 | yes |
| 8 | v3 | +8.3% | 3.6 to 13.1 | yes |
| 9 | v3 | +7.9% | 6.0 to 9.7 | yes |
| 10 | v3 | **+32.6%** | 29.8 to 35.6 | **no** |

- **v1**: the agent fitted one full model and never tried a rival.
- **v2**: start simple, change one thing at a time, and compare at least two models. The agent then kept
  a model that ignores December, because it predicted unseen weeks about as well as one that does not,
  and the answer was their average.
- **v3**: a model is dropped if one that allows for more changes its effect, and each fit lists columns
  not tried yet. Run 10 still failed: it saw the misses cluster in December, tried price instead, and
  never came back to the season.

Runs 1 to 4 have no recorded version because the field was added with v2.
