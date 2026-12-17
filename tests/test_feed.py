from taskspec import effective_spec, instantiate, learn, init_model, features, rank, validate_spec


def test_registry_is_valid(ontology, registry):
    for s in registry:
        assert validate_spec(s, ontology, [x for x in registry if x is not s]) == []


def test_ontology_infers_ranking_fields(ontology, registry):
    eff = effective_spec(registry[0], ontology)  # bill_approval names no ranking fields
    assert eff["ranking"]["due_field"] == "due_date"
    assert eff["ranking"]["amount_field"] == "amount"
    assert eff["audience"]["owner_field"] == "approver"


def test_scope_self_only_shows_viewers_rows(ontology, presets, sample):
    leo = sample["viewers"][2]
    items = instantiate(presets[0]["spec"], ontology, sample["rows"], leo, sample["now"])
    assert len(items) == 1 and items[0]["grouped"]
    assert {r["cardholder"] for r in items[0]["rows"]} == {"Leo Martins"}
    # $14.50 coffee is under $75 and the $38 Uber too; Dec 15 charge is too recent
    assert {r["merchant"] for r in items[0]["rows"]} == {"Delta Air Lines", "Marriott Austin", "Nopa Kitchen"}


def test_audience_roles_gate_the_task(ontology, presets, sample):
    leo = sample["viewers"][2]  # cardholder only
    assert instantiate(presets[2]["spec"], ontology, sample["rows"], leo, sample["now"]) == []


def test_resolved_rows_drop_out(ontology, registry, sample):
    dana = sample["viewers"][0]
    keys = {i["key"] for i in instantiate(registry[0], ontology, sample["rows"], dana, sample["now"])}
    assert "bill_approval:bill_204" not in keys  # already approved


def test_extension_unlocks_new_task(ontology, presets, sample):
    p = presets[3]
    assert validate_spec(p["spec"], ontology)[0].path == "source.entity"
    o2 = ontology.extend(p["extension"])
    assert o2.version == ontology.version + 1
    assert "start_renegotiation" in o2.actions and o2.actions["start_renegotiation"]["added_in"] == 2
    assert validate_spec(p["spec"], o2) == []
    rows = {"contract": [
        {"id": "k1", "vendor": "Gong", "annual_value": 24000, "renewal_date": "2027-01-12", "auto_renew": "on", "status": "active", "owner": "Priya Shah"},
        {"id": "k2", "vendor": "Figma", "annual_value": 26000, "renewal_date": "2027-03-18", "auto_renew": "on", "status": "active", "owner": "Priya Shah"},
        {"id": "k3", "vendor": "Lattice", "annual_value": 32000, "renewal_date": "2026-12-04", "auto_renew": "on", "status": "active", "owner": "Dana Kim"},
    ]}
    items = instantiate(p["spec"], o2, rows, sample["viewers"][0], sample["now"])
    assert [i["key"] for i in items] == ["contract_renewal_soon:k1"]  # k2 too far out, k3 already passed


def test_learning_moves_weights_the_right_way(ontology, registry, sample):
    item = instantiate(registry[2], ontology, sample["rows"], sample["viewers"][0], sample["now"])[0]
    x = features({**item}, ontology, sample["now"])
    m0 = init_model()
    m1 = learn(m0, x, 0)
    assert m1["n"] == 1
    assert m1["w"]["category"] < m0["w"]["category"]
    m2 = learn(m0, x, 1)
    assert m2["w"]["category"] > m0["w"]["category"]


def test_dismissing_a_task_type_lowers_its_rank(ontology, registry, sample):
    dana = sample["viewers"][0]
    items = [i for s in registry for i in instantiate(s, ontology, sample["rows"], dana, sample["now"])]
    m = init_model()
    before = [i["key"] for i in rank(items, ontology, sample["now"], "B", m)]
    target = next(i for i in rank(items, ontology, sample["now"], "B", m) if i["key"].startswith("card_near_limit"))
    for _ in range(5):
        m = learn(m, target["x"], 0)
    after = rank(items, ontology, sample["now"], "B", m)
    new_scores = {i["key"]: i["score"] for i in after}
    old_scores = {i["key"]: i["score"] for i in rank(items, ontology, sample["now"], "B", init_model())}
    assert new_scores[target["key"]] < old_scores[target["key"]]
    assert before  # sanity
