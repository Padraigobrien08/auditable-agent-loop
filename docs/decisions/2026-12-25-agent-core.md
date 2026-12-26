# Plan: the new agent core

Date: 2026-12-25 · Status: **accepted**. "Order" marks what is built.

Extends [`2026-12-25-what-if-simulator.md`](./2026-12-25-what-if-simulator.md). It
replaces W4 and steps 3–7 there.

## Why a new core

In the current loop, code lists the candidate experiments up front and the model mostly picks their
order. We want the next experiment to depend on what the last one showed. That is a different loop,
and a much smaller one.

## The investigator

One function: `investigate(question, data, budget) -> finding`.

*Changed 2026-12-25.* At first the model chose every experiment. In
[the first study](../../studies/agent_vs_script/README.md) that was right on 44% of shops, against 83%
for a script, mostly because it stopped early and skipped tests. The work is now split:

1. **The model reads the question**: which column changes, by how much, and which column is asked about.
2. **Code runs the standard checks**, every time: the simple view; a main model that allows for every
   column, the season, a trend and delays; whether the effect runs backwards; and how the answer moves
   when each thing is left out.
3. **The model judges every column that moves with the change**: does the change cause it, or would it
   have happened anyway? It must answer for each. Code leaves out the ones it causes.
4. **The model looks for reasons the answer is wrong**, with the tools below.
5. **Code finishes**: one test on unseen weeks, then the what-if.

| Tool | What it does |
|---|---|
| `fit` | try another model |
| `challenge` | test whether an effect is chance, or runs backwards |
| `finish` | give the doubts, and what data would settle it |

Only the judgements in step 3 can change the answer. The data cannot settle them, so the page lists each
one with the answer it would give the other way round, and a person can overrule it without a model call.

*Changed 2026-12-26.* Leaving a column out was first an optional tool. In
[the second study](../../studies/agent_on_top/README.md) the model almost never used it.

Code does all the arithmetic. The model describes a model to fit; it never writes code or numbers.

## Leaving room for several agents

There are two kinds of parallel work, and they arrive at different times.

1. **Parallel experiments, one agent.** The model asks for several independent fits at once. This
   comes with the first version.
2. **Parallel agents.** A lead splits an open question ("how do we grow revenue?") or no question
   at all (insights on upload) into separate leads, runs one investigator on each, and combines
   the findings. This comes later.

A single specific what-if stays with one agent. Its steps depend on each other, so splitting it
adds cost without saving time.

Four rules make the second kind an addition rather than a rewrite:

- **An investigator shares no state.** It gets its data, question and budget as arguments. The lead
  will call the same function many times.
- **Everything goes to one append-only log of events,** each tagged with its investigator. The
  screen, the replay and the studies all read that log, so more agents means more lanes.
- **Budgets divide.** The lead hands out shares of a fixed total, so more agents cannot cost more
  than the limit.
- **Findings are typed,** with effect, range, models tried and doubts, so a lead can compare them
  without reading prose.

No agent framework, message bus or agent roles until a study shows a need.

### The risk that grows with more agents

Ten agents searching the same data will find patterns that are only noise. So the most recent part
of the data is held back. Agents explore the rest, and each finding is checked once on the held-back
part, with a stricter bar the more findings there are. The log counts every model tried, including
the dropped ones.

## Is it any good?

Datasets with one known trap each: a season, a delay, a reversed link, a driver with no effect.
Every version is scored on finding the true effect and on not claiming a false one.

| Study | Compared with |
|---|---|
| Does the agent earn its cost? | one model call; a script that fits every model |
| Do several agents help on open questions? | one agent with the same total budget |

If a simpler version wins, we ship that and publish the result.

## Order

1. The investigator answers the shop ads question, with its steps shown live.
   *Built 2026-12-25* in `analyst/`, then run ten times with a real
   model. Nine ranges held the truth and one run was confidently wrong:
   [`the runs`](../../data/evaluation/analyst/2026-12-25-ads-question/README.md).
2. Trap datasets and the first study.
   *Datasets and scripts built 2026-12-25* in
   [`studies/agent_vs_script/`](../../studies/agent_vs_script/README.md). Finished the same day: the agent was right on
   44% of shops and the best script on 83%, so **the agent should not choose the experiments alone**.
   Redesigned in response: code always runs the standard checks, and the agent reads the question and
   then challenges the result. It can change the answer in one way, by arguing that a column is caused
   by the change, and only if the data shows a link. Tested the same day in
   [`studies/agent_on_top/`](../../studies/agent_on_top/README.md): it added nothing, because it almost
   never used that move. The judgement is now a required
   question that a person can correct. Tested on 2026-12-26 in
   [`studies/ask_directly/`](../../studies/ask_directly/README.md): right on 76% of shops, against 49% for
   code only, so this design stays. All results are in [`studies/FINDINGS.md`](../../studies/FINDINGS.md).
3. Any what-if on the shop data, asked in words. The answer leads the page.
4. CSV upload.
5. The lead agent, for open questions and automatic insights, and the second study.
6. Delete the old app, then the README and deploy.

## What goes

The current version is tagged first, and nothing is deleted until step 6.

- **Kept:** `agentic/simulation/`, CSV reading and profiling, model-call logging, spend limits, the
  study runner's ideas, the what-if page.
- **Removed:** the SEC pipeline, the chat chain, the old loop, projects, accounts and access tiers,
  both MCP servers, and the old run, trace and demo screens.

Without accounts, the public demo needs per-visitor limits and a daily spend cap before deploy.
