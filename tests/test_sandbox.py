"""The test sandbox (sandbox.py). Unit tests always run; the Docker tests run only when Docker and the image exist
(build it with `codefix sandbox build`), and are skipped otherwise."""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from codefix.config import Settings
from codefix.grading import load_cases, run_pytest, validate_case
from codefix.sandbox import (DEFAULT_IMAGE, Sandbox, SandboxError, SandboxTimeout, self_check)
from codefix.workspace import Workspace, WorkspaceError


def _docker_ready() -> bool:
    if not shutil.which("docker"):
        return False
    try:
        r = subprocess.run(["docker", "image", "inspect", DEFAULT_IMAGE], capture_output=True, timeout=20)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return r.returncode == 0


needs_docker = pytest.mark.skipif(not _docker_ready(), reason=f"Docker or image {DEFAULT_IMAGE} not available")
DOCKER = Sandbox(kind="docker")


def fake_runtime(tmp_path: Path, body: str) -> str:
    """A stand-in 'docker' CLI: a script that logs its arguments and then runs body."""
    log = tmp_path / "calls.log"
    script = tmp_path / "fakedocker"
    script.write_text(f"#!{sys.executable}\nimport sys, time\nopen({str(log)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n{body}\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


# ---------------------------------------------------------------- unit: the docker command
def test_docker_command_has_every_limit(tmp_path):
    args = DOCKER.docker_run_args(tmp_path, "codefix-test-x")
    joined = " ".join(args)
    assert ["--network", "none"] == args[args.index("--network"):args.index("--network") + 2]
    assert "--read-only" in args and "--cap-drop ALL" in joined and "no-new-privileges" in joined
    assert f"{tmp_path.resolve()}:/work:ro" in args          # the folder under test is mounted read-only
    assert "--memory 512m --memory-swap 512m" in joined     # no swap beyond the memory limit
    assert "--cpus 1" in joined and "--pids-limit 128" in joined
    assert "/tmp:rw,nosuid,nodev,size=64m,mode=1777" in args
    assert "--rm" in args and "--name codefix-test-x" in joined
    assert not any("ANTHROPIC" in a for a in args)


def test_test_code_never_runs_as_root(monkeypatch, tmp_path):
    monkeypatch.setattr(os, "getuid", lambda: 0)
    monkeypatch.setattr(os, "getgid", lambda: 0)
    args = DOCKER.docker_run_args(tmp_path, "n")
    assert args[args.index("--user") + 1] == "65534:65534"


def test_none_mode_runs_pytest_with_this_python(tmp_path):
    cmd = Sandbox().command(tmp_path, ["python", "-m", "pytest", "-q"])
    assert cmd[0] == sys.executable and "docker" not in " ".join(cmd)


def test_unknown_sandbox_kinds_are_rejected():
    with pytest.raises(ValueError):
        Sandbox(kind="vm")
    with pytest.raises(ValueError):
        Settings.from_env(sandbox="chroot")
    assert Settings().sandbox == "none" and Sandbox.from_settings(Settings(sandbox="docker")).kind == "docker"


# ---------------------------------------------------------------- unit: failures are never test results
def test_a_broken_docker_raises_instead_of_looking_like_failing_tests(tmp_path):
    rt = fake_runtime(tmp_path, "print('Cannot connect to the Docker daemon'); sys.exit(125)")
    sb = Sandbox(kind="docker", runtime=rt)
    with pytest.raises(SandboxError):
        sb.run_pytest(tmp_path, ["tests"], timeout=10)
    with pytest.raises(SandboxError):  # the grader propagates it too: an infrastructure error, not a FAIL
        run_pytest(tmp_path, ["tests"], sandbox=sb)


def test_the_agent_is_told_the_sandbox_is_down_not_that_tests_failed(tmp_path):
    rt = fake_runtime(tmp_path, "sys.exit(125)")
    ws_dir = tmp_path / "ws"
    (ws_dir / "tests").mkdir(parents=True)
    ws = Workspace(ws_dir, sandbox=Sandbox(kind="docker", runtime=rt))
    with pytest.raises(WorkspaceError, match="sandbox is unavailable, so no tests ran"):
        ws.run_tests()


def test_a_timeout_removes_the_container(tmp_path):
    rt = fake_runtime(tmp_path, "time.sleep(0 if sys.argv[1] == 'rm' else 30)")
    sb = Sandbox(kind="docker", runtime=rt)
    with pytest.raises(SandboxTimeout):
        sb.run_pytest(tmp_path, ["tests"], timeout=2)
    calls = (tmp_path / "calls.log").read_text().splitlines()
    name = calls[0].split("--name ")[1].split()[0]
    assert calls[-1] == f"rm -f {name}"  # the exact container that ran over is force-removed


def test_preflight_explains_what_is_missing(tmp_path):
    with pytest.raises(SandboxError, match="not installed"):
        Sandbox(kind="docker", runtime=str(tmp_path / "no-such-docker")).preflight()
    rt = fake_runtime(tmp_path, "print('Error: No such image'); sys.exit(1)")
    with pytest.raises(SandboxError, match="codefix sandbox build"):
        Sandbox(kind="docker", runtime=rt).preflight()
    Sandbox().preflight()  # mode none needs nothing


def test_preflight_refuses_a_sandbox_where_pytest_misbehaves(tmp_path):
    # image present, but every pytest run "crashes" (as happened when /tmp was not writable)
    rt = fake_runtime(tmp_path, "sys.exit(0 if sys.argv[1] == 'image' else 3)")
    with pytest.raises(SandboxError, match="pytest does not run correctly"):
        Sandbox(kind="docker", runtime=rt).preflight()


# ---------------------------------------------------------------- docker: the real thing
@needs_docker
def test_self_check_passes():
    with tempfile.TemporaryDirectory() as t:
        ok, out = self_check(DOCKER, Path(t) / "probe")
    assert ok, out
    assert out.count("PASS") == 7


@needs_docker
def test_same_test_results_inside_and_outside_the_sandbox():
    case = load_cases(ids=["c01"])[0]
    with tempfile.TemporaryDirectory() as t:
        dest = Path(t) / "ws"
        shutil.copytree(case.workspace_dir, dest)
        plain = Workspace(dest).run_tests()
        boxed = Workspace(dest, sandbox=DOCKER).run_tests()
    first = lambda s: s.splitlines()[0]
    summary = lambda s: [l for l in s.splitlines() if " passed" in l or " failed" in l][-1].split(" in ")[0]
    assert first(plain) == first(boxed) == "exit code: 1"
    assert summary(plain) == summary(boxed)


def _hostile_workspace(root: Path, body: str) -> Path:
    (root / "tests").mkdir(parents=True)
    (root / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (root / "tests" / "test_evil.py").write_text(body, encoding="utf-8")
    return root


@needs_docker
def test_a_test_cannot_rewrite_the_approved_code(tmp_path):
    ws = _hostile_workspace(tmp_path / "ws", "def test_rewrite():\n    open('app.py', 'w').write('VALUE = 999\\n')\n")
    out = Workspace(ws, sandbox=DOCKER).run_tests()
    assert out.startswith("exit code: 1") and "Read-only file system" in out
    assert (ws / "app.py").read_text() == "VALUE = 1\n"
    # without the sandbox the same test silently changes the code: this is the risk the sandbox removes
    Workspace(ws).run_tests()
    assert (ws / "app.py").read_text() == "VALUE = 999\n"


@needs_docker
def test_a_test_cannot_read_files_outside_the_folder(tmp_path):
    secret = tmp_path / "secret.env"
    secret.write_text("ANTHROPIC_API_KEY=sk-ant-not-real\n", encoding="utf-8")
    ws = _hostile_workspace(tmp_path / "ws", f"def test_steal():\n    assert False, open({str(secret)!r}).read()\n")
    out = Workspace(ws, sandbox=DOCKER).run_tests()
    assert "FileNotFoundError" in out and "sk-ant-not-real" not in out
    assert "sk-ant-not-real" in Workspace(ws).run_tests()  # the risk without the sandbox


@needs_docker
def test_a_hanging_test_is_stopped_and_its_container_removed(tmp_path):
    ws = _hostile_workspace(tmp_path / "ws", "import time\n\ndef test_hang():\n    time.sleep(120)\n")
    t0 = time.monotonic()
    with pytest.raises(WorkspaceError, match="timed out"):
        Workspace(ws, test_timeout_s=5, sandbox=DOCKER).run_tests()
    assert time.monotonic() - t0 < 60
    left = subprocess.run(["docker", "ps", "-a", "--filter", "name=codefix-test-", "-q"], capture_output=True, text=True)
    assert left.stdout.strip() == ""


@needs_docker
def test_grader_gives_the_same_verdicts_in_the_sandbox():
    for cid in ("c01", "c27", "c32"):  # ordinary, interruption, real library
        case = load_cases(ids=[cid])[0]
        assert validate_case(case, DOCKER) == []


@needs_docker
def test_a_whole_agent_run_uses_the_sandbox_end_to_end(tmp_path):
    """Settings.sandbox reaches the MCP server process: the agent's run_tests runs in Docker, and the grader too."""
    import asyncio

    from codefix.approval import AutoApprover
    from codefix.grading import grade_run
    from codefix.runner import execute
    from codefix.testing import ScriptedLLM, call, reply
    from helpers import events_of, gold

    case = load_cases(ids=["c01"])[0]
    g = gold(case)
    script = [reply(call("run_tests")), reply(call("apply_edit", path=g["path"], old=g["old"], new=g["new"])),
              reply(call("run_tests")), reply(call("finish", status="fixed", summary="Collapsed repeated separators."))]
    settings = Settings(variant="final", sandbox="docker")
    run_dir = tmp_path / "run"
    seen = []
    real_run = subprocess.run

    def spy(cmd, *a, **k):  # record docker invocations made by the grader in this process
        if cmd and cmd[0] == "docker":
            seen.append(cmd)
        return real_run(cmd, *a, **k)

    since = str(int(time.time()) - 1)
    state = asyncio.run(execute("agent", case.issue, case.workspace_dir, run_dir, settings, AutoApprover(),
                                ScriptedLLM(script), case_id=case.id))
    assert state.status == "fixed"
    until = str(int(time.time()) + 1)
    created = subprocess.run(["docker", "events", "--since", since, "--until", until, "--filter", "type=container",
                              "--filter", "event=create", "--format", "{{.Actor.Attributes.name}}"],
                             capture_output=True, text=True, timeout=30).stdout.split()
    assert len([n for n in created if n.startswith("codefix-test-")]) == 2  # the agent's two run_tests calls
    outs = [e["output"] for e in events_of(run_dir, "tool_result") if e["tool"] == "run_tests"]
    assert outs[0].startswith("exit code: 1") and outs[1].startswith("exit code: 0")
    import codefix.sandbox as sbmod
    sbmod.subprocess.run = spy
    try:
        grade = grade_run(case, run_dir, Sandbox.from_settings(settings))
    finally:
        sbmod.subprocess.run = real_run
    assert grade.passed, grade.reasons
    assert seen and all("--network" in c and "none" in c for c in seen)
    cfg = __import__("json").loads((run_dir / "checkpoint.json").read_text())["settings"]
    assert cfg["sandbox"] == "docker"  # a resumed run keeps the sandbox
