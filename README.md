# Taskspec

**One task schema for every team. An agent writes the specs, the ontology learns new concepts, and the feed ranks itself.**

A product homepage that surfaces "things you need to do" (approve this bill, add that receipt, fix this sync) is fed by many teams. Each new task type usually means a backend change to the feed service, its own action handlers, its own detail view, and a hand-tuned priority. Taskspec turns that into one reviewed JSON file.

```
"Nudge cardholders to add receipts for charges over $75 older than 3 days"
        │
        ▼  agent (Claude) drafts a spec  ──►  validator  ──►  repair with exact errors (≤2x)
        │
        ▼  valid spec over ontology v1
{ "source": {"entity": "transaction", "where": [...]}, "actions": [{"type": "upload_receipt", "primary": true}], ... }
        │
        ▼  instantiate per viewer → normalise to 5 signals via ontology roles → rank (A: rules, B: learned)
```

![Taskspec demo](docs/screenshot.png)

**[Live demo](https://chadtollison.github.io/taskspec/)** · [The ontology](ontology/base.json) · [Example specs](specs/registry.json) · [First 90 days](docs/first-90-days.md)

## What's in it

| Piece | What it does |
|---|---|
| **Ontology** (`ontology/base.json`) | Entities, typed fields, and **semantic roles**: which field is the owner, the deadline, the timestamp, the money, the label, the status. Plus the standard actions every team gets for free. |
| **Universal task schema** | Every task, from every team, is one shape: audience, source query, title copy, ≤3 standard actions, a detail view, grouping, ranking category, and when it resolves itself. |
| **Validator** (`taskspec/spec.py`, `web/core.js`) | Catches what a reviewer would: unknown fields, a numeric operator on a text field, a destructive button as the primary action, copy that overflows, a task that never resolves, an id another team owns. |
| **Ontology extensions** | When a request needs a concept that doesn't exist ("software contract renewal date"), the agent proposes an extension. A human approves it, the ontology bumps a version with a changelog entry, and every team can use the new entity and actions from then on. This is how the schema learns. |
| **Agent** (`taskspec/agent.py`) | Plain English → spec (+ extension if needed). One Claude call, then the deterministic validator, then up to two repair turns that show Claude the validator's exact error paths. The model proposes; the validator decides. |
| **Ranker** (`taskspec/feed.py`) | Roles let *any* task become the same five signals: category prior, urgency (deadline or age), dollars at stake, volume, bias. Variant A is hand-tuned rules. Variant B is a logistic model of "will this person complete it?", trained offline (`taskspec train`, weights in `models/ranker.json`) and then updated online from completes and dismisses. |
| **Conformance suite** (`conformance/`) | The Python package and the browser implementation run the same 38 validation cases and must produce byte-identical rankings against a golden file, in CI. |

## Live demo

Hosted at **[chadtollison.github.io/taskspec](https://chadtollison.github.io/taskspec/)**, rebuilt by CI on every push to main. Locally, `python scripts/build_web.py` writes a single self-contained `dist/index.html`. In it you can:

1. Pick an example or type a task. With Claude available, the live agent writes the spec and you watch it repair itself against the validator.
2. Edit the JSON by hand. It validates as you type and shows what it inferred from the ontology.
3. Try the contract renewal example: the ontology has no concept of a contract, so the agent proposes an extension. Approve it and the ontology becomes v2.
4. Register the task and see it rank in a homepage preview for three different people, with the score broken down, an A/B toggle, and arrows showing how the two variants disagree.
5. Complete or dismiss tasks and watch variant B's weights move.

## Run it

```bash
pip install -e '.[dev]'        # add ',agent' for the Claude-backed agent
pytest -q                      # 59 tests
node --test tests/conformance.test.mjs   # same cases against the browser implementation

taskspec validate specs/registry.json
taskspec feed --viewer 0 --variant B
taskspec draft "Remind admins 60 days before a software contract auto-renews"   # needs: ant auth login, or ANTHROPIC_API_KEY
```

## Retraining the ranker

```bash
taskspec train            # simulate an impression log, split by company, fit, evaluate, write models/ranker.json
```

There are no real users here, so training runs on a simulated impression log: thousands of synthetic companies, every registered task instantiated for a random viewer, the top of the feed shown, and outcomes drawn from a hidden preference model the trainer has to recover. Swap `simulate_events` for a reader of real feed events and the rest is unchanged. Latest run, on held-out companies:

| | Test AUC | Test log loss |
|---|---|---|
| A · rules | 0.780 | n/a |
| B · previous weights | 0.777 | 0.485 |
| **B · retrained** | **0.796** | **0.458** |

These numbers measure the pipeline against simulated behaviour, not real people.

## Design choices

- **Roles over field names.** The ranker never knows that bills have `due_date` and purchase requests have `needed_by`. It asks the ontology for the field whose role is `deadline`. That is what lets one model rank every team's tasks, and lets a brand new entity rank correctly the day it ships.
- **The model proposes, code decides.** Claude is good at turning intent into structure, and bad at being the final word on a production contract. Every output passes the same validator a human-written spec does, and errors go back to the model by path.
- **Learning needs a human in the loop where it's permanent.** Ranking weights can learn automatically because they're cheap to roll back. Ontology changes are versioned and approved, because other teams build on them.
- **Two implementations, one truth.** The browser preview has to match the backend exactly or the preview lies. The conformance suite makes drift a CI failure.

## What I'd do next with real data

Point `taskspec train` at real impression, complete and dismiss events instead of simulated ones, and model position bias; add exposure logging and a proper holdout so the A/B readout means something; make extensions a PR against `ontology/` with owners per entity; add latency budgets per task type (each source query becomes a precomputed materialized view keyed by viewer); and add per-person fatigue so the same nudge doesn't sit at the top for a week.

## Why I built this

I'm applying to work on a homepage task feed, and I wanted to show how I'd think about the platform rather than describe it. Everything here is my own work, written against made-up sample data. It is not affiliated with or endorsed by any company.

MIT licensed.
