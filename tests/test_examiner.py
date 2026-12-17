import json

import pytest

from harness import build


def product(tmp_path, monkeypatch, files):
    p = build.Product("x", "r")
    p.repo, p.checks = tmp_path / "repo", tmp_path / "checks"
    (p.repo / "mold").mkdir(parents=True)
    (p.repo / "mold" / "tools.json").write_text("[]")
    (p.repo / "APP_CONTRACT.md").write_text("c")

    async def chat(*a, **k):
        return {"files": files, "obsolete": ["test_old"]}
    monkeypatch.setattr(build, "chat", chat)
    monkeypatch.setattr(build, "ledger_row", lambda **k: k)
    return p


async def test_a_wrapped_file_is_used_and_a_broken_one_is_skipped(tmp_path, monkeypatch):
    p = product(tmp_path, monkeypatch, {"test_a.py": {"source": "def test_new():\n    pass\n"}, "test_b.py": "def broken(:"})
    p.checks.mkdir()
    (p.checks / "test_base.py").write_text("def test_old():\n    pass\n")
    await build.examine(p, {}, "order-c@1", change_text="change", virtual_now="t")
    assert [f.name for f in p.checks.glob("test_change_*.py")] == ["test_change_order_c_1_0.py"]
    assert "test_old" in (p.checks / "test_base.py").read_text()
    assert json.loads((p.checks / "OBSOLETE.json").read_text()) == {"test_old": "order-c@1"}


async def test_no_usable_file_is_an_error_the_pipeline_can_retry(tmp_path, monkeypatch):
    with pytest.raises(ValueError):
        await build.examine(product(tmp_path, monkeypatch, {"test_a.py": ["x"]}), {}, "o")


async def test_a_check_file_that_cannot_load_is_repaired_but_never_loses_a_check(tmp_path, monkeypatch):
    p = product(tmp_path, monkeypatch, {})
    p.checks.mkdir()
    f = p.checks / "test_change_1.py"
    f.write_text("def test_a(mode):\n    pass\ndef test_b():\n    pass\n")
    record = {"failed": ["::test_change_1"], "messages": {"::test_change_1": "no argument 'mode'"}, "version": "1.1.0"}
    answers = ["def test_b():\n    pass\n", "def test_a():\n    pass\ndef test_b():\n    pass\n"]

    async def chat(*a, **k):
        return {"source": answers.pop(0)}
    monkeypatch.setattr(build, "chat", chat)
    monkeypatch.setattr(build, "git", lambda *a, **k: "")
    assert await build.review_checks(p, {}, record, "o") == 0 and "mode" in f.read_text()
    assert await build.review_checks(p, {}, record, "o") == 1 and "mode" not in f.read_text()
