#!/usr/bin/env python3
"""Markdown summary of a `claude plugin eval` JSON result (scripts/run-evals.sh --json).

    python3 scripts/eval-summary.py results.json > table.md

One row per case: runs that passed with the plugin and, for a full pass, without it
(baseline). Runs that ended in an error count as failed and are flagged.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List, Tuple


def tally(runs: List[Dict[str, Any]]) -> Tuple[int, int, int]:
    """(passed, total, errors) of one arm."""
    passed = sum(1 for r in runs if r.get("passed"))
    errors = sum(1 for r in runs if r.get("error"))
    return passed, len(runs), errors


def cell(passed: int, total: int, errors: int) -> str:
    if total == 0:
        return "–"
    text = f"{passed}/{total}"
    if errors:
        text += f" ({errors} error{'s' if errors > 1 else ''})"
    return text


def summary(result: Dict[str, Any]) -> str:
    suite = result.get("suite", {})
    plugins = ", ".join(f"{p.get('name')} {p.get('version')}" for p in suite.get("plugins", []))
    baseline = suite.get("ablation") == "with-without"
    lines = [
        f"- Date: {str(result.get('startedAt', '?'))[:10]}",
        f"- Plugin: {plugins or '?'}; Claude Code {result.get('claudeVersion', '?')}",
        f"- Model under test: {suite.get('modelOverride') or 'default'}; "
        f"judge: {suite.get('judgeModel', '?')}",
        f"- Estimated cost (API prices): {float(result.get('costUsd') or 0):.2f} USD",
        "",
        "| Case | With the plugin | Without the plugin |",
        "|---|---|---|",
    ]
    totals = {"with": [0, 0], "without": [0, 0]}
    for case in sorted(result.get("cases", []), key=lambda c: c.get("name", "")):
        arms = case.get("arms", {})
        cells = []
        for arm in ("with", "without"):
            passed, total, errors = tally(arms.get(arm) or [])
            totals[arm][0] += passed
            totals[arm][1] += total
            cells.append(cell(passed, total, errors) if arm == "with" or baseline else "–")
        lines.append(f"| {case.get('name')} | {cells[0]} | {cells[1]} |")
    w, wo = totals["with"], totals["without"]
    lines.append(f"| **Total** | **{w[0]}/{w[1]}** | "
                 + (f"**{wo[0]}/{wo[1]}**" if baseline else "–") + " |")
    return "\n".join(lines) + "\n"


def main(argv: List[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8") as fh:
        result = json.load(fh)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # the table has dashes; Windows uses cp1252
    sys.stdout.write(summary(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
