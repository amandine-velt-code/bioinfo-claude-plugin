"""Nextflow pipelines: what counts as code and as tests, empty nf-test runs, real nf-test (P2)."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

import bioinfo_state as bs
import report_html
from conftest import Project

_HAVE_NF = bool(shutil.which("nextflow") and shutil.which("nf-test")) and os.name != "nt"
needs_nextflow = [
    pytest.mark.needs_nextflow,
    pytest.mark.skipif(not _HAVE_NF and not os.environ.get("BIOINFO_REQUIRE_NEXTFLOW"),
                       reason="nextflow and nf-test not available (Linux, macOS or WSL2)"),
]


@pytest.mark.parametrize("rel", ["nextflow.config", "conf/base.config", "conf/test.config"])
def test_nextflow_configuration_is_code(tmp_path: Path, rel: str):
    """Params, resources and container versions change the results like code does."""
    assert bs.classify(tmp_path, tmp_path / rel) == "source"


@pytest.mark.parametrize("rel", ["nf-test.config", "tests/nextflow.config",
                                 "modules/local/upper/main.nf.test.snap",
                                 "modules/local/upper/tests/main.nf.test"])
def test_nf_test_configuration_and_snapshots_are_tests(tmp_path: Path, rel: str):
    assert bs.classify(tmp_path, tmp_path / rel) == "test"


def test_other_config_files_are_not_code(tmp_path: Path):
    assert bs.classify(tmp_path, tmp_path / "docs" / "mkdocs.config") == "other"


def test_snapshot_next_to_its_test_is_in_the_test_surface(tmp_path: Path):
    snap = tmp_path / "modules" / "local" / "upper" / "main.nf.test.snap"
    snap.parent.mkdir(parents=True)
    snap.write_text("{}", encoding="utf-8")
    (tmp_path / "nf-test.config").write_text("config {}\n", encoding="utf-8")
    surface = bs.test_surface(tmp_path)
    assert "modules/local/upper/main.nf.test.snap" in surface and "nf-test.config" in surface


def test_a_run_without_any_test_is_not_green(project: Project):
    """nf-test prints "No tests to execute." and exits 0."""
    project.to_phase(3)
    project.write("src/pkg/a.py", "def f():\n    return 1\n")
    project.use_tests("print('No tests to execute.')\nsys.exit(0)\n")
    res = project.run_state("test")
    assert res.code != 0 and "ran no test" in res.out, res
    assert project.state()["last_test"]["exit"] != 0


def test_changing_nextflow_config_needs_a_new_green_run(project: Project):
    project.to_phase(3)
    project.make_green()
    project.set_config(languages=["python", "nextflow"])
    project.write("nextflow.config", "params.min_qual = 30\n")
    project.later("nextflow.config")
    res = project.advance()
    assert res.code != 0 and "changed since the last green" in res.out, res


def test_nf_test_searches_the_whole_project(tmp_path: Path):
    """Without nf-test.config, a bare `nf-test test` finds nothing ("No tests to execute.",
    exit 0); `nf-test test .` finds tests/ and modules/**/tests/ alike."""
    (tmp_path / "main.nf").write_text("workflow {}\n", encoding="utf-8")
    assert bs.detect_config(tmp_path)["test_cmds"] == ["nf-test test ."]


@needs_nextflow[0]
@needs_nextflow[1]
def test_real_nf_test_red_then_green(tmp_path: Path):
    (tmp_path / "main.nf").write_text(
        "process UPPER {\n    input: val x\n    output: stdout\n"
        "    script: \"echo ${x} | tr a-z A-Z\"\n}\n"
        "workflow { UPPER(Channel.of('abc')) | view }\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "main.nf.test").write_text(
        'nextflow_process {\n    name "UPPER"\n    script "../main.nf"\n    process "UPPER"\n'
        '    test("uppercases") {\n        when { process { "input[0] = \'abc\'" } }\n'
        '        then {\n            assert process.success\n'
        '            assert process.out[0][0].trim() == "ABC"\n        }\n    }\n}\n',
        encoding="utf-8")
    cfg = bs.detect_config(tmp_path)
    assert cfg["languages"] == ["nextflow"]
    (tmp_path / ".bioinfo" / "junit").mkdir(parents=True)
    code, out, each = bs.run_cmds_each(tmp_path, cfg["test_cmds"], 600, junit=True)
    assert code == 0, out
    junit = report_html.parse_junit(sorted((tmp_path / ".bioinfo" / "junit").glob("*.xml")))
    assert junit and junit["passed"] == 1 and junit["failed"] == 0, junit
    (tmp_path / "main.nf").write_text(
        (tmp_path / "main.nf").read_text(encoding="utf-8").replace("a-z A-Z", "a-z a-z"),
        encoding="utf-8")
    code, out, each = bs.run_cmds_each(tmp_path, cfg["test_cmds"], 600)
    assert code != 0 and bs.valid_red(each), out


def test_pipeline_configuration_needs_no_developer_page(project: Project):
    """Config files are fingerprinted like code, but docs/dev/ pages are for scripts."""
    project.to_phase(3)
    project.make_green()
    project.write("conf/base.config", "process { cpus = 2 }\n")
    project.set_config(docs={"dev_dir": "docs/dev", "required": True})
    res = project.run_state("check")
    assert "base.config" not in res.out, res
