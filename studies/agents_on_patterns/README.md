# Study 4: are the agents worth having?

Status: **parked 2026-12-27, before it was run.** The question was too broad: it asked what causes what across a
whole table, two columns at a time. The app now starts from one target column instead
([`2026-12-27-one-target.md`](../../docs/decisions/2026-12-27-one-target.md)). Only practice tables were ever
made, and their results stay below. The design is as it was frozen.

**Question**: code finds the patterns. Does an agent looking at each one make the list of insights more
correct, compared with rules that need no AI?

## The tables

600 months, five columns. A pair of columns moves together, and often a third is involved. In the numbers
these cases look alike, most of all when effects happen within the month.

| Kind | What is true | Right answer for the pair | Example |
|---|---|---|---|
| real | one causes the other | keep | flu cases, flu medicine sales |
| common_cause | the third causes both | **drop** | ice cream sales, outdoor pool visits (temperature) |
| common_cause_and_real | both of the above | keep | beach visits, ice cream sales (temperature) |
| step_in_between | one acts through the third | keep | lightning strikes, fire damage claims (wildfires) |
| result | both cause the third | keep | web visits, online orders (website server load) |

Eight stories for common_cause and four for each other kind, half with delays of one to three months.
Practice uses other stories. A table is right if every real link is reported and no false one is.

**The score** is out of 100: halfway between the share of common_cause tables with no false link, and the
share of other tables that are right. Reporting everything scores about 50, and so does reporting nothing,
so it does not depend on how many false links we planted.

## Who is compared

All use the app's own search, scan and final test. They differ only in what they say is behind a pattern.

- **agents**: one real agent for each pattern, as in the app.
- **agents, names hidden**: columns called `metric_a` and so on.
- **code_only**: suspects nothing.
- **allow_for_all**: allows for every other column. **The rival**, because it did best of the rules that
  need no AI.
- **what_came_first**: allows for a column if it clearly comes before both.
- **ideal**: knows which columns cause both. It is not perfect, because real links can be weak.

## Free practice, seeds 0 to 15

| Score | code_only | what_came_first | allow_for_all | ideal |
|---|---|---|---|---|
| Overall | 52 | 66 | **82** | 94 |
| Same month | 62 | 62 | **75** | 100 |
| With delays | 42 | 70 | **89** | 89 |

So the most the agents can gain on the rival is about 12 points, all of it in same-month tables. With
delays, allowing for everything is already as good as knowing the answer.

Practice also found a fault in the app. It allowed for a common cause at one moment only, so with delays
even the ideal kept out only 2 of 8 false links. It now allows for the cause's previous six months as well,
and the ideal keeps out all 8. The table above is after that change.

## Practice with the real model

**First, 20 runs, $0.22** (seeds 0 and 1, names shown and hidden, prompt version 3), in
`data/evaluation/agents_on_patterns/practice-models/`. With names shown the agents were right on the same 7 of
10 tables as the rival, because they called too many columns a common cause. Their reasons were often
right and the label wrong, so the question was changed (prompt version 4, F29 in `studies/FINDINGS.md`). The
tables, the scoring and the rules were left as they were.

**Second, the same 20, $0.24** (prompt version 4), in `practice-models-2/`. With names shown:

| | First | Second |
|---|---|---|
| Common causes caught, of 8 | 7 | 8 |
| Other columns wrongly blamed, of 70 | 13 | 4 |
| Tables right, of 10 (the rival: 7) | 7 | 7 |

With names hidden the agents blamed nothing either time. In the second practice one agent said that more
passengers lead to more flights, which is a fair answer our key marks wrong. So one study story with the
same doubt, ad spend and shop sales, was replaced: strong sales can raise ad spend. The agents were not
changed again.

## Design

- **Tables**: 48 of each kind, 240 in total, seeds 1000 to 1047. By simulation from the practice tables,
  if the agents judge 9 tables in 10 like the ideal, rule 1 passes 78% of the time. With 32 it is 58%.
  At 8 in 10 they are about level with the rival, and rule 1 passes 7% of the time.
- **Names hidden**: the first 16 of each kind are run again, 80 in total.
- **Rule 1**: the agents stay if their score is above the rival's, with the 95% range above zero, on the
  same tables. If not, the app allows for every other column itself, and agents only write explanations.
- **Rule 2**: names matter if the score is higher with them than without, with the 95% range above zero.
- **Also reported, with no rule**: same month and with delays apart, and what the agents said of the third
  column.
- **Failed runs**, where an agent never concluded, are tried up to three times, then scored as they stand.
- **Estimated cost**: about $3.80 for 320 runs, at the $0.012 a run seen in practice. If a limit stops it early, only complete sets of five kinds count.

## Limits

- The stories were written to have a clear answer that general knowledge gives. Real columns are murkier.
- Five kinds we chose, effects we chose, one small model.
- With five columns, allowing for everything is cheap. With fifty it would use up the data, and the rival
  would do worse. This study cannot show that.
- It scores which links are reported. It does not score the agents' explanations.

## Run it

    python3 -m studies.agents_on_patterns.run_policies --first-seed 1000 --seeds 48 --out <folder>/policies.jsonl
    python3 -m studies.agents_on_patterns.run_models --first-seed 1000 --seeds 48 --hidden-seeds 16 \
        --out <folder> --limit-usd <limit> --env-file <file>
    python3 -m studies.agents_on_patterns.analyse <folder>
