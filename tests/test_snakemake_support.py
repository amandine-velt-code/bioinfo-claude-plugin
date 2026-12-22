"""Snakemake workflows: detection, commands, unit tests in .tests/, installation (P2)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import List

import pytest

import bioinfo_state as bs
from conftest import Project, make_files

RULE = "Snakefile:rule all:\n    input: []\n"


@pytest.mark.parametrize("files", [
    [RULE],
    ["workflow/Snakefile:rule all:\n    input: []\n"],
    ["workflow/rules/align.smk:rule align:\n    shell: 'true'\n"],
])
def test_snakemake_workflow_is_detected(tmp_path: Path, files: List[str]):
    assert bs.detect_languages(make_files(tmp_path, files)) == ["snakemake"]


def test_snakemake_config_runs_pytest_and_lints_the_workflow(tmp_path: Path):
    cfg = bs.detect_config(make_files(tmp_path, [RULE]))
    assert cfg["languages"] == ["snakemake"]
    assert any("-m pytest" in c for c in cfg["test_cmds"]), cfg
    assert any(c.endswith("snakemake --lint") for c in cfg["lint_cmds"]), cfg


def test_python_and_snakemake_run_pytest_once(tmp_path: Path):
    cfg = bs.detect_config(make_files(tmp_path, [RULE, "scripts/helper.py:x = 1\n"]))
    assert cfg["languages"] == ["python", "snakemake"]
    assert sum("-m pytest" in c for c in cfg["test_cmds"]) == 1, cfg


def test_pytest_command_collects_the_hidden_snakemake_test_folder(tmp_path: Path):
    """pytest skips dot-folders by default, so a plain `pytest -q` never runs .tests/."""
    root = make_files(tmp_path, [RULE, ".tests/unit/test_rule.py:def test_rule():\n"
                                        "    assert False\n"])
    cmd = bs.detect_config(root)["test_cmds"][0]
    exe = "python" if os.name == "nt" else "python3"
    cmd = cmd.replace(exe, f'"{sys.executable}"', 1)
    proc = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, text=True)
    assert proc.returncode == 1 and "test_rule" in proc.stdout, (cmd, proc.stdout)


def test_snakemake_unit_tests_are_part_of_the_tests(tmp_path: Path):
    root = make_files(tmp_path, [RULE, ".tests/unit/test_align.py:def test_a():\n    pass\n",
                                 ".tests/unit/align/data/x.bam:bam"])
    assert bs.classify(root, root / ".tests" / "unit" / "test_align.py") == "test"
    surface = bs.test_surface(root)
    assert ".tests/unit/test_align.py" in surface and ".tests/unit/align/data/x.bam" in surface


def test_snakemake_is_installed_with_the_python_tools():
    assert "snakemake" in bs.py_tools(["snakemake"]) and "pytest" in bs.py_tools(["snakemake"])
    assert "snakemake" not in bs.py_tools(["python"])


def test_snakemake_lint_uses_the_project_venv(tmp_path: Path):
    make_files(tmp_path, [RULE])
    exe = bs.venv_exe(tmp_path, "snakemake")
    for tool in ("python", "snakemake"):
        p = bs.venv_exe(tmp_path, tool)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("", encoding="utf-8")
    lint = bs.lang_cmds(tmp_path, "snakemake")["lint_cmds"][0]
    assert lint == f"{os.path.relpath(exe, tmp_path)} --lint", lint


def test_gate_blocks_a_workflow_without_snakemake_commands(project: Project):
    project.to_phase(3)
    project.make_green()
    project.write("Snakefile", "rule all:\n    input: []\n")
    res = project.advance()
    assert res.code != 0 and "Snakemake code found" in res.out, res


def test_new_snakemake_unit_test_needs_approval(project: Project):
    project.to_phase(3)
    project.make_green()
    project.write(".tests/unit/test_extra.py", "def test_extra():\n    assert True\n")
    res = project.advance()
    assert res.code != 0 and ".tests/unit/test_extra.py" in res.out, res


def test_adding_snakemake_later_widens_the_pytest_run(project: Project):
    project.to_phase(3)
    project.write("Snakefile", "rule all:\n    input: []\n")
    lines = bs.update_config_languages(project.root, ["snakemake"], explicit=False)
    cfg = bs.load_config(project.root)
    pytest_runs = [c for c in cfg["test_cmds"] if "-m pytest" in c]
    assert len(pytest_runs) == 1 and "testpaths=tests .tests" in pytest_runs[0], cfg
    assert any("Snakemake" in line for line in lines), lines
