"""HTML report rendering and developer-doc coverage."""
from __future__ import annotations

import re

import docs_check
import report_html
from conftest import Project


# ------------------------------------------------------------------ Markdown safety
def test_javascript_links_are_neutralised():
    out = report_html.markdown_to_html("[click](javascript:alert(1))")
    assert "javascript:" not in out


def test_link_cannot_inject_attributes():
    out = report_html.markdown_to_html('[x](https://a.org/"onmouseover="alert(1))')
    assert 'onmouseover="' not in out


def test_normal_links_still_work():
    out = report_html.markdown_to_html("[doc](docs/dev/a.py.md) and [site](https://x.org/p?q=1)")
    assert 'href="docs/dev/a.py.md"' in out and 'href="https://x.org/p?q=1"' in out


def test_alt_text_is_escaped_once():
    out = report_html.markdown_to_html("![a & b](missing.png)")
    assert 'alt="a &amp; b"' in out


def test_images_outside_the_project_are_not_embedded(tmp_path):
    root = tmp_path / "proj"
    (root / ".bioinfo").mkdir(parents=True)
    secret = tmp_path / "secret.png"
    secret.write_bytes(b"\x89PNG secret")
    inside = root / "reports" / "figures" / "fig.png"
    inside.parent.mkdir(parents=True)
    inside.write_bytes(b"\x89PNG figure")
    img = report_html._embedder(root, root / ".bioinfo", root)
    assert not img("../../secret.png").startswith("data:")
    assert img("../reports/figures/fig.png").startswith("data:image/png;base64,")


# ------------------------------------------------------------------ report status
def report_text(project: Project) -> str:
    project.fill("REPORT.md")
    res = project.run_state("report")
    assert res.code == 0, res
    html = next((project.root / "reports").glob("*.html")).read_text(encoding="utf-8")
    return re.sub(r"\s+", " ", html)


def test_report_says_verified_when_check_is_green_and_current(project: Project):
    project.to_phase(5)
    assert ">Verified<" in report_text(project)


def test_report_does_not_say_verified_after_code_changed(project: Project):
    project.to_phase(5)
    project.rewind()
    project.write("src/pkg/a.py", "def f():\n    return 1  # changed\n")
    html = report_text(project)
    assert ">Verified<" not in html
    assert "out of date" in html.lower()


# ------------------------------------------------------------------ docs coverage
def test_test_name_must_be_mentioned_as_a_whole_word(tmp_path):
    root = tmp_path
    test = root / "tests" / "test_x.py"
    test.parent.mkdir()
    test.write_text("def test_a():\n    pass\n", encoding="utf-8")
    page = root / "docs" / "dev" / "x.md"
    page.parent.mkdir(parents=True)
    page.write_text("| `test_abc` | something |\n", encoding="utf-8")
    problems, _ = docs_check.coverage(root, [], [test], "docs/dev")
    assert any("test_a" in p for p in problems)


def test_test_name_mentioned_exactly_is_covered(tmp_path):
    root = tmp_path
    test = root / "tests" / "test_x.py"
    test.parent.mkdir()
    test.write_text("def test_a():\n    pass\n", encoding="utf-8")
    page = root / "docs" / "dev" / "x.md"
    page.parent.mkdir(parents=True)
    page.write_text("| `test_a` | something |\n", encoding="utf-8")
    problems, _ = docs_check.coverage(root, [], [test], "docs/dev")
    assert problems == []
