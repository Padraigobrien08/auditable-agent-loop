# Direction: one target column, one experiment at a time

**Status:** approved 2026-12-27. Replaces "one agent for each pattern" in
[`2026-12-27-insights-first.md`](./2026-12-27-insights-first.md) as the way the app looks for insights. That
version still runs at `/insights` until this one has been tried with a real model.

## Why

Padraig's point: the search claimed too much and tried to do too much at once.

- It tested columns two at a time, but several columns together usually explain one.
- It gave one answer for every row, but an effect can differ between rows.
- Each agent judged causes, picked a test and explained it, and never built on a result.

In study 4's practice, all four wrong judgements were contradicted by another agent in the same run, since
each worked alone on a link. A single target needs far fewer judgements.

## The freer version, `?mode=free`

Padraig, later the same day: the steps below are too rigid. Each fixed step had solved a problem, but together
they left the agent filling in a form. So the rules of evidence stay fixed and the path is free.

- **The agent chooses each step**: look at a day or a year closely, make a new column from what it knows, test a
  change, let code search every simple change, or stop.
- **Two questions stay required**: which columns are results of the target, and at the end, what happened in the
  periods still badly wrong. In studies 1 to 3 the model skipped what was optional.
- **Every try is counted.** It has 12 of its own, and the k-th must pass a bar k times as strict as the first
  (alpha spending). All its bars add up to 2.5%, and the searches share another 2.5%. Looking is free.
- **New columns are built from simple conditions**, not from code the agent writes.

*First five real runs, 2026-12-27:* it held up, but all five copies made the same opening moves and none of their
columns was kept (F45 to F47). Several agents will need different jobs, not more freedom.

**The goal, in Padraig's words:** "perfect results are not the goal here, a robust production level flexible multi
agent system is". So results decide whether a part is honest and useful, and are not something to polish.

**Alternative not taken:** letting the agent write Python in a sandbox. It could test anything, but the steps
would be harder to read, and hidden tries harder to count. It is the next step if the conditions prove too few.

**When this is wrong:** if the model wanders or stops at once. Then the fixed versions below, kept as
`?mode=code` and `?mode=agent`, are better, and a study should say which.

## The team, `?mode=team`

Built 2026-12-27 in `analyst/team.py`, because five copies of one agent all did the same thing (F45). The page
`/explain` runs it and shows the investigators side by side. *First three real
runs, 2026-12-27:* different questions, nothing broke, and four faults of ours came to light (F48 to F50). Three
more confirmed the fixes (F51). The team has yet to find something the search did not.

1. The lead says which columns are results. Code runs its search once, for everyone.
2. The lead gives up to three investigators different questions. They work at the same time.
3. Code tests what they found again, together. The lead may ask for one more round, then sums up.

**What makes it dependable**, each with a test that breaks something on purpose:

- Investigators share nothing: each has its own conversation and its own copy of the table and results.
- Money and the chance of being fooled are divided before anyone starts, so finishing order changes nothing.
- Findings are sent as they are proven. A crash loses only later work, and the answer names the question left open.
- After two minutes the lead goes on without the late ones, and counts all their money as spent.
- If the lead gives no usable jobs, code gives its usual ones. If the model is down, code's search still answers.
- Investigators are not shown the worst days, which drew all five to the same one. They can ask for the worst days of
  a kind, such as rainy ones.

**Alternative not taken:** agents talking to each other in one conversation. More flexible, but it costs more, is hard
to replay, and tends to make them agree. An agent framework was not used either: the hard parts here are the shared
bar and the retest, which a framework would not provide.

**When this is wrong:** if the questions depend heavily on each other, or one agent does as well for less.

**Known limits:** a thread that hangs cannot be ended, only left behind. If a visitor leaves, up to one call an agent
may finish and go uncounted. A run lives in one server process, and a restart ends it
(what it had done is saved, see below).

## Looking a day up

Agents can look up what NOAA recorded in Washington on one day (`analyst/records.py`). Code also adds the record to each
of the days the regression got most wrong. It is for saying what happened, not for predicting better (F52).

- **How unusual, not only what.** Code says how the day compares with the others the agent may see. "It rained" explains
  nothing where it often rains.
- **The agent may call an event recorded only if** something stands out that day and the record has every name it used.
  If nothing stands out, code calls it no idea, and if a name is missing, a guess. In real runs the agent said "recorded" of
  every day, so this check matters (F53). This does not check the meaning: a claim with no name in it can still be wrong. So the page
  always shows the record beside it, and says it may not be the reason.
- **Chosen: a small file in the repo.** The same answer every time, nothing to fail in the middle of a run, and no text
  from the open internet that could steer an agent. It would be wrong for uploaded data, whose place and dates we
  cannot know.
- **Not chosen: Open-Meteo** (an estimate: 27 mm on 7 September 2011, where the station measured 72), **Wikipedia's daily news** (mostly
  unrelated, which invites stories) and **live web search**.
- **Known limit.** Held-back days are refused, although the file has them.

## Saved runs

Each step is saved before the visitor sees it, as a row of its own (`analyst_run_events`, append only). So a restart
keeps every step up to that point, and a run reads back exactly as it was sent. `/explain?run=<id>` opens one, and can play
it again without a model. This also works with live runs switched off.

- **One real run ships with the page** (`/explain?run=example`), so there is something to replay on a new server, with live
  runs off, or with no server at all. It is run 3 of the practice runs in F53, unedited, and a test fails if it differs
  from the recording. It shows faults fixed since, such as "guess: nothing stands out", and the page says so.
- **Saving never breaks a run.** If the database fails, the run goes on unsaved. After one lost step nothing more is
  saved, so a saved run never has a hole in it.
- **Not chosen: carrying on after a restart.** That needs a separate worker and every agent's conversation saved. A run
  takes half a minute and costs $0.07, so starting again is cheaper. It would be wrong for runs of many minutes.
- **Not chosen: saving once, at the end.** One write instead of about 40, but a crash would lose everything.
- **Known limits.** A run that was cut off is only called that after 15 quiet minutes. Finished runs on the page are the
  latest five. Nothing is ever deleted. Anyone with a run's address can open it: it holds public data and nothing a
  visitor typed.

## How the fixed versions work

1. **Pick a target column.** For now it is bike rides or global temperature.
2. **The agent says of each other column whether it could be a result of the target.** Results are left out,
   because they make a regression look good and mean nothing.
3. **Code fits a plain regression** on the rest, and shows where it misses.
4. **Code tries every experiment** (a delay, a curve, two columns acting together, or an effect that differs
   between groups), keeps the best, and looks again, up to four times. The bar is stricter the more it tries.
   In the other mode, `?mode=agent`, the agent picks four, one at a time.
5. **Code keeps a change only if it predicts time left out of the fit clearly better**, both than before and
   than leaving the column out altogether.
6. **The agent says what code can't know**: what each result means, and what happened in the six periods the
   regression got most wrong, with how sure it is. The page marks all of it as not checked.
7. **Code tests what is left once** on the last third of the months, stricter the more claims there are.

It says what goes together, not what causes what.

**Alternative not taken:** one flexible model, such as boosted trees, that learns combinations and
differences by itself. It would often predict better. It is harder to put into words, and leaves the agent
little to do.

**When this is wrong:** when two changes only help together, because each is judged alone. And with very few
rows, because leaving years out and holding a third back both use them up.

## Next

1. A few real runs, to see what the agent picks. *Done 2026-12-27:* nothing was kept, and there was almost
   nothing to find (F33, F34).
2. A second dataset where effects are known to differ between rows. *Checked 2026-12-27:* hourly bike rides
   in Washington DC have plenty to find (F35, F36). *Built 2026-12-27:* the loop handles hourly rows, an effect
   can differ by hour of the day, and bikes are the first example at `/explain`. *Practice, five real
   runs:* the agent found the biggest effect at once, then stalled (F38, F39). *Changed after that:* code now
   does the searching by default and the agent does the explaining. Neither that mode nor the
   freer one has met a real model yet.
3. A study on the unseen days: does the agent choose better experiments than a script that tries them all?
   The script never makes anything up but misses more (F40), so a good guesser could win.
4. The target from a person's question, and several agents trying different next steps side by side.
