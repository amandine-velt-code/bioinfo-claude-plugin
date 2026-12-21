#!/usr/bin/env python3
"""Claude Code hooks for bioinfo mode.

Usage (from hooks/hooks.json):
    hooks.py pre-write | pre-bash | prompt | stop | session

Reads the hook event as JSON on stdin. Exit code 2 = action blocked, and the
stderr message is sent back to Claude. Outside a project in bioinfo mode, does
nothing. The guardrails protect against agent drift, not against deliberate
circumvention: the user always keeps control (pause, override).
"""
from __future__ import annotations

import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bioinfo_state as bs  # noqa: E402

ALLOWED_STATE_SUBCMDS = {"status", "setup", "test", "check", "advance", "report", "init", "new", "help"}
READ_ONLY_CMDS = {"cat", "less", "head", "tail", "jq", "grep", "wc", "ls", "diff", "git"}


def block(message: str) -> None:
    sys.stderr.write(f"[bioinfo] BLOCKED — {message}\n")
    sys.exit(2)


def read_event() -> Dict[str, Any]:
    try:
        return json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return {}


def context(event: Dict[str, Any]) -> Optional[Path]:
    return bs.find_root(event.get("cwd"))


def resolve(root: Path, event: Dict[str, Any], raw: str) -> Path:
    p = Path(raw).expanduser()
    if not p.is_absolute():
        p = Path(event.get("cwd") or root) / p
    return p


# --------------------------------------------------------------------------
def check_target(root: Path, state: Dict[str, Any], path: Path, via: str) -> None:
    """Block writing `path` if the current phase does not allow it."""
    kind = bs.classify(root, path)
    phase = int(state.get("phase", 0))
    rel = path.relative_to(root) if str(path).startswith(str(root)) else path
    if kind == "state":
        block(f"`{rel}` is managed only by the state script; do not modify it ({via}). "
              "Approvals come from the user.")
    if state.get("paused"):
        return
    if kind == "config" and phase != 0:
        block("`.bioinfo/config.json` (test/lint/type commands) can only be edited in phase 0. "
              "Weakening checks mid-task is forbidden; ask the user if a change is really "
              f"needed. To fix missing tools, run `{bs.script_cmd()} setup` instead.")
    if kind == "source" and phase < 3:
        block(f"phase {phase} ({bs.PHASES[phase]}): writing source code (`{rel}`) is forbidden "
              "until tests have been written, seen failing (RED) and approved. "
              f"Run `{bs.script_cmd()} status` to see the next step.")
    if kind == "test" and phase < 2:
        block(f"phase {phase} ({bs.PHASES[phase]}): tests are written in phase 2, after "
              "SPEC.md and PLAN.md are approved.")
    if kind == "bioinfo_doc" and path.name in {"SPEC.md", "PLAN.md"}:
        doc_phase = 0 if path.name == "SPEC.md" else 1
        if phase > doc_phase:
            bs.journal(root, f"{path.name} modified in phase {phase} (after its approval) — "
                       "tell the user and get it approved again.")


def pre_write(event: Dict[str, Any]) -> None:
    root = context(event)
    if root is None:
        return
    ti = event.get("tool_input") or {}
    raw = ti.get("file_path") or ti.get("notebook_path") or ti.get("path")
    if not raw:
        return
    state = bs.load_state(root)
    check_target(root, state, resolve(root, event, raw), event.get("tool_name", "write"))


# --------------------------------------------------------------------------
REDIRECT_RE = re.compile(r"(?<![<>&0-9])(?:[12]?>>?|&>)\s*([^\s;&|<>]+)")
TEE_RE = re.compile(r"\btee\s+(?:-a\s+|--append\s+)?([^\s;&|<>]+)")
SED_I_RE = re.compile(r"\bsed\s+(?:-[a-zA-Z]*i[a-zA-Z]*|--in-place)\b")


def shell_targets(cmd: str) -> List[str]:
    targets = REDIRECT_RE.findall(cmd) + TEE_RE.findall(cmd)
    for segment in re.split(r"&&|\|\||;|\|", cmd):
        try:
            toks = shlex.split(segment)
        except ValueError:
            toks = segment.split()
        if not toks:
            continue
        if toks[0] in {"cp", "mv", "install", "ln"} and len(toks) >= 3:
            targets.append(toks[-1])
        if toks[0] == "touch":
            targets += [t for t in toks[1:] if not t.startswith("-")]
        if SED_I_RE.search(segment):
            targets += [t for t in toks[1:]
                        if "." in t and not t.startswith(("-", "s/", "'", '"'))][-1:]
    return [t for t in targets if t not in {"/dev/null", "/dev/stderr", "/dev/stdout"}]


def is_state_script_call(cmd: str) -> bool:
    cmd = re.sub(r"^\s*cd\s+[^;&|]+&&\s*", "", cmd).strip()
    m = re.match(r'^python3?\s+(?:"[^"]*bioinfo_state\.py"|\S*bioinfo_state\.py)\s+(\w+)', cmd)
    if not m or m.group(1) not in ALLOWED_STATE_SUBCMDS:
        return False
    rest = cmd[m.end():]
    # simple arguments only (quoted task description): no chaining
    return bool(re.fullmatch(r"""(\s+("[^"`$]*"|'[^']*'|[^\s;&|`$<>'"]+))*\s*""", rest))


def pre_bash(event: Dict[str, Any]) -> None:
    root = context(event)
    if root is None:
        return
    cmd = (event.get("tool_input") or {}).get("command", "") or ""
    state = bs.load_state(root)
    phase = int(state.get("phase", 0))

    # 1. The state script is only called through its public subcommands.
    if "bioinfo_state" in cmd and not is_state_script_call(cmd):
        block("call the state script only as "
              f"`{bs.script_cmd()} <status|setup|test|check|advance|report|init|new>`, without "
              "chaining it with other commands or importing it.")
    if re.search(r"record_user_event|\"approvals\"|approvals\[", cmd):
        block("approvals can only come from the user.")

    # 2. Protected state files (read-only access allowed).
    protected = re.search(r"\.bioinfo/(state\.json|state\.tmp|journal\.md|history)", cmd)
    if protected and not is_state_script_call(cmd):
        first = cmd.strip().split()[0] if cmd.strip() else ""
        writes = shell_targets(cmd) or SED_I_RE.search(cmd) or re.search(
            r"\b(rm|mv|cp|python3?|perl|ruby|node|truncate|dd)\b", cmd)
        if first not in READ_ONLY_CMDS or writes:
            block("the state files in `.bioinfo/` are read-only for Claude.")

    # 3. Never bypass git hooks.
    if re.search(r"--no-verify\b", cmd) or re.search(
            r"\bgit\s+commit\b[^;&|]*\s-[a-zA-Z]*n", cmd):
        block("`--no-verify` / `git commit -n` is forbidden: pre-commit checks must always run.")

    if state.get("paused"):
        return

    # 4. Shell writes to code, depending on the phase.
    for raw in shell_targets(cmd):
        check_target(root, state, resolve(root, event, raw), "shell command")

    # 5. Deleting approved tests.
    if phase >= 3 and re.search(r"\b(rm|git\s+rm)\b", cmd):
        try:
            toks = shlex.split(cmd)
        except ValueError:
            toks = cmd.split()
        for t in toks:
            p = resolve(root, event, t)
            if p.exists() and bs.classify(root, p) == "test":
                block(f"deleting an approved test (`{t}`) is forbidden. Explain to the user "
                      "why it would be wrong; the decision is theirs.")

    # 6. Commit: checks must be green and up to date.
    if re.search(r"\bgit\s+commit\b", cmd) and phase >= 3:
        info = bs.scan(root)
        code_mtime = max(info["tests_mtime"], info["sources_mtime"])
        key, label = ("last_test", "test") if phase == 3 else ("last_check", "check")
        run = state.get(key)
        if not run or run.get("exit") != 0 or not bs.run_fresh(run, code_mtime):
            block(f"commit refused: `{label}` must be green and more recent than the last "
                  f"code change. Run `{bs.script_cmd()} {label}` first.")


# --------------------------------------------------------------------------
# English keywords; French aliases kept for convenience.
APPROVE_RE = re.compile(r"^\s*(approved?|valid[ée]e?s?)\b", re.IGNORECASE)
OVERRIDE_RE = re.compile(r"^\s*(override|d[ée]rogation)\s*:\s*(.+)", re.IGNORECASE | re.DOTALL)
PAUSE_RE = re.compile(r"^\s*bioinfo\s+pause\b", re.IGNORECASE)
RESUME_RE = re.compile(r"^\s*bioinfo\s+(resume|reprise)\b", re.IGNORECASE)


def prompt(event: Dict[str, Any]) -> None:
    root = context(event)
    if root is None:
        return
    text = event.get("prompt", "") or ""
    msg = None
    if APPROVE_RE.match(text):
        msg = bs.record_user_event(root, "approve")
    elif OVERRIDE_RE.match(text):
        reason = OVERRIDE_RE.match(text).group(2).strip().splitlines()[0][:300]
        msg = bs.record_user_event(root, "override", reason)
    elif PAUSE_RE.match(text):
        msg = bs.record_user_event(root, "pause")
    elif RESUME_RE.match(text):
        msg = bs.record_user_event(root, "resume")
    out = []
    if msg:
        out.append(f"[bioinfo] {msg}")
    out.append(bs.status_text(root, short=True))
    out.append("Follow the `bioinfo` skill (coordinator) for this phase.")
    print("\n".join(out))


# --------------------------------------------------------------------------
def stop(event: Dict[str, Any]) -> None:
    if event.get("stop_hook_active"):
        return  # avoid loops: one reminder per turn
    root = context(event)
    if root is None:
        return
    state = bs.load_state(root)
    if state.get("paused"):
        return
    phase = int(state.get("phase", 0))
    info = bs.scan(root)
    code_mtime = max(info["tests_mtime"], info["sources_mtime"])
    if phase == 2 and state.get("red_run") and not bs.run_fresh(
            state["red_run"], info["tests_mtime"]):
        block(f"tests changed since the last RED run. Run `{bs.script_cmd()} test` and check "
              "they fail for the right reason before handing back to the user.")
    if phase >= 3:
        last = state.get("last_test")
        if code_mtime and (not last or not bs.run_fresh(last, code_mtime)):
            block(f"code was modified without re-running the tests. Run `{bs.script_cmd()} "
                  "test` and report the actual result before handing back. Never claim "
                  "“it works” without this evidence.")


def session(event: Dict[str, Any]) -> None:
    root = context(event)
    if root is None:
        return
    print(bs.status_text(root))
    print("Bioinfo mode is active in this project: load the `bioinfo` skill (coordinator) "
          "before any action and respect the current phase.")


def main() -> int:
    if len(sys.argv) < 2:
        return 0
    event = read_event()
    handler = {"pre-write": pre_write, "pre-bash": pre_bash, "prompt": prompt,
               "stop": stop, "session": session}.get(sys.argv[1])
    if handler is None:
        return 0
    try:
        handler(event)
    except SystemExit:
        raise
    except Exception as exc:  # a hook must never break the session
        sys.stderr.write(f"[bioinfo] internal hook error ({exc!r}) — action not blocked.\n")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
