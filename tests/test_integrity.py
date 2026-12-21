"""Approved tests are frozen by content: any later change needs a new approval (G1, G2, G4, G5)."""
from __future__ import annotations

import json
import os
import shutil

import pytest

from conftest import Project


def gate(project: Project) -> str:
    res = project.advance()
    assert res.code == 1, res
    return res.out


# ------------------------------------------------------------------ G1: every phase after 2
@pytest.mark.parametrize("phase", [3, 4, 6])
def test_modified_approved_test_blocks_every_later_gate(project: Project, phase: int):
    project.to_phase(phase)
    if phase == 3:
        project.make_green()
    if phase == 6:
        project.fill("REPRO.md")
        project.fill("REPORT.md")
    project.rewind()
    project.write("tests/test_a.py",
                  "from pkg.a import f\n\ndef test_f():\n    assert f() in (1, 2)\n")
    project.run_state("check")
    project.run_state("report")
    out = gate(project)
    assert "tests/test_a.py" in out and "approv" in out.lower()


def test_new_approval_unfreezes_and_lists_what_was_approved(project: Project):
    project.to_phase(4)
    project.rewind()
    project.write("tests/test_a.py",
                  "from pkg.a import f\n\ndef test_f():\n    assert f() == 1  # same\n")
    res = project.approve()
    assert "tests/test_a.py (modified)" in res.json()["systemMessage"]
    project.run_state("check")
    project.must_advance()


# ------------------------------------------------------------------ G2: deletion and addition
def test_deleted_test_file_blocks_the_gate(project: Project):
    project.to_phase(3)
    project.make_green()
    project.write("tests/test_b.py", "def test_b():\n    assert True\n")
    project.approve()
    project.rewind()
    os.remove(project.path("tests/test_b.py"))
    project.run_state("test")
    out = gate(project)
    assert "tests/test_b.py" in out and "removed" in out


def test_deleted_test_directory_blocks_the_gate(project: Project):
    project.to_phase(3)
    project.make_green()
    shutil.rmtree(project.path("tests"))
    project.run_state("test")
    out = gate(project)
    assert "tests/test_a.py" in out and "removed" in out


def test_added_test_needs_approval(project: Project):
    project.to_phase(3)
    project.make_green()
    project.write("tests/test_extra.py", "def test_extra():\n    assert 1\n")
    project.run_state("test")
    out = gate(project)
    assert "tests/test_extra.py" in out and "added" in out


def test_touch_without_content_change_is_not_a_change(project: Project):
    project.to_phase(3)
    project.make_green()
    project.later("tests/test_a.py")
    project.later("src/pkg/a.py")
    assert project.stop().code == 0
    project.must_advance()


# ------------------------------------------------------------------ G4: test configuration
def test_pytest_config_in_pyproject_is_part_of_the_approved_tests(project: Project):
    project.to_phase(3)
    project.make_green()
    with open(project.path("pyproject.toml"), "a", encoding="utf-8") as fh:
        fh.write('\n[tool.pytest.ini_options]\naddopts = "-k \'not test_f\'"\n')
    project.run_state("test")
    out = gate(project)
    assert "pyproject.toml" in out


def test_other_pyproject_changes_are_not_test_changes(project: Project):
    project.to_phase(3)
    project.make_green()
    with open(project.path("pyproject.toml"), "a", encoding="utf-8") as fh:
        fh.write('\n[dependency-groups]\ndev = ["pytest>=8"]\n')
    project.run_state("test")
    project.must_advance()


@pytest.mark.parametrize("name", ["pytest.ini", "tox.ini", "setup.cfg", "nf-test.config"])
def test_test_config_files_are_part_of_the_approved_tests(project: Project, name: str):
    project.to_phase(3)
    project.make_green()
    project.write(name, "[pytest]\naddopts = -k 'not slow'\n")
    project.run_state("test")
    assert name in gate(project)


# ------------------------------------------------------------------ G5: snapshots written by runs
SNAPSHOT_RUN = (
    "os.makedirs('tests', exist_ok=True)\n"
    "open(os.path.join('tests', 'main.nf.test.snap'), 'w').write('{\"x\": 1}')\n"
    "p = os.path.join('src', 'pkg', 'a.py')\n"
    "sys.exit(0 if os.path.exists(p) else 1)\n"
)


def test_snapshot_written_during_red_run_keeps_the_run_fresh(project: Project):
    project.to_phase(2)
    project.write("tests/test_a.py", "def test_f():\n    assert False\n")
    project.use_tests(SNAPSHOT_RUN)
    project.run_state("test")
    project.approve()
    project.must_advance()


def test_snapshot_rewritten_during_green_run_does_not_trigger_stop(project: Project):
    project.to_phase(2)
    project.write("tests/test_a.py", "def test_f():\n    assert False\n")
    project.use_tests(SNAPSHOT_RUN)
    project.run_state("test")
    project.approve()
    project.must_advance()
    project.write("src/pkg/a.py", "def f():\n    return 1\n")
    project.run_state("test")
    assert project.stop().code == 0


# ------------------------------------------------------------------ Stop hook still enforces runs
def test_stop_blocks_when_code_changed_after_last_run(project: Project):
    project.to_phase(3)
    project.rewind()
    project.write("src/pkg/a.py", "def f():\n    return 2\n")
    assert project.stop().blocked


# ------------------------------------------------------------------ migration of v1 states
def test_v1_state_in_phase3_is_migrated_without_losing_approvals(project: Project):
    project.to_phase(3)
    project.write("src/pkg/a.py", "def f():\n    return 1\n")
    project.run_state("test")
    sp = project.path(".bioinfo/state.json")
    state = json.loads(sp.read_text(encoding="utf-8"))
    v1 = {"version": 1, "task": state["task"], "phase": 3, "created": state["created"],
          "paused": False, "overrides": [], "report": None, "last_check": None,
          "approvals": {k: (v if isinstance(v, str) else v["time"])
                        for k, v in state["approvals"].items()},
          "red_run": {k: state["red_run"][k] for k in ("time", "exit", "cmds")},
          "last_test": {k: state["last_test"][k] for k in ("time", "exit", "cmds")}}
    sp.write_text(json.dumps(v1), encoding="utf-8")
    project.rewind()
    project.run_state("test")
    project.must_advance()
    assert project.state()["version"] == 2
    assert "migrated" in project.journal().lower()


def test_v1_state_with_tests_edited_after_approval_stays_unapproved(project: Project):
    project.to_phase(3)
    sp = project.path(".bioinfo/state.json")
    state = json.loads(sp.read_text(encoding="utf-8"))
    v1 = {"version": 1, "task": state["task"], "phase": 3, "created": state["created"],
          "paused": False, "overrides": [], "report": None, "last_check": None,
          "red_run": None, "last_test": None,
          "approvals": {k: (v if isinstance(v, str) else v["time"])
                        for k, v in state["approvals"].items()}}
    sp.write_text(json.dumps(v1), encoding="utf-8")
    project.rewind()
    project.write("tests/test_a.py", "def test_f():\n    assert True\n")
    project.run_state("test")
    assert "tests/test_a.py" in gate(project)
