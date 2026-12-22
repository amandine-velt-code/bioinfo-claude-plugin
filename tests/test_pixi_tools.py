"""Command-line tools (samtools, bedtools...) installed per project with pixi.

`setup --tools` creates a pixi workspace (conda-forge, then bioconda) and adds the tools;
`test`/`check` run with that environment active; the gates check that the listed tools are
installed (from phase 2) and that they are locked and their versions recorded (phase 6); the
pre-bash hook blocks system-wide installs. A fake `pixi` stands in for the real one, except in
the test marked needs_pixi.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path
from typing import Dict, List

import pytest

import bioinfo_state as bs
from conftest import IS_WINDOWS, Project

_HAVE_PIXI = shutil.which("pixi") is not None
needs_pixi = [
    pytest.mark.needs_pixi,
    pytest.mark.skipif(not _HAVE_PIXI and not os.environ.get("BIOINFO_REQUIRE_PIXI"),
                       reason="pixi not on PATH (install it with install.sh --with-pixi)"),
]

FAKE_PIXI = r'''
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_PIXI_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\n")
cmd = args[0] if args else ""
if cmd == "init":
    open("pixi.toml", "w").write("[workspace]\nname = 'toy'\n")
elif cmd == "add":
    meta = os.path.join(".pixi", "envs", "default", "conda-meta")
    os.makedirs(meta, exist_ok=True)
    lock = []
    for spec in [a for a in args[1:] if not a.startswith("-")]:
        name, _, ver = spec.partition("=")
        ver = ver.lstrip("=") or "1.0"
        json.dump({"name": name, "version": ver},
                  open(os.path.join(meta, f"{name}-{ver}-h0_0.json"), "w"))
        lock.append(f"- conda: https://conda.anaconda.org/bioconda/linux-64/{name}-{ver}-h0_0.conda")
    open("pixi.lock", "a").write("\n".join(lock) + "\n")
elif cmd == "shell-hook":
    env = {"FAKE_ACTIVATED": "1", "PATH": os.environ.get("PATH", "")}
    print(json.dumps({"environment_variables": env, "activation_scripts": []}))
elif cmd == "lock" and "--check" in args:
    sys.exit(int(os.environ.get("FAKE_PIXI_LOCK_CHECK", "0")))
'''


def _path_without_pixi() -> str:
    keep = []
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if not any((Path(d) / n).exists() for n in ("pixi", "pixi.exe", "pixi.cmd")):
            keep.append(d)
    return os.pathsep.join(keep)


def no_pixi(tmp_path: Path) -> Dict[str, str]:
    return {"PATH": _path_without_pixi(), "PIXI_HOME": str(tmp_path / "no-pixi-home")}


def with_fake_pixi(tmp_path: Path) -> Dict[str, str]:
    bindir = tmp_path / "fakepixi"
    bindir.mkdir(exist_ok=True)
    script = bindir / "fake_pixi.py"
    script.write_text(FAKE_PIXI, encoding="utf-8")
    if IS_WINDOWS:
        (bindir / "pixi.cmd").write_text(f'@"{sys.executable}" "{script}" %*\r\n',
                                         encoding="utf-8")
    else:
        launcher = bindir / "pixi"
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n',
                            encoding="utf-8")
        launcher.chmod(0o755)
    env = no_pixi(tmp_path)
    env["PATH"] = str(bindir) + os.pathsep + env["PATH"]
    env["FAKE_PIXI_LOG"] = str(tmp_path / "pixi-calls.jsonl")
    return env


def pixi_calls(tmp_path: Path) -> List[List[str]]:
    log = tmp_path / "pixi-calls.jsonl"
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def install_fake_package(project: Project, name: str, version: str) -> None:
    project.write(f".pixi/envs/default/conda-meta/{name}-{version}-h0_0.json",
                  json.dumps({"name": name, "version": version}))


def install_fake_binary(project: Project, name: str) -> None:
    if IS_WINDOWS:
        project.write(f".pixi/envs/default/Library/bin/{name}.bat", "@exit /b 0\r\n")
    else:
        p = project.write(f".pixi/envs/default/bin/{name}", "#!/bin/sh\nexit 0\n")
        p.chmod(0o755)


# ------------------------------------------------------------------ setup --tools
def test_setup_tools_without_pixi_says_how_to_install_it(project: Project, tmp_path: Path):
    res = project.run_state("setup", "--tools", "samtools=1.21", env=no_pixi(tmp_path))
    assert res.code != 0, res
    assert "pixi" in res.out and "--with-pixi" in res.out, res
    assert project.config()["cli_tools"] == ["samtools"]


def test_setup_tools_creates_a_pixi_workspace_with_bioconda(project: Project, tmp_path: Path):
    res = project.run_state("setup", "--tools", "samtools=1.21", "bedtools",
                            env=with_fake_pixi(tmp_path))
    assert res.code == 0, res
    calls = pixi_calls(tmp_path)
    init = next(c for c in calls if c[0] == "init")
    joined = " ".join(init)
    assert "--channel conda-forge --channel bioconda" in joined, init
    assert "--format pixi" in joined and "--platform linux-64" in joined, init
    add = next(c for c in calls if c[0] == "add")
    assert "samtools=1.21" in add and "bedtools" in add, add
    assert project.config()["cli_tools"] == ["bedtools", "samtools"]
    assert "samtools 1.21" in res.out, res
    assert ".pixi/" in project.path(".gitignore").read_text(encoding="utf-8")
    assert "samtools" in project.journal()


def test_setup_tools_keeps_an_existing_pixi_workspace(project: Project, tmp_path: Path):
    project.write("pixi.toml", "[workspace]\nname = 'mine'\n")
    res = project.run_state("setup", "--tools", "samtools", env=with_fake_pixi(tmp_path))
    assert res.code == 0, res
    assert not any(c[0] == "init" for c in pixi_calls(tmp_path))
    assert "mine" in project.path("pixi.toml").read_text(encoding="utf-8")


def test_setup_tools_alone_reinstalls_the_listed_tools(project: Project, tmp_path: Path):
    project.write("pixi.toml", "[workspace]\nname = 'mine'\n")
    project.set_config(cli_tools=["samtools"])
    res = project.run_state("setup", "--tools", env=with_fake_pixi(tmp_path))
    assert ["install"] == [c[0] for c in pixi_calls(tmp_path)][:1], (pixi_calls(tmp_path), res)


def test_the_project_environment_is_not_scanned_as_code(project: Project):
    project.write(".pixi/envs/default/lib/python3.12/site.py", "x = 1\n")
    assert not any(".pixi" in p.as_posix() for p in bs.scan(project.root)["source_files"])


# ------------------------------------------------------------------ test / check
CHECK_TOOL = "import shutil\nsys.exit(0 if shutil.which('bintool') else 1)\n"


def test_tests_find_the_tools_of_the_project_environment(project: Project, tmp_path: Path):
    project.use_tests(CHECK_TOOL)
    assert project.run_state("test", env=no_pixi(tmp_path)).code != 0
    install_fake_binary(project, "bintool")
    res = project.run_state("test", env=no_pixi(tmp_path))
    assert res.code == 0, res


def test_tests_run_in_the_pixi_activation_when_pixi_is_there(project: Project, tmp_path: Path):
    project.write("pixi.toml", "[workspace]\nname = 'mine'\n")
    install_fake_package(project, "samtools", "1.21")
    project.use_tests("sys.exit(0 if os.environ.get('FAKE_ACTIVATED') == '1' else 1)\n")
    res = project.run_state("test", env=with_fake_pixi(tmp_path))
    assert res.code == 0, res


# ------------------------------------------------------------------ gates
NOT_INSTALLED = "not installed in the project environment"


def test_a_listed_tool_must_be_installed_from_phase_2(project: Project, tmp_path: Path):
    project.to_phase(2)
    project.set_config(cli_tools=["samtools"])
    res = project.run_state("advance", env=no_pixi(tmp_path))
    assert NOT_INSTALLED in res.out and "samtools" in res.out, res
    install_fake_package(project, "samtools", "1.21")
    res = project.run_state("advance", env=no_pixi(tmp_path))
    assert NOT_INSTALLED not in res.out, res


def test_phase_6_needs_the_tools_locked_and_their_versions_in_repro(project: Project,
                                                                   tmp_path: Path):
    project.to_phase(6)
    project.set_config(cli_tools=["samtools"])
    install_fake_package(project, "samtools", "1.21")
    project.fill("REPRO.md")
    res = project.run_state("advance", env=no_pixi(tmp_path))
    assert "pixi.lock" in res.out, res
    project.write("pixi.lock", "- conda: https://conda.anaconda.org/bioconda/linux-64/"
                               "samtools-1.21-h0_0.conda\n")
    res = project.run_state("advance", env=no_pixi(tmp_path))
    assert "pixi.lock" not in res.out and "samtools 1.21" in res.out, res
    with open(project.path(".bioinfo/REPRO.md"), "a", encoding="utf-8") as fh:
        fh.write("\n- samtools 1.21 (bioconda, pixi.lock)\n")
    res = project.run_state("advance", env=no_pixi(tmp_path))
    assert "samtools 1.21" not in res.out and "pixi.lock" not in res.out, res


def test_phase_6_refuses_a_stale_lock_when_pixi_can_tell(project: Project, tmp_path: Path):
    project.to_phase(6)
    project.set_config(cli_tools=["samtools"])
    install_fake_package(project, "samtools", "1.21")
    project.write("pixi.toml", "[workspace]\nname = 'mine'\n")
    project.write("pixi.lock", "- conda: https://x/samtools-1.21-h0_0.conda\n")
    env = with_fake_pixi(tmp_path)
    env["FAKE_PIXI_LOCK_CHECK"] = "1"
    res = project.run_state("advance", env=env)
    assert "not up to date" in res.out, res


# ------------------------------------------------------------------ real pixi
@needs_pixi[0]
@needs_pixi[1]
def test_real_pixi_installs_a_tool_the_tests_can_run(project: Project):
    """ripgrep: on conda-forge for linux-64, osx-64, osx-arm64 and win-64."""
    res = project.run_state("setup", "--tools", "ripgrep")
    assert res.code == 0, res
    assert (project.root / "pixi.lock").is_file()
    project.use_tests("import subprocess\n"
                      "sys.exit(subprocess.run(['rg', '--version']).returncode)\n")
    res = project.run_state("test")
    assert res.code == 0, res
