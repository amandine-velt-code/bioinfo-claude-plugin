"""R projects: detection, commands, setup, run classification, gates (P2-R)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List

import pytest

import bioinfo_state as bs
from conftest import STATE_PY, Project, clean_env


def make(root: Path, files: List[str]) -> Path:
    """Create files; 'path:content' sets the content."""
    for spec in files:
        rel, _, text = spec.partition(":")
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text or "x <- 1\n", encoding="utf-8")
    return root


# ------------------------------------------------------------------ detection
@pytest.mark.parametrize("files", [
    ["R/clean.R"],
    ["scripts/analysis.R"],
    ["analysis/02_de/run_deseq.R"],
    ["report.Rmd"],
    ["toy.Rproj"],
    ["renv.lock"],
    ["notebooks/a.qmd:```{r}\nx <- 1\n```\n"],
])
def test_r_project_is_detected_wherever_its_code_lives(tmp_path: Path, files: List[str]):
    assert bs.detect_languages(make(tmp_path, files)) == ["r"]


def test_python_quarto_document_is_not_r(tmp_path: Path):
    make(tmp_path, ["notebooks/a.qmd:```{python}\nx = 1\n```\n", "a.py:x = 1\n"])
    assert bs.detect_languages(tmp_path) == ["python"]


def test_mixed_python_and_r_project(tmp_path: Path):
    make(tmp_path, ["pyproject.toml:[project]\nname='x'\n", "R/plots.R"])
    assert bs.detect_languages(tmp_path) == ["python", "r"]


def test_empty_project_defaults_to_python(tmp_path: Path):
    assert bs.detect_languages(tmp_path) == ["python"]


def test_r_code_in_ignored_folders_does_not_count(tmp_path: Path):
    make(tmp_path, ["results/old.R", ".venv/lib/x.R", "data/raw/load.R", "a.py:x = 1\n"])
    assert bs.detect_languages(tmp_path) == ["python"]


# ------------------------------------------------------------------ commands
def test_r_config_runs_testthat_and_not_pytest(tmp_path: Path):
    cfg = bs.detect_config(make(tmp_path, ["scripts/analysis.R"]))
    assert cfg["languages"] == ["r"]
    assert any("testthat::test_dir" in c for c in cfg["test_cmds"]), cfg
    assert not any("pytest" in c for c in cfg["test_cmds"]), cfg


def test_r_package_tests_load_the_package(tmp_path: Path):
    cfg = bs.detect_config(make(tmp_path, ["DESCRIPTION:Package: toy\n", "R/f.R"]))
    assert "testthat::test_local(stop_on_failure = TRUE)" in cfg["test_cmds"][0], cfg


def test_r_lint_does_not_assume_an_R_folder(tmp_path: Path):
    cfg = bs.detect_config(make(tmp_path, ["scripts/analysis.R"]))
    lint = " ".join(cfg["lint_cmds"])
    assert "lintr::lint_dir" in lint and "lint_dir('R')" not in lint, cfg


def test_r_commands_never_use_vanilla_so_renv_activates(tmp_path: Path):
    cfg = bs.detect_config(make(tmp_path, ["renv.lock", "R/f.R"]))
    assert not any("--vanilla" in c for c in cfg["test_cmds"] + cfg["lint_cmds"])


def test_rscript_on_path_is_used_as_is():
    assert bs.find_rscript(which=lambda n: "/usr/bin/Rscript", env={}, windows=False) == "Rscript"


def test_rscript_found_under_program_files_on_windows(tmp_path: Path):
    for v in ("R-4.3.2", "R-4.4.1"):
        make(tmp_path, [f"PF/R/{v}/bin/Rscript.exe:"])
    found = bs.find_rscript(which=lambda n: None, env={"ProgramFiles": str(tmp_path / "PF")},
                            windows=True)
    assert found == str(tmp_path / "PF" / "R" / "R-4.4.1" / "bin" / "Rscript.exe")


def test_rscript_missing_everywhere():
    assert bs.find_rscript(which=lambda n: None, env={}, windows=True) is None


def test_full_rscript_path_is_quoted(tmp_path: Path):
    exe = r"C:\Program Files\R\R-4.4.1\bin\Rscript.exe"
    cmds = bs.r_cmds(make(tmp_path, ["R/f.R"]), rscript=exe)
    assert all(c.startswith(f'"{exe}" -e ') for c in cmds["test_cmds"] + cmds["lint_cmds"])


# ------------------------------------------------------------------ run classification
def two_commands(project: Project, first: str, second: str) -> None:
    cmds = []
    for i, body in enumerate((first, second)):
        script = project.tools / f"cmd{i}.py"
        script.write_text("import sys\n" + body, encoding="utf-8")
        cmds.append(f'"{sys.executable}" "{script}"')
    project.set_config(test_cmds=cmds, lint_cmds=[], type_cmds=[])


def red_ready(project: Project) -> None:
    project.to_phase(2)
    project.write("tests/testthat/test-a.R", 'test_that("a", { expect_equal(f(), 1) })\n')


def test_testthat_without_test_files_is_not_a_valid_red(project: Project):
    red_ready(project)
    project.use_tests("print('Error: No test files found')\nsys.exit(1)\n")
    project.run_state("test")
    assert project.state()["red_run"] is None


def test_missing_r_package_is_a_missing_tool_not_a_red(project: Project):
    red_ready(project)
    project.use_tests("print('Error in loadNamespace(x) : there is no package called "
                      "\\u2018testthat\\u2019')\nsys.exit(1)\n")
    res = project.run_state("test")
    assert project.state()["red_run"] is None
    assert "tool seems to be missing" in res.out, res


def test_a_command_without_tests_does_not_hide_a_genuine_red(project: Project):
    red_ready(project)
    two_commands(project, "print('1 failed: could not find function f')\nsys.exit(1)\n",
                 "print('no tests ran')\nsys.exit(5)\n")
    project.run_state("test")
    assert project.state()["red_run"] is not None


def test_a_missing_tool_in_any_command_is_not_a_valid_red(project: Project):
    red_ready(project)
    two_commands(project, "print('1 failed: AssertionError')\nsys.exit(1)\n",
                 "print('sh: 1: Rscript: not found')\nsys.exit(127)\n")
    project.run_state("test")
    assert project.state()["red_run"] is None


# ------------------------------------------------------------------ setup and gates
def test_setup_with_explicit_language_in_phase_0_sets_the_commands(project: Project):
    project.run_state("setup", "r")
    cfg = project.config()
    assert cfg["languages"] == ["r"], cfg
    assert not any("pytest" in c or "fake_tests" in c for c in cfg["test_cmds"]), cfg
    assert any("testthat" in c for c in cfg["test_cmds"]), cfg


def test_setup_after_phase_0_adds_a_new_language_without_removing(project: Project):
    project.to_phase(3)
    project.make_green()
    before = project.config()["test_cmds"]
    project.write("R/plots.R", "p <- function() 1\n")
    res = project.run_state("setup")
    cfg = project.config()
    assert "r" in cfg["languages"], res
    assert cfg["test_cmds"][:len(before)] == before, cfg
    assert any("testthat" in c for c in cfg["test_cmds"]), cfg
    assert "added" in project.journal().lower()


def test_setup_after_phase_0_never_removes_a_language(project: Project):
    project.to_phase(1)
    before = project.config()["test_cmds"]
    res = project.run_state("setup", "r")
    assert project.config()["test_cmds"][:len(before)] == before
    assert "phase 0" in res.out, res


def test_gate_blocks_when_a_language_has_no_test_command(project: Project):
    project.to_phase(3)
    project.make_green()
    project.write("R/plots.R", "p <- function() 1\n")
    res = project.advance()
    assert res.code != 0
    assert "R code" in res.out and "setup" in res.out, res


def test_run_with_other_test_commands_is_not_current(project: Project):
    project.to_phase(3)
    project.make_green()
    cfg = project.config()
    project.set_config(test_cmds=cfg["test_cmds"] + [cfg["test_cmds"][0]])
    res = project.advance()
    assert res.code != 0 and "test commands changed" in res.out, res


def test_testthat_snapshot_is_part_of_the_approved_tests(project: Project):
    project.to_phase(3)
    project.make_green()
    project.write("tests/testthat/_snaps/plots.md", "# plot\n\n    [1] 3\n")
    res = project.advance()
    assert res.code != 0 and "_snaps" in res.out, res


# ------------------------------------------------------------------ real R (optional)
def _have_testthat() -> bool:
    if not shutil.which("Rscript"):
        return False
    proc = subprocess.run(["Rscript", "-e", "library(testthat)"], capture_output=True)
    return proc.returncode == 0


@pytest.mark.needs_r
@pytest.mark.skipif(not _have_testthat() and not os.environ.get("BIOINFO_REQUIRE_R"),
                    reason="Rscript with testthat not available")
def test_real_r_project_goes_red_then_green(tmp_path: Path):
    root = tmp_path / "r proj"
    root.mkdir()

    def state_cmd(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(STATE_PY), *args], cwd=root,
                              capture_output=True, env=clean_env(), timeout=300)

    assert state_cmd("init", "toy R task").returncode == 0
    state_cmd("setup", "r")
    cfg = json.loads((root / ".bioinfo" / "config.json").read_text(encoding="utf-8"))
    cfg["docs"] = {"dev_dir": "docs/dev", "required": False}
    (root / ".bioinfo" / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    p = Project(root, tmp_path)
    for _ in range(2):
        p.fill("SPEC.md" if p.state()["phase"] == 0 else "PLAN.md")
        p.approve()
        p.must_advance()
    p.write("tests/testthat/test-f.R",
            'source(file.path("..", "..", "R", "f.R"))\n'
            'test_that("f doubles", { expect_equal(f(2), 4) })\n')
    p.write("R/f.R", "f <- function(x) x\n")
    res = p.run_state("test")
    assert p.state()["red_run"] is not None, res
    p.approve()
    p.must_advance()
    p.write("R/f.R", "f <- function(x) 2 * x\n")
    res = p.run_state("test")
    assert res.code == 0, res
    p.must_advance()
