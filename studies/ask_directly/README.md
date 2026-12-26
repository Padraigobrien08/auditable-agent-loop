# Study 3: does asking directly work?

Status: **design frozen 2026-12-26**, before any shop from seed 2000 was generated.

**Question.** In [study 2](../agent_on_top/README.md) the agent could leave out a column that ads cause,
and almost never did. Now code asks about every column that moves with ads, and the agent must say of
each: caused by the change, a separate cause, or cannot tell. Does that turn into better answers?

## What stays the same

The shops, grades, fixed behaviours and rules are study 2's, so the results can be compared. The shops
are new ones, from seed 2000. The model is still `gpt-5.4-mini`. The prompt is version 6.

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
