"""The same cases run against web/core.js in tests/conformance.test.mjs."""
import json
from pathlib import Path

import pytest

from taskspec import instantiate, rank, init_model, validate_spec
from taskspec.conformance import apply_edits

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "conformance/cases.json").read_text())
GOLDEN = json.loads((ROOT / "conformance/rankings.golden.json").read_text())


@pytest.mark.parametrize("case", CASES["spec_cases"], ids=lambda c: c["name"])
def test_spec_case(case, ontology, registry, presets):
    p = presets[case["start"]]
    spec = apply_edits(p["spec"], case.get("set"), case.get("delete"))
    o = ontology.extend(p["extension"]) if case.get("extend") else ontology
    got = sorted({i.path for i in validate_spec(spec, o, registry)})
    assert got == sorted(case["expect"])


@pytest.mark.parametrize("case", CASES["extension_cases"], ids=lambda c: c["name"])
def test_extension_case(case, ontology, presets):
    ext = apply_edits(presets[case["start"]]["extension"], case.get("set"), case.get("delete"))
    got = sorted({i.path for i in ontology.validate_extension(ext)})
    assert got == sorted(case["expect"])


@pytest.mark.parametrize("i", range(len(CASES["ranking_cases"])))
def test_ranking_matches_golden(i, ontology, registry, presets, sample):
    c = CASES["ranking_cases"][i]
    specs = registry + [presets[j]["spec"] for j in c["with_presets"]]
    viewer = sample["viewers"][c["viewer"]]
    items = [it for s in specs for it in instantiate(s, ontology, sample["rows"], viewer, sample["now"])]
    ranked = rank(items, ontology, sample["now"], c["variant"], init_model())
    got = [[it["key"], round(it["score"], 6)] for it in ranked]
    assert got == GOLDEN[i]
