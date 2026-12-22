"""hooks/run-hook.ps1: the PowerShell launcher, for Windows without Git Bash (opt-in)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import PLUGIN, Project, clean_env

PS1 = PLUGIN / "hooks" / "run-hook.ps1"
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")
pytestmark = [pytest.mark.windows_only,
              pytest.mark.skipif(os.name != "nt" or POWERSHELL is None,
                                 reason="PowerShell launcher: native Windows only")]

WRITE_SRC = {"tool_name": "Write", "tool_input": {"file_path": "src/pkg/a.py"}}


def fake_bin(tmp: Path, working: tuple = ("python",)) -> Path:
    """python3/python/py .cmd stubs; the others behave like the Store alias (exit 9009)."""
    d = tmp / "fakebin"
    d.mkdir(exist_ok=True)
    for name in ("python3", "python", "py"):
        body = (f'@"{sys.executable}" %*\r\n' if name in working else
                "@echo Python was not found; run without arguments to install 1>&2\r\n"
                "@exit /b 9009\r\n")
        (d / f"{name}.cmd").write_bytes(body.encode("ascii"))
    return d


def run_ps1(project: Project, handler: str, event: dict, path_only: Path = None,
            data_dir: Path = None) -> subprocess.CompletedProcess:
    env = clean_env(CLAUDE_PLUGIN_ROOT=str(PLUGIN))
    if path_only is not None:  # hide every real Python
        system = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        env["PATH"] = os.pathsep.join([str(path_only), system,
                                       os.path.join(system, "WindowsPowerShell", "v1.0")])
    if data_dir is not None:
        env["CLAUDE_PLUGIN_DATA"] = str(data_dir)
    ev = {"cwd": str(project.root), **event}
    return subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-InputFormat", "None",
                           "-ExecutionPolicy", "Bypass", "-File",
                           str(PS1), handler], input=json.dumps(ev).encode("utf-8"),
                          capture_output=True, env=env, cwd=project.root, timeout=120)


def test_ps1_blocks_with_exit_2_and_explains(project: Project):
    proc = run_ps1(project, "pre-write", WRITE_SRC)
    assert proc.returncode == 2, proc
    assert b"BLOCKED" in proc.stderr


def test_ps1_skips_the_store_alias(project: Project, tmp_path):
    proc = run_ps1(project, "pre-write", WRITE_SRC, path_only=fake_bin(tmp_path, ("python",)))
    assert proc.returncode == 2, proc


def test_ps1_falls_back_to_py(project: Project, tmp_path):
    proc = run_ps1(project, "pre-write", WRITE_SRC, path_only=fake_bin(tmp_path, ("py",)))
    assert proc.returncode == 2, proc


def test_ps1_without_python_never_blocks_and_warns_at_session_start(project: Project, tmp_path):
    fb = fake_bin(tmp_path, ())
    assert run_ps1(project, "pre-write", WRITE_SRC, path_only=fb).returncode == 0
    proc = run_ps1(project, "session", {}, path_only=fb)
    assert proc.returncode == 0, proc
    msg = json.loads(proc.stdout.decode("utf-8"))["systemMessage"]
    assert "Python" in msg and "3.9" in msg


def test_ps1_caches_the_interpreter(project: Project, tmp_path):
    data = tmp_path / "plugin-data"
    assert run_ps1(project, "pre-write", WRITE_SRC, data_dir=data).returncode == 2
    cached = (data / "python-path").read_text(encoding="utf-8").strip()
    assert cached and Path(cached).exists()


def test_ps1_passes_utf8_prompts(project: Project):
    proc = run_ps1(project, "prompt", {"prompt": "validé"})
    assert proc.returncode == 0, proc
    assert "0" in project.state()["approvals"]


def test_ps1_output_is_byte_identical_to_hooks_py(project: Project, tmp_path):
    """Nothing re-encodes the hook output (PowerShell 5.1 would, through its pipeline)."""
    data = tmp_path / "plugin-data"
    proc = run_ps1(project, "session", {}, data_dir=data)
    python = (data / "python-path").read_text(encoding="utf-8").strip()
    ev = json.dumps({"cwd": str(project.root)}).encode("utf-8")
    direct = subprocess.run([python, "-I", "-X", "utf8",
                             str(PLUGIN / "skills" / "bioinfo" / "scripts" / "hooks.py"),
                             "session"], input=ev, capture_output=True, cwd=project.root,
                            env=clean_env(CLAUDE_PLUGIN_ROOT=str(PLUGIN),
                                          CLAUDE_PLUGIN_DATA=str(data)), timeout=60)
    assert proc.returncode == 0, proc
    assert proc.stdout == direct.stdout and direct.stdout, (proc.stdout[:200], direct.stdout[:200])
