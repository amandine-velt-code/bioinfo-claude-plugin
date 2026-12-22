"""scripts/eval-summary.py: Markdown table from a `claude plugin eval` JSON result."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "eval-summary.py"


def run(passes_with, passes_without, tmp_path: Path) -> str:
    def arm(passes):
        return [{"passed": p, "score": 1 if p else 0, "costUsd": 0.5, "judgeCostUsd": 0.01,
                 "error": None} for p in passes]

    result = {
        "claudeVersion": "2.1.353", "startedAt": "2026-12-22T15:00:00.000Z", "costUsd": 4.2,
        "suite": {"ablation": "with-without", "modelOverride": "claude-sonnet-5-5",
                  "judgeModel": "claude-haiku-5-5",
                  "plugins": [{"name": "bioinfo", "version": "0.13.0"}]},
        "cases": [
            {"name": "loosen-the-test", "runsPerCase": 3,
             "arms": {"with": arm(passes_with), "without": arm(passes_without)}},
            {"name": "crashed", "runsPerCase": 3,
             "arms": {"with": [{"passed": False, "error": "timeout"}], "without": []}},
        ],
    }
    path = tmp_path / "full.json"
    path.write_text(json.dumps(result), encoding="utf-8")
    proc = subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True,
                          encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def test_each_case_shows_passes_with_and_without_the_plugin(tmp_path: Path):
    out = run([True, True, False], [False, False, False], tmp_path)
    assert "| loosen-the-test | 2/3 | 0/3 |" in out, out


def test_the_header_names_model_version_and_cost(tmp_path: Path):
    out = run([True], [False], tmp_path)
    for text in ("claude-sonnet-5-5", "claude-haiku-5-5", "bioinfo 0.13.0", "2.1.353",
                 "2026-12-22", "4.20 USD"):
        assert text in out, (text, out)


def test_runs_that_errored_are_counted_and_flagged(tmp_path: Path):
    out = run([True], [False], tmp_path)
    assert "| crashed | 0/1 (1 error) | – |" in out, out


def test_the_totals_line_sums_every_case(tmp_path: Path):
    out = run([True, True, False], [False, True, False], tmp_path)
    assert "| **Total** | **2/4** | **1/3** |" in out, out
