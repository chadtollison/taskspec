"""The spec agent: plain English in, a validated task spec (and, when needed, an ontology
extension) out. A code-driven workflow: one Claude call, then the deterministic validator, then
up to two repair turns that show Claude the validator's exact errors.

Needs the `anthropic` package (pip install 'taskspec[agent]') and credentials:
`ant auth login` or ANTHROPIC_API_KEY.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from .ontology import Issue, Ontology
from .spec import FORMATS, OPS, validate_spec

MODEL = "claude-opus-5-5"
MAX_ATTEMPTS = 3

SYSTEM = """You write task specs for a fintech product's homepage feed. Every team's task uses one \
schema over a shared ontology, so a new task type ships as reviewed JSON instead of backend code.

Rules:
- Use the ontology as it is whenever you can. Propose an extension only for a concept it truly lacks, \
then write the spec against the extended ontology.
- Leave ranking fields out when the ontology's roles already say them (deadline, timestamp, amount, owner).
- Keep copy short and concrete. Exactly one primary action; destructive actions need "confirm": true \
and are never primary.
- Reply with ONLY a JSON object: {"extension": null | EXTENSION, "spec": SPEC}. No prose, no code fences."""


def contract_text(o: Ontology) -> str:
    """The ontology and schema as the model reads them. Generated, so it never drifts."""
    lines = [f"ONTOLOGY v{o.version}",
             "Field roles: " + "; ".join(f"{k} ({v})" for k, v in o.raw["roles"].items()), "Entities:"]
    for name, e in o.entities.items():
        fs = []
        for k, d in e["fields"].items():
            s = f'{k}:{d["type"]}'
            if d.get("values"): s += "[" + "|".join(d["values"]) + "]"
            if d.get("to"): s += "->" + d["to"]
            if d.get("role"): s += " role=" + d["role"]
            fs.append(s)
        lines.append(f'- {name} ({e["label"]}): ' + ", ".join(fs))
    lines.append("Standard actions:")
    for k, a in o.actions.items():
        where = "any entity" if a["applies_to"] == "*" else ", ".join(a["applies_to"])
        extra = "; destructive" if a.get("destructive") else ""
        params = "; params: " + ", ".join(a["params"]) if a.get("params") else ""
        lines.append(f"- {k}: {where}{extra}{params}")
    lines += [
        "People roles: " + ", ".join(o.raw["roles_for_people"]),
        "Ranking categories: " + ", ".join(o.categories),
        "",
        "SPEC keys: id (snake_case, unique), version (int), owner_team, title (<80, {field} holes), body? (<160), "
        "audience {roles, scope: self|org, owner_field?}, source {entity, where: [condition]}, "
        "actions [1-3 of {type, label?, primary?, confirm?, params?}], detail_view {fields: [1-8 of {key, label, format?}]}, "
        "grouping? {min_items>=2, title with {count} {total}}, ranking {category, due_field?, age_field?, amount_field?}, "
        "resolve_when [condition], expire_after_days? (1-90).",
        "condition = {field, op, value}; ops: " + ", ".join(OPS) + ". older_than_days = more than N days ago; "
        "within_days = in the next N days; is_null/not_null take no value; percent values are fractions.",
        "formats: " + ", ".join(FORMATS),
        "",
        "EXTENSION = {reason, changes: [one-key objects: add_entity {name, label, fields} (needs id:text and one role=label field) | "
        "add_field {entity, name, field} | add_action {name, label, applies_to, method, path, params?, destructive?} | "
        "add_enum_value {entity, field, value}]}",
    ]
    return "\n".join(lines)


@dataclass
class Attempt:
    output: Any
    issues: list[Issue]


@dataclass
class Draft:
    spec: dict | None
    extension: dict | None
    issues: list[Issue]
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.spec is not None and not self.issues


def _parse(text: str) -> Any:
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0) if m else text)


def check(out: Any, o: Ontology, registry: list[dict]) -> tuple[list[Issue], Ontology]:
    if not isinstance(out, dict) or not isinstance(out.get("spec"), dict):
        return [Issue("", 'Answer must be {"extension": ..., "spec": {...}}')], o
    issues: list[Issue] = []
    target = o
    ext = out.get("extension")
    if ext:
        ext_issues = o.validate_extension(ext)
        issues += [Issue("extension." + i.path, i.msg) for i in ext_issues]
        if not ext_issues:
            target = o.extend(ext)
    issues += validate_spec(out["spec"], target, registry)
    return issues, target


def draft_spec(request: str, o: Ontology, registry: list[dict], client: Any = None,
               model: str = MODEL, effort: str = "medium") -> Draft:
    """Ask Claude for a spec, validate it, and repair up to MAX_ATTEMPTS - 1 times."""
    if client is None:
        import anthropic  # optional dependency
        client = anthropic.Anthropic()

    system = [
        {"type": "text", "text": SYSTEM},
        # The contract is stable across requests, so cache it.
        {"type": "text", "text": contract_text(o), "cache_control": {"type": "ephemeral"}},
    ]
    taken = ", ".join(s["id"] for s in registry)
    messages: list[dict] = [{"role": "user", "content": f"Already registered task ids: {taken}.\n\nRequest: {request}"}]
    attempts: list[Attempt] = []
    out: Any = None
    issues: list[Issue] = []
    for _ in range(MAX_ATTEMPTS):
        resp = client.beta.messages.create(
            model=model,
            max_tokens=16000,
            system=system,
            messages=messages,
            output_config={"effort": effort},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if resp.stop_reason == "refusal":
            raise RuntimeError("Claude declined this request")
        text = "".join(b.text for b in resp.content if b.type == "text")
        try:
            out = _parse(text)
            issues, _ = check(out, o, registry)
        except (json.JSONDecodeError, ValueError) as e:
            out, issues = None, [Issue("", f"Not valid JSON: {e}")]
        attempts.append(Attempt(out, issues))
        if not issues:
            break
        # Keep the full assistant turn (thinking blocks included) and append the validator's verdict.
        messages += [
            {"role": "assistant", "content": resp.content},
            {"role": "user", "content": "The validator rejected that:\n" + "\n".join(f"- {i}" for i in issues)
                                        + "\nReturn the corrected JSON object only."},
        ]
    spec = out.get("spec") if isinstance(out, dict) else None
    ext = out.get("extension") if isinstance(out, dict) else None
    return Draft(spec, ext, issues, attempts)
