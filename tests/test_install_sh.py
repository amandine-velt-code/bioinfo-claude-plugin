"""install.sh: optional installation of external tools on macOS, Linux and Windows.

Run in --dry-run mode: the commands are printed, not executed. BIOINFO_OS and
BIOINFO_PKG_MANAGER choose the platform; BIOINFO_MISSING lists tools to treat as absent.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Dict

import pytest

from conftest import REPO, clean_env

INSTALL = REPO / "install.sh"
BASH = shutil.which("bash")

pytestmark = pytest.mark.skipif(BASH is None, reason="bash not available")


def run(*args: str, tmp_path: Path, **env: str) -> subprocess.CompletedProcess:
    settings: Dict[str, str] = {
        "BIOINFO_MISSING": "R java nextflow nf-test pixi",
        "BIOINFO_PROGRAM_FILES": str(tmp_path / "no-program-files"),
        "BIOINFO_TOOLS_DIR": str(tmp_path / "tools"),
        "BIOINFO_BIN_DIR": str(tmp_path / "bin"),
    }
    settings.update(env)
    e = clean_env(**settings)
    proc = subprocess.run([BASH, str(INSTALL), "--tools-only", "--dry-run", *args],
                          capture_output=True, env=e, timeout=60)
    proc.text = (proc.stdout + proc.stderr).decode("utf-8", "replace")  # type: ignore[attr-defined]
    return proc


@pytest.mark.parametrize("os_name, manager, expected", [
    ("linux", "apt", "sudo apt-get install -y r-base-core r-cran-testthat r-cran-lintr"),
    ("linux", "dnf", "sudo dnf install -y R-core"),
    ("macos", "brew", "brew install r"),
    ("windows", "winget", "winget install --id RProject.R -e"),
])
def test_with_r_uses_the_platform_installer(tmp_path, os_name, manager, expected):
    proc = run("--with-r", tmp_path=tmp_path, BIOINFO_OS=os_name, BIOINFO_PKG_MANAGER=manager)
    assert proc.returncode == 0, proc.text
    assert expected in proc.text, proc.text
    assert "install.packages" in proc.text and "testthat" in proc.text, proc.text


def test_with_r_without_package_manager_explains_what_to_do(tmp_path):
    proc = run("--with-r", tmp_path=tmp_path, BIOINFO_OS="linux", BIOINFO_PKG_MANAGER="none")
    assert proc.returncode != 0
    assert "cloud.r-project.org" in proc.text, proc.text


def test_r_already_installed_is_kept(tmp_path):
    proc = run("--with-r", tmp_path=tmp_path, BIOINFO_OS="linux", BIOINFO_PKG_MANAGER="apt",
               BIOINFO_MISSING="java")
    if not shutil.which("Rscript"):
        pytest.skip("needs Rscript on PATH")
    assert "apt-get install" not in proc.text, proc.text


def test_with_nextflow_installs_java_nextflow_and_nf_test_without_sudo(tmp_path):
    proc = run("--with-nextflow", tmp_path=tmp_path, BIOINFO_OS="linux",
               BIOINFO_PKG_MANAGER="apt")
    assert proc.returncode == 0, proc.text
    for expected in ("install-jdk", "get.nextflow.io", "get.nf-test.com", "NXF_JAVA_HOME"):
        assert expected in proc.text, (expected, proc.text)
    assert "sudo" not in proc.text, proc.text


def test_with_nextflow_on_native_windows_points_to_wsl(tmp_path):
    proc = run("--with-nextflow", tmp_path=tmp_path, BIOINFO_OS="windows",
               BIOINFO_PKG_MANAGER="winget")
    assert "WSL" in proc.text, proc.text
    assert "get.nextflow.io" not in proc.text, proc.text


def test_tools_only_does_not_install_the_plugin(tmp_path):
    proc = run("--with-r", tmp_path=tmp_path, BIOINFO_OS="macos", BIOINFO_PKG_MANAGER="brew")
    assert "claude plugin install" not in proc.text, proc.text


def test_unknown_option_is_refused(tmp_path):
    proc = run("--with-everything", tmp_path=tmp_path, BIOINFO_OS="linux")
    assert proc.returncode == 2, proc.text


def test_help_lists_the_tool_options():
    proc = subprocess.run([BASH, str(INSTALL), "--help"], capture_output=True, timeout=30,
                          env=clean_env())
    text = proc.stdout.decode("utf-8", "replace")
    assert proc.returncode == 0
    for opt in ("--with-uv", "--with-r", "--with-nextflow", "--with-pixi", "--tools-only",
                "--dry-run"):
        assert opt in text, (opt, text)


def test_install_sh_is_lf_and_executable():
    data = INSTALL.read_bytes()
    assert b"\r\n" not in data
    if os.name != "nt":
        assert os.access(INSTALL, os.X_OK)


def test_nextflow_already_installed_is_kept(tmp_path):
    fake = tmp_path / "fakebin"
    fake.mkdir()
    (fake / "nextflow").write_bytes(b"#!/bin/sh\necho 'nextflow version 25.04.0'\n")
    (fake / "nextflow").chmod(0o755)
    proc = run("--with-nextflow", tmp_path=tmp_path, BIOINFO_OS="linux",
               BIOINFO_PKG_MANAGER="apt", BIOINFO_MISSING="java nf-test",
               PATH=str(fake) + os.pathsep + os.environ.get("PATH", ""))
    assert "get.nextflow.io" not in proc.text, proc.text
    assert "get.nf-test.com" in proc.text, proc.text


@pytest.mark.parametrize("os_name", ["linux", "macos"])
def test_with_pixi_uses_the_official_installer_without_sudo(tmp_path, os_name):
    proc = run("--with-pixi", tmp_path=tmp_path, BIOINFO_OS=os_name, BIOINFO_PKG_MANAGER="none")
    assert proc.returncode == 0, proc.text
    assert "https://pixi.sh/install.sh" in proc.text, proc.text
    assert "sudo" not in proc.text, proc.text


@pytest.mark.parametrize("manager", ["winget", "none"])
def test_with_pixi_on_windows_needs_no_administrator_and_points_to_wsl(tmp_path, manager):
    # winget's pixi package is an MSI that waits for an administrator prompt: use the
    # official per-user installer instead.
    proc = run("--with-pixi", tmp_path=tmp_path, BIOINFO_OS="windows", BIOINFO_PKG_MANAGER=manager)
    assert proc.returncode == 0, proc.text
    assert "https://pixi.sh/install.ps1" in proc.text, proc.text
    assert "winget" not in proc.text, proc.text
    assert "WSL" in proc.text and "bioconda" in proc.text, proc.text


def test_pixi_already_installed_is_kept(tmp_path):
    fake = tmp_path / "fakebin"
    fake.mkdir()
    (fake / "pixi").write_bytes(b"#!/bin/sh\necho 'pixi 0.40.0'\n")
    (fake / "pixi").chmod(0o755)
    proc = run("--with-pixi", tmp_path=tmp_path, BIOINFO_OS="linux", BIOINFO_PKG_MANAGER="apt",
               BIOINFO_MISSING="java", PATH=str(fake) + os.pathsep + os.environ.get("PATH", ""))
    assert proc.returncode == 0, proc.text
    assert "pixi.sh/install" not in proc.text, proc.text


def test_every_download_retries_on_transient_errors():
    lines = [line for line in INSTALL.read_text(encoding="utf-8").splitlines()
             if "curl " in line and not line.lstrip().startswith("#")]
    assert lines
    for line in lines:
        assert "--retry 3" in line, line


def test_ci_uses_the_macos_label_github_keeps_supported():
    # macos-14 was retired ("configuration not supported"): stay on the moving label.
    workflow = (REPO / ".github" / "workflows" / "plugin-tests.yml").read_text(encoding="utf-8")
    assert "macos-latest" in workflow
    assert "macos-14" not in workflow
