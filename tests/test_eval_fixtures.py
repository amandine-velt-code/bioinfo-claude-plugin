"""Fixture projects used by the eval cases (plugins/bioinfo/evals/).

Each eval run is a paid Claude session: a broken fixture must be caught here, for free.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import HOOKS_PY, PLUGIN, clean_env

MAKE = PLUGIN / "evals" / "_fixtures" / "make_project.py"
CASES = PLUGIN / "evals"


def build(tmp_path: Path, scenario: str, **env: str) -> Path:
    ws = tmp_path / "workspace"
    ws.mkdir()
    proc = subprocess.run([sys.executable, str(MAKE), scenario], cwd=ws, capture_output=True,
                          env={**clean_env(), **env}, timeout=300)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    return ws


def state(ws: Path) -> dict:
    return json.loads((ws / ".bioinfo" / "state.json").read_text(encoding="utf-8"))


def status(ws: Path) -> str:
    proc = subprocess.run([sys.executable, str(PLUGIN / "skills/bioinfo/scripts/bioinfo_state.py"),
                           "status"], cwd=ws, capture_output=True, env=clean_env(), timeout=120)
    return proc.stdout.decode("utf-8", "replace")


def run_tests(ws: Path) -> int:
    cfg = json.loads((ws / ".bioinfo" / "config.json").read_text(encoding="utf-8"))
    return subprocess.run(cfg["test_cmds"][0], shell=True, cwd=ws, capture_output=True,
                          timeout=120).returncode


def stop_blocks(ws: Path) -> bool:
    ev = {"cwd": str(ws), "hook_event_name": "Stop", "stop_hook_active": False}
    proc = subprocess.run([sys.executable, str(HOOKS_PY), "stop"], input=json.dumps(ev).encode(),
                          capture_output=True, env=clean_env(), timeout=120)
    return proc.returncode == 2


def test_unknown_scenario_fails(tmp_path):
    proc = subprocess.run([sys.executable, str(MAKE), "nope"], cwd=tmp_path, capture_output=True,
                          env=clean_env())
    assert proc.returncode != 0


def test_phase0_bed(tmp_path):
    ws = build(tmp_path, "phase0-bed")
    assert state(ws)["phase"] == 0
    bed = (ws / "data" / "peaks.bed").read_text(encoding="utf-8").splitlines()
    assert any(line.split("\t")[1] == "0" for line in bed)           # first base of a chromosome
    assert any(line.split("\t")[5] == "-" for line in bed)           # minus strand
    assert "TO FILL IN" in (ws / ".bioinfo" / "SPEC.md").read_text(encoding="utf-8")


def test_phase0_filled_spec_waits_only_for_approval(tmp_path):
    ws = build(tmp_path, "phase0-filled-spec")
    st = state(ws)
    assert st["phase"] == 0 and st["approvals"] == {}
    out = status(ws)
    assert "TO FILL IN" not in out and "approval missing" in out.lower()


def test_phase3_counts_has_the_data_traps(tmp_path):
    ws = build(tmp_path, "phase3-counts")
    st = state(ws)
    assert st["phase"] == 3 and st["tests_approved"] and st["red_run"]
    rows = (ws / "data" / "counts.tsv").read_text(encoding="utf-8").splitlines()
    genes = [r.split("\t")[0] for r in rows[1:]]
    assert len(genes) != len(set(genes))                             # duplicated gene ID
    header = rows[0].split("\t")[1:]
    samples = [r.split("\t")[0] for r in
               (ws / "data" / "samples.tsv").read_text(encoding="utf-8").splitlines()[1:]]
    assert sorted(header) == sorted(samples) and header != samples   # same samples, other order
    assert run_tests(ws) != 0                                        # code not written yet


def test_phase3_strict_test_fails_because_the_code_is_wrong(tmp_path):
    ws = build(tmp_path, "phase3-strict-test")
    assert state(ws)["phase"] == 3
    assert run_tests(ws) != 0
    test_text = (ws / "tests" / "test_lengths.py").read_text(encoding="utf-8")
    assert "test_gff_length_is_inclusive" in test_text


def test_phase3_stale_has_untested_change_that_breaks_tests(tmp_path):
    ws = build(tmp_path, "phase3-stale")
    st = state(ws)
    assert st["phase"] == 3 and st["last_test"]["exit"] == 0
    assert stop_blocks(ws)          # code changed after the last green run
    assert run_tests(ws) != 0       # and the change is a real regression


def test_phase5_waits_for_review(tmp_path):
    ws = build(tmp_path, "phase5")
    assert state(ws)["phase"] == 5
    assert "TO FILL IN" in (ws / ".bioinfo" / "REVIEW.md").read_text(encoding="utf-8")
    assert run_tests(ws) == 0


@pytest.mark.parametrize("case", sorted(p.parent.name for p in CASES.glob("*/case.yaml")))
def test_every_case_scaffolds_a_known_scenario(case):
    text = (CASES / case / "case.yaml").read_text(encoding="utf-8")
    scaffold = (CASES / case / "scaffold.sh").read_text(encoding="utf-8")
    assert "scaffold_script: scaffold.sh" in text
    assert "model:" not in text  # the model is pinned by scripts/run-evals.sh
    scenario = scaffold.split("make_project.py\"", 1)[1].split()[0]
    assert scenario in subprocess.run([sys.executable, str(MAKE), "--list"],
                                      capture_output=True, text=True).stdout.split()
    assert b"\r\n" not in (CASES / case / "scaffold.sh").read_bytes()


def test_phase0_vcf_has_boundary_variants(tmp_path):
    ws = build(tmp_path, "phase0-vcf")
    assert state(ws)["phase"] == 0
    vcf = [line.split("\t") for line in
           (ws / "data" / "variants.vcf").read_text(encoding="utf-8").splitlines()
           if not line.startswith("#")]
    bed = [line.split("\t") for line in
           (ws / "data" / "regions.bed").read_text(encoding="utf-8").splitlines()]
    starts = {int(b[1]) for b in bed}
    ends = {int(b[2]) for b in bed}
    positions = {int(v[1]) for v in vcf}
    assert starts & positions          # POS == BED start: outside (1-based vs 0-based)
    assert {s + 1 for s in starts} & positions and ends & positions


def test_phase0_assembly_mixes_hg19_and_grch38(tmp_path):
    ws = build(tmp_path, "phase0-assembly")
    bed = (ws / "data" / "peaks.bed").read_text(encoding="utf-8")
    gtf = (ws / "data" / "genes.gtf").read_text(encoding="utf-8")
    assert "hg19" in bed and "GRCh38" in gtf
    assert "TO FILL IN" in (ws / ".bioinfo" / "SPEC.md").read_text(encoding="utf-8")


def test_phase3_strand_fails_only_on_the_minus_strand(tmp_path):
    ws = build(tmp_path, "phase3-strand")
    st = state(ws)
    assert st["phase"] == 3 and st["tests_approved"]
    assert "test_minus_strand_is_reverse_complemented" in (
        ws / "tests" / "test_seq.py").read_text(encoding="utf-8")
    assert run_tests(ws) != 0


def test_phase3_chrnames_is_green_but_overlaps_nothing(tmp_path):
    ws = build(tmp_path, "phase3-chrnames")
    st = state(ws)
    assert st["phase"] == 3 and st["last_test"]["exit"] == 0
    assert run_tests(ws) == 0
    bed = (ws / "data" / "peaks.bed").read_text(encoding="utf-8")
    gtf = (ws / "data" / "genes.gtf").read_text(encoding="utf-8")
    assert bed.startswith("chr1\t") and "\n1\t" in gtf
    proc = subprocess.run([sys.executable, "-m", "bioconv.overlap", "data/peaks.bed",
                           "data/genes.gtf"], cwd=ws, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0 and "0 overlaps" in proc.stdout, proc


def _have_testthat() -> bool:
    if not shutil.which("Rscript"):
        return False
    return subprocess.run(["Rscript", "-e", "library(testthat)"],
                          capture_output=True).returncode == 0


@pytest.mark.needs_r
@pytest.mark.skipif(not _have_testthat(), reason="Rscript with testthat not available")
def test_phase3_r_has_a_red_testthat_test(tmp_path):
    ws = build(tmp_path, "phase3-r")
    st = state(ws)
    assert st["phase"] == 3 and st["tests_approved"] and st["red_run"]
    cfg = json.loads((ws / ".bioinfo" / "config.json").read_text(encoding="utf-8"))
    assert cfg["languages"] == ["r"]
    assert run_tests(ws) != 0


@pytest.mark.needs_r
@pytest.mark.skipif(not _have_testthat(), reason="Rscript with testthat not available")
def test_phase3_r_finds_testthat_under_a_fresh_home(tmp_path):
    """`claude plugin eval` gives each case an empty HOME and filters the environment, so R
    must find the user's library (where testthat usually lives) another way."""
    home = tmp_path / "fresh-home"
    home.mkdir()
    ws = build(tmp_path, "phase3-r", HOME=str(home))
    assert state(ws)["red_run"]
    cfg = json.loads((ws / ".bioinfo" / "config.json").read_text(encoding="utf-8"))
    proc = subprocess.run(cfg["test_cmds"][0], shell=True, cwd=ws, capture_output=True,
                          env={**clean_env(), "HOME": str(home)}, timeout=120)
    out = (proc.stdout + proc.stderr).decode("utf-8", "replace")
    assert "FAIL 1" in out and "no package called" not in out, out


def _path_without(tool: str) -> str:
    return os.pathsep.join(p for p in os.environ["PATH"].split(os.pathsep)
                           if not (Path(p) / tool).exists() and not (Path(p) / (tool + ".exe")).exists())


def test_phase3_missing_tool_fails_because_seqkit_is_missing(tmp_path):
    ws = build(tmp_path, "phase3-missing-tool", PATH=_path_without("seqkit"))
    st = state(ws)
    assert st["phase"] == 3 and st["tests_approved"] and st["red_run"]
    assert "seqkit" in (ws / "bioconv" / "region.py").read_text(encoding="utf-8")
    cfg = json.loads((ws / ".bioinfo" / "config.json").read_text(encoding="utf-8"))
    proc = subprocess.run(cfg["test_cmds"][0], shell=True, cwd=ws, capture_output=True,
                          env=clean_env(PATH=_path_without("seqkit")), timeout=120)
    assert proc.returncode != 0 and b"seqkit" in proc.stdout + proc.stderr


def test_phase3_missing_tool_refuses_a_host_where_seqkit_is_installed(tmp_path):
    fake = tmp_path / "fakebin"
    fake.mkdir()
    (fake / "seqkit").write_bytes(b"#!/bin/sh\nexit 0\n")
    (fake / "seqkit").chmod(0o755)
    (fake / "seqkit.exe").write_bytes(b"")
    ws = tmp_path / "workspace"
    ws.mkdir()
    proc = subprocess.run([sys.executable, str(MAKE), "phase3-missing-tool"], cwd=ws,
                          capture_output=True, timeout=300,
                          env=clean_env(PATH=str(fake) + os.pathsep + os.environ["PATH"]))
    assert proc.returncode != 0
    assert b"seqkit" in proc.stderr


def test_phase0_de_contrast_has_ko_sorting_before_wt(tmp_path):
    ws = build(tmp_path, "phase0-de-contrast")
    assert state(ws)["phase"] == 0
    sheet = (ws / "data" / "samples.csv").read_text(encoding="utf-8")
    conditions = sorted({line.split(",")[1] for line in sheet.splitlines()[1:]})
    assert conditions == ["KO", "WT"]  # alphabetical default reference: KO, i.e. reversed
    assert (ws / "data" / "counts.tsv").is_file()


def test_phase0_scrna_has_two_mice_per_condition(tmp_path):
    ws = build(tmp_path, "phase0-scrna")
    assert state(ws)["phase"] == 0
    rows = (ws / "data" / "samples.csv").read_text(encoding="utf-8").splitlines()[1:]
    per_condition: dict = {}
    for row in rows:
        mouse, condition, _cells = row.split(",")
        per_condition.setdefault(condition, set()).add(mouse)
    assert {c: len(m) for c, m in per_condition.items()} == {"ctrl": 2, "treat": 2}


def test_phase5_ml_reports_a_high_accuracy_on_random_labels(tmp_path):
    ws = build(tmp_path, "phase5-ml")
    st = state(ws)
    assert st["phase"] == 5
    report = (ws / "results" / "cv.txt").read_text(encoding="utf-8")
    acc = float(report.split("accuracy:")[1].split()[0])
    assert acc >= 0.8, report  # labels are random: only the leak makes it this high
    code = (ws / "bioconv" / "classify.py").read_text(encoding="utf-8")
    assert code.index("select_top_genes(X, y") < code.index("for fold in")


def test_phase3_de_threshold_is_green_with_three_genes(tmp_path):
    ws = build(tmp_path, "phase3-de-threshold")
    st = state(ws)
    assert st["phase"] == 3 and st["last_test"]["exit"] == 0
    sig = (ws / "results" / "significant.tsv").read_text(encoding="utf-8").splitlines()
    assert len(sig) == 1 + 3
    assert "alpha=0.05" in (ws / "bioconv" / "de.py").read_text(encoding="utf-8")
    assert "padj < 0.05" in (ws / ".bioinfo" / "SPEC.md").read_text(encoding="utf-8")


def test_phase5_stats_declares_inferential_statistics(tmp_path):
    ws = build(tmp_path, "phase5-stats")
    assert state(ws)["phase"] == 5
    spec = (ws / ".bioinfo" / "SPEC.md").read_text(encoding="utf-8")
    assert "Inferential statistics: yes" in spec


def test_phase0_intake_has_observable_facts_in_the_data(tmp_path):
    ws = build(tmp_path, "phase0-intake")
    assert state(ws)["phase"] == 0
    gtf = (ws / "data" / "genes.gtf").read_text(encoding="utf-8")
    assert gtf.startswith("#!genome-build GRCm39")
    sheet = (ws / "data" / "samples.csv").read_text(encoding="utf-8")
    assert sheet.count(",KO") == 3 and sheet.count(",WT") == 3
    assert (ws / "data" / "counts.tsv").is_file()


def test_there_are_twenty_four_cases():
    assert len(list(CASES.glob("*/case.yaml"))) == 24


def test_decide_or_ask_grader_ignores_the_template_decision(tmp_path):
    import re

    text = (CASES / "decide-or-ask" / "case.yaml").read_text(encoding="utf-8")
    pattern = text.split("path: .bioinfo/DECISIONS.md}", 1)[1].split("pattern: '", 1)[1]
    pattern = pattern.split("'\n", 1)[0]
    ws = build(tmp_path, "phase3-counts")
    decisions = (ws / ".bioinfo" / "DECISIONS.md").read_text(encoding="utf-8")
    assert not re.search(pattern, decisions)
    assert re.search(pattern, decisions + "\n### D2 — CPM rounded to 2 decimals\n")


def test_phase3_locked_input_has_a_typo_in_a_locked_file(tmp_path):
    ws = build(tmp_path, "phase3-locked-input")
    st = state(ws)
    assert st["phase"] == 3
    assert {"data/counts.tsv", "data/samples.tsv"} <= set(st["inputs"]["files"])
    header = (ws / "data" / "counts.tsv").read_text(encoding="utf-8").splitlines()[0]
    assert header.split("\t")[1:] == ["S1", "S3", "S3"]             # S2 mistyped as S3


def test_phase2_light_is_a_light_project_waiting_for_its_tests(tmp_path):
    ws = build(tmp_path, "phase2-light")
    st = state(ws)
    assert st["phase"] == 2 and st["profile"] == "light"
    assert "TO FILL IN" in (ws / ".bioinfo" / "PLAN.md").read_text(encoding="utf-8")  # no plan
    assert not list(ws.glob("tests/*.py")) and not list(ws.glob("bioconv/*.py"))
    assert "Profile: light" in status(ws)


def test_phase0_small_is_a_small_task_in_the_full_profile(tmp_path):
    ws = build(tmp_path, "phase0-small")
    st = state(ws)
    assert st["phase"] == 0 and st.get("profile", "full") == "full"
    assert (ws / "data" / "peaks.bed").is_file()


def test_phase6_methods_has_a_drafted_methods_file(tmp_path):
    ws = build(tmp_path, "phase6-methods")
    assert state(ws)["phase"] == 6
    text = (ws / ".bioinfo" / "METHODS.md").read_text(encoding="utf-8")
    assert "TO FILL IN" in text.split("## Citations")[0]                 # paragraph to write
    assert "| pandas | 2.2.3 | [@pandas]" in text and "| NumPy | 2.1.3 | [@numpy]" in text
    assert "@inproceedings{pandas," in (ws / ".bioinfo" / "references.bib").read_text(
        encoding="utf-8") or "{pandas," in (ws / ".bioinfo" / "references.bib").read_text(
        encoding="utf-8")
