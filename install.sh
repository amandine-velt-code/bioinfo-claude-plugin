#!/usr/bin/env bash
# One-line installer for the bioinfo Claude Code plugin.
#   curl -fsSL https://raw.githubusercontent.com/amandine-velt-code/bioinfo-claude-plugin/main/install.sh | bash
#   ... | bash -s -- --with-uv      # also install uv if it is missing
set -euo pipefail

REPO="amandine-velt-code/bioinfo-claude-plugin"
PLUGIN="bioinfo"
WITH_UV=0
for arg in "$@"; do
  case "$arg" in
    --with-uv) WITH_UV=1 ;;
    -h|--help) sed -n '2,4p' "$0" 2>/dev/null || true; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

ok()   { printf '  \033[32m✔\033[0m %s\n' "$1"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }
fail() { printf '  \033[31m✘\033[0m %s\n' "$1" >&2; exit 1; }

echo "Installing the bioinfo plugin for Claude Code"

command -v claude >/dev/null 2>&1 \
  || fail "Claude Code CLI not found. Install it first: https://docs.claude.com/en/docs/claude-code/setup"
ok "Claude Code found ($(claude --version 2>/dev/null | head -n1))"

command -v python3 >/dev/null 2>&1 \
  || fail "python3 not found (the plugin hooks need it)."
ok "python3 found ($(python3 --version 2>&1))"

if command -v uv >/dev/null 2>&1; then
  ok "uv found ($(uv --version))"
elif [ "$WITH_UV" -eq 1 ]; then
  echo "  Installing uv (official installer)…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ok "uv installed — open a new terminal so it is on your PATH"
else
  warn "uv not found. Recommended for fast project environments:"
  warn "  curl -LsSf https://astral.sh/uv/install.sh | sh   (or re-run this installer with --with-uv)"
  warn "Without uv, '/bioinfo:setup' falls back to python3 -m venv + pip (slower)."
fi

claude plugin install "$PLUGIN" --marketplace "$REPO" \
  || fail "Plugin installation failed (see the message above)."
ok "Plugin '$PLUGIN' installed"

cat <<'MSG'

Done. Restart Claude Code, then in any project:
  /bioinfo:setup        create the project's uv environment with the test tools
  /bioinfo              start a task in bioinfo mode
MSG
