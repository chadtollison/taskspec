"""One task schema for every team. Validation mirrors web/core.js exactly (see /conformance)."""
from __future__ import annotations

import copy
import re
from typing import Any

from .ontology import Issue, Ontology

ALLOWED_TOP = ["id", "version", "owner_team", "title", "body", "audience", "source", "actions",
               "detail_view", "grouping", "ranking", "resolve_when", "expire_after_days"]
OPS = {
    "eq": "any", "neq": "any", "in": "list", "gt": "num", "gte": "num", "lt": "num", "lte": "num",
    "older_than_days": "date", "within_days": "date", "is_null": "none", "not_null": "none",
}
FORMATS = ["text", "money", "date", "user", "status", "percent", "number"]
NUMERIC = ["money", "number", "percent"]
ID_RE = re.compile(r"^[a-z][a-z0-9_]{2,47}$")
HOLE = re.compile(r"\{(\w+)\}")

__all__ = ["Issue", "validate_spec", "effective_spec", "OPS", "FORMATS"]


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate_spec(spec: Any, o: Ontology, others: list[dict] | None = None) -> list[Issue]:
    errs: list[Issue] = []
    err = lambda p, m: errs.append(Issue(p, m))  # noqa: E731
    if not isinstance(spec, dict):
        err("", "Spec must be a JSON object")
        return errs
    for k in spec:
        if k not in ALLOWED_TOP:
            err(k, f'Unknown key "{k}"')

    sid = spec.get("id")
    if not isinstance(sid, str) or not ID_RE.match(sid):
        err("id", "snake_case, 3 to 48 characters, starting with a letter")
    elif any(x.get("id") == sid for x in (others or [])):
        err("id", f'"{sid}" is already registered by another team')
    if "version" in spec and not (_is_int(spec["version"]) and spec["version"] >= 1):
        err("version", "Positive integer")
    if not isinstance(spec.get("owner_team"), str) or not spec["owner_team"].strip():
        err("owner_team", "Every task needs an owning team for on-call and metrics")

    src = spec.get("source")
    entity = None
    if not isinstance(src, dict):
        err("source", "Required: { entity, where }")
    else:
        if src.get("entity") not in o.entities:
            err("source.entity", f'Unknown entity "{src.get("entity")}". The ontology has: {", ".join(o.entities)}. '
                                 "If it is truly new, propose an extension.")
        else:
            entity = src["entity"]
        where = src.get("where")
        if not isinstance(where, list) or not where:
            err("source.where", "Give at least one condition so the task does not match every row")
        elif entity:
            for i, c in enumerate(where):
                _check_cond(c, f"source.where[{i}]", o, entity, err)

    a = spec.get("audience")
    people = o.raw["roles_for_people"]
    if not isinstance(a, dict):
        err("audience", "Required: { roles, scope }")
    else:
        roles = a.get("roles")
        if not isinstance(roles, list) or not roles:
            err("audience.roles", "At least one role")
        else:
            for i, r in enumerate(roles):
                if r not in people:
                    err(f"audience.roles[{i}]", f'Unknown role "{r}". Use: {", ".join(people)}')
        if a.get("scope") not in ("self", "org"):
            err("audience.scope", '"self" (rows that belong to the viewer) or "org" (all rows)')
        if a.get("scope") == "self" and entity:
            of = a.get("owner_field") or o.field_by_role(entity, "owner")
            if not of:
                err("audience.owner_field", f"{entity} has no owner field in the ontology; name a user field")
            elif (o.field(entity, of) or {}).get("type") != "user":
                err("audience.owner_field", f'"{of}" must be a user field of {entity}')

    def copy_ok(s, p, mx, extra=()):
        if not isinstance(s, str) or not s.strip():
            err(p, "Required")
            return
        if len(HOLE.sub("xxxxxxxxxx", s)) > mx:
            err(p, f"Keep it under {mx} characters once filled in")
        if entity:
            for f in HOLE.findall(s):
                if not o.field(entity, f) and f not in extra:
                    err(p, f"{{{f}}} is not a field of {entity}")

    copy_ok(spec.get("title"), "title", 80)
    if "body" in spec:
        copy_ok(spec["body"], "body", 160)

    acts = spec.get("actions")
    if not isinstance(acts, list) or not acts:
        err("actions", "At least one action")
    else:
        if len(acts) > 3:
            err("actions", "At most 3 actions keeps the feed scannable")
        prim = sum(1 for x in acts if isinstance(x, dict) and x.get("primary"))
        if prim != 1:
            err("actions", f"Exactly one action must be primary (found {prim})")
        for i, x in enumerate(acts):
            p = f"actions[{i}]"
            d = o.actions.get(x.get("type")) if isinstance(x, dict) else None
            if not d:
                err(p + ".type", f'Unknown action "{x.get("type") if isinstance(x, dict) else x}". '
                                 f'Standard actions: {", ".join(o.actions)}')
                continue
            if entity and d["applies_to"] != "*" and entity not in d["applies_to"]:
                err(p + ".type", f'"{x["type"]}" does not apply to {entity}')
            if "label" in x and (not isinstance(x["label"], str) or len(x["label"]) > 24):
                err(p + ".label", "Text under 24 characters")
            if d.get("destructive") and x.get("confirm") is not True:
                err(p + ".confirm", f'"{x["type"]}" is destructive, so it needs "confirm": true')
            if d.get("destructive") and x.get("primary"):
                err(p + ".primary", "A destructive action cannot be the primary button")

    dv = spec.get("detail_view")
    fields = dv.get("fields") if isinstance(dv, dict) else None
    if not isinstance(fields, list) or not fields:
        err("detail_view.fields", "List 1 to 8 fields")
    else:
        if len(fields) > 8:
            err("detail_view.fields", "At most 8 fields")
        for i, f in enumerate(fields):
            p = f"detail_view.fields[{i}]"
            if not isinstance(f, dict) or not entity:
                continue
            if not o.field(entity, f.get("key", "")):
                err(p + ".key", f'"{f.get("key")}" is not a field of {entity}')
            if "format" in f and f["format"] not in FORMATS:
                err(p + ".format", "Use: " + ", ".join(FORMATS))

    if "grouping" in spec:
        g = spec["grouping"]
        if not isinstance(g, dict) or not _is_int(g.get("min_items")) or g["min_items"] < 2:
            err("grouping.min_items", "Integer, at least 2")
        copy_ok(g.get("title") if isinstance(g, dict) else None, "grouping.title", 80, ("count", "total"))

    r = spec.get("ranking")
    if not isinstance(r, dict):
        err("ranking", "Required: { category }")
    else:
        if r.get("category") not in o.categories:
            err("ranking.category", "Use one of: " + ", ".join(o.categories))
        if entity:
            for k in ("due_field", "age_field"):
                if k in r and (o.field(entity, r[k]) or {}).get("type") != "date":
                    err("ranking." + k, "Must be a date field")
            if "amount_field" in r and (o.field(entity, r["amount_field"]) or {}).get("type") not in NUMERIC:
                err("ranking.amount_field", "Must be a money or number field")
            eff = effective_spec(spec, o)
            if not eff["ranking"].get("due_field") and not eff["ranking"].get("age_field"):
                err("ranking", f"{entity} has no deadline or timestamp in the ontology; set due_field or age_field")

    rw = spec.get("resolve_when")
    if not isinstance(rw, list) or not rw:
        err("resolve_when", "Say when the task resolves itself, so it never goes stale")
    elif entity:
        for i, c in enumerate(rw):
            _check_cond(c, f"resolve_when[{i}]", o, entity, err)
    if "expire_after_days" in spec:
        v = spec["expire_after_days"]
        if not (_is_int(v) and 1 <= v <= 90):
            err("expire_after_days", "Integer from 1 to 90")
    return errs


def _check_cond(c, p, o: Ontology, entity: str, err) -> None:
    if not isinstance(c, dict):
        err(p, "Condition must be { field, op, value }")
        return
    f = o.field(entity, c.get("field", ""))
    if not f:
        err(p + ".field", f'"{c.get("field")}" is not a field of {entity}')
        return
    kind = OPS.get(c.get("op"))
    if not kind:
        err(p + ".op", f'Unknown op "{c.get("op")}". Use: {", ".join(OPS)}')
        return
    if kind == "num" and f["type"] not in NUMERIC:
        err(p + ".op", f'"{c["op"]}" needs a numeric field; {c["field"]} is {f["type"]}')
    if kind == "date" and f["type"] != "date":
        err(p + ".op", f'"{c["op"]}" needs a date field; {c["field"]} is {f["type"]}')
    if kind == "none" and "value" in c:
        err(p + ".value", f'"{c["op"]}" takes no value')
    if kind != "none" and "value" not in c:
        err(p + ".value", "Missing value")
    if kind in ("num", "date") and "value" in c and not _is_num(c["value"]):
        err(p + ".value", "Must be a number")
    if kind == "list" and not isinstance(c.get("value"), list):
        err(p + ".value", '"in" needs an array')
    if f["type"] == "enum" and kind in ("any", "list") and "value" in c:
        vals = c["value"] if isinstance(c["value"], list) else [c["value"]]
        for v in vals:
            if v not in f["values"]:
                err(p + ".value", f'"{v}" is not a {c["field"]} value. Use: {", ".join(f["values"])}')


def effective_spec(spec: dict, o: Ontology) -> dict:
    """Fill in what the ontology already knows (deadline, timestamp, amount, owner)."""
    s = copy.deepcopy(spec)
    ent = (s.get("source") or {}).get("entity")
    s.setdefault("ranking", {})
    s["inferred"] = []

    def fill(obj, key, role):
        if key not in obj:
            f = o.field_by_role(ent, role)
            if f:
                obj[key] = f
                s["inferred"].append(f"{key} = {f} (role {role})")

    fill(s["ranking"], "due_field", "deadline")
    if not s["ranking"].get("due_field"):
        fill(s["ranking"], "age_field", "timestamp")
    fill(s["ranking"], "amount_field", "amount")
    if isinstance(s.get("audience"), dict) and s["audience"].get("scope") == "self":
        fill(s["audience"], "owner_field", "owner")
    return s
