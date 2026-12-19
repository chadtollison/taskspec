"""Turn specs into feed items and rank them. Any task from any team becomes the same five signals,
because the ontology says which field is the deadline, the timestamp and the money."""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from datetime import date
from typing import Any

from .ontology import Ontology
from .spec import effective_spec

FEATURES = ["bias", "category", "urgency", "impact", "volume"]
BASELINE = {"bias": 0.0, "category": 0.35, "urgency": 0.4, "impact": 0.25, "volume": 0.0}


def _days(a: str, b: str) -> float:
    return (date.fromisoformat(a) - date.fromisoformat(b)).days


def _empty(v: Any) -> bool:
    return v is None or v == ""


def test(row: dict, c: dict, now: str) -> bool:
    v, op, x = row.get(c["field"]), c["op"], c.get("value")
    if op == "eq": return v == x
    if op == "neq": return v != x
    if op == "in": return v in x
    if op in ("gt", "gte", "lt", "lte"):
        if v is None: return False
        return {"gt": v > x, "gte": v >= x, "lt": v < x, "lte": v <= x}[op]
    if op == "is_null": return _empty(v)
    if op == "not_null": return not _empty(v)
    if op == "older_than_days": return not _empty(v) and _days(now, v) > x
    if op == "within_days": return not _empty(v) and 0 <= _days(v, now) <= x
    return False


def instantiate(spec: dict, o: Ontology, rows_by_entity: dict, viewer: dict, now: str) -> list[dict]:
    s = effective_spec(spec, o)
    if not any(r in viewer["roles"] for r in s["audience"]["roles"]):
        return []
    ent = s["source"]["entity"]
    rows = [r for r in rows_by_entity.get(ent, []) if all(test(r, c, now) for c in s["source"]["where"])]
    rows = [r for r in rows if not all(test(r, c, now) for c in s["resolve_when"])]
    if s["audience"]["scope"] == "self":
        rows = [r for r in rows if r.get(s["audience"]["owner_field"]) == viewer["name"]]
    if not rows:
        return []
    g = s.get("grouping")
    if g and len(rows) >= g["min_items"]:
        return [{"key": f'{s["id"]}:group', "spec": s, "rows": rows, "grouped": True}]
    return [{"key": f'{s["id"]}:{r["id"]}', "spec": s, "rows": [r], "grouped": False} for r in rows]


def features(item: dict, o: Ontology, now: str) -> dict[str, float]:
    r, rows = item["spec"]["ranking"], item["rows"]
    urgency = 0.0
    if r.get("due_field"):
        soonest = min(_days(x[r["due_field"]], now) for x in rows)
        urgency = 1.0 if soonest <= 0 else max(0.0, 1 - soonest / 30)
    elif r.get("age_field"):
        oldest = max(_days(now, x[r["age_field"]]) for x in rows)
        urgency = min(1.0, max(0.0, oldest / 30))
    impact = 0.0
    if r.get("amount_field"):
        amt = sum(float(x.get(r["amount_field"]) or 0) for x in rows)
        impact = min(1.0, math.log10(1 + amt) / 5)
    return {"bias": 1.0, "category": o.categories[r["category"]]["prior"], "urgency": urgency,
            "impact": impact, "volume": min(1.0, math.log2(len(rows)) / 4)}


def _sigmoid(z: float) -> float:
    return 1 / (1 + math.exp(-z))


MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "ranker.json"
# Hand-set starting weights, used before any training run and as the start of the first one.
PRIOR_WEIGHTS = {"bias": -2.2, "category": 1.6, "urgency": 1.9, "impact": 1.2, "volume": 0.4}


def init_model(path: str | Path | None = MODEL_PATH) -> dict:
    """Variant B as shipped: the weights from the last offline training run, if there is one."""
    p = Path(path) if path else None
    if p and p.exists():
        return {"w": dict(json.loads(p.read_text())["w"]), "n": 0}
    return {"w": dict(PRIOR_WEIGHTS), "n": 0}


def score(x: dict, variant: str, model: dict) -> float:
    if variant == "A":
        return sum(x[f] * BASELINE[f] for f in FEATURES)
    return _sigmoid(sum(x[f] * model["w"][f] for f in FEATURES))


def rank(items: list[dict], o: Ontology, now: str, variant: str = "B", model: dict | None = None) -> list[dict]:
    model = model or init_model()
    out = []
    for it in items:
        x = features(it, o, now)
        out.append({**it, "x": x, "score": score(x, variant, model)})
    return sorted(out, key=lambda i: -i["score"])


def learn(model: dict, x: dict, label: int, lr: float = 0.3) -> dict:
    """One SGD step on log loss. label 1 = completed, 0 = dismissed."""
    m = copy.deepcopy(model)
    g = _sigmoid(sum(x[f] * m["w"][f] for f in FEATURES)) - label
    for f in FEATURES:
        m["w"][f] -= lr * g * x[f]
    m["n"] += 1
    return m
