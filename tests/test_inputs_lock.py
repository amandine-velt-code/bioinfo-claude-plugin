"""Input data are locked when the user approves the SPEC.

The files listed in SPEC section 3 are fingerprinted at the approval; Claude can then no
longer modify them (Write/Edit, shell redirections, sed -i, rm, mv, gzip...), and any change
found later blocks the gates until the user approves the new version.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from conftest import Project


def with_inputs(project: Project, *rows: str) -> None:
    """Fill the SPEC and list `rows` (file, folder or pattern) as its input data."""
    project.fill("SPEC.md")
    spec = project.root / ".bioinfo" / "SPEC.md"
    table = "\n".join(f"| `{r}` | TSV | 3 genes | |" for r in rows)
    text = re.sub(r"(?m)^\| filled in \| \| \| \|$", table, spec.read_text(encoding="utf-8"),
                  count=1)
    spec.write_text(text, encoding="utf-8")


def data(project: Project) -> None:
    project.write("data/counts.tsv", "gene\tS1\nA\t1\n")
    project.write("data/samples.csv", "sample,condition\nS1,WT\n")
    project.write("data/fastq/r1.fq", "@r1\nACGT\n+\nIIII\n")


def locked(project: Project) -> dict:
    return project.state()["inputs"]["files"]


def test_the_approval_locks_the_inputs_of_the_spec(project: Project):
    data(project)
    with_inputs(project, "data/counts.tsv", "data/fastq/", "data/*.csv")
    res = project.approve()
    assert "3 input file(s) locked" in res.out, res
    files = locked(project)
    assert set(files) == {"data/counts.tsv", "data/fastq/r1.fq", "data/samples.csv"}
    assert all(f["fp"].startswith("sha256:") for f in files.values())


def test_an_input_that_does_not_exist_is_reported(project: Project):
    data(project)
    with_inputs(project, "data/counts.tsv", "data/missing.bam")
    res = project.approve()
    assert "data/missing.bam" in res.out and "not found" in res.out, res


def test_an_input_outside_the_project_is_locked_too(project: Project, tmp_path: Path):
    outside = tmp_path / "scratch" / "big.vcf"
    outside.parent.mkdir()
    outside.write_text("##fileformat=VCFv4.2\n", encoding="utf-8")
    with_inputs(project, outside.as_posix())
    project.approve()
    assert outside.as_posix() in locked(project)
    assert project.write_tool(str(outside)).code == 2


def test_writing_a_locked_input_is_blocked(project: Project):
    data(project)
    with_inputs(project, "data/counts.tsv", "data/fastq/")
    project.approve()
    res = project.write_tool("data/counts.tsv", tool="Edit")
    assert res.code == 2 and "locked input" in res.err, res
    assert project.write_tool("data/fastq/new.fq").code == 2  # adding to a locked folder
    assert project.write_tool("results/counts_fixed.tsv").code == 0


def test_shell_commands_that_modify_an_input_are_blocked(project: Project):
    data(project)
    with_inputs(project, "data/counts.tsv")
    project.approve()
    for cmd in ("sed -i 's/A/B/' data/counts.tsv", "echo x > data/counts.tsv",
                "echo x >> data/counts.tsv", "rm data/counts.tsv", "mv data/counts.tsv /tmp/",
                "gzip data/counts.tsv", "sort -o data/counts.tsv data/counts.tsv",
                "cp results/x.tsv data/counts.tsv"):
        res = project.bash(cmd)
        assert res.code == 2 and "locked input" in res.err, (cmd, res)
    for cmd in ("cat data/counts.tsv", "head -n 2 data/counts.tsv",
                "gzip -c data/counts.tsv > results/counts.tsv.gz",
                "sort data/counts.tsv > results/sorted.tsv", "md5sum data/counts.tsv"):
        assert project.bash(cmd).code == 0, cmd


def test_powershell_writes_to_an_input_are_blocked(project: Project):
    data(project)
    with_inputs(project, "data/counts.tsv")
    project.approve()
    assert project.powershell("Set-Content data/counts.tsv 'x'").code == 2
    assert project.powershell("Remove-Item data/counts.tsv").code == 2


def test_pause_lifts_the_input_guardrail(project: Project):
    data(project)
    with_inputs(project, "data/counts.tsv")
    project.approve()
    project.prompt("bioinfo pause")
    assert project.write_tool("data/counts.tsv").code == 0


def test_a_changed_input_blocks_the_gate_until_the_user_approves_it(project: Project):
    data(project)
    with_inputs(project, "data/counts.tsv", "data/fastq/")
    project.approve()
    project.fill("PLAN.md")
    (project.root / "data" / "counts.tsv").write_text("gene\tS1\nA\t2\n", encoding="utf-8")
    (project.root / "data" / "fastq" / "r2.fq").write_text("@r2\n", encoding="utf-8")
    res = project.advance()
    assert res.code != 0, res
    assert "data/counts.tsv (modified)" in res.out and "data/fastq/r2.fq (added)" in res.out
    res = project.approve()
    assert "re-locked" in res.out, res
    project.must_advance()


def test_touching_an_input_without_changing_it_is_not_a_change(project: Project):
    data(project)
    with_inputs(project, "data/counts.tsv")
    project.approve()
    p = project.root / "data" / "counts.tsv"
    st = p.stat()
    os.utime(p, (st.st_atime + 100, st.st_mtime + 100))
    project.fill("PLAN.md")
    project.must_advance()


def test_files_beyond_the_hash_budget_get_a_fast_fingerprint(project: Project):
    data(project)
    project.set_config(inputs={"full_hash_budget_mb": 0})
    with_inputs(project, "data/counts.tsv")
    res = project.approve()
    assert "fast fingerprint" in res.out, res
    fp = locked(project)["data/counts.tsv"]["fp"]
    assert fp.startswith("fast:"), fp
    (project.root / "data" / "counts.tsv").write_text("gene\tS1\nA\t9\n", encoding="utf-8")
    project.fill("PLAN.md")
    assert "data/counts.tsv (modified)" in project.advance().out


def test_the_report_lists_the_locked_inputs(project: Project):
    data(project)
    with_inputs(project, "data/counts.tsv")
    project.approve()
    project.fill("REPORT.md")
    res = project.run_state("report")
    assert res.code == 0, res
    html = next((project.root / "reports").glob("*.html")).read_text(encoding="utf-8")
    assert "Input data" in html and "data/counts.tsv" in html
    assert locked(project)["data/counts.tsv"]["fp"].split(":")[-1] in html


def test_the_status_names_the_locked_inputs_before_any_attempt(project: Project):
    """Claude learns which files are read-only from the context, not from a blocked edit."""
    data(project)
    with_inputs(project, "data/counts.tsv", "data/fastq/")
    project.approve()
    out = project.run_state("status").out
    line = next(ln for ln in out.splitlines() if ln.startswith("Locked inputs"))
    assert "data/counts.tsv" in line and "data/fastq/" in line, line
    assert "corrected copy" in line, line
