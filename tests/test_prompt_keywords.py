"""User keywords (UserPromptSubmit hook): what counts as an approval, and what the user sees."""
from __future__ import annotations

import pytest

from conftest import CP1252_ENV, Project


def approvals(project: Project):
    return project.state().get("approvals", {})


@pytest.mark.parametrize("text", ["approved", "Approved, go ahead", "  APPROVED.",
                                  "validé", "Validée", "validés !"])
def test_real_approvals_are_recorded(project: Project, text: str):
    project.prompt(text)
    assert "0" in approvals(project), text


@pytest.mark.parametrize("text", ["approve? I am not sure about section 5",
                                  "approved?", "approve the plan please",
                                  "validé ? je ne suis pas sûre", "valider ?",
                                  "I approved it yesterday"])
def test_questions_and_other_wordings_are_not_approvals(project: Project, text: str):
    project.prompt(text)
    assert approvals(project) == {}, text


def test_approval_is_confirmed_to_the_user(project: Project):
    res = project.prompt("approved")
    msg = res.json()["systemMessage"]
    assert "Approval recorded" in msg and "phase 0" in msg


def test_near_miss_is_flagged_to_the_user(project: Project):
    res = project.prompt("approve? not sure")
    assert "not recorded" in res.json()["systemMessage"].lower()


def test_status_goes_to_claude_context(project: Project):
    res = project.prompt("hello")
    ctx = res.json()["hookSpecificOutput"]["additionalContext"]
    assert "Phase 0/7" in ctx


def test_ordinary_prompt_shows_nothing_to_the_user(project: Project):
    assert "systemMessage" not in project.prompt("please inspect the data").json()


# ------------------------------------------------------------------ encoding (Windows bug C4)
def test_french_approval_under_cp1252_stdin(project: Project):
    project.prompt("validé", env=CP1252_ENV)
    assert "0" in approvals(project)


def test_french_override_under_cp1252_stdin(project: Project):
    project.prompt("dérogation : données de démonstration", env=CP1252_ENV)
    overrides = project.state()["overrides"]
    assert overrides and overrides[0]["reason"] == "données de démonstration"


def test_approval_that_cannot_be_saved_is_reported(project: Project):
    project.fill("SPEC.md")
    (project.root / ".bioinfo" / "state.tmp").mkdir()  # the state write fails
    res = project.prompt("approved")
    assert res.code == 0, res
    assert "could not be saved" in res.json().get("systemMessage", ""), res


def test_event_with_a_utf8_bom_is_still_read(project: Project):
    """Windows PowerShell and .NET may prefix piped UTF-8 with a BOM: the event must still be
    read, otherwise every action would be let through silently."""
    import json
    import subprocess
    import sys

    from conftest import HOOKS_PY, clean_env
    ev = {"cwd": str(project.root), "tool_name": "Write",
          "tool_input": {"file_path": "src/pkg/a.py"}}
    proc = subprocess.run([sys.executable, str(HOOKS_PY), "pre-write"],
                          input=b"\xef\xbb\xbf" + json.dumps(ev).encode("utf-8"),
                          cwd=project.root, capture_output=True, env=clean_env(), timeout=60)
    assert proc.returncode == 2, proc
