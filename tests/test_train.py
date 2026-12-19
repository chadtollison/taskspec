import json
from pathlib import Path

from taskspec import init_model
from taskspec.feed import FEATURES, PRIOR_WEIGHTS
from taskspec.train import HIDDEN_PREFERENCES, auc, evaluate, fit, simulate_events, split

ROOT = Path(__file__).resolve().parent.parent


def test_auc_matches_hand_count():
    assert auc([0.1, 0.4, 0.35, 0.8], [0, 0, 1, 1]) == 0.75
    assert auc([0.5, 0.5], [0, 1]) == 0.5


def test_split_keeps_companies_apart(ontology, registry, sample):
    ev = simulate_events(ontology, registry, sample["viewers"], sample["now"], companies=60)
    tr, te = split(ev)
    assert tr and te
    assert not {e["company"] for e in tr} & {e["company"] for e in te}


def test_simulation_is_deterministic(ontology, registry, sample):
    a = simulate_events(ontology, registry, sample["viewers"], sample["now"], companies=30, seed=3)
    b = simulate_events(ontology, registry, sample["viewers"], sample["now"], companies=30, seed=3)
    assert a == b


def test_training_moves_toward_hidden_preferences_and_beats_prior(ontology, registry, presets, sample):
    specs = registry + [p["spec"] for p in presets[:3]]
    ev = simulate_events(ontology, specs, sample["viewers"], sample["now"], companies=600)
    tr, te = split(ev)
    w = fit(tr, PRIOR_WEIGHTS, epochs=600)
    for f in ("category", "urgency", "impact"):
        assert abs(w[f] - HIDDEN_PREFERENCES[f]) < abs(PRIOR_WEIGHTS[f] - HIDDEN_PREFERENCES[f])
    assert evaluate(w, te).log_loss < evaluate(PRIOR_WEIGHTS, te).log_loss


def test_shipped_model_is_the_one_in_models_dir():
    m = json.loads((ROOT / "models/ranker.json").read_text())
    assert set(m["w"]) == set(FEATURES)
    assert init_model()["w"] == m["w"]
    assert m["test_metrics"]["retrained_B"]["log_loss"] < m["test_metrics"]["previous_B"]["log_loss"]
    assert "simulated" in m["data"]
