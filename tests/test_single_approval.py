"""One approval for the scoping: SPEC and PLAN approved together in phase 0.

When PLAN.md is complete before the user approves in phase 0, that "approved" covers both
documents and `advance` goes straight to phase 2. Otherwise the plan is approved on its own in
phase 1, as before. Any later edit of the plan needs a new approval.
"""
from __future__ import annotations

from conftest import Project


def scoping_ready(project: Project, with_plan: bool = True) -> None:
    project.fill("SPEC.md")
    if with_plan:
        project.fill("PLAN.md")


def test_spec_and_plan_approved_together_go_straight_to_phase_2(project: Project):
    scoping_ready(project)
    res = project.approve()
    assert "SPEC.md" in res.out and "PLAN.md" in res.out, res
    project.must_advance()
    assert project.state()["phase"] == 2
    assert "approved together" in project.journal()
    docs = project.state()["approvals"]["0"]["docs"]
    assert set(docs) == {"SPEC.md", "PLAN.md"}


def test_without_a_plan_the_plan_is_approved_in_phase_1(project: Project):
    scoping_ready(project, with_plan=False)
    project.approve()
    project.must_advance()
    assert project.state()["phase"] == 1
    assert "PLAN.md" not in project.state()["approvals"]["0"]["docs"]
    project.fill("PLAN.md")
    res = project.advance()
    assert res.code != 0 and "approval missing for the plan" in res.out.lower(), res
    project.approve()
    project.must_advance()
    assert project.state()["phase"] == 2


def test_a_plan_edited_after_the_approval_needs_a_new_one(project: Project):
    scoping_ready(project)
    project.approve()
    plan = project.path(".bioinfo/PLAN.md")
    plan.write_text(plan.read_text(encoding="utf-8") + "\n- One more step.\n", encoding="utf-8")
    res = project.advance()
    assert project.state()["phase"] == 1, res
    res = project.advance()
    assert res.code != 0 and "approval missing for the plan" in res.out.lower(), res


def test_phase_0_says_spec_and_plan_can_be_approved_together(project: Project):
    res = project.run_state("status")
    assert "PLAN.md" in res.out and "together" in res.out, res


def test_phase_0_starts_with_the_intake_and_waits_for_the_answers(project: Project):
    out = project.run_state("status").out
    assert "intake" in out.lower(), out
    assert "recommended answer" in out.lower(), out
    assert "wait for the answers" in out.lower(), out


def test_phase_3_says_to_log_own_choices_as_they_are_made(project: Project):
    project.to_phase(3)
    out = project.run_state("status").out
    assert "DECISIONS.md" in out and "as you make" in out, out


def test_phase_0_writes_the_spec_at_once_when_the_user_asks_for_it(project: Project):
    out = project.run_state("status").out.lower()
    assert "unless the user asks for the spec" in out, out
    assert "assumption to confirm" in out, out
