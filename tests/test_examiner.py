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
