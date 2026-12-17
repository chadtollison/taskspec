"""The agent's repair loop, with a scripted stand-in for the API client."""
import json
from types import SimpleNamespace

from taskspec.agent import contract_text, draft_spec


class FakeClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        text = self.replies.pop(0)
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])


def test_repairs_using_validator_errors(ontology, registry, presets):
    good = presets[2]["spec"]
    bad = {**good, "actions": [{"type": "lock_card", "primary": True}]}  # destructive primary, no confirm
    fc = FakeClient([json.dumps({"extension": None, "spec": bad}), json.dumps({"extension": None, "spec": good})])
    dr = draft_spec("lock dormant cards", ontology, registry, client=fc)
    assert dr.ok and len(dr.attempts) == 2
    feedback = fc.calls[1]["messages"][-1]["content"]
    assert "actions[0].confirm" in feedback and "actions[0].primary" in feedback
    assert fc.calls[0]["model"] == "claude-opus-5-5"


def test_extension_round_trip(ontology, registry, presets):
    p = presets[3]
    fc = FakeClient([json.dumps({"extension": p["extension"], "spec": p["spec"]})])
    dr = draft_spec(p["prompt"], ontology, registry, client=fc)
    assert dr.ok and dr.extension["changes"][0]["add_entity"]["name"] == "contract"


def test_gives_up_after_three_attempts(ontology, registry):
    fc = FakeClient(["not json"] * 3)
    dr = draft_spec("anything", ontology, registry, client=fc)
    assert not dr.ok and len(dr.attempts) == 3


def test_contract_text_lists_everything(ontology):
    t = contract_text(ontology)
    for name in ontology.entities:
        assert f"- {name} (" in t
    assert "upload_receipt" in t and "role=deadline" in t
