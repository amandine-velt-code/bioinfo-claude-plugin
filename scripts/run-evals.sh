#!/bin/bash
# Run the behavioural evals of the bioinfo plugin (plugins/bioinfo/evals/).
#
#   scripts/run-evals.sh smoke [options]   1 run per case, no baseline     (budget 5 USD)
#   scripts/run-evals.sh full  [options]   3 runs per case, with baseline  (budget 25 USD)
#
# Options:
#   --max-cost <usd>   cost ceiling for the whole run; 0 disables it
#   --case <glob>      only the cases whose name matches
#   --model <id>       model under test (default: claude-sonnet-5-5)
#   -j <n>             runs in parallel (default 1)
#   --json <path>      also write the full result as JSON
#   --keep-temp        keep the scaffolded projects, for debugging
#
# Needs Claude Code logged in, Python 3 as python3, and an OS sandbox for Bash/Write/Edit:
# macOS, Linux, or WSL2 on Windows (native Windows refuses these tools in evals).
# Runs use your own credential: a subscription counts against its usage limits, an API key
# (ANTHROPIC_API_KEY) is billed per token. The ceiling is an estimate in API prices.
set -euo pipefail

usage() { sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }

mode="${1:-}"
case "$mode" in
  smoke) runs=1; ablation=none; budget=5 ;;
  full) runs=3; ablation=with-without; budget=25 ;;
  -h|--help) usage 0 ;;
  *) usage 2 >&2 ;;
esac
shift

model=claude-sonnet-5-5
judge=claude-haiku-5-5
jobs=1
extra=()
while [ $# -gt 0 ]; do
  case "$1" in
    --max-cost) budget="$2"; shift 2 ;;
    --case) extra+=(--case "$2"); shift 2 ;;
    --model) model="$2"; shift 2 ;;
    -j) jobs="$2"; shift 2 ;;
    --json) extra+=(--json "$2"); shift 2 ;;
    --keep-temp) extra+=(--keep-temp); shift ;;
    -h|--help) usage 0 ;;
    *) echo "unknown option: $1" >&2; usage 2 >&2 ;;
  esac
done

# Fail fast, before any session starts, when the OS sandbox or a tool is missing.
need() {
  echo "[evals] $1" >&2
  shift
  for line in "$@"; do echo "    $line" >&2; done
  exit 3
}
preflight() {
  command -v claude >/dev/null || need "Claude Code (claude) is not on PATH." \
    "Install it and log in: https://code.claude.com/docs"
  command -v python3 >/dev/null || need "python3 is not on PATH (the case scaffolds need it)."
  case "$(uname -s)" in
    Darwin) ;;  # the sandbox is built into macOS
    Linux)
      local missing=()
      command -v bwrap >/dev/null || missing+=(bubblewrap)
      command -v socat >/dev/null || missing+=(socat)
      if [ ${#missing[@]} -gt 0 ]; then
        local install="install the packages: ${missing[*]}"
        if command -v apt-get >/dev/null; then install="sudo apt-get install -y ${missing[*]}"
        elif command -v dnf >/dev/null; then install="sudo dnf install -y ${missing[*]}"
        elif command -v pacman >/dev/null; then install="sudo pacman -S ${missing[*]}"
        fi
        need "The OS sandbox that evals need for Bash/Write/Edit is missing (${missing[*]})." \
          "$install"
      fi
      bwrap --ro-bind / / true 2>/dev/null || need \
        "bwrap is installed but cannot create a sandbox (unprivileged user namespaces disabled?)." \
        "Check: bwrap --ro-bind / / true"
      ;;
    MINGW*|MSYS*|CYGWIN*)
      need "Native Windows cannot sandbox Bash/Write/Edit, so evals refuse to run them." \
        "Run this script from WSL2 (Ubuntu): wsl -d Ubuntu, then scripts/run-evals.sh $mode" ;;
  esac
  if ! Rscript -e 'library(testthat)' >/dev/null 2>&1; then
    echo "[evals] warning: Rscript with testthat not found: the R cases (tag r) will fail." >&2
    echo "    Install R with: bash install.sh --tools-only --with-r" >&2
  fi
}
preflight

cost=()
if [ "$budget" != "0" ]; then cost=(--max-cost-usd "$budget"); fi

if [ -n "${ANTHROPIC_API_KEY:-}" ]; then
  echo "[evals] ANTHROPIC_API_KEY is set: runs are billed to that API key." >&2
else
  echo "[evals] No ANTHROPIC_API_KEY: runs use your Claude login (subscription usage limits)." >&2
fi
echo "[evals] mode=$mode runs=$runs model=$model judge=$judge ceiling=${budget} USD (0 = none)" >&2

cd "$(dirname "$0")/.."
exec claude plugin eval plugins/bioinfo \
  --runs "$runs" --ablation "$ablation" \
  --model "$model" --judge-model "$judge" \
  --scaffold --allow-tools Write Edit Bash --trust-plugin --no-publish \
  -j "$jobs" ${cost[@]+"${cost[@]}"} ${extra[@]+"${extra[@]}"}
