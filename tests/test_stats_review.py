"""Statistical analysis plan in the SPEC, statistician and machine-learning reviewers, and the
phase 5 gate that requires their review.

The SPEC answers two questions with yes or no: inferential statistics, predictive modelling.
Each "yes" makes a read-only reviewer agent required in phase 5. A SubagentStop hook records
each review an agent completes during phase 5 (Claude cannot write that record); the gate then
requires that record, a section of REVIEW.md for the agent and a decision on every remark.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Tuple

import pytest

import bioinfo_state as bs
from conftest import PLUGIN, STATE_PY, Project

STATE = f'"{STATE_PY}"'
NOT_REVIEWED = "has not reviewed the work in phase 5"


def subagent_stop(project: Project, agent_type: str, message: str = "S1. A remark.") -> None:
    res = project.hook("subagent-stop", {"hook_event_name": "SubagentStop",
                                         "agent_type": agent_type, "agent_id": "a1",
                                         "last_assistant_message": message,
                                         "stop_hook_active": False})
    assert res.code == 0, res


def review_section(project: Project, heading: str, rows: str) -> None:
    path = project.path(".bioinfo/REVIEW.md")
    text = path.read_text(encoding="utf-8")
    text = re.sub(rf"(?ms)^## [^\n]*{re.escape(heading)}[^\n]*\n.*?(?=^## |\Z)", "", text)
    text += (f"\n## Review ({heading})\n| # | Remark | Severity | Decision |\n|---|---|---|---|\n"
             + rows + "\n")
    path.write_text(text, encoding="utf-8")


def at_phase5(project: Project, stats: Tuple[str, str]) -> Project:
    project.spec_stats = stats
    project.to_phase(5)
    project.fill("REVIEW.md")
    project.fill("DECISIONS.md")
    project.approve()
    return project


# ------------------------------------------------------------------ templates and agents
def test_the_spec_template_has_a_statistical_analysis_plan():
    spec = (PLUGIN / "templates" / "SPEC.md").read_text(encoding="utf-8")
    assert "## 7. Statistical analysis plan" in spec
    for item in ("Inferential statistics", "Predictive modelling", "Unit of replication",
                 "reference level", "Multiple testing", "fixed before", "leakage"):
        assert item.lower() in spec.lower(), item


def test_the_review_template_has_a_section_per_reviewer():
    review = (PLUGIN / "templates" / "REVIEW.md").read_text(encoding="utf-8")
    assert "bioinfo-statistician" in review and "bioinfo-ml-reviewer" in review


@pytest.mark.parametrize("name", ["bioinfo-statistician", "bioinfo-ml-reviewer"])
def test_the_reviewer_agents_are_read_only(name: str):
    text = (PLUGIN / "agents" / f"{name}.md").read_text(encoding="utf-8")
    front = text.split("---")[1]
    assert f"name: {name}" in front
    tools = re.search(r"^tools:\s*(.+)$", front, re.MULTILINE).group(1)
    assert not {"Write", "Edit", "MultiEdit", "NotebookEdit"} & {t.strip() for t in
                                                                 tools.split(",")}


def test_subagent_stop_is_wired_to_the_hook():
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    cmds = [h["command"] for e in hooks["hooks"]["SubagentStop"] for h in e["hooks"]]
    assert any("subagent-stop" in c for c in cmds)


# ------------------------------------------------------------------ phase 0
def test_the_spec_must_answer_yes_or_no(project: Project):
    project.fill("SPEC.md")
    spec = project.path(".bioinfo/SPEC.md")
    spec.write_text(spec.read_text(encoding="utf-8").replace(
        "- Inferential statistics: no", "- Inferential statistics: maybe"), encoding="utf-8")
    project.approve()
    res = project.advance()
    assert res.code != 0 and "Inferential statistics" in res.out, res
    spec.write_text(spec.read_text(encoding="utf-8").replace("maybe", "yes"), encoding="utf-8")
    project.approve()
    project.must_advance()


@pytest.mark.parametrize("stats, expected", [
    (("no", "no"), []),
    (("yes", "no"), ["bioinfo-statistician"]),
    (("no", "yes"), ["bioinfo-ml-reviewer"]),
    (("Yes", "YES"), ["bioinfo-statistician", "bioinfo-ml-reviewer"]),
])
def test_required_reviewers_follow_the_spec(project: Project, stats, expected):
    project.spec_stats = stats
    project.fill("SPEC.md")
    assert bs.required_reviewers(project.root) == expected


# ------------------------------------------------------------------ the SubagentStop hook
def test_a_completed_review_is_recorded_in_phase_5(project: Project):
    at_phase5(project, ("yes", "no"))
    subagent_stop(project, "bioinfo:bioinfo-statistician")
    reviews = project.state()["reviews"]
    assert [r["agent"] for r in reviews] == ["bioinfo-statistician"]
    assert reviews[0]["phase"] == 5
    assert "bioinfo-statistician" in project.journal()


def test_reviews_outside_phase_5_and_other_agents_are_not_recorded(project: Project):
    project.to_phase(3)
    subagent_stop(project, "bioinfo:bioinfo-statistician")
    assert not project.state().get("reviews")
    project.to_phase(5)
    subagent_stop(project, "general-purpose")
    subagent_stop(project, "bioinfo:bioinfo-statistician", message="")
    assert not project.state().get("reviews")


def test_the_subagent_hook_never_breaks_on_a_strange_event(project: Project):
    res = project.hook("subagent-stop", {"hook_event_name": "SubagentStop", "agent_type": 42})
    assert res.code == 0, res


def test_claude_cannot_record_a_review_itself(project: Project):
    cmd = ("python3 -c 'import bioinfo_state as b; "
           "b.record_review(b.find_root(), \"bioinfo-statistician\")'")
    assert project.bash(cmd).blocked


# ------------------------------------------------------------------ phase 5 gate
def test_phase_5_needs_the_statistician_when_the_spec_has_statistics(project: Project):
    at_phase5(project, ("yes", "no"))
    res = project.advance()
    assert NOT_REVIEWED in res.out and "bioinfo-statistician" in res.out, res
    subagent_stop(project, "bioinfo:bioinfo-statistician")
    review_section(project, "bioinfo-statistician", "| S1 | Wrong test | Blocking | |")
    project.approve()
    res = project.advance()
    assert NOT_REVIEWED not in res.out, res
    assert "S1" in res.out and "decision" in res.out.lower(), res
    review_section(project, "bioinfo-statistician",
                   "| S1 | Wrong test | Blocking | fixed: Welch test, bioconv/de.py:12 |")
    project.approve()
    project.must_advance()


def test_phase_5_needs_a_section_for_each_required_reviewer(project: Project):
    at_phase5(project, ("no", "yes"))
    subagent_stop(project, "bioinfo:bioinfo-ml-reviewer")
    text = project.path(".bioinfo/REVIEW.md").read_text(encoding="utf-8")
    text = re.sub(r"(?ms)^## [^\n]*bioinfo-ml-reviewer[^\n]*\n.*?(?=^## |\Z)", "", text)
    project.path(".bioinfo/REVIEW.md").write_text(text, encoding="utf-8")
    project.approve()
    res = project.advance()
    assert "has no section for the bioinfo-ml-reviewer" in res.out, res
    review_section(project, "bioinfo-ml-reviewer", "No remark.")
    project.approve()
    project.must_advance()


def test_phase_5_needs_no_extra_reviewer_without_statistics_or_ml(project: Project):
    at_phase5(project, ("no", "no"))
    res = project.advance()
    assert res.code == 0 and NOT_REVIEWED not in res.out, res


def test_phase_5_says_what_is_allowed(project: Project):
    at_phase5(project, ("yes", "yes"))
    res = project.run_state("status")
    assert "bioinfo-statistician" in res.out and "bioinfo-ml-reviewer" in res.out, res
