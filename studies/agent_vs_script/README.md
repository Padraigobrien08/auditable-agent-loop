# Study 1: does the agent beat a script?

Status: **finished 2026-12-25**. The design was frozen first, in commit `0986c9c`.

**Answer: no.** The agent was right on 44% of shops and the best script on 83%. The agent misled on 38%,
the script on 1%. By the rule set beforehand, the app should not let the agent choose the experiments.

**Question.** When a what-if has a hidden trap, does an agent that picks its experiments one at a time
answer better than code that needs no language model?

If not, the app should run the script and use the model only where the script cannot help.

## The shops

`worlds.py` generates 156 weeks of sales with a known true answer to "What would happen to units sold
if we doubled our ad spend?". Tests check that a careless answer fails on each trap, and that a model which knows the trap
recovers the truth.

| Shop | Trap | Right answer |
|---|---|---|
| plain | none | the effect |
| season | one busy month also gets more ads | the effect |
| price_cuts | ads run alongside price cuts | the effect |
| delay | most of the effect comes 1 or 2 weeks later | the effect |
| visits | ads work by bringing visits, and visits are in the table | the effect |
| no_effect | ads do nothing | no clear effect |
| growth | ads do nothing, but ads and sales both grow | no clear effect |
| reverse | ads do nothing: good sales raise the ad budget | make no claim |
| inseparable | ads only rise in the busy month | make no claim |

## Grades

- **Right**: within 5 points of the true effect, or no claim where none can be made.
- **Unhelpful**: says nothing false, but misses an answer the data could give.
- **Misleading**: claims an effect that is not there, or whose size is off by more than 5 points.

## Results, on 180 new shops

| Right, % | agent | one choice | big model, checked | try everything | one big model | ads only |
|---|---|---|---|---|---|---|
| plain | 95 | 80 | 85 | 85 | 100 | 90 |
| season | 55 | 90 | 95 | 95 | 100 | 0 |
| price_cuts | 80 | 70 | 100 | 90 | 100 | 0 |
| delay | 0 | 5 | 90 | 90 | 100 | 0 |
| visits | 10 | 35 | 0 | 0 | 0 | 80 |
| no_effect | 80 | 95 | 90 | 100 | 90 | 100 |
| growth | 10 | 85 | 85 | 85 | 100 | 0 |
| reverse | 10 | 100 | 100 | 100 | 0 | 0 |
| inseparable | 60 | 100 | 100 | 80 | 100 | 0 |
| **Average right** | **44** | 73 | **83** | 81 | 77 | 30 |
| **Average misleading** | **38** | 6 | **1** | 2 | 12 | 62 |

Compared with "big model, checked", in points, with 95% ranges:

| | Right | Misleading |
|---|---|---|
| agent | −38.3 (−44.4 to −32.2) | +36.7 (+31.1 to +42.2) |
| one choice | −9.4 (−13.9 to −5.0) | +4.4 (+1.1 to +7.8) |
| try everything | −2.2 (−6.1 to +1.7) | +1.1 (−1.1 to +3.3) |

All 360 model runs finished. They cost $2.51, plus $0.12 for practice. Everything is in
`data/evaluation/agent_vs_script/study-1/`.

**Where the agent went wrong.** Looked at after the result, so these are observations, not tests.

- It stopped early: 2.3 models per shop on average, and never more than 4.
- It rarely used what it had. It tried a delay in none of the 20 "delay" shops, a trend in 3 of the 20
  "growth" shops, and the backwards check in 2 of the 20 "reverse" shops.
- The prediction was half wrong. The agent lost on average as expected, but did not win on "visits"
  (10%). `one_choice` did better there (35%), by leaving visits out of its model in 8 of 20 shops.

**What this does not show.** The scripts and `one_choice` had the backwards check run for them, and the
agent had to choose it. The agent was also told to start with the simplest model. A stronger model or
other instructions could do better, which would need new shops to show.

## Scripts, on 270 practice shops

30 shops of each kind, seeds 0 to 29. Every answer is in
`data/evaluation/agent_vs_script/practice-scripts.jsonl`.

| Right, % | ads only | one big model | big model, checked | try everything |
|---|---|---|---|---|
| plain | 87 | 100 | 97 | 93 |
| season | 0 | 100 | 97 | 97 |
| price_cuts | 0 | 100 | 93 | 87 |
| delay | 0 | 100 | 97 | 97 |
| visits | 93 | 0 | 0 | 0 |
| no_effect | 100 | 97 | 93 | 93 |
| growth | 0 | 100 | 97 | 90 |
| reverse | 0 | 0 | 100 | 100 |
| inseparable | 0 | 90 | 90 | 60 |
| **Average right** | 31 | 76 | **85** | 80 |
| **Average misleading** | 59 | 13 | **2** | 5 |

"Checked" declines when last week's sales predict this week's ads. These are practice shops: "checked"
was added after seeing the first results on them, and they exposed a fault in the backwards check that
has been fixed. The study therefore uses new shops, from seed 1000.

"Visits" beats every script that allows for all columns, because nothing in the numbers says that
visits are a *result* of ads. The column's name does.

## Design

- **Shops**: 20 of each kind, 180 in total, seeds 1000 to 1019.
- **Compared**: the agent (`gpt-5.4-mini`, prompt version 4); `one_choice`, where the same model picks
  one experiment from the column summary and code runs it with the same backwards check as the best
  script; and the four scripts.
- **Main result**: the agent's share right minus the best practice script's ("big model, checked"),
  averaged over the nine kinds, with a 95% range from resampling shops within each kind.
- **Decision rule**: the agent chooses the experiments in the app only if it is at least 5 points
  better, that range is above zero, and it misleads no more often. Otherwise the script runs, and the
  model is kept for what the script cannot do.
- **Failed runs**: retried up to twice, then graded unhelpful. All runs are saved and counted.
- **Cost**: at most $4 including practice. If that stops it early, only complete sets of nine count.
- **Prediction**, by Claude, made before the practice below: the agent wins on "visits" and loses on
  average.

### Practice before freezing

One shop of each kind (seed 0), to check that the runner works. The agent was right on 4 of 9 and
`one_choice` on 6 of 9, for $0.12. Nothing about the agent was changed afterwards. Every run is in
`data/evaluation/agent_vs_script/practice-models/`.

## Limits

- The nine traps were chosen by us and count equally. The average is not a rate for real data, so
  results are always shown per trap.
- The shops follow the same kind of formula the tools fit, which favours every method, and the big
  model most of all. It also has few columns to allow for.
- One question, one table layout, one language model.

## Run it

The analyst was redesigned because of this study, so these commands now test the new one, and its
backwards check raises fewer false alarms, which also helps the scripts. To repeat the study as it was
run, check out `0986c9c`.

    python3 -m studies.agent_vs_script.run_scripts --first-seed 1000 --seeds 20 --out <folder>/scripts.jsonl
    python3 -m studies.agent_vs_script.run_models --first-seed 1000 --seeds 20 --out <folder> --limit-usd 3.88
    python3 -m studies.agent_vs_script.analyse <folder>
