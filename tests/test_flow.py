"""Baseline behaviour that already works and must keep working."""
from __future__ import annotations

import json
import subprocess
import sys

from conftest import HOOKS_PY, Project, clean_env


def test_hooks_are_inert_outside_bioinfo_projects(tmp_path):
    ev = {"cwd": str(tmp_path), "tool_name": "Write",
          "tool_input": {"file_path": str(tmp_path / "a.py")}}
    proc = subprocess.run([sys.executable, str(HOOKS_PY), "pre-write"],
                          input=json.dumps(ev).encode(), capture_output=True, env=clean_env(),
                          cwd=tmp_path)
    assert proc.returncode == 0
    assert proc.stdout == b"" and proc.stderr == b""


def test_internal_errors_never_block(project: Project):
    (project.root / ".bioinfo" / "state.json").write_text("{not json", encoding="utf-8")
    res = project.write_tool(str(project.path("src/a.py")))
    assert res.code == 0, res


def test_phase0_blocks_source_and_tests_but_allows_spec(project: Project):
    assert project.write_tool(str(project.path("src/pkg/a.py"))).blocked
    assert project.write_tool(str(project.path("tests/test_a.py"))).blocked
    assert project.write_tool(str(project.path(".bioinfo/SPEC.md"))).code == 0


def test_state_file_is_never_writable_by_claude(project: Project):
    assert project.write_tool(str(project.path(".bioinfo/state.json"))).blocked
    assert project.bash("echo {} > .bioinfo/state.json").blocked
    assert project.bash("cat .bioinfo/state.json").code == 0


def test_config_is_frozen_after_phase0(project: Project):
    assert project.write_tool(str(project.path(".bioinfo/config.json"))).code == 0
    project.to_phase(1)
    assert project.write_tool(str(project.path(".bioinfo/config.json"))).blocked


def test_phase2_allows_tests_and_blocks_source(project: Project):
    project.to_phase(2)
    assert project.write_tool(str(project.path("tests/test_b.py"))).code == 0
    assert project.write_tool(str(project.path("tests/data/x.tsv"))).code == 0
    assert project.write_tool(str(project.path("src/pkg/a.py"))).blocked
    assert project.bash("cat > src/pkg/a.py <<'EOF'\nx = 1\nEOF").blocked
    assert project.bash("sed -i 's/a/b/' src/pkg/a.py").blocked


def test_gate0_requires_filled_spec_and_approval(project: Project):
    res = project.advance()
    assert res.code == 1 and "TO FILL IN" in res.out
    project.fill("SPEC.md")
    assert project.advance().code == 1
    project.approve()
    project.must_advance()
    assert project.state()["phase"] == 1


def test_red_must_be_observed_before_leaving_phase2(project: Project):
    project.to_phase(2)
    project.write("tests/test_a.py", "def test_f():\n    assert False\n")
    project.approve()
    res = project.advance()
    assert res.code == 1 and "RED" in res.out


def test_no_verify_is_always_blocked(project: Project):
    assert project.bash("git commit --no-verify -m x").blocked


def test_override_passes_one_gate_and_is_logged(project: Project):
    project.prompt("override: exploratory spike, spec later")
    project.must_advance()
    assert project.state()["phase"] == 1
    assert "OVERRIDE" in project.journal()
    assert project.advance().code == 1  # used once only


def test_pause_suspends_phase_rules_but_not_state_protection(project: Project):
    project.prompt("bioinfo pause")
    assert project.write_tool(str(project.path("src/pkg/a.py"))).code == 0
    assert project.write_tool(str(project.path(".bioinfo/state.json"))).blocked
    project.prompt("bioinfo resume")
    assert project.write_tool(str(project.path("src/pkg/a.py"))).blocked


def test_full_happy_path_to_done(project: Project):
    project.to_phase(6)
    project.fill("REPRO.md")
    project.fill("REPORT.md")
    assert project.run_state("check").code == 0
    res = project.run_state("report")
    assert res.code == 0, res
    assert list((project.root / "reports").glob("*.html"))
    project.must_advance()
    assert project.state()["phase"] == 7
