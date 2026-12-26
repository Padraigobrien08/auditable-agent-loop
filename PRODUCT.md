# Product

## Register

product

## Users

The **primary audience is a technical reviewer** evaluating the engineering — someone who arrives with no account, no context, and little patience, and who forms a judgement in under five minutes. They are not trying to analyse a company; they are trying to find out whether the reasoning is real and whether the claims hold up under a drill-down. See [`docs/demo-script.md`](docs/demo-script.md).

The **modelled end user** is an operator or analyst who needs results they can trust without ambiguity — traceable, isolated, inspectable runs rather than a black-box model answer. They ask a what-if, read the range, change an assumption, and check the evidence behind it. The product is designed for them; it is currently *shown* to reviewers.

Access is tiered by cost (see [`docs/decisions/2026-08-11-showcase-direction.md`](docs/decisions/2026-08-11-showcase-direction.md)): **replay** of recorded investigations with no account, a **guest** tier running the deterministic chain in one click, and an **adaptive** tier running the full agentic loop, unlocked by an invite code at registration.

## Product Purpose

A **what-if simulator for tabular data**. A user uploads a table or opens a demo dataset and asks what would happen if something changed. An agent loop tests several models of the data, challenges them, and returns a range with the assumptions behind it, which the user can edit and rerun. It also surfaces the main drivers and unusual changes without being asked. The plan is [`docs/decisions/2026-12-25-what-if-simulator.md`](docs/decisions/2026-12-25-what-if-simulator.md).

**Built today:** a first what-if screen (`/what-if`) over one demo dataset, with sliders, ranges and editable assumptions; and, separately, the investigation loop over past data. **Not built yet:** asking what-ifs in words, competing models, simulating uploaded data, automatic insights and the Studies page.

The governing invariant: **the LLM plans and interprets; deterministic code computes.** No number in a trace is produced by a language model.

Success is a run the user trusts: every claim links to evidence, every experiment has typed inputs and outputs, every run is reproducible from persisted structured state, and the interface never implies more certainty than the evidence supports. Uncertainty and failure are first-class outputs — `insufficient_evidence` is a valid, honest answer, not a degraded one.

Every link between columns is labelled **exact**, **estimated** or **assumed**. An estimate the data cannot prove is causal is shown as a range and labelled "estimated, not proven".

SEC EDGAR is one data adapter, and is leaving the main path. The loop, evidence model and trace run over any uploaded table.

## Brand Personality

Precise, trustworthy, calm. Quiet, exact, auditable — the answer earns trust by showing its work, not by asserting confidence. Voice is specific and literal: name the metric and the finding, surface what weakens the claim, avoid marketing cadence. The interface recedes so the analysis is the hero; low chrome, neutral ground, no decoration competing with the content.

## Anti-references

- **AI-slop warmth** — cream/sand body backgrounds, glassmorphism, serif display faces, soft gradient glow. (The warm/editorial direction explicitly rejected during design; it read as generic and undermined the "precise/technical" trust signal.)
- **Generic SaaS** — the hero-metric template (big number + small label + gradient), identical icon-card grids, gradient heroes, a tracked-uppercase eyebrow above every section.
- **Cluttered enterprise dashboard** — dense competing chrome, low-hierarchy data dumps, everything visible at once. Density without hierarchy is the opposite of the "calm" goal.

## Design Principles

- **Show your work.** Trust is earned by inspectability, not claimed. Every answer traces to persisted runs, artifacts, and evidence; the "View trace / Evidence / Critic" paths are first-class, not buried.
- **Deterministic core, honest surface.** The numbers come from deterministic code; the model selects and interprets. The UI never implies more certainty than the evidence supports — confidence reads, blocking caveats, and an explicit "what weakens the claim" are part of the answer, not fine print.
- **Uncertainty is an answer.** A run that stops on `insufficient_evidence` has succeeded at being honest. Typed termination reasons and `supported` / `weakened` / `rejected` / `inconclusive` hypothesis states are surfaced as outcomes, never buried as errors.
- **Quiet confidence.** Neutral zinc ground, restrained accent, one job per screen. The content is the hero; the interface should read as considered and get out of the way.
- **Frictionless entry.** A visitor reaches a real, finished investigation with no sign-up and no empty input box, and can run their own in one click. The first screen shows work already done, not a login wall.
- **One system across surfaces.** Chat, runs, trace, and artifacts share a single visual language. Leaving the chat to inspect evidence should feel like the same product, not a different app.

## Accessibility & Inclusion

WCAG 2.1 AA. Body text ≥4.5:1 against its ground (including placeholder text); large/label text ≥3:1. Every animation has a `prefers-reduced-motion` alternative. Full keyboard navigation with a visible focus state on every interactive element. Semantic status color (confidence good/medium/bad, caveat warning/info) must remain distinguishable by more than hue and must clear contrast on the dark ground.
