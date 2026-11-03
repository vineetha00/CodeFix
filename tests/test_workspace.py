import os

import pytest

from codefix.config import Settings, cost_usd, load_pricing
from codefix.workspace import Workspace, WorkspaceError, scrubbed_env


@pytest.fixture
def ws(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "mod.py").write_text("def f():\n    return 1\n\ndef g():\n    return 1\n", encoding="utf-8")
    (tmp_path / "tests" / "test_mod.py").write_text("from mod import f\n\ndef test_f():\n    assert f() == 1\n", encoding="utf-8")
    return Workspace(tmp_path)


@pytest.mark.parametrize("bad", ["../x", "/etc/passwd", "a/../../x", "C:\\Windows\\x", "", "  "])
def test_rejects_paths_outside_workspace(ws, bad):
    with pytest.raises(WorkspaceError):
        ws.resolve(bad)


def test_rejects_symlink_escape(ws, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    (outside / "secret.txt").write_text("secret")
    try:
        os.symlink(outside, ws.root / "link")
    except OSError:
        pytest.skip("symlinks not supported")
    with pytest.raises(WorkspaceError):
        ws.read_file("link/secret.txt")


def test_read_file_numbers_lines_and_ranges(ws):
    assert ws.read_file("mod.py", 1, 2).splitlines() == ["   1 | def f():", "   2 |     return 1"]
    with pytest.raises(WorkspaceError):
        ws.read_file("mod.py", 5, 2)
    with pytest.raises(WorkspaceError):
        ws.read_file("nope.py")


def test_search_code(ws):
    assert "mod.py:1: def f():" in ws.search_code(r"def f")
    assert ws.search_code("zzz") == "no matches"
    with pytest.raises(WorkspaceError):
        ws.search_code("(")


def test_edit_must_be_unique_and_exact(ws):
    with pytest.raises(WorkspaceError, match="matches 2 places"):
        ws.apply_edit("mod.py", "return 1", "return 2")
    with pytest.raises(WorkspaceError, match="not found"):
        ws.apply_edit("mod.py", "return 99", "return 2")
    with pytest.raises(WorkspaceError, match="identical"):
        ws.apply_edit("mod.py", "def f():", "def f():")
    ws.apply_edit("mod.py", "def f():\n    return 1", "def f():\n    return 2")
    assert "return 2" in (ws.root / "mod.py").read_text()


def test_preview_does_not_change_the_file(ws):
    before = (ws.root / "mod.py").read_text()
    diff = ws.preview_edit("mod.py", "def f():\n    return 1", "def f():\n    return 2")
    assert "-    return 1" in diff and "+    return 2" in diff
    assert (ws.root / "mod.py").read_text() == before


def test_tests_and_non_python_files_are_read_only(ws):
    (ws.root / "notes.txt").write_text("x")
    (ws.root / "conftest.py").write_text("x = 1\n")
    for path in ["tests/test_mod.py", "conftest.py", "notes.txt"]:
        with pytest.raises(WorkspaceError):
            ws.apply_edit(path, "x", "y")
    with pytest.raises(WorkspaceError, match="cannot be created"):
        ws.apply_edit("new.py", "a", "b")


def test_edit_preserves_crlf_line_endings(tmp_path):
    (tmp_path / "a.py").write_bytes(b"x = 1\r\ny = 2\r\n")
    Workspace(tmp_path).apply_edit("a.py", "x = 1", "x = 3")
    assert (tmp_path / "a.py").read_bytes() == b"x = 3\r\ny = 2\r\n"


def test_run_tests_passes_and_reports_exit_code(ws):
    out = ws.run_tests()
    assert out.startswith("exit code: 0")
    with pytest.raises(WorkspaceError, match="inside tests"):
        ws.run_tests("mod.py")


def test_run_tests_times_out(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_slow.py").write_text("import time\n\ndef test_slow():\n    time.sleep(5)\n")
    with pytest.raises(WorkspaceError, match="timed out"):
        Workspace(tmp_path, test_timeout_s=1).run_tests()


def test_test_subprocess_cannot_see_api_key(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret")
    assert "ANTHROPIC_API_KEY" not in scrubbed_env()
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_env.py").write_text(
        "import os\n\ndef test_no_key():\n    assert 'ANTHROPIC_API_KEY' not in os.environ\n"
    )
    assert Workspace(tmp_path).run_tests().startswith("exit code: 0")


# ---- cost accounting and settings -------------------------------------------------
def test_cost_uses_per_million_rates():
    pricing = load_pricing()
    assert cost_usd("claude-sonnet-5-5", 1000, 200, pricing) == pytest.approx((1000 * 2 + 200 * 10) / 1e6)


def test_haiku_long_prompt_tier():
    pricing = load_pricing()
    short = cost_usd("claude-haiku-5-5", 100_000, 1000, pricing)
    long = cost_usd("claude-haiku-5-5", 100_001, 1000, pricing)
    assert short == pytest.approx((100_000 * 0.10 + 1000 * 0.50) / 1e6)
    assert long == pytest.approx((100_001 * 0.50 + 1000 * 2.50) / 1e6)


def test_unpriced_model_fails_loudly():
    with pytest.raises(KeyError):
        cost_usd("some-new-model", 1, 1, load_pricing())


def test_settings_overrides_ignore_none(monkeypatch):
    monkeypatch.setenv("CODEFIX_MAX_STEPS", "7")
    s = Settings.from_env(model=None, max_steps=None, max_cost_usd=0.1)
    assert (s.max_steps, s.max_cost_usd, s.model) == (7, 0.1, "claude-sonnet-5-5")
