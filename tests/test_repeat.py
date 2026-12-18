import json

from harness import pipeline as pl
from harness.store import Store


def setup(tmp_path, monkeypatch, new_answer):
    monkeypatch.setattr(pl, "ROOT", tmp_path)
    monkeypatch.setattr(pl, "RELEASES", tmp_path / "releases.jsonl")
    monkeypatch.setattr(pl, "CHECKS", tmp_path / "checks")
    monkeypatch.setattr(pl, "CONV", tmp_path / "conv")
    monkeypatch.setattr(pl, "SHAPES", tmp_path / "shapes.json")
    monkeypatch.setattr(pl, "ledger_row", lambda **k: k)
    store = Store(tmp_path / "h.db")
    for oid in ("order-1@old", "order-1@new"):
        store.x("insert into orders (order_id, run_id, client_name, request_text, product_id, virtual_now) values (?,?,?,?,?,?)",
                oid, "r", "Halden Trail", "Build a desk.", "ht-" + oid[-3:], "t")
    (tmp_path / "work/products/ht-old/repo").mkdir(parents=True)
    (tmp_path / "work/products/ht-old/checkpoint.json").write_text(json.dumps({"mold": {"rules": []}, "ctx": {"tools": []}, "samples": {}}))
    (tmp_path / "checks/ht-old").mkdir(parents=True)
    (tmp_path / "conv/ht-old").mkdir(parents=True)
    (tmp_path / "conv/ht-old/order-1@old.jsonl").write_text(json.dumps(
        {"kind": "qa", "persona_id": "ivy", "question": "Window?", "why": "", "round": 1, "answer": "30 days"}) + "\n")
    (tmp_path / "releases.jsonl").write_text(json.dumps({"kind": "new_product", "product_id": "ht-old", "order_id": "order-1@old", "commit": "abc"}) + "\n")
    asked = []

    class Disc:
        def __init__(self, *a):
            self.qa = []

        async def ask(self, persona, question, why, n):
            asked.append(question)
            self.qa.append({"answer": new_answer})
    monkeypatch.setattr(pl, "Discovery", Disc)

    async def patch(disc, mold, text, now):
        return {"rules": []}
    monkeypatch.setattr(pl, "patch_mold", patch)
    p = pl.Pipeline(store, None)

    async def build(*a, **k):
        return "sha", {"pass": True}
    monkeypatch.setattr(p, "_build_and_gate", build)
    prod = pl.Product("ht-new", "r")
    prod.checks = tmp_path / "checks/ht-new"
    started = []
    monkeypatch.setattr(prod, "init_from", lambda repo, sha: started.append(sha))
    monkeypatch.setattr(prod, "write_mold", lambda *a: None)
    monkeypatch.setattr(prod, "commit", lambda m: "sha")

    async def nothing(*a):
        return 1
    monkeypatch.setattr(prod, "ensure_github", nothing)
    monkeypatch.setattr(prod, "issue", nothing)
    return p, prod, store.order("order-1@new"), asked, started


async def test_same_order_and_answers_start_from_the_earlier_release(tmp_path, monkeypatch):
    p, prod, o, asked, started = setup(tmp_path, monkeypatch, "Within 30 days of delivery.")
    out = await p._repeat_order(prod, o, None, p.repeat_of(o))
    assert out[0] == "sha" and asked == ["Window?"] and started == ["abc"]


async def test_a_changed_number_means_a_new_build(tmp_path, monkeypatch):
    p, prod, o, _, started = setup(tmp_path, monkeypatch, "45 days")
    assert await p._repeat_order(prod, o, None, p.repeat_of(o)) is None and started == []
    assert p.answered["order-1@new"] == [{"answer": "45 days"}]
