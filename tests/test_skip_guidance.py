"""A blocked step says who can skip it (the user, with an override) and never suggests
turning bioinfo mode off."""
from __future__ import annotations

from conftest import Project



def test_blocked_code_write_says_only_the_user_can_skip_and_never_to_disable(project: Project):
    res = project.write_tool("src/pkg/a.py")
    assert res.code == 2
    assert "override: <reason>" in res.err
    assert "never suggest removing" in res.err.lower()


def test_blocked_code_write_recommends_the_compliant_path_with_its_risk(project: Project):
    """Skipping is the user's right, not an option Claude puts on the table."""
    err = project.write_tool("src/pkg/a.py").err
    assert "concrete risk" in err, err
    assert "do not offer skipping as an option" in err.lower(), err
