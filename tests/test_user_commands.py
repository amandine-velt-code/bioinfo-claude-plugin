"""User commands /bioinfo:start, status, report and doctor: skills only the user can invoke."""
from __future__ import annotations

import re

import pytest

from conftest import PLUGIN

COMMANDS = ("start", "status", "report", "doctor")


@pytest.mark.parametrize("name", COMMANDS)
def test_command_is_a_user_only_skill(name):
    text = (PLUGIN / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
    front = text.split("---")[1]
    assert re.search(rf"(?m)^name: {name}$", front)
    assert re.search(r"(?m)^disable-model-invocation: true$", front)
    assert f"/bioinfo:{name}" in front


@pytest.mark.parametrize("name", COMMANDS)
def test_commands_never_approve_or_override(name):
    body = (PLUGIN / "skills" / name / "SKILL.md").read_text(encoding="utf-8").lower()
    assert "record_user_event" not in body and "state.json" not in body
