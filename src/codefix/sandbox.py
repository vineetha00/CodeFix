"""Where test code runs. Tests execute code the agent edited, so they are the riskiest thing CodeFix does.

Two modes (Settings.sandbox, CODEFIX_SANDBOX, or --sandbox):

* "none"    pytest runs as a child process on this machine, with a scrubbed environment (no API key) and a timeout.
            Test code can still read your files and use the network. This is the default, so the offline test suite
            and graders without Docker can run everything.
* "docker"  pytest runs in a throw-away container (image built by `codefix sandbox build`):
              - no network (--network none)
              - only the folder under test is visible, mounted READ-ONLY, so a test cannot rewrite the code you
                approved; /tmp is a small in-memory scratch space
              - no other files from this machine (no home folder, no .env, no API key; the environment is empty)
              - runs as your own non-root user id, all Linux capabilities dropped, no privilege escalation,
                read-only root filesystem
              - 512 MB memory (no swap), 1 CPU, at most 128 processes
              - killed (docker rm -f) when the time limit is reached
            `codefix sandbox check` proves each of these on your machine.

The same choice applies to the agent's run_tests tool and to the grader's visible and hidden tests.
"""
from __future__ import annotations

import os
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

SANDBOX_KINDS = ("none", "docker")
DEFAULT_IMAGE = "codefix-sandbox:1"
PYTEST_ARGS = ["-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider"]

DOCKERFILE = """\
# CodeFix test sandbox: Python 3.13 and pytest, nothing else. Built by `codefix sandbox build`.
FROM python:3.13-slim
RUN pip install --no-cache-dir pytest==9.2.0
WORKDIR /work
"""

# Exit codes the docker CLI itself uses: 125 = docker failed (daemon down, bad flag), 126/127 = cannot run the command.
_DOCKER_FAILURE_CODES = (125, 126, 127)


class SandboxError(RuntimeError):
    """The sandbox itself is unavailable (Docker not running, image missing). Never reported as a test result."""


class SandboxTimeout(Exception):
    pass


def host_env() -> dict[str, str]:
    """Environment for the child process: pytest itself (mode none) or the docker CLI (mode docker).
    Never forwards ANTHROPIC_API_KEY or other secrets."""
    keep = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "LANG", "LC_ALL")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _docker_cli_env() -> dict[str, str]:
    env = host_env()
    for k in ("HOME", "USER", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "DOCKER_CERT_PATH",
              "DOCKER_TLS_VERIFY", "XDG_RUNTIME_DIR"):
        if k in os.environ:
            env[k] = os.environ[k]
    return env


@dataclass(frozen=True)
class Sandbox:
    kind: str = "none"
    image: str = DEFAULT_IMAGE
    runtime: str = "docker"  # the CLI to call; "podman" also works with these flags
    memory: str = "512m"
    cpus: str = "1"
    pids: int = 128

    def __post_init__(self):
        if self.kind not in SANDBOX_KINDS:
            raise ValueError(f"sandbox must be one of {SANDBOX_KINDS}, not '{self.kind}'")

    @classmethod
    def from_settings(cls, settings) -> "Sandbox":
        return cls(kind=getattr(settings, "sandbox", "none"), image=getattr(settings, "sandbox_image", DEFAULT_IMAGE))

    # ---------------------------------------------------------------- command building
    def docker_run_args(self, workdir: Path, name: str) -> list[str]:
        user = f"{os.getuid()}:{os.getgid()}" if hasattr(os, "getuid") else "65534:65534"
        if user.startswith("0:"):
            user = "65534:65534"  # never run test code as root, even if CodeFix itself does
        return [
            self.runtime, "run", "--rm", "--name", name,
            "--network", "none",
            "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,size=64m,mode=1777",
            "--memory", self.memory, "--memory-swap", self.memory, "--cpus", self.cpus, "--pids-limit", str(self.pids),
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--user", user,
            "--env", "HOME=/tmp", "--env", "PYTHONDONTWRITEBYTECODE=1",
            "--volume", f"{Path(workdir).resolve()}:/work:ro", "--workdir", "/work",
            self.image,
        ]

    def command(self, workdir: Path, argv: list[str], name: str | None = None) -> list[str]:
        """argv is the command inside the sandbox, e.g. ["python", "-m", "pytest", ...]."""
        if self.kind == "none":
            return [sys.executable, *argv[1:]] if argv and argv[0] == "python" else list(argv)
        return [*self.docker_run_args(workdir, name or self.new_name()), *argv]

    @staticmethod
    def new_name() -> str:
        return f"codefix-test-{uuid.uuid4().hex[:12]}"

    # ---------------------------------------------------------------- running
    def run(self, workdir: Path, argv: list[str], timeout: float) -> tuple[int, str]:
        """Run argv in the sandbox with workdir as the current folder. Returns (exit code, stdout+stderr).
        Raises SandboxTimeout when the time limit is reached and SandboxError when the sandbox cannot run at all."""
        name = self.new_name()
        cmd = self.command(workdir, argv, name)
        env = host_env() if self.kind == "none" else _docker_cli_env()
        try:
            proc = subprocess.run(cmd, cwd=workdir, env=env, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            if self.kind == "docker":
                self._kill(name)
            raise SandboxTimeout from None
        except FileNotFoundError as e:
            raise SandboxError(f"cannot start '{cmd[0]}': {e}") from None
        out = proc.stdout + proc.stderr
        if self.kind == "docker" and proc.returncode in _DOCKER_FAILURE_CODES:
            raise SandboxError(f"docker could not run the tests (exit {proc.returncode}): {out.strip()[-400:]}")
        return proc.returncode, out

    def run_pytest(self, workdir: Path, targets: list[str], timeout: float) -> tuple[int, str]:
        return self.run(workdir, ["python", *PYTEST_ARGS, *targets], timeout)

    def _kill(self, name: str) -> None:
        try:
            subprocess.run([self.runtime, "rm", "-f", name], env=_docker_cli_env(), capture_output=True, timeout=30)
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

    # ---------------------------------------------------------------- readiness
    def preflight(self) -> None:
        """Fail fast, before any money is spent, if the docker sandbox cannot run."""
        if self.kind == "none":
            return
        try:
            proc = subprocess.run([self.runtime, "image", "inspect", self.image], env=_docker_cli_env(),
                                  capture_output=True, text=True, timeout=60)
        except FileNotFoundError:
            raise SandboxError(f"'{self.runtime}' is not installed. Install Docker Desktop, or use --sandbox none.") from None
        except subprocess.TimeoutExpired:
            raise SandboxError(f"'{self.runtime}' did not answer; is Docker running?") from None
        if proc.returncode != 0:
            msg = (proc.stderr or proc.stdout).strip()
            if "daemon" in msg.lower() or "connect" in msg.lower():
                raise SandboxError(f"Docker is not running ({msg[-200:]}). Start Docker Desktop and try again.")
            raise SandboxError(f"sandbox image '{self.image}' not found. Build it once with:  codefix sandbox build")
        self.smoke_test()

    def smoke_test(self) -> None:
        """Run one passing and one failing test in the sandbox. A sandbox that cannot run pytest properly would
        make every fix look broken, so it must fail here, loudly, and never be graded as a FAIL."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "smoke"
            (work / "tests").mkdir(parents=True)
            (work / "tests" / "test_smoke.py").write_text(
                "def test_passes():\n    assert 1 + 1 == 2\n\n\ndef test_fails():\n    assert 1 + 1 == 3\n", encoding="utf-8")
            try:
                code, out = self.run_pytest(work, ["tests"], timeout=120)
            except SandboxTimeout:
                raise SandboxError("pytest did not finish in the sandbox within 120 s") from None
        if code != 1 or "1 failed, 1 passed" not in out:
            raise SandboxError(f"pytest does not run correctly in the sandbox (exit {code}): {out.strip()[-400:]}")

    def build(self) -> int:
        proc = subprocess.run([self.runtime, "build", "-t", self.image, "-"], input=DOCKERFILE, text=True,
                              env=_docker_cli_env())
        return proc.returncode


# ---------------------------------------------------------------- self-check
CHECK_SCRIPT = r"""
import os, socket, sys
results = []
def check(name, ok, detail=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""), flush=True)
try:
    socket.create_connection(("1.1.1.1", 53), timeout=3).close(); net = "connected"
except OSError as e:
    net = type(e).__name__
check("no network", net != "connected", net)
try:
    open("/work/codefix_probe.txt", "w").write("x"); wrote = True
except OSError:
    wrote = False
check("folder under test is read-only", not wrote)
check("no secrets in the environment", not any(k.startswith("ANTHROPIC") for k in os.environ), ",".join(sorted(os.environ)))
check("not running as root", os.getuid() != 0, f"uid {os.getuid()}")
visible = sorted(os.listdir("/work"))
check("only the folder under test is mounted", visible == ["probe_marker.txt"], str(visible))
try:
    pids = []
    for _ in range(400):
        pid = os.fork()
        if pid == 0:
            import time; time.sleep(5); os._exit(0)
        pids.append(pid)
    limited = False
except OSError:
    limited = True
check("process count is limited", limited, f"started {len(pids)} before the limit")
try:
    block = bytearray(900 * 1024 * 1024); mem = "allocated 900 MB"
except MemoryError:
    mem = "MemoryError"
print("INFO memory: " + mem, flush=True)
sys.exit(0 if all(results) else 1)
"""


def self_check(sandbox: Sandbox, scratch: Path) -> tuple[bool, str]:
    """Run probes inside the docker sandbox. scratch must be an empty folder; a marker file is placed in it.
    (Never run with kind "none": the probes would start hundreds of processes on this machine.)"""
    if sandbox.kind != "docker":
        return False, "the self-check only applies to --sandbox docker"
    scratch.mkdir(parents=True, exist_ok=True)
    (scratch / "probe_marker.txt").write_text("marker", encoding="utf-8")
    try:
        code, out = sandbox.run(scratch, ["python", "-c", CHECK_SCRIPT], timeout=120)
    except SandboxTimeout:
        return False, "the self-check timed out"
    except SandboxError as e:
        return False, str(e)
    # Memory: a container over its limit is killed (exit 137) or gets MemoryError; allocating 900 MB means no limit.
    if code == 137 or "MemoryError" in out:
        out += "PASS memory is limited (over 512 MB the process is stopped)\n"
    else:
        out += "FAIL memory is limited (900 MB could be allocated)\n"
    return "FAIL" not in out, out
