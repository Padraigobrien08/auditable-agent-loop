# Direction: insights first, what-ifs second

**Status:** approved 2026-12-27. Changes the order in
[`2026-12-25-agent-core.md`](./2026-12-25-agent-core.md); the rest of it stands.

## Why

A what-if about one table is mostly a fixed recipe. Our studies showed code does that better, and left the
agent one judgement to make. Looking for patterns with no question asked has no recipe: what to test next
depends on what was just found, and on knowing what the columns mean.

## How it works

1. The agent proposes an idea: a link, a yearly high point, or a trend.
2. Code tests it on the first two thirds of the months. The agent sees the result and goes on.
3. It puts up to five ideas forward. Code tests those once on the last third, and is stricter the more
   there are (Holm's correction).
4. The page shows what held up, what did not, what could not be checked, and every idea tried.

The agent's explanation of a pattern is shown as unchecked, because code cannot test it.

**Alternative not taken:** test every pair of columns and rank them. That is study 4's opponent. It cannot
say which patterns another column explains away, or why one matters, but it may find just as many.

## Steps

1. One agent on climate data. *Built 2026-12-27, run only with scripted agents.*
2. A few real runs, to see what it does. *Done 2026-12-27:* a script that tests everything found more
   (F22), and one insight had its order backwards (F23).
3. **Study 4:** agents against the script that tests everything, on made-up data with known patterns. If
   the agent does not find more real ones without more false ones, no more agents are added, and the
   project is presented as a study of where agents help.
4. If it passes, several agents at once, each with its own idea.
5. Uploads, and asking a what-if about an insight. The what-if agent handles only weekly data and
   percentage changes so far.
