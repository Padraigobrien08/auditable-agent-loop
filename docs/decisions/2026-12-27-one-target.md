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

## How it works

1. **Pick a target column.** For now it is bike rides or global temperature.
2. **The agent says of each other column whether it could be a result of the target.** Results are left out,
   because they make a regression look good and mean nothing.
3. **Code fits a plain regression** on the rest, and shows where it misses.
4. **Code tries every experiment** (a delay, a curve, two columns acting together, or an effect that differs
   between groups), keeps the best, and looks again, up to four times. The bar is stricter the more it tries.
   In the other mode, `?chooser=agent`, the agent picks four, one at a time.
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
   does the searching by default and the agent does the explaining. That mode has not met a real model yet.
3. A study on the unseen days: does the agent choose better experiments than a script that tries them all?
   The script never makes anything up but misses more (F40), so a good guesser could win.
4. The target from a person's question, and several agents trying different next steps side by side.
