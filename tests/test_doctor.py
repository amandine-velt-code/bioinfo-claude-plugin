"""`doctor`: which tools are installed, which ones this project needs, how to install the rest.

It works outside a bioinfo project too. Its exit code is 1 only when a tool the project
needs is missing. The session start mentions it when a needed tool is missing.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Dict, Iterable

import pytest

from conftest import STATE_PY, Project, clean_env

IS_WINDOWS = os.name == "nt"
UNIX_R = ("/Library/Frameworks/R.framework/Resources/bin/Rscript", "/opt/homebrew/bin/Rscript",
          "/usr/local/bin/Rscript")


def fake_tools(tmp_path: Path, tools: Dict[str, str]) -> Dict[str, str]:
    """An environment whose PATH holds only fake tools printing the given version line."""
    bindir = tmp_path / "fakebin"
    bindir.mkdir(exist_ok=True)
    for name, line in tools.items():
        if IS_WINDOWS:
            (bindir / f"{name}.cmd").write_text(f"@echo {line}\r\n", encoding="utf-8")
        else:
            exe = bindir / name
            exe.write_text(f"#!/bin/sh\necho '{line}'\n", encoding="utf-8")
            exe.chmod(0o755)
    empty = tmp_path / "empty"
    empty.mkdir(exist_ok=True)
    env = {"PATH": str(bindir), "PIXI_HOME": str(empty), "ProgramFiles": str(empty),
           "ProgramW6432": str(empty), "LOCALAPPDATA": str(empty), "HOME": str(empty),
           "USERPROFILE": str(empty)}
    if IS_WINDOWS:
        env["PATH"] += os.pathsep + os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                                                 "System32")
    return env


BASE = {"git": "git version 2.43.0", "sh": "sh", "bash": "GNU bash, version 5.2.21"}


def doctor(cwd: Path, env: Dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(STATE_PY), "doctor"], cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8",
                          env=clean_env(**env), timeout=120)


def line_of(out: str, tool: str) -> str:
    return next((ln for ln in out.splitlines() if ln.strip().startswith(tool + " ")), "")


def no_unix_r() -> bool:
    return IS_WINDOWS or not any(Path(p).is_file() for p in UNIX_R)


def test_doctor_works_outside_a_project_and_lists_the_tools(tmp_path: Path):
    env = fake_tools(tmp_path, {**BASE, "uv": "uv 0.9.5"})
    proc = doctor(tmp_path, env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "0.9.5" in line_of(proc.stdout, "uv")
    assert "2.43.0" in line_of(proc.stdout, "git")
    assert "missing" in line_of(proc.stdout, "pixi")
    assert "--with-pixi" in proc.stdout


@pytest.mark.skipif(not no_unix_r(), reason="R installed in a fixed location on this host")
def test_a_project_needing_r_fails_when_r_is_missing(project: Project, tmp_path: Path):
    project.set_config(languages=["r"])
    proc = doctor(project.root, fake_tools(tmp_path, BASE))
    assert proc.returncode == 1, proc.stdout
    assert "required" in line_of(proc.stdout, "Rscript")
    assert "--with-r" in proc.stdout


def test_command_line_tools_make_pixi_required(project: Project, tmp_path: Path):
    project.set_config(languages=["python"], cli_tools=["samtools"])
    proc = doctor(project.root, fake_tools(tmp_path, {**BASE, "uv": "uv 0.9.5"}))
    assert proc.returncode == 1, proc.stdout
    assert "required" in line_of(proc.stdout, "pixi")


def test_a_complete_python_project_passes(project: Project, tmp_path: Path):
    project.set_config(languages=["python"])
    proc = doctor(project.root, fake_tools(tmp_path, {**BASE, "uv": "uv 0.9.5"}))
    assert proc.returncode == 0, proc.stdout


def test_install_hints_follow_the_operating_system(tmp_path: Path):
    env = fake_tools(tmp_path, {"sh": "sh"})
    proc = doctor(tmp_path, {**env, "BIOINFO_OS": "Windows"})
    assert "Git for Windows" in proc.stdout
    proc = doctor(tmp_path, {**env, "BIOINFO_OS": "Linux"})
    assert "Git for Windows" not in proc.stdout and "git" in proc.stdout


@pytest.mark.skipif(not no_unix_r(), reason="R installed in a fixed location on this host")
def test_session_start_points_to_doctor_when_a_needed_tool_is_missing(project: Project,
                                                                      tmp_path: Path):
    project.set_config(languages=["r"])
    env = fake_tools(tmp_path, BASE)
    res = project.hook("session", {"hook_event_name": "SessionStart"}, env=env)
    assert "/bioinfo:doctor" in res.out and "Rscript" in res.out, res
