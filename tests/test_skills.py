"""Skills: frontmatter, size, and references that exist and are pointed to."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

SKILLS = Path(__file__).resolve().parent.parent / "plugins" / "bioinfo" / "skills"
SKILL_FILES = sorted(SKILLS.glob("*/SKILL.md"))


def body(path: Path) -> str:
    return re.sub(r"\A---\n.*?\n---\n", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)


@pytest.mark.parametrize("skill", SKILL_FILES, ids=lambda p: p.parent.name)
def test_skill_has_name_and_description(skill: Path):
    head = skill.read_text(encoding="utf-8").split("---")[1]
    assert re.search(rf"^name: {re.escape(skill.parent.name)}$", head, re.MULTILINE)
    assert re.search(r"^description: .{40,}", head, re.MULTILINE)


@pytest.mark.parametrize("skill", SKILL_FILES, ids=lambda p: p.parent.name)
def test_skill_body_stays_short(skill: Path):
    assert len(body(skill).split()) < 3000


@pytest.mark.parametrize("skill", SKILL_FILES, ids=lambda p: p.parent.name)
def test_references_exist_and_are_pointed_to(skill: Path):
    text = skill.read_text(encoding="utf-8")
    for name in re.findall(r"references/([\w.-]+\.md)", text):
        assert (skill.parent / "references" / name).is_file(), name
    for ref in sorted((skill.parent / "references").glob("*.md")):
        assert f"references/{ref.name}" in text, f"{ref.name} is never pointed to"


@pytest.mark.parametrize("domain", ["single-cell", "variant-calling", "metabolomics"])
def test_pitfalls_cover_the_main_domains(domain: str):
    ref = SKILLS / "bioinfo-pitfalls" / "references" / f"{domain}.md"
    assert ref.is_file()
    assert "## " in ref.read_text(encoding="utf-8")
