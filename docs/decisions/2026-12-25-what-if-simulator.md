# Direction: a what-if simulator for tabular data

Date: 2026-12-25 · Status: **accepted**

This is the active plan, with the agent and build order now in
[`2026-12-25-agent-core.md`](./2026-12-25-agent-core.md) (replacing W4 and steps 3–7). It replaces the sequencing in
[`2026-10-05-scaffold-vs-model.md`](./2026-10-05-scaffold-vs-model.md), and D3–D5 of
[`2026-08-11-showcase-direction.md`](./2026-08-11-showcase-direction.md) once the work below
reaches them. That file's audience, hosting and budget decisions (D1, D2, D6–D8) still hold.

**Section 2 describes the target, not what runs today.** Section 4 marks what is built. The agent
loop itself can still only describe past data: none of its 16 tools simulates a change.

## 1. What we are building

Upload a table or open a demo dataset, then ask what would happen if something changed. An agent
tests several models of the data and returns a range, with the assumptions behind it.

The comparison is Excel's What-If Analysis. Excel needs the user to have written the formulas
already. An uploaded CSV has none, so here the agent has to work out how the columns relate,
and show how far that can be trusted.

## 2. The product

- **Insights on open.** The main drivers and unusual changes, each with a suggested what-if.
- **Three kinds of question**, matching Excel's three tools:

  | Question | Excel equivalent |
  |---|---|
  | What if we raise prices 5%? | Scenario Manager |
  | What gets us to £50k? | Goal Seek |
  | Which input matters most? | Data Table |

- **An answer is a range**, with a before/after chart and the assumptions it rests on.
- **Assumptions can be edited**, and the result recomputes without a model call.
- **The trace** shows which models were tried, which were rejected, and why.
- **Scenarios can be saved and compared.**
- **A Studies page** shows the experiments behind the design, including rejected ideas. Features
  link to the study that shaped them.

## 3. Decisions

### W1 — Every link between columns says where it came from

- **exact**: an identity that holds in the data, such as revenue = price × units;
- **estimated**: fitted from the data, with a range;
- **assumed**: supplied by the user.

### W2 — Estimate when cause is unproven, and say so

An estimate that the data cannot prove is causal is shown as a range labelled "estimated, not
proven", with an assumption the user can edit. The simulator declines only when the data has no
usable signal for the question.

Declining every unproven question would decline nearly all of them, because uploaded data is
rarely from an experiment. The cost of this choice is that a labelled estimate can still be wrong.

This is a real risk, not a theoretical one. "What if we add 5 staff?" was put to
`demo/datasets/operational_delivery.csv` with three ordinary regressions of delivery days:

| Regression includes | Predicted change |
|---|---|
| staff | 0.20 days faster |
| staff, order volume | 0.66 days faster |
| staff, order volume, region | 0.31 days faster |
| **truth: staff is not used to generate delivery days** | **none** |

In all three the staff coefficient is at least four standard errors from zero. So a small error
bar on one model is not enough: disagreement between plausible models has to widen the range.

### W3 — The invariant stays, extended to scenarios

The LLM plans and interprets; deterministic code computes. Every number comes from the data, from
code, or from the user. A scenario value read out of a question ("5%") is checked against the
question's text before it is used.

### W4 — One engine

The investigation loop becomes the only engine. The chat chain and its four plan templates are
retired once the loop covers a what-if from end to end. SEC filings leave the main path. What
depends on the chain is mapped before anything is deleted.

The guest tier runs on that chain, so it needs a replacement with a spend cap before then.

### W5 — Studies settle design decisions

Each study states its question and its decision rule before it runs, and is published whichever
way it comes out.

| Question | Decides |
|---|---|
| Does the loop beat a single model call? | whether the loop earns its cost |
| Do 80% ranges contain the truth about 80% of the time? | how ranges are computed |
| How often is an effect claimed that is not there? | when to warn or decline |
| Does the critic catch bad models? | whether the critic stays |
| How many automatic insights are noise? | how strict the filter is |

Generated data makes these scorable, because the true effect is known.

**The scaffold-vs-model study is paused, not deleted.** It was built but never run. Its case
generator, ablation switches, bare-model condition and runner are the starting point for the first
and fourth questions. Its recorded predictions stay as written, and apply only to that study.

## 4. Sequence

Each step is reviewed before the next starts.

1. **Demo dataset.** Small sales data with known true effects, including one misleading link.
   *Built 2026-12-25:* `scripts/build_sales_dataset.py` writes `demo/datasets/shop_sales.csv`.
2. **First working screen.** `/what-if` opens the shop data, with sliders, a range, a weekly chart
   and editable assumptions. One model, fitted with the time of year held fixed.
   *Built 2026-12-25:* `agentic/simulation/`, `POST /v1/what-if/{dataset}/simulate`.
   *Removed 2026-12-26:* the sliders, their chart and that endpoint. They used a second model that could
   disagree with the agent's, and ignored a person's corrections. People type a question instead. The demo
   shop is now `demo/datasets/shop_ads.csv`, from study 2's generator (`both`, seed 4). It was picked because
   it shows the judgement mattering, so it is an illustration, not evidence.
3. **Ask in words.** The agent turns "what if we raise prices 10%?" into a scenario.
4. **The loop.** Several competing models, a range that reflects their disagreement, and a critic
   checking for confounding and for values outside the data. The trace shows its work.
5. **Your own data.** CSV upload with the outcome and drivers found by the agent, automatic
   insights, and saved scenarios.
6. **Studies page,** starting with range coverage and false effects on generated data.
7. **Retire the chat chain** (W4), rebuild the README around what works, and deploy.

The product is the app. There is no command-line version.

## 5. Not doing

- General forecasting. A what-if compares two versions of the same period.
- Claiming cause from observational data.
- Editing spreadsheets, or importing Excel formulas.
