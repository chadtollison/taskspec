"""Offline training for variant B, the learned feed ranker.

The model predicts p(complete) for a feed item from the five ontology signals. In production the
training data would be the feed's impression log: one row per (viewer, item) shown, labelled 1 if
the viewer completed the task and 0 if they dismissed or ignored it.

This repo has no real users, so `simulate_events` builds that log from synthetic companies: random
rows for every entity, every registered task instantiated for a random viewer, the top of the feed
shown, and outcomes drawn from a hidden preference model. The hidden model is what training should
recover, which makes the pipeline testable. Swap `simulate_events` for a reader of real events and
nothing else changes.
"""
from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterable

from .feed import FEATURES, features, instantiate, rank
from .ontology import Ontology

# What simulated people actually do: they act on urgent and important-category work, care about
# dollars less than the old weights assumed, and skip big grouped chores.
HIDDEN_PREFERENCES = {"bias": -3.2, "category": 2.6, "urgency": 3.0, "impact": 0.5, "volume": -0.8}
PEOPLE = ["Dana Kim", "Priya Shah", "Leo Martins", "Ava Brooks", "Carl Diaz", "Nina Park"]
LABELS = ["Northline", "Brightwave", "Cobalt", "Harbor", "Lattice", "Figma", "Gong", "Datadog", "Zendesk"]


def _sigmoid(z: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def _random_rows(o: Ontology, entity: str, now: str, rng: random.Random, n: int) -> list[dict]:
    base = date.fromisoformat(now)
    rows = []
    for i in range(n):
        row: dict[str, Any] = {}
        for k, f in o.entities[entity]["fields"].items():
            t = f["type"]
            if k == "id":
                row[k] = f"{entity[:3]}_{i}"
            elif t == "money":
                row[k] = round(math.exp(rng.uniform(math.log(20), math.log(60000))), 2)
            elif t == "number":
                row[k] = rng.randint(0, 100)
            elif t == "percent":
                row[k] = round(rng.uniform(0, 1.05), 3)
            elif t == "date":
                row[k] = (base + timedelta(days=rng.randint(-90, 45))).isoformat()
            elif t == "user":
                row[k] = rng.choice(PEOPLE)
            elif t == "enum":
                row[k] = rng.choice(f["values"])
            elif f.get("role") == "label":
                row[k] = rng.choice(LABELS)
            else:
                row[k] = rng.choice([None, "note"])
        rows.append(row)
    return rows


def simulate_events(o: Ontology, specs: list[dict], viewers: list[dict], now: str, *,
                    companies: int = 3000, shown: int = 6, seed: int = 7,
                    truth: dict[str, float] = HIDDEN_PREFERENCES) -> list[dict]:
    """Impression log from synthetic companies. Each event: {company, viewer, key, x, label}."""
    rng = random.Random(seed)
    events = []
    for c in range(companies):
        rows = {e: _random_rows(o, e, now, rng, rng.randint(3, 10)) for e in o.entities}
        viewer = rng.choice(viewers)
        items = [it for s in specs for it in instantiate(s, o, rows, viewer, now)]
        # What the feed showed: the top of today's ranking.
        for it in rank(items, o, now, "A")[:shown]:
            x = it["x"]
            p = _sigmoid(sum(truth[f] * x[f] for f in FEATURES))
            events.append({"company": c, "viewer": viewer["name"], "key": it["key"], "x": x,
                           "label": int(rng.random() < p)})
    return events


@dataclass
class Metrics:
    log_loss: float
    auc: float


def predict(w: dict[str, float], x: dict[str, float]) -> float:
    return _sigmoid(sum(w[f] * x[f] for f in FEATURES))


def auc(scores: list[float], labels: list[int]) -> float:
    """Probability a random positive outranks a random negative (ties count half)."""
    pairs = sorted(zip(scores, labels))
    pos = sum(labels)
    neg = len(labels) - pos
    if not pos or not neg:
        return float("nan")
    rank_sum, i = 0.0, 0
    while i < len(pairs):
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        avg_rank = (i + j + 1) / 2  # 1-based average rank of the tie block
        rank_sum += avg_rank * sum(l for _, l in pairs[i:j])
        i = j
    return (rank_sum - pos * (pos + 1) / 2) / (pos * neg)


def evaluate(w: dict[str, float], events: list[dict]) -> Metrics:
    eps = 1e-9
    ps = [predict(w, e["x"]) for e in events]
    ys = [e["label"] for e in events]
    ll = -sum(y * math.log(p + eps) + (1 - y) * math.log(1 - p + eps) for p, y in zip(ps, ys)) / len(ys)
    return Metrics(round(ll, 4), round(auc(ps, ys), 4))


def split(events: list[dict], test_share: float = 0.2) -> tuple[list[dict], list[dict]]:
    """Split by company, so no company's feed is in both sets."""
    test = [e for e in events if e["company"] % round(1 / test_share) == 0]
    train = [e for e in events if e["company"] % round(1 / test_share) != 0]
    return train, test


def fit(events: Iterable[dict], start: dict[str, float], *, epochs: int = 1500, lr: float = 2.0,
        l2: float = 1e-3) -> dict[str, float]:
    """Full-batch gradient descent on L2-regularised log loss. Deterministic."""
    data = [(e["x"], e["label"]) for e in events]
    w = dict(start)
    n = len(data)
    for _ in range(epochs):
        grad = {f: 0.0 for f in FEATURES}
        for x, y in data:
            g = predict(w, x) - y
            for f in FEATURES:
                grad[f] += g * x[f]
        for f in FEATURES:
            reg = 0.0 if f == "bias" else l2 * w[f]
            w[f] -= lr * (grad[f] / n + reg)
    return {f: round(v, 4) for f, v in w.items()}


def train(o: Ontology, specs: list[dict], viewers: list[dict], now: str, start: dict[str, float],
          **sim: Any) -> dict:
    """Simulate, split, fit, evaluate. Returns the model file contents."""
    events = simulate_events(o, specs, viewers, now, **sim)
    tr, te = split(events)
    w = fit(tr, start)
    rules = [sum(x * y for x, y in zip(
        [e["x"][f] for f in FEATURES], [0.0, 0.35, 0.4, 0.25, 0.0])) for e in te]
    return {
        "name": "taskspec-ranker",
        "trained_on": now,
        "data": "simulated impression log (see taskspec/train.py); not real users",
        "features": FEATURES,
        "w": w,
        "events": {"total": len(events), "train": len(tr), "test": len(te),
                   "completion_rate": round(sum(e["label"] for e in events) / len(events), 4)},
        "test_metrics": {
            "rules_A": {"auc": round(auc(rules, [e["label"] for e in te]), 4)},
            "previous_B": evaluate(start, te).__dict__,
            "retrained_B": evaluate(w, te).__dict__,
        },
        "previous_w": start,
        "hidden_preferences": HIDDEN_PREFERENCES,
    }


def save(model: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(model, indent=2) + "\n")
