"""HTML report, P3: per-test results from JUnit XML, print mode, language attribute."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import bioinfo_state as bs
import report_html
from conftest import Project

PYTEST_TESTS = """import pytest

def test_one():
    assert True

def test_two():
    assert 1 + 1 == 2

@pytest.mark.skip(reason="not relevant here")
def test_three():
    pass
"""

NF_JUNIT = """<?xml version="1.0" encoding="UTF-8"?>
<testsuites>
  <testsuite name="UPPER" tests="2" failures="1" errors="0" skipped="0" time="7.1">
    <testcase name="uppercases" classname="tests/main.nf.test" time="3.5"/>
    <testcase name="keeps order" classname="tests/main.nf.test" time="3.6">
      <failure message="assert false">stack</failure>
    </testcase>
  </testsuite>
</testsuites>
"""


def use_real_pytest(project: Project) -> None:
    project.write("tests/test_real.py", PYTEST_TESTS)
    project.set_config(test_cmds=[f'"{sys.executable}" -m pytest -q tests/test_real.py'],
                       lint_cmds=[], type_cmds=[])


def report_html_text(project: Project) -> str:
    if not (project.root / ".bioinfo" / "REPORT.md").read_text(encoding="utf-8").strip():
        project.fill("REPORT.md")
    res = project.run_state("report")
    assert res.code == 0, res
    return next((project.root / "reports").glob("*.html")).read_text(encoding="utf-8")


# ------------------------------------------------------------------ JUnit
def test_parse_junit_counts_each_outcome(tmp_path: Path):
    p = tmp_path / "nf.xml"
    p.write_text(NF_JUNIT, encoding="utf-8")
    res = report_html.parse_junit([p])
    assert res["passed"] == 1 and res["failed"] == 1 and res["skipped"] == 0
    assert {"name": "keeps order", "suite": "tests/main.nf.test", "status": "failed",
            "time": 3.6} in res["cases"]


def test_parse_junit_ignores_a_broken_file(tmp_path: Path):
    p = tmp_path / "bad.xml"
    p.write_text("<testsuite><testcase", encoding="utf-8")
    assert report_html.parse_junit([p]) is None


def test_junit_is_requested_from_pytest_and_nf_test_only():
    cmd, env = bs.junit_request("python -m pytest -q", 0)
    assert cmd == "python -m pytest -q" and "--junitxml=.bioinfo/junit/cmd-0.xml" in \
        env["PYTEST_ADDOPTS"]
    cmd, env = bs.junit_request("nf-test test .", 1)
    assert cmd == "nf-test test . --junitxml .bioinfo/junit/cmd-1.xml" and not env
    r = 'Rscript -e "testthat::test_dir(\'tests/testthat\')"'
    assert bs.junit_request(r, 2) == (r, {})


def test_test_run_records_per_test_results(project: Project):
    project.to_phase(3)
    use_real_pytest(project)
    res = project.run_state("test")
    assert res.code == 0, res
    junit = project.state()["last_test"]["junit"]
    assert (junit["passed"], junit["failed"], junit["skipped"]) == (2, 0, 1), junit
    assert "$ " + project.config()["test_cmds"][0] in res.out  # the configured command


def test_report_shows_per_test_results_of_a_current_check(project: Project):
    project.to_phase(3)
    use_real_pytest(project)
    project.set_config(docs={"dev_dir": "docs/dev", "required": False})
    assert project.run_state("check").code == 0
    page = re.sub(r"\s+", " ", report_html_text(project))
    assert "2 passed" in page and "1 skipped" in page, page[:2000]
    assert "test_two" in page and "Test results" in page


def test_report_hides_results_of_an_out_of_date_check(project: Project):
    project.to_phase(3)
    use_real_pytest(project)
    project.set_config(docs={"dev_dir": "docs/dev", "required": False})
    assert project.run_state("check").code == 0
    project.rewind()
    project.write("src/pkg/a.py", "def f():\n    return 2\n")
    page = re.sub(r"\s+", " ", report_html_text(project))
    assert "2 passed" not in page and "Test results" not in page


# ------------------------------------------------------------------ language
def set_report(project: Project, first_line: str) -> None:
    project.fill("REPORT.md")
    p = project.root / ".bioinfo" / "REPORT.md"
    p.write_text(first_line + "\n" + p.read_text(encoding="utf-8"), encoding="utf-8")


def test_report_language_comes_from_report_md(project: Project):
    project.to_phase(5)
    set_report(project, "<!-- lang: fr -->")
    page = report_html_text(project)
    assert '<html lang="fr">' in page
    assert re.search(r'<div class="cards" lang="en">', page)  # generated labels stay English


def test_report_language_defaults_to_english(project: Project):
    project.to_phase(5)
    assert '<html lang="en">' in report_html_text(project)


def test_report_language_is_validated(project: Project):
    project.to_phase(5)
    set_report(project, '<!-- lang: x"><script>alert(1)</script> -->')
    page = report_html_text(project)
    assert '<html lang="en">' in page and "<script>alert" not in page


# ------------------------------------------------------------------ print
def test_report_can_be_printed(project: Project):
    project.to_phase(5)
    page = report_html_text(project)
    assert "window.print()" in page and "@page" in page
    assert re.search(r"@media print\{[^}]*\.no-print\{display:none", page)


def test_junit_files_do_not_make_the_code_look_modified(project: Project):
    import subprocess
    project.to_phase(3)
    use_real_pytest(project)
    project.set_config(docs={"dev_dir": "docs/dev", "required": False})
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
    project.fill("REPORT.md")
    project.write(".gitignore", "__pycache__/\n")
    subprocess.run(["git", "init", "-q"], cwd=project.root, check=True)
    subprocess.run(git + ["add", "-A"], cwd=project.root, check=True)
    subprocess.run(git + ["commit", "-q", "-m", "x"], cwd=project.root, check=True)
    assert project.run_state("check").code == 0
    assert (project.root / ".bioinfo" / "junit" / "cmd-0.xml").is_file()
    st = subprocess.run(["git", "status", "--porcelain"], cwd=project.root, capture_output=True,
                        text=True).stdout
    assert "uncommitted changes" not in report_html_text(project), st
