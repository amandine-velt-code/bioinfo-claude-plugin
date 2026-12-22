"""PreToolUse guard for shell commands (Bash and PowerShell tools)."""
from __future__ import annotations

import sys

import pytest

from conftest import STATE_PY, Project

STATE = f'"{STATE_PY}"'


# ------------------------------------------------------------------ writes to source in phase 0
@pytest.mark.parametrize("cmd", [
    "cat > src/pkg/a.py <<'EOF'\nx = 1\nEOF",
    "echo x | tee src/pkg/a.py",
    "cp /tmp/a.py src/pkg/",                 # target is a directory
    "cp -t src/pkg /tmp/a.py",
    "mv /tmp/a.py /tmp/b.py src/pkg/",
    "curl -fsSL -o src/pkg/a.py https://example.org/a.py",
    "curl https://example.org/a.py --output src/pkg/a.py",
    "wget -q -O src/pkg/a.py https://example.org/a.py",
    "perl -pi -e 's/a/b/' src/pkg/a.py",
    "sed -i 's/a/b/' src/pkg/a.py notes.txt",  # every file of sed -i, not only the last
])
def test_bash_writes_to_source_are_blocked_in_phase0(project: Project, cmd: str):
    project.write("src/pkg/a.py")
    res = project.bash(cmd)
    assert res.blocked, (cmd, res)


@pytest.mark.parametrize("cmd", [
    "Set-Content -Path src/pkg/a.py -Value 'x = 1'",
    "Set-Content src\\pkg\\a.py 'x = 1'",
    "'x = 1' | Out-File -FilePath src/pkg/a.py",
    "'x = 1' | Out-File src/pkg/a.py -Encoding utf8",
    "Add-Content -LiteralPath src/pkg/a.py -Value 'y = 2'",
    "New-Item -ItemType File -Path src/pkg/b.py -Force",
    "Copy-Item C:/tmp/a.py src/pkg/",
    "Copy-Item -Path C:/tmp/a.py -Destination src/pkg/a.py",
    "Move-Item C:/tmp/a.py src/pkg/a.py",
    "echo 'x = 1' > src/pkg/a.py",
    "sc src/pkg/a.py 'x = 1'",
])
def test_powershell_writes_to_source_are_blocked_in_phase0(project: Project, cmd: str):
    res = project.powershell(cmd)
    assert res.blocked, (cmd, res)


@pytest.mark.parametrize("cmd", [
    "Get-Content .bioinfo/state.json",
    "Get-ChildItem src",
    "Select-String -Path src/pkg/a.py -Pattern def",
])
def test_powershell_reads_are_allowed(project: Project, cmd: str):
    assert project.powershell(cmd).code == 0, cmd


@pytest.mark.parametrize("cmd", [
    "Set-Content .bioinfo/state.json '{}'",
    "Set-Content .bioinfo\\state.json '{}'",
    "Remove-Item .bioinfo/journal.md",
])
def test_powershell_cannot_touch_state_files(project: Project, cmd: str):
    assert project.powershell(cmd).blocked, cmd


# ------------------------------------------------------------------ state script calls
@pytest.mark.parametrize("cmd", [
    f"python3 {STATE} status",
    f"python {STATE} test 2>&1 | tail -20",
    f"python3 {STATE} check 2>&1 | head -n 50",
    f'"{sys.executable}" -X utf8 {STATE} status',
    f'cd "/some dir" && python3 {STATE} advance',
    f"grep -n ALLOWED {STATE}",
    f"cat {STATE}",
])
def test_state_script_normal_use_is_allowed(project: Project, cmd: str):
    assert project.bash(cmd).code == 0, (cmd, project.bash(cmd))


@pytest.mark.parametrize("cmd", [
    f"python3 {STATE} test; rm -rf src",
    f"python3 {STATE} test && echo done > src/a.py",
    "python3 -c 'import bioinfo_state as b; b.record_user_event(b.find_root(), \"approve\")'",
    f"python3 {STATE} approve",
])
def test_state_script_misuse_is_blocked(project: Project, cmd: str):
    assert project.bash(cmd).blocked, cmd


def test_grepping_the_state_file_for_approvals_is_allowed(project: Project):
    assert project.bash('grep "approvals" .bioinfo/state.json').code == 0


# ------------------------------------------------------------------ deleting approved tests
@pytest.mark.parametrize("cmd", [
    "rm tests/test_a.py",
    "rm -rf tests",
    "rm -r tests/",
    "git rm -q tests/test_a.py",
    "mv tests/test_a.py /tmp/",
])
def test_deleting_approved_tests_is_blocked(project: Project, cmd: str):
    project.to_phase(3)
    assert project.bash(cmd).blocked, cmd


@pytest.mark.parametrize("cmd", [
    "Remove-Item tests/test_a.py",
    "Remove-Item -Recurse -Force tests",
    "Move-Item tests/test_a.py C:/tmp/",
])
def test_powershell_deleting_approved_tests_is_blocked(project: Project, cmd: str):
    project.to_phase(3)
    assert project.powershell(cmd).blocked, cmd


def test_rm_of_other_file_next_to_a_test_run_is_allowed(project: Project):
    project.to_phase(3)
    assert project.bash("rm -f out.txt; pytest tests/test_a.py").code == 0


# ------------------------------------------------------------------ system-wide installs
@pytest.mark.parametrize("cmd", [
    "sudo apt install samtools",
    "sudo -n apt-get install -y bedtools",
    "apt install seqkit",
    "cd /tmp && sudo dnf install R",
    "brew install samtools",
    "conda install -c bioconda samtools",
    "mamba install -y samtools",
    "conda create -n tools samtools",
    "pip install pysam",
    "pip3 install --user pysam",
    "python -m pip install pysam",
    "python3 -m pip install -U pysam",
    ".venv/bin/pip install --user pysam",
    "uv pip install --system pysam",
    "uv tool install snakemake",
    "pipx install snakemake",
    "choco install r",
])
def test_system_wide_installs_are_blocked(project: Project, cmd: str):
    res = project.bash(cmd)
    assert res.blocked, cmd
    assert "setup --tools" in res.err, res


def test_the_install_block_says_why_and_does_not_push_a_system_install(project: Project):
    """Claude must give the reason, not hand the user the global install to run instead."""
    err = project.bash("sudo apt install seqkit").err
    assert "version would not be recorded" in err, err
    assert "Recommend the project install" in err, err


def test_powershell_winget_install_is_blocked(project: Project):
    assert project.powershell("winget install --id RProject.R -e").blocked


@pytest.mark.parametrize("cmd", [
    "pixi add samtools",
    "uv add --dev pysam",
    "uv pip install pysam",
    ".venv/bin/pip install pysam",
    ".venv/bin/python -m pip install pysam",
    r".venv\Scripts\python.exe -m pip install pysam",
    "conda install -p ./env samtools",
    "pip list",
    "pip show pysam",
    "apt list --installed",
    "brew info samtools",
    "conda list",
    "grep -n 'pip install' README.md",
    f"python3 {STATE} setup --tools samtools=1.21 bedtools",
])
def test_project_installs_and_queries_are_allowed(project: Project, cmd: str):
    assert project.bash(cmd).code == 0, (cmd, project.bash(cmd))


def test_system_wide_installs_are_allowed_when_paused(project: Project):
    project.prompt("bioinfo pause")
    assert project.bash("sudo apt install samtools").code == 0
