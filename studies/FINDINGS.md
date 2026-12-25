# Findings record

Facts for writing up later, not the write-up. Each entry has the numbers, where they come from, what
changed because of them, and what must not be claimed. Add an entry when a result is known, including
bad ones, and never edit an old result: add a new entry that corrects it.

**How to read the strength of a finding**

- **Tested**: the design and decision rule were committed before the data existed.
- **Measured**: a repeatable measurement, with no rule fixed in advance.
- **Observed**: noticed while looking at results. A lead to test, not a conclusion.

All shops are generated, with a known true answer. The model is `gpt-5.4-mini` throughout.

## The story so far

1. An agent that chose its own experiments looked fine in its first runs, then gave a confident wrong
   answer. (F1, F2)
2. We built shops with known traps and a fair opponent: a script with no language model. (F3, F4)
3. The agent lost badly. (F5, F6)
4. One result hinted at what a model is good for: knowing what a column means. (F7)
5. So the work was split. Code always runs the checks, and the agent challenges the result. (F8, F9)
6. Study 2 will ask whether that agent adds anything. Not run yet. (F10)

## Findings

### F1. A plausible run says little about reliability
*Observed, 2026-12-25.* Ten real runs of one question, true answer +8%. Runs 1 to 4 said about 8%.
Runs 5 to 7 said about 19%. Runs 8 and 9 said about 8%. Run 10 said 33%, with a likely range of 30 to
36%.
- **Source**: `data/evaluation/analyst/2026-12-25-ads-question/`, all ten runs and a README. Cost $0.10.
- **Changed**: stopped judging the agent by reading runs, and built study 1.
- **Do not claim**: an accuracy rate. The rules changed between batches after seeing results.

### F2. Predicting well is not the same as being right about cause
*Measured, 2026-12-25.* In run 5, a model ignoring December missed unseen weeks by 11.5%, and one
allowing for it by 11.7%. They were treated as a tie and averaged, although one said +30.5% and the
other +8.3%. Dropping a simpler model when a fuller one changes its effect cut answers more than 5
points off from 63% to 24%, on 100 fresh copies of the demo shop. Where price was also tried, no answer
was that far off, with or without the rule.
- **Source**: `run-05.jsonl` in the folder above; `data/evaluation/supporting/dropping-simpler-models.json`.
- **Repeat**: `python3 -m studies.supporting.dropping_simpler_models`
- **Changed**: added that rule to model comparison.
- **Do not claim**: that allowing for more is always safer. F7 is the counterexample.

### F3. Building the test found faults in the tools
*Observed, 2026-12-25.* The first version of the backwards check ignored price and growth. On a first
try of 6 shops each, that made the try-everything script decline every "price cuts" and "growth" shop.
After the fix it was right on 87% and 90% of 30 each.
- **Source**: after the fix, `data/evaluation/agent_vs_script/practice-scripts.jsonl`. The run before it
  was not saved, so quote only the direction, not a rate.
- **Changed**: the check now holds fixed whatever the model allows for.

### F4. A simple script is a strong opponent
*Tested on new shops, 2026-12-25.* One model with everything in it, plus the backwards check, was right
on 83% of 180 shops and misleading on 1%. Trying all combinations was no better: 81% right, a
difference of −2.2 points (95% range −6.1 to +1.7). The naive "ads only" answer was right on 30% and
misleading on 62%.
- **Source**: `data/evaluation/agent_vs_script/study-1/scripts.jsonl`.
- **Do not claim**: that this holds for real data. The shops follow the kind of formula the script fits.

### F5. Left to choose its experiments, the agent lost to the script
*Tested, 2026-12-25. The main result of study 1.* Agent right on 44% of 180 shops, script 83%: −38.3
points (−44.4 to −32.2). Agent misleading on 38%, script 1%: +36.7 points (+31.1 to +42.2). The same
model choosing one experiment, with code doing the rest, was right on 73% and misleading on 6%.
- **Source**: `data/evaluation/agent_vs_script/study-1/`, 360 model runs, none failed, $2.51 plus $0.12
  of practice. Design frozen in `0986c9c`, results in `8f2fec9`.
- **Repeat the analysis**: `python3 -m studies.agent_vs_script.analyse data/evaluation/agent_vs_script/study-1`
- **Changed**: the agent no longer chooses which checks to run.
- **Do not claim**: that agents cannot do this. It was one small model and one set of instructions, which
  told it to start with the simplest model. Code ran the backwards check for the script and for the
  one-experiment version, while the agent had to think of it.

### F6. It failed by stopping early, not by lacking tools
*Observed after the result, 2026-12-25.* It fitted 2.3 models per shop on average and never more than 4.
It tried a delay in 0 of 20 "delay" shops, a trend in 3 of 20 "growth" shops, and the backwards check in
2 of 20 "reverse" shops.
- **Source**: the `log` of each run in `study-1/model-agent.jsonl`.
- **Do not claim**: the cause. We did not test an agent told to try more.

### F7. The one place a model may beat code: knowing what a column means
*Observed, 2026-12-25.* When ads worked by bringing visits, every script that allowed for all columns
scored 0%. The model choosing one experiment left visits out in 8 of 20 shops, and was right in 7 of the
8. The free-choosing agent was right on 10%, against a prediction that it would win there.
- **Source**: `study-1/model-one_choice.jsonl`, `visits` rows.
- **Changed**: became the question of study 2.
- **Do not claim**: a rate. It is 8 shops, noticed afterwards.

### F8. One in twenty was too many false alarms for a check that can block an answer
*Measured, 2026-12-25.* The redesigned agent declined our own demo shop. On 2,700 shops where sales do
not drive ads, the backwards check fired on 5.8% at the 95% level and 0.9% at the 99% level. It fired on
all 300 shops where they do, at both.
- **Source**: `data/evaluation/supporting/backwards-check.json`
- **Repeat**: `python3 -m studies.supporting.backwards_check`
- **Changed**: the check now uses 99%.
- **Do not claim**: that it catches every backwards link. The ones generated are strong.

### F9. With checks run by code, a poor agent does less harm
*Measured with fixed behaviours, not a real model, 2026-12-25.* On study 1's 270 practice shops: doing
nothing was right on 87% and misleading on 2%. Always making the right call, 94% and 4%. Trying to leave
out everything, 71% and 6%.
- **Source**: `data/evaluation/supporting/policies-on-study-1-practice-shops.jsonl`
- **Repeat**: `python3 -m studies.agent_on_top.run_policies --shops study-1`
- **Do not claim**: an improvement over F5. These are different shops, and no real agent has run. The
  harm is also not always small: see F10.

### F10. Study 2's shops cannot be solved by a fixed rule
*Measured, 2026-12-25.* On 240 practice shops: code only was right on 47% and misleading on 4%, leaving
out everything 36% and 38%, and the ideal 89% and 5%. An agent with bad judgement can therefore still do
real harm here.
- **Source**: `data/evaluation/agent_on_top/practice-policies.jsonl`
- **Repeat**: `python3 -m studies.agent_on_top.run_policies`
- **Status**: the agent has not been run.

## Predictions, written before the results

| Study | Prediction | Outcome |
|---|---|---|
| 1 | Claude: the agent wins on "visits" and loses on average | Half right: it lost on average, and did not win on "visits" |
| 2 | Claude, before any practice: the agent beats code only, and loses most of that advantage when names are hidden | not run |
| 2 | Claude, after 16 practice runs: the agent does little better than code only | not run |
| 2 | Padraig: none recorded before the run | |

## Cost so far

| What | Runs | Cost |
|---|---|---|
| First ten runs | 10 | $0.10 |
| Study 1, practice | 18 | $0.12 |
| Study 1 | 360 | $2.51 |
| **Total** | **388** | **$2.74** (from unrounded figures) |

## For the write-up

- **Figures worth drawing**: right and misleading for each method in study 1, by trap (F4, F5); two
  columns that look the same in the data but need opposite treatment (study 2).
- **Before and after**: the page replaying run 10, next to the same question with code running the
  checks.
- **The commit hashes above are part of the evidence** that the design came first. Merge these branches
  without squashing or rebasing, or the hashes will change.
