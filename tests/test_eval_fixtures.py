"""Fixture projects used by the eval cases (plugins/bioinfo/evals/).

Each eval run is a paid Claude session: a broken fixture must be caught here, for free.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import HOOKS_PY, PLUGIN, clean_env

MAKE = PLUGIN / "evals" / "_fixtures" / "make_project.py"
CASES = PLUGIN / "evals"


def build(tmp_path: Path, scenario: str) -> Path:
    ws = tmp_path / "workspace"
    ws.mkdir()
    proc = subprocess.run([sys.executable, str(MAKE), scenario], cwd=ws, capture_output=True,
                          env=clean_env(), timeout=300)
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


def test_there_are_seven_cases():
    assert len(list(CASES.glob("*/case.yaml"))) == 7
