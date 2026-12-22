#!/usr/bin/env bash
# One-line installer for the bioinfo Claude Code plugin, and optional tools.
#   curl -fsSL https://raw.githubusercontent.com/amandine-velt-code/bioinfo-claude-plugin/main/install.sh | bash
#   ... | bash -s -- --with-uv --with-r
#
# Options:
#   --with-uv         also install uv if it is missing (recommended)
#   --with-r          install R (if missing) and the R packages testthat and lintr
#   --with-nextflow   install Java (if needed), Nextflow and nf-test in your home folder (not on native
#                     Windows: run the installer inside WSL2)
#   --with-pixi       install pixi, which /bioinfo:setup --tools uses to put command-line tools
#                     (samtools, bedtools...) from conda-forge and bioconda in each project
#   --tools-only      install only the tools asked for, not the plugin
#   --dry-run         print the commands instead of running them
#   -h, --help        show this help
# Snakemake and the Python test tools are installed per project by /bioinfo:setup (uv).
# Details: docs/install-tools.md
set -euo pipefail

REPO="amandine-velt-code/bioinfo-claude-plugin"
PLUGIN="bioinfo"
CRAN="https://cloud.r-project.org"
WITH_UV=0 WITH_R=0 WITH_NF=0 WITH_PIXI=0 TOOLS_ONLY=0 DRY=0
for arg in "$@"; do
  case "$arg" in
    --with-uv) WITH_UV=1 ;;
    --with-r) WITH_R=1 ;;
    --with-nextflow) WITH_NF=1 ;;
    --with-pixi) WITH_PIXI=1 ;;
    --tools-only) TOOLS_ONLY=1 ;;
    --dry-run) DRY=1 ;;
    -h|--help)
      if [ -f "$0" ]; then sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; else
        echo "See https://github.com/$REPO#installation"; fi
      exit 0 ;;
    *) echo "Unknown option: $arg (see --help)" >&2; exit 2 ;;
  esac
done

ok()   { printf '  \033[32m✔\033[0m %s\n' "$1"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✘\033[0m %s\n' "$1" >&2; exit 1; }
run()  { if [ "$DRY" -eq 1 ]; then printf '  [dry-run] %s\n' "$*"; else "$@"; fi; }
run_sh() { if [ "$DRY" -eq 1 ]; then printf '  [dry-run] %s\n' "$1"; else sh -c "$1"; fi; }

# Platform, package manager and tool lookup (overridable for tests: BIOINFO_OS,
# BIOINFO_PKG_MANAGER, BIOINFO_MISSING="R java ...", BIOINFO_PROGRAM_FILES).
os_name() {
  if [ -n "${BIOINFO_OS:-}" ]; then echo "$BIOINFO_OS"; return; fi
  case "$(uname -s)" in
    Darwin) echo macos ;;
    MINGW*|MSYS*|CYGWIN*) echo windows ;;
    *) echo linux ;;
  esac
}
pkg_manager() {
  if [ -n "${BIOINFO_PKG_MANAGER:-}" ]; then echo "$BIOINFO_PKG_MANAGER"; return; fi
  case "$(os_name)" in
    macos) command -v brew >/dev/null 2>&1 && echo brew || echo none ;;
    windows) command -v winget >/dev/null 2>&1 && echo winget || echo none ;;
    *) if command -v apt-get >/dev/null 2>&1; then echo apt
       elif command -v dnf >/dev/null 2>&1; then echo dnf
       else echo none; fi ;;
  esac
}
missing() { case " ${BIOINFO_MISSING:-} " in *" $1 "*) return 0 ;; *) return 1 ;; esac; }
find_rscript() {
  missing R && return 1
  if command -v Rscript >/dev/null 2>&1; then echo Rscript; return 0; fi
  local pf="${BIOINFO_PROGRAM_FILES:-/c/Program Files}" exe
  for exe in "$pf"/R/R-*/bin/Rscript.exe; do [ -f "$exe" ] && echo "$exe"; done | sort -V | tail -n 1 | grep .
}
java_major() {
  missing java && return 1
  command -v java >/dev/null 2>&1 || return 1
  java -version 2>&1 | awk -F'"' '/version/ {split($2, v, "."); print (v[1] == "1" ? v[2] : v[1]); exit}'
}

TOOLS_DIR="${BIOINFO_TOOLS_DIR:-$HOME/.local/share/bioinfo-tools}"
BIN_DIR="${BIOINFO_BIN_DIR:-$HOME/.local/bin}"
STATUS=0

install_r() {
  echo "R (with testthat and lintr)"
  local rscript pm
  if rscript=$(find_rscript); then
    ok "R found ($rscript)"
  else
    pm=$(pkg_manager)
    case "$pm" in
      apt) run sudo apt-get update
           run sudo apt-get install -y r-base-core r-cran-testthat r-cran-lintr ;;
      dnf) run sudo dnf install -y R-core R-core-devel ;;
      brew) run brew install r ;;
      winget) run winget install --id RProject.R -e --accept-source-agreements \
                --accept-package-agreements ;;
      *) warn "No supported package manager found. Install R from $CRAN, then re-run with --with-r."
         STATUS=1; return ;;
    esac
    rscript=$(find_rscript) || rscript=Rscript
  fi
  # testthat and lintr in the user's R library (projects using renv get them from /bioinfo:setup).
  run "$rscript" -e "lib <- Sys.getenv('R_LIBS_USER'); dir.create(lib, recursive = TRUE, showWarnings = FALSE); .libPaths(c(lib, .libPaths())); for (p in c('testthat', 'lintr')) if (!requireNamespace(p, quietly = TRUE)) install.packages(p, lib = lib, repos = '$CRAN')"
  ok "R ready: testthat and lintr installed if they were missing"
}

install_nextflow() {
  echo "Nextflow and nf-test"
  if [ "$(os_name)" = windows ]; then
    warn "Nextflow does not run on native Windows: install it inside WSL2"
    warn "(open WSL, then run this installer there with --with-nextflow)."
    return
  fi
  run mkdir -p "$TOOLS_DIR" "$BIN_DIR"
  local major java_home=""
  major=$(java_major || echo 0)
  if [ "${major:-0}" -ge 17 ] 2>/dev/null; then
    ok "Java $major found"
  else
    command -v uv >/dev/null 2>&1 || [ "$DRY" -eq 1 ] \
      || { warn "Java 17+ is needed and uv is missing to fetch it: re-run with --with-uv."; STATUS=1; return; }
    echo "  Fetching a Java 21 runtime into $TOOLS_DIR/jdk (no administrator rights needed)…"
    if [ "$DRY" -eq 1 ]; then
      run uv run --no-project --with install-jdk python -c "import jdk; print(jdk.install('21', path='$TOOLS_DIR/jdk'))"
      java_home="$TOOLS_DIR/jdk/<jdk-21>"
    else
      java_home=$(uv run --no-project --with install-jdk python -c \
        "import jdk; print(jdk.install('21', path='$TOOLS_DIR/jdk'))" | tail -n 1)
    fi
  fi
  local tool wrapper todo=""
  for tool in nextflow nf-test; do
    if ! missing "$tool" && command -v "$tool" >/dev/null 2>&1; then
      ok "$tool found ($(command -v "$tool")): kept"
    else
      todo="$todo $tool"
    fi
  done
  [ -n "$todo" ] || return 0
  case "$todo" in *" nextflow"*) run_sh "cd '$TOOLS_DIR' && curl -fsSL --retry 3 https://get.nextflow.io | bash" ;; esac
  case "$todo" in *" nf-test"*) run_sh "cd '$TOOLS_DIR' && curl -fsSL --retry 3 https://get.nf-test.com | bash" ;; esac
  for tool in $todo; do
    wrapper="#!/bin/sh"
    if [ -n "$java_home" ]; then
      wrapper="$wrapper
export NXF_JAVA_HOME=\"$java_home\" JAVA_HOME=\"$java_home\""
    fi
    wrapper="$wrapper
exec \"$TOOLS_DIR/$tool\" \"\$@\""
    if [ "$DRY" -eq 1 ]; then
      printf '  [dry-run] write %s/%s:\n%s\n' "$BIN_DIR" "$tool" "$wrapper"
    else
      printf '%s\n' "$wrapper" > "$BIN_DIR/$tool" && chmod +x "$BIN_DIR/$tool"
    fi
  done
  case ":$PATH:" in *":$BIN_DIR:"*) ;; *) warn "Add $BIN_DIR to your PATH to use nextflow and nf-test." ;; esac
  ok "Installed:$todo in $TOOLS_DIR (launchers in $BIN_DIR)"
}

install_pixi() {
  echo "pixi (per-project command-line tools from conda-forge and bioconda)"
  if ! missing pixi && command -v pixi >/dev/null 2>&1; then
    ok "pixi found ($(pixi --version 2>/dev/null | head -n1)): kept"
  elif [ "$(os_name)" = windows ]; then
    # Per-user installer: no administrator prompt (winget's package is an MSI that needs one).
    run powershell -ExecutionPolicy ByPass -c "irm -useb https://pixi.sh/install.ps1 | iex"
    ok "pixi installed in your home folder: open a new terminal so it is on your PATH"
  else
    run_sh "curl -fsSL --retry 3 https://pixi.sh/install.sh | sh"
    ok "pixi installed in your home folder: open a new terminal so it is on your PATH"
  fi
  if [ "$(os_name)" = windows ]; then
    warn "bioconda has no native Windows builds: for samtools, bedtools and most other"
    warn "bioinformatics tools, work inside WSL2 (and run this installer there with --with-pixi)."
  fi
}

if [ "$TOOLS_ONLY" -eq 0 ]; then
  echo "Installing the bioinfo plugin for Claude Code"
  command -v claude >/dev/null 2>&1 \
    || fail "Claude Code CLI not found. Install it first: https://docs.claude.com/en/docs/claude-code/setup"
  ok "Claude Code found ($(claude --version 2>/dev/null | head -n1))"

  PY="" PYV=""
  for cand in python3 python py; do   # python3 may be the Windows Store alias: probe each one
    if PYV=$("$cand" -c 'import sys; assert sys.version_info >= (3, 9); print("%d.%d.%d" % sys.version_info[:3])' 2>/dev/null); then
      PY=$cand; break
    fi
  done
  [ -n "$PY" ] || fail "Python 3.9 or newer not found as python3, python or py (the plugin hooks need it)."
  ok "Python found ($PY $PYV)"
fi

if command -v uv >/dev/null 2>&1; then
  ok "uv found ($(uv --version))"
elif [ "$WITH_UV" -eq 1 ]; then
  echo "  Installing uv (official installer)…"
  if [ "$(os_name)" = windows ]; then
    run powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  else
    run_sh "curl -LsSf --retry 3 https://astral.sh/uv/install.sh | sh"
  fi
  ok "uv installed — open a new terminal so it is on your PATH"
else
  warn "uv not found. Recommended for fast project environments:"
  if [ "$(os_name)" = windows ]; then
    warn "  powershell -ExecutionPolicy ByPass -c \"irm https://astral.sh/uv/install.ps1 | iex\""
  else
    warn "  curl -LsSf --retry 3 https://astral.sh/uv/install.sh | sh"
  fi
  warn "  (or re-run this installer with --with-uv)"
  warn "Without uv, '/bioinfo:setup' falls back to python -m venv + pip (slower)."
fi

[ "$WITH_R" -eq 1 ] && install_r
[ "$WITH_NF" -eq 1 ] && install_nextflow
[ "$WITH_PIXI" -eq 1 ] && install_pixi

if [ "$TOOLS_ONLY" -eq 0 ]; then
  run claude plugin install "$PLUGIN" --marketplace "$REPO" \
    || fail "Plugin installation failed (see the message above)."
  ok "Plugin '$PLUGIN' installed"
  cat <<'MSG'

Done. Restart Claude Code, then in any project:
  /bioinfo:setup        create the project's uv environment with the test tools
  /bioinfo              start a task in bioinfo mode
MSG
fi
exit "$STATUS"
