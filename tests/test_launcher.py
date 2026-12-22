"""hooks/run-hook.sh: find a working Python >= 3.9 on macOS, Linux and Windows (Git Bash)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import LAUNCHER, PLUGIN, Project, clean_env

SH = shutil.which("sh")
pytestmark = pytest.mark.skipif(SH is None, reason="needs a POSIX sh (Git Bash on Windows)")


def fake_bin(tmp: Path, working: tuple = ("python",)) -> Path:
    """python3, python and py stubs; those in `working` forward to the real interpreter,
    the others behave like the Windows Store alias (message + exit 9009)."""
    d = tmp / "fakebin"
    d.mkdir(exist_ok=True)
    real = Path(sys.executable).as_posix()
    for name in ("python3", "python", "py"):
        body = (f'exec "{real}" "$@"\n' if name in working else
                'echo "Python was not found; run without arguments to install" >&2\n'
                "exit 9009\n")
        p = d / name
        p.write_bytes(("#!/bin/sh\n" + body).encode("utf-8"))  # LF, Python 3.9-compatible
        p.chmod(0o755)
    return d


def run_launcher(project: Project, handler: str, event: dict, path_prefix: Path = None,
                 data_dir: Path = None) -> subprocess.CompletedProcess:
    env = clean_env(CLAUDE_PLUGIN_ROOT=str(PLUGIN))
    if path_prefix is not None:
        env["PATH"] = str(path_prefix) + os.pathsep + env.get("PATH", "")
    if data_dir is not None:
        env["CLAUDE_PLUGIN_DATA"] = str(data_dir)
    ev = {"cwd": str(project.root), **event}
    return subprocess.run([SH, str(LAUNCHER), handler], input=json.dumps(ev).encode(),
                          capture_output=True, env=env, cwd=project.root, timeout=120)


WRITE_SRC = {"tool_name": "Write", "tool_input": {"file_path": "src/pkg/a.py"}}


def test_launcher_blocks_with_exit_2(project: Project):
    proc = run_launcher(project, "pre-write", WRITE_SRC)
    assert proc.returncode == 2, proc
    assert b"BLOCKED" in proc.stderr


def test_launcher_skips_the_store_alias_and_uses_python(project: Project, tmp_path):
    fb = fake_bin(tmp_path, working=("python",))
    proc = run_launcher(project, "pre-write", WRITE_SRC, path_prefix=fb)
    assert proc.returncode == 2, proc


def test_launcher_falls_back_to_py(project: Project, tmp_path):
    fb = fake_bin(tmp_path, working=("py",))
    proc = run_launcher(project, "pre-write", WRITE_SRC, path_prefix=fb)
    assert proc.returncode == 2, proc


def test_launcher_without_python_never_blocks_and_warns_at_session_start(project: Project,
                                                                         tmp_path):
    fb = fake_bin(tmp_path, working=())
    proc = run_launcher(project, "pre-write", WRITE_SRC, path_prefix=fb)
    assert proc.returncode == 0, proc
    proc = run_launcher(project, "session", {}, path_prefix=fb)
    assert proc.returncode == 0
    msg = json.loads(proc.stdout)["systemMessage"]
    assert "Python" in msg and "3.9" in msg


def test_launcher_caches_the_interpreter(project: Project, tmp_path):
    data = tmp_path / "plugin-data"
    proc = run_launcher(project, "pre-write", WRITE_SRC, data_dir=data)
    assert proc.returncode == 2, proc
    cached = (data / "python-path").read_text(encoding="utf-8").strip()
    assert cached and Path(cached).exists()


def test_launcher_passes_utf8_prompts(project: Project):
    proc = run_launcher(project, "prompt", {"prompt": "validé"})
    assert proc.returncode == 0, proc
    assert "0" in project.state()["approvals"]


def test_hooks_json_uses_the_launcher_for_every_hook():
    cfg = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    handlers = set()
    for event, groups in cfg["hooks"].items():
        for group in groups:
            for h in group["hooks"]:
                cmd = h["command"]
                assert cmd.startswith('sh "${CLAUDE_PLUGIN_ROOT}/hooks/run-hook.sh" '), cmd
                handlers.add(cmd.rsplit(" ", 1)[1])
    assert handlers == {"session", "prompt", "pre-write", "pre-bash", "stop", "subagent-stop"}
    matchers = [g.get("matcher", "") for g in cfg["hooks"]["PreToolUse"]]
    assert any("PowerShell" in m.split("|") and "Bash" in m.split("|") for m in matchers)


def test_launcher_has_lf_line_endings():
    assert b"\r\n" not in LAUNCHER.read_bytes()


def test_powershell_launcher_is_ascii_with_lf_line_endings():
    """Windows PowerShell 5.1 reads BOM-less scripts in the ANSI code page."""
    data = (LAUNCHER.parent / "run-hook.ps1").read_bytes()
    data.decode("ascii")
    assert b"\r\n" not in data
