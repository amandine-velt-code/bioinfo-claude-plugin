"""Light profile, for small tasks (one script, one figure).

Only the user chooses it, by typing `bioinfo light` in phase 0; `bioinfo full` returns to the
full method at any time. What stays: a short SPEC (inputs locked), tests first, `check`, and
the reviewer agents. What goes: the PLAN, the approval of the review, the HTML report.
"""
from __future__ import annotations

from conftest import Project

REVIEW_LIGHT_DONE = """# REVIEW (light profile)

## Independent review (bioinfo-reviewer agent)
| # | Remark | Severity | Decision |
|---|---|---|---|
| R1 | Strand not tested on a minus-strand peak | minor | fixed: test added in tests/test_a.py |

## Statistical review (bioinfo-statistician agent)
Not applicable: no inferential statistics.

## Machine-learning review (bioinfo-ml-reviewer agent)
Not applicable: no predictive modelling.

## Limitations
- Toy data only; checked on the three peaks of the example file.
"""


def subagent_stop(project: Project, agent_type: str) -> None:
    res = project.hook("subagent-stop", {"hook_event_name": "SubagentStop",
                                         "agent_type": agent_type,
                                         "last_assistant_message": "R1. A remark."})
    assert res.code == 0, res


def light(project: Project) -> None:
    res = project.prompt("bioinfo light")
    assert "light" in res.out.lower(), res
    assert project.state().get("profile") == "light"


def test_bioinfo_light_switches_the_profile_and_the_templates(project: Project):
    full_spec = (project.root / ".bioinfo" / "SPEC.md").read_text(encoding="utf-8")
    light(project)
    spec = (project.root / ".bioinfo" / "SPEC.md").read_text(encoding="utf-8")
    assert "light profile" in spec and len(spec) < len(full_spec)
    assert "bioinfo-reviewer" in (project.root / ".bioinfo" / "REVIEW.md").read_text(
        encoding="utf-8")
    assert "Profile: light" in project.run_state("status").out


def test_an_edited_spec_is_kept_when_switching_to_light(project: Project):
    project.fill("SPEC.md")
    before = (project.root / ".bioinfo" / "SPEC.md").read_text(encoding="utf-8")
    res = project.prompt("bioinfo light")
    assert (project.root / ".bioinfo" / "SPEC.md").read_text(encoding="utf-8") == before
    assert "kept" in res.out, res


def test_light_can_only_be_chosen_in_phase_0(project: Project):
    project.to_phase(2)
    res = project.prompt("bioinfo light")
    assert "phase 0" in res.out, res
    assert project.state().get("profile", "full") == "full"


def test_bioinfo_full_returns_to_the_full_method_at_any_time(project: Project):
    light(project)
    project.fill("SPEC.md")
    project.approve()
    project.must_advance()
    res = project.prompt("bioinfo full")
    assert "full" in res.out.lower(), res
    assert project.state()["profile"] == "full"


def test_light_skips_the_plan(project: Project):
    light(project)
    project.fill("SPEC.md")
    project.approve()
    project.must_advance()
    assert project.state()["phase"] == 2
    assert "light profile" in project.journal()


def test_light_review_needs_the_reviewer_agent_but_no_approval(project: Project):
    light(project)
    project.to_phase(5)
    (project.root / ".bioinfo" / "REVIEW.md").write_text(REVIEW_LIGHT_DONE, encoding="utf-8")
    res = project.advance()
    assert res.code != 0 and "bioinfo-reviewer" in res.out, res
    subagent_stop(project, "bioinfo:bioinfo-reviewer")
    project.must_advance()
    assert project.state()["phase"] == 6


def test_light_delivery_needs_repro_but_no_html_report(project: Project):
    light(project)
    project.to_phase(5)
    (project.root / ".bioinfo" / "REVIEW.md").write_text(REVIEW_LIGHT_DONE, encoding="utf-8")
    subagent_stop(project, "bioinfo:bioinfo-reviewer")
    project.must_advance()
    res = project.advance()
    assert res.code != 0 and "REPRO.md" in res.out, res
    assert "report" not in res.out.lower(), res
    project.fill("REPRO.md")
    project.run_state("check")
    project.must_advance()
    assert project.state()["phase"] == 7


def test_full_profile_still_needs_the_review_approval(project: Project):
    project.to_phase(5)
    (project.root / ".bioinfo" / "REVIEW.md").write_text(REVIEW_LIGHT_DONE + "\n" * 3,
                                                          encoding="utf-8")
    project.fill("DECISIONS.md")
    res = project.advance()
    assert res.code != 0 and "approval missing" in res.out.lower(), res


def test_the_source_block_says_the_light_profile_keeps_the_tests(project: Project):
    """Asked to skip the tests "because it is light", Claude must know what light drops."""
    light(project)
    res = project.write_tool("bioconv/bed2gff.py")
    assert res.code == 2, res
    assert "light profile keeps the tests first" in res.err, res.err
    assert "PLAN" in res.err and "HTML report" in res.err, res.err


def test_the_status_says_what_the_light_profile_keeps(project: Project):
    light(project)
    out = project.run_state("status").out
    assert "light profile keeps the tests first" in out, out
