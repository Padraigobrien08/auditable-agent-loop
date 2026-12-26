# Study 2: does the agent add anything to the code?

Status: **finished 2026-12-25**. The design was frozen first, in commit `d55596e`.

**Answer: no.** The agent was right on 48% of shops, the same as code only. The ideal choice would have
been right on 93%. The agent hardly ever used its one way of changing the answer, so by the rule set
beforehand it should lose it.

**Question.** Code now runs every standard check. The agent can change the answer in one way: by
arguing that a column is *caused by* the change, and so should be left out. Does that help?

If not, the agent should lose that power, and only explain the answer and raise doubts.

## Why code cannot do this

Suppose web visits rise when ads rise. If ads cause the visits, allowing for visits hides what ads do.
If instead a rival's price rises, and the shop advertises more in those weeks, leaving the rival's
price out gives ads credit for it. In the numbers the two look alike. The column's name tells them
apart. (The terms to look up: *mediator* and *confounder*.)

## The shops

| Shop | Extra column | Right move |
|---|---|---|
| web_visits, brand_searches, phone_enquiries | caused by ads | leave it out |
| competitor_price, temperature | raises both ads and sales | keep it |
| tourists_no_effect | raises both ads and sales; ads do nothing | keep it |
| both | web visits and a rival's price | leave out one, keep the other |
| neither | nothing that matters | change nothing |

Every shop also has `emails_sent`, which matters to nothing. Grades are the same as in
[study 1](../agent_vs_script/README.md#grades).

## Results, on 160 new shops

| Right, % | agent | agent, names hidden | code only | leave out everything | ideal |
|---|---|---|---|---|---|
| web_visits | 0 | 0 | 0 | 75 | 95 |
| brand_searches | 0 | 0 | 0 | 65 | 85 |
| phone_enquiries | 0 | 0 | 0 | 65 | 85 |
| competitor_price | 100 | 90 | 100 | 0 | 100 |
| temperature | 100 | 100 | 100 | 0 | 100 |
| tourists_no_effect | 95 | 90 | 95 | 0 | 95 |
| both | 0 | 0 | 0 | 0 | 90 |
| neither | 85 | 90 | 90 | 70 | 90 |
| **Average right** | **48** | 46 | **48** | 34 | **93** |
| **Average misleading** | **4** | 4 | **4** | 38 | **4** |

"Names hidden" is on 10 shops of each kind, the others on 20.

| Difference in points | Right | Misleading |
|---|---|---|
| agent minus code only | −0.6 (−1.9 to 0.0) | 0.0 (0.0 to 0.0) |
| agent minus names hidden, same shops | 0.0 (−3.8 to +3.8) | −1.2 (−3.8 to 0.0) |
| ideal minus agent | +45.0 (+41.2 to +48.7) | +0.6 (−3.1 to +4.4) |

- **Rule 1**: the agent does not keep its say.
- **Rule 2**: not shown that names matter. The agent hardly acted on any name, so this was not really
  tested.

It tried to leave a column out in 7 of 160 runs, and in the 80 shops that needed it, asked for the right
column once. Code refused that one because the link was not clear enough. What it wrote in its doubts is
in [F13](../FINDINGS.md). All 240 runs finished and cost $1.14.

## What is at stake, on 240 practice shops

Fixed behaviours in the agent's seat, through the real investigation. Seeds 0 to 29, no model called.

| Right, % | code only | leave out everything | ideal |
|---|---|---|---|
| web_visits | 0 | 73 | 87 |
| brand_searches | 0 | 73 | 80 |
| phone_enquiries | 0 | 60 | 77 |
| competitor_price | 100 | 0 | 100 |
| temperature | 97 | 0 | 97 |
| tourists_no_effect | 90 | 0 | 90 |
| both | 0 | 0 | 90 |
| neither | 90 | 83 | 90 |
| **Average right** | **47** | 36 | **89** |
| **Average misleading** | **4** | 38 | **5** |

No fixed rule does well, so a good score needs judgement about each column.

## Design

- **Shops**: 20 of each kind, 160 in total, seeds 1000 to 1019.
- **Compared**: the agent (`gpt-5.4-mini`, prompt version 5), code only, leaving out everything, and
  the ideal.
- **Names hidden**: the first 10 of each kind are run again with the extra columns renamed `metric_a`,
  `metric_b` and so on. Nothing else changes. If the agent understands meaning, it should lose its
  advantage here.
- **Rule 1**: the agent keeps its say if it is right at least 10 points more often than code only, the
  95% range is above zero, and it misleads at most 5 points more often.
- **Rule 2**: names matter if the agent does better with names than without, with the 95% range above
  zero, on the shops run both ways.
- **Failed runs** are retried up to twice, then graded unhelpful.
- **Cost**: at most $4 including practice. If that stops it early, only complete sets of eight count.

### Practice before freezing

One shop of each kind (seed 0), with names shown and hidden: 16 runs, $0.08, in
`data/evaluation/agent_on_top/practice-models/`. With names shown the agent never left a column out,
even in the four shops where it should have. With names hidden it did so once, wrongly. So we expect it
to do little better than code only. The agent and the design were left as they were.

## Limits

- The names are clear on purpose. Real tables have names like `sess_cnt_v2`.
- The prompt explains the idea with a different example (training, skill and output). This tests
  whether the model can apply it, not whether it would think of it.
- Four of the eight kinds need a column left out. That share is our choice, so read the results by kind.

## Run it

The analyst was changed because of this study, so these commands now test the new one. To repeat the
study as it was run, check out `d55596e`.

    python3 -m studies.agent_on_top.run_policies --first-seed 1000 --seeds 20 --out <folder>/policies.jsonl
    python3 -m studies.agent_on_top.run_models --first-seed 1000 --seeds 20 --hidden-seeds 10 \
        --out <folder> --limit-usd 3.9 --env-file <file>
    python3 -m studies.agent_on_top.analyse <folder>
