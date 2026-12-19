"""taskspec validate | draft | feed"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import init_model, instantiate, load_ontology, rank, validate_spec
from .ontology import DEFAULT_PATH

ROOT = DEFAULT_PATH.parent.parent


def _json(p: str | Path):
    return json.loads(Path(p).read_text())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="taskspec", description="One task schema for every team.")
    ap.add_argument("--ontology", default=str(DEFAULT_PATH))
    ap.add_argument("--registry", default=str(ROOT / "specs/registry.json"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="Validate spec files (CI-friendly exit code)")
    v.add_argument("files", nargs="+")
    v.add_argument("--extension", help="Validate against the ontology with this extension applied")
    d = sub.add_parser("draft", help="Write a spec from plain English with Claude")
    d.add_argument("request")
    f = sub.add_parser("feed", help="Print the ranked feed for a sample viewer")
    f.add_argument("--viewer", type=int, default=0)
    f.add_argument("--variant", choices=["A", "B"], default="B")
    f.add_argument("--data", default=str(ROOT / "data/sample.json"))
    t = sub.add_parser("train", help="Retrain the variant B ranker offline and write models/ranker.json")
    t.add_argument("--companies", type=int, default=3000, help="Simulated companies in the impression log")
    t.add_argument("--out", default=str(ROOT / "models/ranker.json"))
    t.add_argument("--data", default=str(ROOT / "data/sample.json"))
    a = ap.parse_args(argv)

    o = load_ontology(a.ontology)
    registry = _json(a.registry)

    if a.cmd == "validate":
        if a.extension:
            o = o.extend(_json(a.extension))
        bad = 0
        for p in a.files:
            doc = _json(p)
            for spec in doc if isinstance(doc, list) else [doc]:
                name = f"{p}#{spec.get('id')}" if isinstance(doc, list) else p
                others = [s for s in registry if s.get("id") != spec.get("id")]
                issues = validate_spec(spec, o, others)
                for i in issues:
                    print(f"{name}: {i}")
                bad += bool(issues)
                if not issues:
                    print(f"{name}: ok (ontology v{o.version})")
        return 1 if bad else 0

    if a.cmd == "draft":
        from .agent import draft_spec
        dr = draft_spec(a.request, o, registry)
        print(json.dumps({"extension": dr.extension, "spec": dr.spec}, indent=2))
        print(f"\n{len(dr.attempts)} attempt(s); " + ("valid" if dr.ok else "still invalid:"), file=sys.stderr)
        for i in dr.issues:
            print(f"  {i}", file=sys.stderr)
        return 0 if dr.ok else 1

    if a.cmd == "train":
        from .train import save, train
        data = _json(a.data)
        presets = [p["spec"] for p in _json(ROOT / "specs/presets.json")[:3]]
        start = init_model(a.out)["w"]
        m = train(o, registry + presets, data["viewers"], data["now"], start, companies=a.companies)
        save(m, a.out)
        tm = m["test_metrics"]
        print(f"{m['events']['train']} train / {m['events']['test']} test events (simulated)")
        print(f"test AUC  rules {tm['rules_A']['auc']:.4f}  previous {tm['previous_B']['auc']:.4f}  retrained {tm['retrained_B']['auc']:.4f}")
        print(f"test loss previous {tm['previous_B']['log_loss']:.4f}  retrained {tm['retrained_B']['log_loss']:.4f}")
        print("weights", m["w"], "->", a.out)
        return 0

    data = _json(a.data)
    viewer = data["viewers"][a.viewer]
    items = [i for s in registry for i in instantiate(s, o, data["rows"], viewer, data["now"])]
    for n, it in enumerate(rank(items, o, data["now"], a.variant, init_model()), 1):
        print(f"{n:>2}. {it['score']:.3f}  {it['key']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
