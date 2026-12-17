"""The shared ontology: entities, typed fields with semantic roles, and standard actions.

The ontology is data (ontology/base.json). It grows through *extensions*: the agent proposes one
when a request needs a concept that doesn't exist yet, a human approves it, and every team can use
it from the next version on. Validation rules match web/core.js; /conformance checks both.
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SNAKE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")
ROLE_TYPES = {
    "owner": ["user"], "deadline": ["date"], "timestamp": ["date"],
    "amount": ["money"], "label": ["text"], "status": ["enum"],
}
DEFAULT_PATH = Path(__file__).resolve().parent.parent / "ontology" / "base.json"


@dataclass(frozen=True)
class Issue:
    path: str
    msg: str

    def __str__(self) -> str:
        return f"{self.path or '(root)'}: {self.msg}"


class Ontology:
    def __init__(self, raw: dict[str, Any]):
        self.raw = raw

    # -- lookups
    @property
    def version(self) -> int:
        return self.raw["version"]

    @property
    def entities(self) -> dict[str, Any]:
        return self.raw["entities"]

    @property
    def actions(self) -> dict[str, Any]:
        return self.raw["actions"]

    @property
    def categories(self) -> dict[str, Any]:
        return self.raw["categories"]

    def field(self, entity: str, name: str) -> dict[str, Any] | None:
        e = self.entities.get(entity)
        return e["fields"].get(name) if e else None

    def field_by_role(self, entity: str, role: str) -> str | None:
        e = self.entities.get(entity)
        if not e:
            return None
        return next((k for k, f in e["fields"].items() if f.get("role") == role), None)

    # -- learning
    def validate_extension(self, ext: Any) -> list[Issue]:
        errs: list[Issue] = []
        err = lambda p, m: errs.append(Issue(p, m))  # noqa: E731
        if not isinstance(ext, dict) or not isinstance(ext.get("changes"), list) or not ext["changes"]:
            err("changes", "An extension needs at least one change")
            return errs
        if not isinstance(ext.get("reason"), str) or not ext["reason"].strip():
            err("reason", "Say why the ontology needs this")
        new_entities: dict[str, Any] = {}
        new_actions: dict[str, Any] = {}
        for i, c in enumerate(ext["changes"]):
            p = f"changes[{i}]"
            if not isinstance(c, dict) or len(c) != 1:
                err(p, "Each change has exactly one of add_entity, add_field, add_action, add_enum_value")
                continue
            (kind, v), = c.items()
            v = v or {}
            if kind == "add_entity":
                name = v.get("name") or ""
                if not SNAKE.match(name):
                    err(p + ".name", "snake_case name")
                elif name in self.entities or name in new_entities:
                    err(p + ".name", f'"{name}" already exists')
                if not v.get("label"):
                    err(p + ".label", "Required")
                fs = v.get("fields") or {}
                if not fs.get("id") or fs["id"].get("type") != "text":
                    err(p + ".fields.id", "Every entity needs an id field of type text")
                self._check_fields(fs, p + ".fields", err, new_entities)
                if not any((f or {}).get("role") == "label" for f in fs.values()):
                    err(p + ".fields", 'One field needs role "label" so tasks can name a row')
                new_entities[name] = v
            elif kind == "add_field":
                ent = self.entities.get(v.get("entity")) or new_entities.get(v.get("entity"))
                if not ent:
                    err(p + ".entity", f'Unknown entity "{v.get("entity")}"')
                    continue
                name = v.get("name") or ""
                if not SNAKE.match(name):
                    err(p + ".name", "snake_case name")
                elif name in ent["fields"]:
                    err(p + ".name", f'{v["entity"]}.{name} already exists')
                merged = {**ent["fields"], name: v.get("field")}
                self._check_fields({name: v.get("field")}, p + ".field", err, new_entities, merged)
            elif kind == "add_action":
                name = v.get("name") or ""
                if not SNAKE.match(name):
                    err(p + ".name", "snake_case name")
                elif name in self.actions or name in new_actions:
                    err(p + ".name", f'Action "{name}" already exists')
                if not v.get("label") or len(v["label"]) > 24:
                    err(p + ".label", "Label under 24 characters")
                if v.get("method") not in ("GET", "POST", "PATCH", "DELETE"):
                    err(p + ".method", "GET, POST, PATCH or DELETE")
                if not isinstance(v.get("path"), str) or not v["path"].startswith("/"):
                    err(p + ".path", "Path starting with /")
                applies = v.get("applies_to")
                if applies != "*":
                    if not isinstance(applies, list) or not applies:
                        err(p + ".applies_to", '"*" or a list of entities')
                    else:
                        for n in applies:
                            if n not in self.entities and n not in new_entities:
                                err(p + ".applies_to", f'Unknown entity "{n}"')
                if v.get("method") == "DELETE" and not v.get("destructive"):
                    err(p + ".destructive", "DELETE actions must be marked destructive")
                new_actions[name] = v
            elif kind == "add_enum_value":
                f = self.field(v.get("entity", ""), v.get("field", ""))
                if not f or f.get("type") != "enum":
                    err(p, f'{v.get("entity")}.{v.get("field")} is not an enum')
                elif v.get("value") in f["values"]:
                    err(p + ".value", f'"{v["value"]}" already exists')
                elif not SNAKE.match(v.get("value") or ""):
                    err(p + ".value", "snake_case value")
            else:
                err(p, f'Unknown change "{kind}"')
        return errs

    def _check_fields(self, fs, p, err, new_entities, all_fields=None):
        counts: dict[str, int] = {}
        for f in (all_fields or fs).values():
            if isinstance(f, dict) and f.get("role"):
                counts[f["role"]] = counts.get(f["role"], 0) + 1
        for name, f in fs.items():
            q = f"{p}.{name}"
            if not SNAKE.match(name):
                err(q, "snake_case name")
            if not isinstance(f, dict) or f.get("type") not in self.raw["types"]:
                err(q + ".type", "Use one of: " + ", ".join(self.raw["types"]))
                continue
            if f["type"] == "enum" and (not isinstance(f.get("values"), list) or len(f["values"]) < 2):
                err(q + ".values", "An enum needs at least 2 values")
            if f["type"] == "ref" and f.get("to") not in self.entities and f.get("to") not in new_entities:
                err(q + ".to", f'Unknown entity "{f.get("to")}"')
            role = f.get("role")
            if role is not None:
                if role not in self.raw["roles"]:
                    err(q + ".role", "Use one of: " + ", ".join(self.raw["roles"]))
                else:
                    if counts.get(role, 0) > 1:
                        err(q + ".role", f'Only one field per entity can have role "{role}"')
                    want = ROLE_TYPES.get(role)
                    if want and f["type"] not in want:
                        err(q + ".role", f'Role "{role}" needs type {" or ".join(want)}')

    def extend(self, ext: dict[str, Any], by: str = "agent, approved by a human") -> "Ontology":
        """Return a new ontology version with the extension applied. Validate first."""
        problems = self.validate_extension(ext)
        if problems:
            raise ValueError("Invalid extension: " + "; ".join(map(str, problems)))
        n = copy.deepcopy(self.raw)
        nv = n["version"] + 1
        for c in ext["changes"]:
            if "add_entity" in c:
                v = c["add_entity"]
                n["entities"][v["name"]] = {"label": v["label"], "fields": copy.deepcopy(v["fields"]), "added_in": nv}
            elif "add_field" in c:
                v = c["add_field"]
                n["entities"][v["entity"]]["fields"][v["name"]] = {**copy.deepcopy(v["field"]), "added_in": nv}
            elif "add_action" in c:
                v = copy.deepcopy(c["add_action"])
                name = v.pop("name")
                n["actions"][name] = {**v, "added_in": nv}
            elif "add_enum_value" in c:
                v = c["add_enum_value"]
                n["entities"][v["entity"]]["fields"][v["field"]]["values"].append(v["value"])
        n["version"] = nv
        n["changelog"] = n.get("changelog", []) + [{"version": nv, "note": ext["reason"], "by": by}]
        return Ontology(n)

    def to_json(self) -> str:
        return json.dumps(self.raw, indent=2)


def load_ontology(path: str | Path = DEFAULT_PATH) -> Ontology:
    return Ontology(json.loads(Path(path).read_text()))
