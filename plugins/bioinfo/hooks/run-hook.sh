#!/bin/sh
# Runs a bioinfo hook with a working Python >= 3.9, on macOS, Linux and Windows (Git Bash).
#   sh run-hook.sh <session|prompt|pre-write|pre-bash|stop>
# The event JSON is passed through on stdin. Exit code 2 (block) only ever comes from
# hooks.py: when no usable Python is found, the hook does nothing and the action proceeds.
handler="$1"
here=$(dirname -- "$0")
hooks="$here/../skills/bioinfo/scripts/hooks.py"
cache=""
[ -n "$CLAUDE_PLUGIN_DATA" ] && cache="$CLAUDE_PLUGIN_DATA/python-path"

python=""
if [ -n "$cache" ] && [ -f "$cache" ]; then
  IFS= read -r python <"$cache" || true
  [ -n "$python" ] && [ -x "$python" ] || python=""
fi

if [ -z "$python" ]; then
  # python3 may be the Windows Store alias (exits 9009): every candidate is probed.
  for cand in python3 python py; do
    found=$("$cand" -c 'import sys
if sys.version_info < (3, 9): sys.exit(1)
sys.stdout.write(sys.executable.replace("\\", "/"))' 2>/dev/null </dev/null) || continue
    if [ -n "$found" ]; then python=$found; break; fi
  done
  if [ -n "$python" ] && [ -n "$cache" ]; then
    mkdir -p "$CLAUDE_PLUGIN_DATA" 2>/dev/null && printf '%s\n' "$python" >"$cache" 2>/dev/null
  fi
fi

if [ -z "$python" ]; then
  if [ "$handler" = "session" ]; then
    printf '%s\n' '{"systemMessage": "bioinfo plugin: no Python 3.9 or newer was found on PATH (tried python3, python and py), so the bioinfo mode guardrails are OFF in this session. Install Python 3.9+ or fix PATH, then start a new session."}'
  fi
  echo "bioinfo plugin: no Python >= 3.9 found (python3, python, py); hook skipped." >&2
  exit 0
fi

exec "$python" -I -X utf8 "$hooks" "$handler"
