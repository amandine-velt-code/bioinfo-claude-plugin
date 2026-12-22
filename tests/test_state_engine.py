"""State engine: test runs, encoding, generated commands, task lifecycle."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

import bioinfo_state as bs
from conftest import CP1252_ENV, IS_WINDOWS, Project


# ------------------------------------------------------------------ RED validity (C2)
def test_missing_interpreter_stub_is_not_a_valid_red(project: Project):
    """The Windows Store alias for python3 prints a message and exits 9009."""
    project.to_phase(2)
    project.write("tests/test_a.py", "def test_f():\n    assert False\n")
    project.use_tests("print('Python was not found; run without arguments to install from "
                      "the Microsoft Store, or disable this shortcut')\nsys.exit(9009)\n")
    res = project.run_state("test")
    assert project.state()["red_run"] is None, res
    assert "missing" in res.out.lower()


@pytest.mark.parametrize("message", [
    "'pytest' is not recognized as an internal or external command",
    "'pytest' n'est pas reconnu en tant que commande interne ou externe",
    "sh: 1: pytest: not found",
])
def test_unknown_command_is_not_a_valid_red(project: Project, message: str):
    project.to_phase(2)
    project.write("tests/test_a.py", "def test_f():\n    assert False\n")
    project.use_tests(f"print({message!r})\nsys.exit(1)\n")
    project.run_state("test")
    assert project.state()["red_run"] is None


def test_genuine_failure_is_a_valid_red(project: Project):
    project.to_phase(2)
    project.write("tests/test_a.py", "def test_f():\n    assert False\n")
    project.run_state("test")
    assert project.state()["red_run"]["exit"] == 1


# ------------------------------------------------------------------ encoding (C4)
def test_check_reports_missing_docs_without_crashing_on_cp1252(project: Project):
    project.to_phase(4)
    project.set_config(docs={"dev_dir": "docs/dev", "required": True})
    res = project.run_state("check", env=CP1252_ENV)
    assert "Traceback" not in res.out + res.err, res
    assert res.code == 3
    assert project.state()["last_check"]["exit"] == 3


def test_non_ascii_test_output_is_recorded_on_cp1252(project: Project):
    project.to_phase(3)
    project.write("src/pkg/a.py", "def f():\n    return 1\n")
    project.use_tests("sys.stdout.buffer.write('✓ résultat → ok, Ā\\n'.encode('utf-8'))\n")
    res = project.run_state("test", env=CP1252_ENV)
    assert "Traceback" not in res.out + res.err, res
    assert project.state()["last_test"]["exit"] == 0


# ------------------------------------------------------------------ generated commands (C3)
def test_venv_test_command_actually_runs(project: Project):
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", ".venv"], cwd=project.root,
                   check=True, capture_output=True)
    cmd = bs.python_cmds(project.root)["test_cmds"][0]
    assert cmd.endswith(" -m pytest -q")
    probe = cmd[: -len(" -m pytest -q")] + ' -c "print(42)"'
    code, out = bs.run_cmds(project.root, [probe], 60)
    assert code == 0 and "42" in out, out


def test_r_commands_quote_for_both_posix_and_windows_shells(tmp_path):
    (tmp_path / "DESCRIPTION").write_text("Package: x\n", encoding="utf-8")
    cfg = bs.detect_config(tmp_path)
    r_cmds = [c for c in cfg["test_cmds"] + cfg["lint_cmds"] if c.startswith("Rscript")]
    assert len(r_cmds) == 2
    for cmd in r_cmds:
        # cmd.exe does not understand single quotes: the -e argument is double-quoted.
        assert cmd.startswith('Rscript -e "') and cmd.endswith('"'), cmd


# ------------------------------------------------------------------ status command (C1)
def test_status_prints_the_interpreter_that_runs_the_plugin(project: Project):
    res = project.run_state("status")
    assert os.path.basename(sys.executable) in res.out
    assert "-X utf8" in res.out
    assert 'python3 "' not in res.out


# ------------------------------------------------------------------ task lifecycle
def test_new_task_refused_mid_task_without_override(project: Project):
    project.to_phase(2)
    assert project.run_state("new", "other task").code == 1
    assert project.state()["task"] == "toy task"


def test_new_task_mid_task_with_override_archives_as_abandoned(project: Project):
    project.to_phase(2)
    project.prompt("override: wrong question, starting over")
    res = project.run_state("new", "other task")
    assert res.code == 0, res
    assert project.state()["task"] == "other task"
    hist = list((project.root / ".bioinfo" / "history").iterdir())
    assert len(hist) == 1
    old = json.loads((hist[0] / "state.json").read_text(encoding="utf-8"))
    assert old.get("abandoned", {}).get("reason") == "wrong question, starting over"
    assert "abandoned" in project.journal().lower()


@pytest.mark.skipif(not IS_WINDOWS, reason="cmd.exe behaviour")
def test_windows_venv_command_uses_native_separators(project: Project):
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", ".venv"], cwd=project.root,
                   check=True, capture_output=True)
    cmd = bs.python_cmds(project.root)["test_cmds"][0]
    assert "/" not in cmd.split(" -m ", 1)[0]


def test_unwritable_state_is_a_clear_message_not_a_traceback(project: Project):
    """A read-only .bioinfo/ (e.g. a sandbox) must not crash the state script."""
    project.to_phase(3)
    project.make_green()
    (project.root / ".bioinfo" / "state.tmp").mkdir()  # the atomic write cannot create it
    res = project.run_state("test")
    out = res.out + res.err
    assert "Traceback" not in out, res
    assert "[bioinfo]" in out and "could not save" in out.lower(), res
    assert ".bioinfo" in out, res
    assert res.code not in (0, 1), res  # neither "green" nor "tests failed"


def test_state_write_retries_a_transient_lock(project: Project, monkeypatch):
    """On Windows an antivirus or indexer can hold state.json open for a moment."""
    import bioinfo_state as bs
    real = bs.os.replace
    calls = {"n": 0}

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise PermissionError(13, "The process cannot access the file")
        return real(src, dst)

    monkeypatch.setattr(bs.os, "replace", flaky)
    state = bs.load_state(project.root)
    state["task"] = "saved after retries"
    bs.save_state(project.root, state)
    assert project.state()["task"] == "saved after retries"
