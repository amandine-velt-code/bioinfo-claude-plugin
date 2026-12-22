#!/usr/bin/env python3
"""Claude Code hooks for bioinfo mode.

Usage (from hooks/hooks.json, through hooks/run-hook.sh):
    hooks.py pre-write | pre-bash | prompt | stop | session

Reads the hook event as JSON on stdin. Exit code 2 = action blocked, and the
stderr message is sent back to Claude. Outside a project in bioinfo mode, does
nothing. The guardrails protect against agent drift, not against deliberate
circumvention: the user always keeps control (pause, override).

`pre-bash` handles both the Bash and the PowerShell tools.
"""
from __future__ import annotations

import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bioinfo_state as bs  # noqa: E402

ALLOWED_STATE_SUBCMDS = {"status", "setup", "test", "check", "advance", "report", "init", "new",
                         "help", "doctor"}
READ_ONLY_CMDS = {
    "cat", "less", "more", "head", "tail", "jq", "grep", "rg", "wc", "ls", "diff", "git", "file",
    "stat", "type", "findstr",
    # PowerShell
    "get-content", "gc", "select-string", "sls", "get-item", "gi", "get-childitem", "gci",
    "dir", "test-path", "get-filehash", "measure-object", "format-hex",
}
WRITE_HINT_RE = re.compile(
    r"\b(rm|mv|cp|python[\d.]*|py|perl|ruby|node|truncate|dd|sed|tee|set-content|add-content|"
    r"out-file|remove-item|move-item|copy-item|new-item|clear-content|ri|del|sc|ac)\b",
    re.IGNORECASE)


def block(message: str) -> None:
    sys.stderr.write(f"[bioinfo] BLOCKED — {message}\n")
    sys.exit(2)


def read_event() -> Dict[str, Any]:
    """Decode stdin as UTF-8 whatever the console code page (cp1252 on Windows)."""
    try:
        raw = sys.stdin.buffer.read()
        return json.loads(raw.decode("utf-8-sig", errors="replace") or "{}")
    except (ValueError, OSError):
        return {}


def context(event: Dict[str, Any]) -> Optional[Path]:
    return bs.find_root(event.get("cwd"))


def resolve(root: Path, event: Dict[str, Any], raw: str) -> Path:
    p = Path(bs.native_path(raw)).expanduser()
    if not p.is_absolute():
        p = Path(event.get("cwd") or root) / p
    return p


# --------------------------------------------------------------------------
# Write targets
# --------------------------------------------------------------------------
def check_target(root: Path, state: Dict[str, Any], path: Path, via: str) -> None:
    """Block writing `path` if the current phase does not allow it."""
    kind = bs.classify(root, path)
    phase = int(state.get("phase", 0))
    rel = bs.display_path(root, path)
    if kind == "state":
        block(f"`{rel}` is managed only by the state script; do not modify it ({via}). "
              "Approvals come from the user.")
    if state.get("paused"):
        return
    check_input(root, state, path, via)
    if kind == "other":
        return
    if kind == "config" and phase != 0:
        block("`.bioinfo/config.json` (test/lint/type commands) can only be edited in phase 0. "
              "Weakening checks mid-task is forbidden; ask the user if a change is really "
              f"needed. To fix missing tools, run `{bs.script_cmd()} setup` instead.")
    if kind == "source" and phase < 3:
        block(f"phase {phase} ({bs.PHASES[phase]}): writing source code (`{rel}`) is forbidden "
              "until tests have been written, seen failing (RED) and approved. "
              f"Run `{bs.script_cmd()} status` to see the next step, and load the `bioinfo` "
              "skill. Recommend the quick compliant path (a short SPEC, a few small tests, "
              "then the code) and name the concrete risk the tests guard against (for "
              "example an off-by-one between coordinate conventions). Do not offer skipping "
              "as an option. "
              + ("Tell the user the light profile keeps the tests first: it only drops the "
                 "PLAN, the approval of the review and the HTML report. " if bs.is_light(state)
                 else "")
              + "If the user asks how to skip: only the user can, by typing `override: <reason>` "
              "(logged); never suggest removing .bioinfo/, the hooks or the plugin.")
    if kind == "test" and phase < 2:
        block(f"phase {phase} ({bs.PHASES[phase]}): tests are written in phase 2, after "
              "SPEC.md and PLAN.md are approved.")
    if kind == "bioinfo_doc" and path.name in {"SPEC.md", "PLAN.md"}:
        doc_phase = 0 if path.name == "SPEC.md" else 1
        if phase > doc_phase:
            bs.journal(root, f"{path.name} modified in phase {phase} (after its approval) — "
                       "tell the user and get it approved again.")


def check_input(root: Path, state: Dict[str, Any], path: Path, via: str) -> None:
    """Block modifying a locked input (SPEC section 3, fingerprinted at the approval)."""
    hit = bs.locked_input(root, state, path)
    if hit:
        block(f"`{hit}` is a locked input of the analysis (SPEC section 3, fingerprinted when "
              f"the user approved it): input data are read-only ({via}). Handle the problem in "
              "the code, or write a corrected copy under results/, and tell the user; only the "
              "user can accept a new version of an input.")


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
# Shell command analysis (heuristic: it targets drift, not deliberate evasion)
# --------------------------------------------------------------------------
HEREDOC_RE = re.compile(r"(<<-?\s*(['\"]?)(\w+)\2[^\n]*)\n.*?\n[ \t]*\3[ \t]*(?=\n|$)", re.DOTALL)
SEGMENT_SEP_RE = re.compile(r"\|\||&&|;|\||\n")
REDIRECT_RE = re.compile(
    r"(?<![<>&0-9-])(?:[12*]?>>?|&>)(?!&)\s*(\"[^\"]*\"|'[^']*'|[^\s;&|<>]+)")


def strip_heredocs(cmd: str) -> str:
    """Keep the line that opens a heredoc (it holds the redirection), drop its body."""
    return HEREDOC_RE.sub(lambda m: m.group(1), cmd)


def words(segment: str) -> List[str]:
    """Split like a shell, without treating backslashes as escapes (Windows paths)."""
    lex = shlex.shlex(segment, posix=True)
    lex.whitespace_split = True
    lex.escape = ""
    lex.commenters = ""
    try:
        return list(lex)
    except ValueError:
        return segment.split()


def segments(cmd: str) -> List[List[str]]:
    out = []
    for seg in SEGMENT_SEP_RE.split(strip_heredocs(cmd)):
        w = words(seg.strip())
        if w:
            out.append(w)
    return out


def _unquote(s: str) -> str:
    return s[1:-1] if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'" else s


def _base(s: str) -> str:
    return re.split(r"[\\/]", s.rstrip("/\\"))[-1]


def _join(d: str, name: str) -> str:
    return d.rstrip("/\\") + "/" + name


def _cmd_name(word: str) -> str:
    return _base(word).lower()


def _options_and_positionals(args: List[str], with_value: Iterable[str]) -> Tuple[Dict[str, str],
                                                                                 List[str]]:
    opts: Dict[str, str] = {}
    pos: List[str] = []
    with_value = set(with_value)
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("--") and "=" in a:
            k, v = a.split("=", 1)
            opts[k] = v
        elif a in with_value:
            opts[a] = args[i + 1] if i + 1 < len(args) else ""
            i += 1
        elif a.startswith("-") and a != "-":
            opts[a] = ""
        else:
            pos.append(a)
        i += 1
    return opts, pos


def _inplace_files(args: List[str], script_opts: Iterable[str]) -> List[str]:
    """Files edited in place by sed -i / perl -i: positionals minus the script."""
    script_opts = set(script_opts)
    files: List[str] = []
    script_given = False
    i = 0
    while i < len(args):
        a = args[i]
        if a in script_opts:
            script_given = True
            i += 2
            continue
        if a.startswith("-") and a != "-":
            i += 1
            continue
        if not script_given:
            script_given = True  # first positional is the script
        else:
            files.append(a)
        i += 1
    return files


def _copy_targets(pos: List[str], target_dir: Optional[str]) -> List[str]:
    if target_dir:
        return [_join(target_dir, _base(s)) for s in pos]
    if len(pos) < 2:
        return []
    dest, srcs = pos[-1], pos[:-1]
    out = [_join(dest, _base(s)) for s in srcs]
    if len(srcs) == 1 and not dest.endswith(("/", "\\")):
        out.append(dest)  # dest may be a file or an existing directory
    return out


def bash_writes(w: List[str]) -> List[str]:
    cmd, args = _cmd_name(w[0]), w[1:]
    if cmd in {"cp", "mv", "install", "ln"}:
        opts, pos = _options_and_positionals(
            args, {"-t", "--target-directory", "-S", "--suffix", "-m", "--mode", "-o", "-g",
                   "--owner", "--group"})
        tdir = opts.get("-t") or opts.get("--target-directory")
        return _copy_targets(pos, tdir)
    if cmd == "sort":
        out = []
        for i, a in enumerate(args):
            if a.startswith("--output="):
                out.append(a.split("=", 1)[1])
            elif a in {"-o", "--output"} and i + 1 < len(args):
                out.append(args[i + 1])
            elif re.match(r"^-o.+", a):
                out.append(a[2:])
        return out
    if cmd in {"touch", "tee", "truncate"}:
        return _options_and_positionals(args, {"-s", "--size", "-r", "-d"})[1]
    if cmd in {"sed", "gsed"} and any(re.match(r"^-[a-zA-Z]*i", a) or a.startswith("--in-place")
                                      for a in args):
        return _inplace_files(args, {"-e", "--expression", "-f", "--file"})
    if cmd == "perl" and any(re.match(r"^-[a-zA-Z]*i", a) for a in args):
        return _inplace_files(args, {"-e", "-E", "-M", "-I"})
    if cmd == "curl":
        out = []
        for i, a in enumerate(args):
            if a.startswith("--output="):
                out.append(a.split("=", 1)[1])
            elif (a == "--output" or re.match(r"^-[a-zA-Z]*o$", a)) and i + 1 < len(args):
                out.append(args[i + 1])
        return out
    if cmd == "wget":
        out = []
        for i, a in enumerate(args):
            if a.startswith("--output-document="):
                out.append(a.split("=", 1)[1])
            elif (a == "--output-document" or re.match(r"^-[a-zA-Z]*O$", a)) \
                    and i + 1 < len(args):
                out.append(args[i + 1])
        return out
    return []


def bash_removals(w: List[str]) -> List[str]:
    cmd, args = _cmd_name(w[0]), w[1:]
    if cmd == "git" and args[:1] == ["rm"]:
        cmd, args = "rm", args[1:]
    if cmd in {"rm", "unlink", "rmdir"}:
        return _options_and_positionals(args, set())[1]
    if cmd in COMPRESSORS:  # replace the file by its (de)compressed version, unless kept
        if any(a in {"-c", "--stdout", "--to-stdout", "-k", "--keep", "-t", "--test", "-l",
                     "--list"} or re.match(r"^-[a-zA-Z]*[cktl]", a) for a in args):
            return []
        return _options_and_positionals(args, {"-S", "--suffix", "-@", "--threads", "-p",
                                               "--processes", "-b", "-l"})[1]
    if cmd == "mv":
        opts, pos = _options_and_positionals(args, {"-t", "--target-directory", "-S"})
        return pos if (opts.get("-t") or opts.get("--target-directory")) else pos[:-1]
    return []


COMPRESSORS = {"gzip", "gunzip", "bgzip", "pigz", "unpigz", "bzip2", "bunzip2", "xz", "unxz",
               "lzma", "unlzma"}


PS_WRITE = {"set-content", "sc", "add-content", "ac", "out-file", "new-item", "ni",
            "clear-content", "clc", "tee-object", "tee"}
PS_COPY = {"copy-item", "cpi", "copy", "cp", "move-item", "mi", "move", "mv"}
PS_MOVE = {"move-item", "mi", "move", "mv"}
PS_REMOVE = {"remove-item", "ri", "rm", "del", "erase", "rd", "rmdir"}
PS_SWITCHES = {"-force", "-recurse", "-nonewline", "-append", "-passthru", "-whatif",
               "-confirm", "-noclobber", "-container", "-asbytestream"}
PS_PATH_PARAMS = ("-path", "-literalpath", "-filepath", "-pspath", "-lp")


def ps_params(args: List[str]) -> Tuple[Dict[str, Any], List[str]]:
    named: Dict[str, Any] = {}
    pos: List[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("-") and len(a) > 1 and not a[1].isdigit():
            key = a.lower().split(":", 1)[0]
            if ":" in a:
                named[key] = a.split(":", 1)[1]
            elif key in PS_SWITCHES or i + 1 >= len(args) or args[i + 1].startswith("-"):
                named[key] = True
            else:
                named[key] = args[i + 1]
                i += 1
        else:
            pos.append(a)
        i += 1
    return named, pos


def _ps_paths(named: Dict[str, Any], pos: List[str], all_positional: bool = False) -> List[str]:
    for k in PS_PATH_PARAMS:
        if isinstance(named.get(k), str):
            return [p for p in named[k].split(",") if p]
    if all_positional:
        return pos
    return pos[:1]


def ps_writes(w: List[str]) -> List[str]:
    cmd = w[0].lower()
    named, pos = ps_params(w[1:])
    if cmd in PS_WRITE:
        return _ps_paths(named, pos)
    if cmd in PS_COPY:
        srcs = _ps_paths(named, pos)
        rest = pos[1:] if not any(isinstance(named.get(k), str) for k in PS_PATH_PARAMS) else pos
        dest = named.get("-destination") if isinstance(named.get("-destination"), str) \
            else (rest[0] if rest else None)
        if not dest:
            return []
        return [dest] + [_join(dest, _base(s)) for s in srcs]
    return []


def ps_removals(w: List[str]) -> List[str]:
    cmd = w[0].lower()
    named, pos = ps_params(w[1:])
    if cmd in PS_REMOVE:
        return _ps_paths(named, pos, all_positional=True)
    if cmd in PS_MOVE:
        return _ps_paths(named, pos)
    return []


def shell_targets(cmd: str, powershell: bool = False) -> List[str]:
    """Paths a shell command is likely to write (redirections and known commands)."""
    body = strip_heredocs(cmd)
    targets = [_unquote(t) for t in REDIRECT_RE.findall(body)]
    for w in segments(cmd):
        targets += ps_writes(w) if powershell else bash_writes(w)
    return [t for t in targets
            if t and t.lower() not in {"/dev/null", "/dev/stderr", "/dev/stdout", "$null",
                                       "nul"}]


def shell_removals(cmd: str, powershell: bool = False) -> List[str]:
    out: List[str] = []
    for w in segments(cmd):
        out += ps_removals(w) if powershell else bash_removals(w)
    return out


# --------------------------------------------------------------------------
# Calls to the state script
# --------------------------------------------------------------------------
_ARG = r"""(?:"[^"`$]*"|'[^']*'|[^\s;&|`$<>'"]+)"""
STATE_CALL_RE = re.compile(
    r"""^\s*(?:cd\s+(?:"[^"]*"|'[^']*'|[^\s;&|]+)\s*(?:&&|;)\s*)?"""
    r"""(?:&\s*)?(?P<interp>"[^"]+"|'[^']+'|[^\s"';&|<>]+)"""
    r"""(?P<opts>(?:\s+-X\s+\S+|\s+-[A-Za-z]+)*)"""
    r"""\s+(?P<script>"[^"]*bioinfo_state\.py"|'[^']*bioinfo_state\.py'|[^\s"';&|<>]*"""
    r"""bioinfo_state\.py)"""
    r"""\s+(?P<sub>\w+)(?P<rest>.*)$""", re.DOTALL)
REST_RE = re.compile(
    rf"(?:\s+{_ARG})*(?:\s+2>&1)?"
    rf"(?:\s*\|\s*(?:tail|head|grep|cat|less|more|Select-Object|Out-String)(?:\s+{_ARG})*)?\s*",
    re.IGNORECASE)
INTERP_NAME_RE = re.compile(r"^(?:python[\d.]*|py)(?:\.exe)?$", re.IGNORECASE)
RUNS_PYTHON_RE = re.compile(
    r"""(?:^|[\s;&|(])&?\s*["']?[^\s"';&|<>]*?\b(?:python[\d.]*|py)(?:\.exe)?["']?(?=\s)""",
    re.IGNORECASE)


def is_state_script_call(cmd: str) -> bool:
    m = STATE_CALL_RE.match(cmd)
    if not m or m.group("sub") not in ALLOWED_STATE_SUBCMDS:
        return False
    if not INTERP_NAME_RE.match(_base(_unquote(m.group("interp")))):
        return False
    return REST_RE.fullmatch(m.group("rest")) is not None



# --------------------------------------------------------------------------
# System-wide installs (the project must record its tools and their versions)
# --------------------------------------------------------------------------
SYSTEM_PKG_MANAGERS = {"apt", "apt-get", "aptitude", "dnf", "yum", "zypper", "brew", "port",
                       "snap", "choco", "winget", "scoop"}
CONDA_LIKE = {"conda", "mamba", "micromamba"}
PIP_RE = re.compile(r"^pip[\d.]*(?:\.exe)?$")
PY_RE = re.compile(r"^(?:python[\d.]*|py)(?:\.exe)?$")
SUDO_OPTS_WITH_VALUE = {"-u", "-g", "-h", "-p", "-C", "-T", "-r", "-t", "-U"}


def _in_project_env(word: str) -> bool:
    """Interpreter or pip of the project .venv (relative path, or one inside .venv)."""
    w = word.replace("\\", "/")
    return ".venv/" in w or w.startswith("venv/")


def _local_prefix(value: str) -> bool:
    v = value.replace("\\", "/")
    return bool(v) and not v.startswith(("/", "~", "$")) and not re.match(r"^[A-Za-z]:", v) \
        and ".." not in v.split("/")


def global_install(w: List[str]) -> bool:
    """True if this command segment installs software outside the project."""
    while w and _cmd_name(w[0]) in {"sudo", "doas"}:
        rest = w[1:]
        while rest and rest[0].startswith("-"):
            rest = rest[2:] if rest[0] in SUDO_OPTS_WITH_VALUE else rest[1:]
        w = rest
    if not w:
        return False
    name, args = _cmd_name(w[0]), [a for a in w[1:]]
    sub = next((a for a in args if not a.startswith("-")), "")
    if name in SYSTEM_PKG_MANAGERS:
        return sub in {"install", "reinstall"}
    if name == "pacman":
        return any(re.match(r"^-S[a-z]*$", a) for a in args)
    if name == "apk":
        return sub == "add"
    if name in CONDA_LIKE:
        if sub == "env":
            subs = [a for a in args if not a.startswith("-")]
            sub = subs[1] if len(subs) > 1 else ""
        if sub not in {"install", "create", "update"}:
            return False
        opts = _options_and_positionals(args, {"-p", "--prefix", "-n", "--name", "-c",
                                               "--channel", "-f", "--file"})[0]
        prefix = opts.get("-p") or opts.get("--prefix") or ""
        return not _local_prefix(prefix)
    if name == "pipx":
        return sub == "install"
    if name == "uv":
        if args[:2] == ["tool", "install"]:
            return True
        return args[:2] == ["pip", "install"] and "--system" in args
    if PIP_RE.match(name) or (PY_RE.match(name) and args[:2] == ["-m", "pip"]):
        rest = args[2:] if not PIP_RE.match(name) else args
        if not rest or rest[0] != "install":
            return False
        return not _in_project_env(w[0]) or "--user" in rest \
            or "--break-system-packages" in rest
    return False

# --------------------------------------------------------------------------
def contains_tests(root: Path, path: Path, limit: int = 5000) -> Optional[Path]:
    """`path` if it is a test file, or the first test file below it if it is a directory."""
    if bs.classify(root, path) == "test" and path.is_file():
        return path
    if path.is_dir():
        for i, f in enumerate(path.rglob("*")):
            if i > limit:
                break
            if f.is_file() and bs.classify(root, f) == "test":
                return f
    return None


def pre_bash(event: Dict[str, Any]) -> None:
    root = context(event)
    if root is None:
        return
    cmd = (event.get("tool_input") or {}).get("command", "") or ""
    powershell = event.get("tool_name") == "PowerShell"
    state = bs.load_state(root)
    phase = int(state.get("phase", 0))
    norm = cmd.replace("\\", "/")

    # 1. The state script is only run through its public subcommands.
    if "bioinfo_state" in cmd and not is_state_script_call(cmd) and (
            RUNS_PYTHON_RE.search(cmd) or re.search(r"\bimport\b|runpy|exec\(", cmd)):
        block("run the state script only as "
              f"`{bs.script_cmd()} <status|setup|test|check|advance|report|init|new>` "
              "(optionally followed by `2>&1 | tail -n 50`), without chaining other commands "
              "or importing it.")
    if "record_user_event" in cmd or "record_review" in cmd:
        block("approvals can only come from the user.")

    # 2. Protected state files (read-only access allowed).
    if re.search(r"\.bioinfo/(state\.json|state\.tmp|journal\.md|history)", norm) \
            and not is_state_script_call(cmd):
        first = segments(cmd)[0][0] if segments(cmd) else ""
        if _cmd_name(first) not in READ_ONLY_CMDS or shell_targets(cmd, powershell) \
                or WRITE_HINT_RE.search(cmd):
            block("the state files in `.bioinfo/` are read-only for Claude.")

    # 3. Never bypass git hooks.
    if re.search(r"--no-verify\b", cmd) or re.search(
            r"\bgit\s+commit\b[^;&|\n]*\s-[a-zA-Z]*n\b", cmd):
        block("`--no-verify` / `git commit -n` is forbidden: pre-commit checks must always run.")

    targets = shell_targets(cmd, powershell)
    for raw in targets:  # state files are protected even when paused
        if bs.classify(root, resolve(root, event, raw)) == "state":
            check_target(root, state, resolve(root, event, raw), "shell command")

    if state.get("paused"):
        return

    # 4. No system-wide install: tools go in the project, with their versions recorded.
    for w in segments(cmd):
        if global_install(w):
            block(f"system-wide install refused (`{' '.join(w)}`): the project must record its "
                  "tools and their versions to be reproducible. Command-line tools (samtools, "
                  f"bedtools...): `{bs.script_cmd()} setup --tools samtools=1.21` (pixi, "
                  "conda-forge and bioconda, locked in pixi.lock). Python packages: "
                  f"`{bs.script_cmd()} setup` or `uv add --dev <package>` (project .venv). "
                  "Tell the user why: with a system install the tool's version would not be "
                  "recorded, so nobody could reproduce the analysis. Recommend the project "
                  "install; only if the user insists do they run a system install themselves.")

    # 5. Shell writes to code, depending on the phase, and to locked inputs.
    for raw in targets:
        check_target(root, state, resolve(root, event, raw), "shell command")
    for raw in shell_removals(cmd, powershell):
        check_input(root, state, resolve(root, event, raw), "shell command")

    # 6. Deleting or moving away approved tests.
    if phase >= 3:
        for raw in shell_removals(cmd, powershell):
            hit = contains_tests(root, resolve(root, event, raw))
            if hit is not None:
                block(f"deleting or moving an approved test (`{bs.display_path(root, hit)}`) is "
                      "forbidden. Explain to the user why it would be wrong; the decision is "
                      "theirs.")

    # 7. Commit: checks must be green and up to date.
    if re.search(r"\bgit\s+commit\b", cmd) and phase >= 3:
        key, label = ("last_test", "test") if phase == 3 else ("last_check", "check")
        if not bs.run_is_current(root, state, key):
            block(f"commit refused: `{label}` must be green and more recent than the last "
                  f"code change. Run `{bs.script_cmd()} {label}` first.")


# --------------------------------------------------------------------------
# User keywords. English; French aliases kept for convenience.
APPROVE_RE = re.compile(r"^\s*(approved|valid[ée]e?s?)(?![\w?])(?!\s*\?)", re.IGNORECASE)
NEAR_APPROVE_RE = re.compile(r"^\s*(approve[ds]?|valid[ée]e?s?|valider)\b", re.IGNORECASE)
OVERRIDE_RE = re.compile(r"^\s*(override|d[ée]rogation)\s*:\s*(.+)", re.IGNORECASE | re.DOTALL)
PAUSE_RE = re.compile(r"^\s*bioinfo\s+pause\b", re.IGNORECASE)
RESUME_RE = re.compile(r"^\s*bioinfo\s+(resume|reprise)\b", re.IGNORECASE)
LIGHT_RE = re.compile(r"^\s*bioinfo\s+(light|l[ée]ger)\b", re.IGNORECASE)
FULL_RE = re.compile(r"^\s*bioinfo\s+(full|complet)\b", re.IGNORECASE)


def prompt(event: Dict[str, Any]) -> None:
    root = context(event)
    if root is None:
        return
    text = event.get("prompt", "") or ""
    msg = None
    try:
        if APPROVE_RE.match(text):
            msg = bs.record_user_event(root, "approve")
        elif OVERRIDE_RE.match(text):
            reason = OVERRIDE_RE.match(text).group(2).strip().splitlines()[0][:300]
            msg = bs.record_user_event(root, "override", reason)
        elif PAUSE_RE.match(text):
            msg = bs.record_user_event(root, "pause")
        elif RESUME_RE.match(text):
            msg = bs.record_user_event(root, "resume")
        elif LIGHT_RE.match(text):
            msg = bs.record_user_event(root, "light")
        elif FULL_RE.match(text):
            msg = bs.record_user_event(root, "full")
    except bs.StateWriteError as e:
        msg = (f"Your keyword could not be saved ({e}): nothing was recorded. Close what may "
               "lock .bioinfo/ (or make it writable) and send it again.")
    if msg is None and NEAR_APPROVE_RE.match(text):
        msg = ("Not recorded as an approval: to approve, start your message with the word "
               "“approved” (not a question).")
    ctx = []
    if msg:
        ctx.append(f"[bioinfo] {msg}")
    ctx.append(bs.status_text(root, short=True))
    ctx.append("Follow the `bioinfo` skill (coordinator) for this phase.")
    out: Dict[str, Any] = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                  "additionalContext": "\n".join(ctx)}}
    if msg:
        out["systemMessage"] = f"[bioinfo] {msg}"
    print(json.dumps(out, ensure_ascii=False))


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
    if phase == 2 and state.get("red_run") and not bs.run_is_current(root, state, "red_run",
                                                                       tests_only=True):
        block(f"tests changed since the last RED run. Run `{bs.script_cmd()} test` and check "
              "they fail for the right reason before handing back to the user.")
    if phase >= 3 and bs.has_code(root) and not bs.run_is_current(root, state, "last_test",
                                                                  any_exit=True):
        block(f"code was modified without re-running the tests. Run `{bs.script_cmd()} "
              "test` and report the actual result before handing back. Never claim "
              "“it works” without this evidence.")


def subagent_stop(event: Dict[str, Any]) -> None:
    """Record a review completed by one of the plugin's reviewer agents (phase 5)."""
    root = context(event)
    if root is None:
        return
    agent = str(event.get("agent_type") or "").split(":")[-1]
    message = event.get("last_assistant_message")
    if agent in bs.REVIEW_AGENTS and isinstance(message, str) and message.strip():
        bs.record_review(root, agent)


def session(event: Dict[str, Any]) -> None:
    root = context(event)
    if root is None:
        return
    print(bs.status_text(root))
    try:
        missing = bs.missing_needed_tools(root)
    except Exception:  # never break a session start
        missing = []
    if missing:
        print("[bioinfo] Tools this project needs are missing: " + ", ".join(missing)
              + ". Tell the user to run /bioinfo:doctor (it says how to install them).")
    print("Bioinfo mode is active in this project: load the `bioinfo` skill (coordinator) "
          "before any action and respect the current phase.")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    if len(sys.argv) < 2:
        return 0
    event = read_event()
    handler = {"pre-write": pre_write, "pre-bash": pre_bash, "prompt": prompt,
               "stop": stop, "session": session,
               "subagent-stop": subagent_stop}.get(sys.argv[1])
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
