"""Bundle the demo into one self-contained HTML file: web/index.html + core.js + JSON data -> dist/index.html."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def build() -> Path:
    bundle = {
        "ontology": json.loads((ROOT / "ontology/base.json").read_text()),
        "registry": json.loads((ROOT / "specs/registry.json").read_text()),
        "presets": json.loads((ROOT / "specs/presets.json").read_text()),
        "data": json.loads((ROOT / "data/sample.json").read_text()),
        "model": json.loads((ROOT / "models/ranker.json").read_text()),
    }
    data = json.dumps(bundle, separators=(",", ":")).replace("<", "\\u003c")
    html = (ROOT / "web/index.html").read_text()
    core = (ROOT / "web/core.js").read_text()
    assert "/*@DATA*/" in html and "/*@CORE*/" in html
    html = html.replace("/*@DATA*/", data).replace("/*@CORE*/", core)
    out = ROOT / "dist/index.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html)
    return out


if __name__ == "__main__":
    print(build())
