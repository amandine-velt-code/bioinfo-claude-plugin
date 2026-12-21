"""Path classification: what belongs to the project, on every OS."""
from __future__ import annotations

import pytest

import bioinfo_state as bs
from conftest import IS_WINDOWS, Project


def test_files_outside_the_project_are_not_project_code(project: Project, tmp_path):
    outside = tmp_path / "scratch" / "explore.py"
    assert bs.classify(project.root, outside) == "other"
    assert project.write_tool(str(outside)).code == 0


def test_sibling_directory_with_same_prefix_is_outside(project: Project):
    sibling = project.root.parent / (project.root.name + "2") / "a.py"
    res = project.write_tool(str(sibling))
    assert res.code == 0 and "internal hook error" not in res.err, res


def test_relative_and_absolute_paths_agree(project: Project):
    assert project.write_tool("src/pkg/a.py").blocked
    assert project.write_tool(str(project.path("src/pkg/a.py"))).blocked


def test_backslash_paths_are_understood(project: Project):
    assert bs.classify(project.root, project.root / ".bioinfo\\state.json") == "state"
    assert bs.classify(project.root, project.root / "src\\pkg\\a.py") == "source"
    assert project.write_tool(str(project.root) + "\\.bioinfo\\state.json").blocked


@pytest.mark.skipif(not IS_WINDOWS, reason="Git Bash path form only exists on Windows")
def test_git_bash_drive_paths_are_resolved(project: Project):
    drive = project.root.drive[0].lower()
    posix = "/" + drive + project.root.as_posix()[2:] + "/src/pkg/a.py"
    assert project.bash(f"echo x > '{posix}'").blocked
