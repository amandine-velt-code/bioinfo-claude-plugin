"""Shared fixtures for the plugin test suite.

Hooks and the state script are run as real subprocesses (stdin bytes in, exit code and
stderr out), the way Claude Code runs them. Pure functions are imported directly.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins" / "bioinfo"
SCRIPTS = PLUGIN / "skills" / "bioinfo" / "scripts"
HOOKS_PY = SCRIPTS / "hooks.py"
STATE_PY = SCRIPTS / "bioinfo_state.py"
LAUNCHER = PLUGIN / "hooks" / "run-hook.sh"

sys.path.insert(0, str(SCRIPTS))

IS_WINDOWS = os.name == "nt"

# Environment variables that would leak the developer's own Claude Code session into tests.
_LEAKY = ("CLAUDE_PROJECT_DIR", "CLAUDE_PLUGIN_DATA", "CLAUDE_PLUGIN_ROOT", "PYTHONUTF8",
          "PYTHONIOENCODING")


def clean_env(**extra: str) -> Dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _LEAKY}
    env.update(extra)
    return env


# Simulates a Windows console/pipe whatever the OS: stdin/stdout/stderr in cp1252.
CP1252_ENV = {"PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}


class Result:
    def __init__(self, proc: "subprocess.CompletedProcess[bytes]") -> None:
        self.code = proc.returncode
        self.out = proc.stdout.decode("utf-8", errors="replace")
        self.err = proc.stderr.decode("utf-8", errors="replace")

    @property
    def blocked(self) -> bool:
        return self.code == 2

    def json(self) -> Dict[str, Any]:
        return json.loads(self.out)

    def __repr__(self) -> str:
        return f"Result(code={self.code}, out={self.out[-800:]!r}, err={self.err[-800:]!r})"


def shift_times(obj: Any, seconds: float) -> Any:
    """Shift every ISO timestamp found in a JSON structure."""
    if isinstance(obj, dict):
        return {k: shift_times(v, seconds) for k, v in obj.items()}
    if isinstance(obj, list):
        return [shift_times(v, seconds) for v in obj]
    if isinstance(obj, str) and len(obj) >= 19 and obj[4:5] == "-" and obj[10:11] == "T":
        try:
            t = _dt.datetime.fromisoformat(obj)
        except ValueError:
            return obj
        return (t + _dt.timedelta(seconds=seconds)).isoformat(timespec="seconds")
    return obj


class Project:
    """A throwaway user project in bioinfo mode (path contains a space on purpose)."""

    def __init__(self, root: Path, tools: Path) -> None:
        self.root = root
        self.tools = tools

    # ---------------------------------------------------------------- files
    def path(self, rel: str) -> Path:
        return self.root / rel

    def write(self, rel: str, text: str = "x = 1\n") -> Path:
        p = self.path(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def later(self, rel: str, seconds: float = 3600) -> None:
        """Give a file an mtime clearly after every recorded event."""
        t = time.time() + seconds
        os.utime(self.path(rel), (t, t))

    def rewind(self, seconds: float = 600) -> None:
        """Move the whole history (recorded times and file mtimes) into the past, so that
        anything done afterwards is unambiguously later, without sleeping."""
        sp = self.root / ".bioinfo" / "state.json"
        state = json.loads(sp.read_text(encoding="utf-8"))
        sp.write_text(json.dumps(shift_times(state, -seconds), indent=2), encoding="utf-8")
        for dirpath, _dirs, files in os.walk(self.root):
            for f in files:
                p = os.path.join(dirpath, f)
                st = os.stat(p)
                os.utime(p, (st.st_atime - seconds, st.st_mtime - seconds))

    # answers of the SPEC's statistical analysis plan: (inferential statistics, ML)
    spec_stats = ("no", "no")

    def fill(self, doc: str) -> None:
        p = self.root / ".bioinfo" / doc
        text = p.read_text(encoding="utf-8").replace("TO FILL IN", "filled in")
        if doc == "SPEC.md":
            text = re.sub(r"(?m)^- Inferential statistics\b.*$",
                          f"- Inferential statistics: {self.spec_stats[0]}", text)
            text = re.sub(r"(?m)^- Predictive modelling\b.*$",
                          f"- Predictive modelling (ML): {self.spec_stats[1]}", text)
        if doc == "DECISIONS.md":
            text += "\n### D1 — A decision\n- **Choice:** A\n"
        p.write_text(text, encoding="utf-8")

    # ---------------------------------------------------------------- state
    def state(self) -> Dict[str, Any]:
        return json.loads((self.root / ".bioinfo" / "state.json").read_text(encoding="utf-8"))

    def config(self) -> Dict[str, Any]:
        return json.loads((self.root / ".bioinfo" / "config.json").read_text(encoding="utf-8"))

    def set_config(self, **values: Any) -> None:
        cfg = self.config()
        cfg.update(values)
        (self.root / ".bioinfo" / "config.json").write_text(json.dumps(cfg, indent=2),
                                                            encoding="utf-8")

    def journal(self) -> str:
        return (self.root / ".bioinfo" / "journal.md").read_text(encoding="utf-8")

    def use_tests(self, body: str) -> None:
        """Replace the test command with a Python script (outside the project) whose body
        decides the exit code. The script runs with the project root as cwd."""
        script = self.tools / f"fake_tests_{abs(hash(body))}.py"
        script.write_text("import os, sys\n" + body, encoding="utf-8")
        self.set_config(test_cmds=[f'"{sys.executable}" "{script}"'], lint_cmds=[],
                        type_cmds=[])

    def use_default_tests(self) -> None:
        """Green iff src/pkg/a.py defines f."""
        self.use_tests(
            "p = os.path.join('src', 'pkg', 'a.py')\n"
            "ok = os.path.exists(p) and 'def f' in open(p).read()\n"
            "print('1 passed' if ok else '1 failed: AssertionError')\n"
            "sys.exit(0 if ok else 1)\n")

    # ---------------------------------------------------------------- processes
    def run_state(self, *args: str, env: Optional[Dict[str, str]] = None) -> Result:
        proc = subprocess.run([sys.executable, str(STATE_PY), *args], cwd=self.root,
                              capture_output=True, env=clean_env(**(env or {})), timeout=120)
        return Result(proc)

    def hook(self, handler: str, event: Dict[str, Any],
             env: Optional[Dict[str, str]] = None, cwd: Optional[Path] = None) -> Result:
        ev = {"cwd": str(cwd or self.root), "session_id": "test", **event}
        proc = subprocess.run([sys.executable, str(HOOKS_PY), handler],
                              input=json.dumps(ev, ensure_ascii=False).encode("utf-8"),
                              cwd=self.root, capture_output=True,
                              env=clean_env(**(env or {})), timeout=120)
        return Result(proc)

    def write_tool(self, file_path: str, tool: str = "Write") -> Result:
        return self.hook("pre-write", {"hook_event_name": "PreToolUse", "tool_name": tool,
                                       "tool_input": {"file_path": file_path}})

    def bash(self, command: str) -> Result:
        return self.hook("pre-bash", {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                      "tool_input": {"command": command}})

    def powershell(self, command: str) -> Result:
        return self.hook("pre-bash", {"hook_event_name": "PreToolUse",
                                      "tool_name": "PowerShell",
                                      "tool_input": {"command": command}})

    def prompt(self, text: str, env: Optional[Dict[str, str]] = None) -> Result:
        return self.hook("prompt", {"hook_event_name": "UserPromptSubmit", "prompt": text},
                         env=env)

    def stop(self) -> Result:
        return self.hook("stop", {"hook_event_name": "Stop", "stop_hook_active": False})

    # ---------------------------------------------------------------- phases
    def approve(self) -> Result:
        res = self.prompt("approved")
        assert res.code == 0, res
        return res

    def advance(self) -> Result:
        return self.run_state("advance")

    def must_advance(self) -> None:
        res = self.advance()
        assert res.code == 0, res

    def make_green(self) -> None:
        """Phase 3: write the code that makes the default test pass, and record the run."""
        self.write("src/pkg/a.py", "def f():\n    return 1\n")
        res = self.run_state("test")
        assert res.code == 0, res

    def to_phase(self, target: int) -> None:
        """Drive the project through the gates, the legitimate way."""
        self.use_default_tests()
        steps = {
            0: lambda: (self.fill("SPEC.md"), self.approve()),
            1: lambda: (self.fill("PLAN.md"), self.approve()),
            2: lambda: (self.write("tests/test_a.py",
                                   "from pkg.a import f\n\ndef test_f():\n    assert f() == 1\n"),
                        self.run_state("test"), self.approve()),
            3: lambda: (self.write("src/pkg/a.py", "def f():\n    return 1\n"),
                        self.run_state("test")),
            4: lambda: self.run_state("check"),
            5: lambda: (self.fill("REVIEW.md"), self.fill("DECISIONS.md"), self.approve()),
        }
        while self.state()["phase"] < target:
            steps[self.state()["phase"]]()
            self.must_advance()


@pytest.fixture
def project(tmp_path: Path) -> Project:
    root = tmp_path / "toy proj"
    root.mkdir()
    tools = tmp_path / "tools"
    tools.mkdir()
    (root / "pyproject.toml").write_text('[project]\nname = "toy"\nversion = "0.1.0"\n',
                                         encoding="utf-8")
    proc = subprocess.run([sys.executable, str(STATE_PY), "init", "toy task"], cwd=root,
                          capture_output=True, env=clean_env(), timeout=120)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    p = Project(root, tools)
    p.set_config(docs={"dev_dir": "docs/dev", "required": False})
    p.use_default_tests()
    return p


def make_files(root: Path, files: List[str]) -> Path:
    """Create files under root; 'path:content' sets the content."""
    for spec in files:
        rel, _, text = spec.partition(":")
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text or "x <- 1\n", encoding="utf-8")
    return root
