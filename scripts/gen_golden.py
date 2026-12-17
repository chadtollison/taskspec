"""Regenerate conformance/rankings.golden.json from the Python implementation."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from taskspec import init_model, instantiate, load_ontology, rank  # noqa: E402

o = load_ontology()
reg = json.loads((ROOT / "specs/registry.json").read_text())
pre = json.loads((ROOT / "specs/presets.json").read_text())
data = json.loads((ROOT / "data/sample.json").read_text())
cases = json.loads((ROOT / "conformance/cases.json").read_text())["ranking_cases"]
out = []
for c in cases:
    specs = reg + [pre[j]["spec"] for j in c["with_presets"]]
    v = data["viewers"][c["viewer"]]
    items = [i for s in specs for i in instantiate(s, o, data["rows"], v, data["now"])]
    out.append([[i["key"], round(i["score"], 6)] for i in rank(items, o, data["now"], c["variant"], init_model())])
(ROOT / "conformance/rankings.golden.json").write_text(json.dumps(out, indent=1) + "\n")
print("wrote", len(out), "rankings")
