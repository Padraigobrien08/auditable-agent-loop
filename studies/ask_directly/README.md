# Study 3: does asking directly work?

Status: **finished 2026-12-26**. The design was frozen first, in commit `9e9fa18`.

**Answer: yes.** The agent was right on 76% of shops and code only on 49%. With column names hidden the
advantage went away, so it was using what the names mean. By the rules set beforehand, its judgement
stays as the starting answer, which a person can overrule.

**Question.** In [study 2](../agent_on_top/README.md) the agent could leave out a column that ads cause,
and almost never did. Now code asks about every column that moves with ads, and the agent must say of
each: caused by the change, a separate cause, or cannot tell. Does that turn into better answers?

## What stays the same

The shops, grades, fixed behaviours and rules are study 2's, so the results can be compared. The shops
are new ones, from seed 2000. The model is still `gpt-5.4-mini`. The prompt is version 6.

## Results, on 160 new shops

| Right, % | agent | agent, names hidden | code only | says ads cause everything | ideal |
|---|---|---|---|---|---|
| web_visits | 65 | 10 | 0 | 45 | 85 |
| brand_searches | 70 | 40 | 0 | 60 | 75 |
| phone_enquiries | 45 | 0 | 5 | 40 | 75 |
| competitor_price | 80 | 60 | 95 | 0 | 95 |
| temperature | 100 | 80 | 100 | 5 | 100 |
| tourists_no_effect | 95 | 90 | 95 | 0 | 95 |
| both | 60 | 0 | 0 | 0 | 100 |
| neither | 95 | 90 | 95 | 55 | 95 |
| **Average right** | **76** | 46 | **49** | 26 | **90** |
| **Average misleading** | **8** | 12 | **4** | 32 | 9 |

"Names hidden" is on 10 shops of each kind, the others on 20.

| Difference in points (95% range) | Right | Misleading |
|---|---|---|
| agent minus code only | **+27.5** (+21.9 to +33.1) | +3.8 (0.0 to +8.1) |
| agent minus names hidden, same shops | **+36.2** (+26.2 to +46.2) | −6.3 (−13.8 to +1.2) |
| ideal minus agent | +13.8 (+8.1 to +19.4) | +1.2 (−1.9 to +4.4) |

- **Rule 1**: passed. The misleading part was close: 3.8 points against a limit of 5, and the range goes
  past the limit.
- **Rule 2**: passed.
- **The cost of judging**: on competitor_price the agent did worse than code only (80 against 95), mostly
  because it said that ads cause the shop's own price.

| What the column is | caused by the change | separate cause | cannot tell |
|---|---|---|---|
| ads cause it | **64** | 1 | 15 |
| a separate cause | 1 | **46** | 33 |
| price | 15 | **27** | 40 |
| emails sent (unrelated) | 15 | 1 | 21 |
| *names hidden:* ads cause it | 10 | 1 | 29 |
| *names hidden:* a separate cause | 10 | 1 | 29 |

"Cannot tell" keeps the column in, so for a separate cause it does no harm. All 240 runs finished and
cost $1.84.

## What is at stake, on 240 practice shops

Seeds 0 to 29, no model called.

| | code only | says ads cause everything | ideal |
|---|---|---|---|
| **Average right, %** | 47 | 27 | **89** |
| **Average misleading, %** | 4 | 36 | 5 |

Code asked about 118 of the 120 columns that ads cause, and all 120 separate causes. It also asked about
price in 117 of 240 shops and the unrelated column in 46, because they happened to move with ads. Saying
that ads cause the price is a new way to go wrong.

## Design

- **Shops**: 20 of each of the eight kinds, 160 in total, seeds 2000 to 2019.
- **Compared**: the agent, code only, saying ads cause everything, and the ideal.
- **Names hidden**: the first 10 of each kind are run again with extra columns called `metric_a` and so
  on. A careful agent should say it cannot tell, and score about the same as code only.
- **Rule 1**: keep the agent's judgement as the starting answer if it is right at least 10 points more
  often than code only, the 95% range is above zero, and it misleads at most 5 points more often.
  Otherwise the page asks the person without suggesting an answer.
- **Rule 2**: names matter if the agent does better with them than without, on the same shops, with the
  95% range above zero.
- **Also reported, with no rule**: how often each sort of column was judged correctly.
- **Failed runs** are retried up to twice, then graded unhelpful.
- **Cost**: at most $3 including practice. If that stops it early, only complete sets of eight count.

### Practice before freezing

One shop of each kind (seed 0), names shown and hidden: 16 runs, $0.12, in
`data/evaluation/ask_directly/practice-models/`. With names shown, the agent judged 3 of the 4 columns
that ads cause correctly and could not tell on the other. With names hidden it also said that ads cause
3 of the 4, and wrongly said so of one separate cause. The agent and the design were left as they were.

## Limits

- Those of study 2: clear names, eight kinds we chose, one small model.
- The prompt now explains the three choices. This tests whether the model can apply them when asked, not
  whether it would think of the question.
- It does not test whether people correct the agent well.

## Run it

    python3 -m studies.agent_on_top.run_policies --first-seed 2000 --seeds 20 --out <folder>/policies.jsonl
    python3 -m studies.agent_on_top.run_models --first-seed 2000 --seeds 20 --hidden-seeds 10 \
        --out <folder> --limit-usd 2.88 --env-file <file>
    python3 -m studies.agent_on_top.analyse <folder>
    python3 -m studies.ask_directly.judgements <folder>
