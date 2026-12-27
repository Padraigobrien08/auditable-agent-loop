# Direction: insights first, what-ifs second

**Status:** approved 2026-12-27. Insights still come first, but how they are found is replaced by
[`2026-12-27-one-target.md`](./2026-12-27-one-target.md). Changes the order in
[`2026-12-25-agent-core.md`](./2026-12-25-agent-core.md); the rest of it stands.

## Why

A what-if about one table is mostly a fixed recipe. Our studies showed code does that better, and left the
agent one judgement to make. Looking for patterns with no question asked has no recipe: what to test next
depends on what was just found, and on knowing what the columns mean.

## How it works

Rebuilt on 2026-12-27, after a first version where the agent chose what to test did worse than a script
that tests everything (F22).

1. **Code tests every simple pattern** on the first two thirds of the months: links at delays up to a
   year, yearly high points, and trends. It corrects for the number of tests of each kind.
2. **Code checks which column of a link comes first**, and says they move together if neither clearly does.
3. **One agent investigates each pattern**, all at the same time. It must say of every other column whether
   it could be behind the pattern, and code then allows for the ones it names. It must say what its
   explanation predicts, and code tests that. Then it concludes: what explains the pattern, what would
   prove that wrong, and whether it is obvious.
4. **Code tests what is left once** on the last third, stricter the more claims there are (Holm's
   correction).
5. The page shows what held up, what did not, what could not be checked, and what was explained away.

The agents have no optional steps, because in our studies optional steps were skipped (F11).

The agent's explanation of a pattern is shown as unchecked, because code cannot test it.

**Alternative not taken:** stop after step 2 and add step 4. That is study 4's opponent. It is free, and it
already finds all six known patterns in the climate data. It cannot say which patterns another column
explains away, or why one matters.

**When this is wrong:** with hundreds of columns, correcting for every test hides real patterns, and an
agent choosing where to look could do better.

## Steps

1. One agent on climate data. *Built and replaced 2026-12-27.*
2. A few real runs, to see what it does. *Done 2026-12-27:* a script that tests everything found more
   (F22), and one insight had its order backwards (F23).
3. Code finds the patterns and one agent investigates each. *Built 2026-12-27.* Five real runs changed no
   result on the climate data (F25, F26), which has few common causes to find.
4. **Study 4:** rules that need no AI against the script with agents, on made-up data with known patterns and
   known common causes. *Drafted 2026-12-27:* [`studies/agents_on_patterns/`](../../studies/agents_on_patterns/README.md). If the agents do not beat the best such rule, it replaces them, and the project is presented as a study of where agents help.
5. Uploads, and asking a what-if about an insight. The what-if agent handles only weekly data and
   percentage changes so far.
