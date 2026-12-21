#!/usr/bin/env python3
"""State engine for bioinfo mode.

Bioinfo mode is active in a project as soon as it contains `.bioinfo/state.json`.
This script manages phases, gates, recorded test/check runs and the project
toolchain setup.

Commands (run from the project root):
    init "<task>"     activate bioinfo mode and create .bioinfo/
    setup             create/complete the project environment with uv
                      (pytest, ruff, mypy, hypothesis, pandera, pydantic) and
                      point .bioinfo/config.json at it
    new "<task>"      archive the finished (or abandoned by override) task and start a new one
    status            show the current phase and what is missing to move on
    test              run the test commands and record the result
    check             run tests + lint + type checks + doc coverage and record the result
    advance           move to the next phase if the gate is passed
    report            build the self-contained HTML analysis report in reports/

User approvals, overrides and pauses are NOT available from the command line:
only the UserPromptSubmit hook records them, from what the user types.

Freshness is decided by content fingerprints (sha256), not by file times: an
approval freezes the exact content of the approved document or of the whole
test surface (test code, test data, snapshots, test configuration), and a run
is current only while the code it ran on is unchanged.

Standard library only (Python >= 3.9).
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docs_check  # noqa: E402
import report_html  # noqa: E402

STATE_VERSION = 2
STATE_DIR = ".bioinfo"
STATE_FILE = "state.json"
CONFIG_FILE = "config.json"
JOURNAL_FILE = "journal.md"
PLACEHOLDER = "TO FILL IN"

PHASES = [
    "Scoping (SPEC.md)",
    "Plan (PLAN.md)",
    "Tests first (RED)",
    "Implementation (GREEN)",
    "Full verification",
    "Scientific review (REVIEW.md)",
    "Reproducibility and delivery (REPRO.md)",
    "Done",
]
DONE = len(PHASES) - 1
APPROVED_DOC = {0: "SPEC.md", 1: "PLAN.md", 5: "REVIEW.md"}
REPORT_INPUTS = ("REPORT.md", "DECISIONS.md", "REVIEW.md", "REPRO.md")

PY_DEV_TOOLS = ["pytest", "hypothesis", "ruff", "mypy", "pandera", "pydantic"]
PROJECT_PYTHON = "3.12"  # default for a new project .venv when the project pins nothing

R_TEST_CMD = "Rscript -e \"testthat::test_dir('tests/testthat', stop_on_failure = TRUE)\""
R_LINT_CMD = "Rscript -e \"quit(status = length(lintr::lint_dir('R')) > 0)\""

CODE_EXT = {
    ".py", ".pyx", ".r", ".rmd", ".qmd", ".nf", ".smk", ".sh", ".bash",
    ".pl", ".rs", ".c", ".cpp", ".h", ".jl", ".sql", ".awk", ".ipynb",
}
CODE_NAMES = {"snakefile", "makefile"}
DEFAULT_IGNORE_DIRS = {
    ".git", STATE_DIR, "work", "results", ".nextflow", "node_modules", ".venv",
    "venv", "env", "__pycache__", ".snakemake", "renv", ".mypy_cache",
    ".ruff_cache", ".pytest_cache", "site-packages", "build", "dist", ".tox",
    ".nf-test", "data", "raw", "output", "outputs",
}
CACHE_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".hypothesis",
              ".nf-test", ".Rproj.user"}
TEST_DIR_NAMES = {"tests", "test", "testthat", "testdata", "fixtures"}
# Files at the project root that configure how tests run: part of the approved tests.
TEST_CONFIG_FILES = ("pytest.ini", "tox.ini", "setup.cfg", "nf-test.config")
PYPROJECT_TEST_KEY = "pyproject.toml [tool.pytest]"
BIG_FILE = 5 * 1024 * 1024  # above: fingerprint by size + mtime instead of content


# --------------------------------------------------------------------------
# Utilities
# --------------------------------------------------------------------------
def now_iso() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def iso_to_ts(value: Optional[str]) -> float:
    if not value:
        return 0.0
    try:
        return _dt.datetime.fromisoformat(value).timestamp()
    except ValueError:
        return 0.0


def native_path(raw: str) -> str:
    """Git Bash `/c/Users/x` -> `C:/Users/x` on Windows; backslashes -> `/` elsewhere."""
    raw = raw.strip()
    if os.name == "nt":
        m = re.match(r"^/([a-zA-Z])(/.*)?$", raw)
        if m:
            raw = m.group(1).upper() + ":" + (m.group(2) or "/")
        return raw
    return raw.replace("\\", "/")


def find_root(start: Optional[str] = None) -> Optional[Path]:
    """Root of the project in bioinfo mode (directory holding .bioinfo/state.json)."""
    candidates: List[Path] = []
    env_dir = os.environ.get("CLAUDE_PROJECT_DIR")
    if start:
        candidates.append(Path(native_path(start)))
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.append(Path.cwd())
    for cand in candidates:
        try:
            cand = cand.resolve()
        except OSError:
            continue
        for d in [cand, *cand.parents]:
            if (d / STATE_DIR / STATE_FILE).is_file():
                return d
    return None


def state_path(root: Path) -> Path:
    return root / STATE_DIR / STATE_FILE


def load_state(root: Path) -> Dict[str, Any]:
    with open(state_path(root), encoding="utf-8") as fh:
        state = json.load(fh)
    if int(state.get("version", 1)) < STATE_VERSION:
        state = migrate_v1(root, state)
        save_state(root, state)
        journal(root, "State migrated from version 1 to version 2 (content fingerprints); "
                      "approvals and runs that were still valid were kept.")
    return state


class StateWriteError(Exception):
    """A file in .bioinfo/ could not be written (read-only file system, permissions...)."""

    def __init__(self, path: Path, error: OSError) -> None:
        super().__init__(f"{path}: {error.strerror or error}")
        self.path = path
        self.error = error


def save_state(root: Path, state: Dict[str, Any]) -> None:
    path = state_path(root)
    tmp = path.with_suffix(".tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(state, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except OSError as e:
        raise StateWriteError(tmp, e) from e


def load_config(root: Path) -> Dict[str, Any]:
    path = root / STATE_DIR / CONFIG_FILE
    if path.is_file():
        try:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def save_config(root: Path, cfg: Dict[str, Any]) -> None:
    path = root / STATE_DIR / CONFIG_FILE
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(cfg, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
    except OSError as e:
        raise StateWriteError(path, e) from e


def journal(root: Path, message: str) -> None:
    path = root / STATE_DIR / JOURNAL_FILE
    try:
        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(f"- {now_iso()} — {message}\n")
    except OSError as e:
        raise StateWriteError(path, e) from e


def plugin_root() -> Path:
    # skills/bioinfo/scripts/bioinfo_state.py -> plugin root
    return Path(__file__).resolve().parents[3]


def script_cmd() -> str:
    """The exact command Claude should use: this interpreter, in UTF-8 mode."""
    exe = Path(sys.executable).as_posix()
    return f'"{exe}" -X utf8 "{Path(__file__).resolve().as_posix()}"'


def display_path(root: Path, path: Path) -> str:
    parts = rel_parts(root, path)
    return "/".join(parts) if parts is not None else str(path)


# --------------------------------------------------------------------------
# File classification
# --------------------------------------------------------------------------
def rel_parts(root: Path, path: Path) -> Optional[Tuple[str, ...]]:
    """Path parts relative to the project root, or None if outside the project."""
    path = Path(native_path(str(path)))
    try:
        return path.resolve().relative_to(root.resolve()).parts
    except (ValueError, OSError):
        return None


def is_code_file(path: Path) -> bool:
    name = path.name.lower()
    if name in CODE_NAMES or name.endswith(".nf.test"):
        return True
    return path.suffix.lower() in CODE_EXT


def _is_test_parts(parts: Tuple[str, ...]) -> bool:
    name = parts[-1].lower()
    if name.startswith(("test_", "test-")):
        return True
    if name.endswith(("_test.py", "_test.r", ".nf.test", ".test.nf")):
        return True
    if name in {"conftest.py", "setup.r", "helper.r"}:
        return True
    return any(p.lower() in TEST_DIR_NAMES for p in parts[:-1])


def is_test_file(root: Path, path: Path) -> bool:
    parts = rel_parts(root, path)
    return bool(parts) and _is_test_parts(parts)  # type: ignore[arg-type]


def classify(root: Path, path: Path) -> str:
    """Return 'state', 'config', 'bioinfo_doc', 'test', 'source' or 'other'.
    Files outside the project are 'other': they are not the project's code."""
    parts = rel_parts(root, path)
    if not parts:
        return "other"
    if parts[0] == STATE_DIR:
        if len(parts) == 2 and parts[1] in (STATE_FILE, "state.tmp", JOURNAL_FILE):
            return "state"
        if len(parts) == 2 and parts[1] == CONFIG_FILE:
            return "config"
        if len(parts) >= 2 and parts[1] == "history":
            return "state"
        return "bioinfo_doc"
    if parts[0] in {".venv", "venv"}:
        return "other"
    if _is_test_parts(parts):
        return "test"
    if is_code_file(Path(parts[-1])):
        return "source"
    return "other"


def iter_tracked(root: Path, ignore_dirs: Iterable[str]) -> Iterable[Path]:
    ignore = set(DEFAULT_IGNORE_DIRS) | set(ignore_dirs)
    for dirpath, dirnames, filenames in os.walk(root):
        rel = [p.lower() for p in Path(dirpath).relative_to(root).parts]
        in_tests = any(p in TEST_DIR_NAMES for p in rel)

        def keep(d: str) -> bool:
            if d in CACHE_DIRS:
                return False
            if in_tests and not d.startswith("."):
                return True  # everything under tests/ (including tests/data) is tracked
            return d not in ignore and not d.startswith(".")

        dirnames[:] = [d for d in dirnames if keep(d)]
        for f in filenames:
            if f.endswith((".pyc", ".pyo", ".Rhistory")) or f in {".DS_Store", ".RData"}:
                continue
            yield Path(dirpath) / f


def scan(root: Path) -> Dict[str, Any]:
    cfg = load_config(root)
    tests: List[Path] = []
    sources: List[Path] = []
    for p in iter_tracked(root, cfg.get("ignore_dirs", [])):
        kind = classify(root, p)
        if kind == "test":
            tests.append(p)  # test code and test data both belong to the test surface
        elif kind == "source":
            sources.append(p)

    def newest(paths: List[Path]) -> float:
        best = 0.0
        for p in paths:
            try:
                best = max(best, p.stat().st_mtime)
            except OSError:
                pass
        return best

    return {
        "n_test_files": len([p for p in tests if is_code_file(p)]),
        "n_source_files": len(sources),
        "tests_mtime": newest(tests),
        "sources_mtime": newest(sources),
        "test_files": [p for p in tests if is_code_file(p)],
        "test_all": tests,
        "source_files": sources,
    }


def has_code(root: Path) -> bool:
    info = scan(root)
    return bool(info["test_all"] or info["source_files"])


# --------------------------------------------------------------------------
# Content fingerprints
# --------------------------------------------------------------------------
def file_digest(path: Path) -> str:
    try:
        st = path.stat()
        if st.st_size > BIG_FILE:
            return f"size={st.st_size};mtime_ns={st.st_mtime_ns}"
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return "unreadable"


def _rel(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def pyproject_test_section(root: Path) -> Optional[str]:
    pp = root / "pyproject.toml"
    if not pp.is_file():
        return None
    lines, keep = [], False
    for line in pp.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.lstrip().startswith("["):
            keep = line.strip().startswith(("[tool.pytest", "[[tool.pytest"))
        if keep:
            lines.append(line.rstrip())
    return "\n".join(lines).strip() or None


def test_surface(root: Path, info: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """Everything that decides what the tests check: test code, test data, snapshots,
    and the test configuration. Maps a project-relative name to a content digest."""
    info = info or scan(root)
    surface = {_rel(root, p): file_digest(p) for p in info["test_all"]}
    for name in TEST_CONFIG_FILES:
        p = root / name
        if p.is_file():
            surface[name] = file_digest(p)
    section = pyproject_test_section(root)
    if section:
        surface[PYPROJECT_TEST_KEY] = hashlib.sha256(section.encode("utf-8")).hexdigest()
    return surface


def fingerprint(mapping: Dict[str, str]) -> str:
    h = hashlib.sha256()
    for k in sorted(mapping):
        h.update(f"{k}\0{mapping[k]}\n".encode("utf-8"))
    return h.hexdigest()


def code_fingerprints(root: Path) -> Tuple[str, str]:
    """(tests fingerprint, tests + sources fingerprint)."""
    info = scan(root)
    tests = test_surface(root, info)
    sources = {_rel(root, p): file_digest(p) for p in info["source_files"]}
    return fingerprint(tests), fingerprint({**tests, **{"src:" + k: v
                                                        for k, v in sources.items()}})


def doc_digest(root: Path, name: str) -> Optional[str]:
    p = doc_path(root, name)
    return file_digest(p) if p.is_file() else None


def surface_diff(approved: Optional[Dict[str, str]], current: Dict[str, str]) -> List[str]:
    approved = approved or {}
    out = [f"{k} (modified)" for k in sorted(current) if k in approved and approved[k] != current[k]]
    out += [f"{k} (removed)" for k in sorted(approved) if k not in current]
    out += [f"{k} (added)" for k in sorted(current) if k not in approved]
    return out


def report_fingerprint(root: Path, code_fp: str) -> str:
    docs = {n: doc_digest(root, n) or "-" for n in REPORT_INPUTS}
    return fingerprint({**docs, "code": code_fp})


def run_is_current(root: Path, state: Dict[str, Any], key: str, tests_only: bool = False,
                   any_exit: bool = False) -> bool:
    """True if the recorded run `key` exists, is green (unless any_exit, or for red_run),
    and ran on exactly the current code (or the current tests, with tests_only)."""
    run = state.get(key)
    if not run:
        return False
    if key != "red_run" and not any_exit and run.get("exit") != 0:
        return False
    tests_fp, code_fp = code_fingerprints(root)
    if tests_only:
        return run.get("tests_fingerprint") == tests_fp
    return run.get("fingerprint") == code_fp


# --------------------------------------------------------------------------
# Configuration detection
# --------------------------------------------------------------------------
def venv_bin(root: Path) -> Path:
    return root / ".venv" / ("Scripts" if os.name == "nt" else "bin")


def venv_exe(root: Path, name: str) -> Path:
    return venv_bin(root) / (name + (".exe" if os.name == "nt" else ""))


def detect_languages(root: Path) -> List[str]:
    has = lambda *names: any((root / n).exists() for n in names)  # noqa: E731
    py = has("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt") or any(
        root.glob("*.py")) or (root / "src").is_dir()
    r = has("DESCRIPTION", "renv.lock") or any(root.glob("*.R")) or (
        root / "tests" / "testthat").is_dir()
    nf = has("main.nf", "nextflow.config")
    langs = []
    if py or not (r or nf):
        langs.append("python")
    if r:
        langs.append("r")
    if nf:
        langs.append("nextflow")
    return langs


def python_cmds(root: Path) -> Dict[str, List[str]]:
    """Commands valid in the platform shell used by `test`/`check` (sh, or cmd.exe on
    Windows): native separators, no single quotes."""
    if venv_exe(root, "python").exists():
        def tool(name: str) -> str:
            return os.path.relpath(venv_exe(root, name), root)
        py, ruff, mypy = tool("python"), tool("ruff"), tool("mypy")
    else:
        py = "python" if os.name == "nt" else "python3"
        ruff, mypy = "ruff", "mypy"
    target = "src" if (root / "src").is_dir() else "."
    return {
        "test_cmds": [f"{py} -m pytest -q"],
        "lint_cmds": [f"{ruff} check ."],
        "type_cmds": [f"{mypy} {target}"],
    }


def detect_config(root: Path) -> Dict[str, Any]:
    langs = detect_languages(root)
    cfg: Dict[str, Any] = {"languages": langs, "test_cmds": [], "lint_cmds": [], "type_cmds": []}
    if "python" in langs:
        for k, v in python_cmds(root).items():
            cfg[k] += v
    if "r" in langs:
        cfg["test_cmds"].append(R_TEST_CMD)
        cfg["lint_cmds"].append(R_LINT_CMD)
    if "nextflow" in langs:
        cfg["test_cmds"].append("nf-test test")
        cfg["lint_cmds"].append("nextflow lint .")
    cfg.update({
        "docs": {"dev_dir": "docs/dev", "required": True},
        "ignore_dirs": [],
        "timeout_s": 1800,
        "_note": ("Claude may edit this file only in phase 0 (scoping). Any empty or "
                  "neutralised command must be justified in SPEC.md and approved."),
    })
    return cfg


# --------------------------------------------------------------------------
# Gates
# --------------------------------------------------------------------------
def doc_path(root: Path, name: str) -> Path:
    return root / STATE_DIR / name


def doc_approved(root: Path, state: Dict[str, Any], phase: int, name: str) -> bool:
    entry = state.get("approvals", {}).get(str(phase))
    return isinstance(entry, dict) and entry.get("docs", {}).get(name) == doc_digest(root, name)


def tests_changes(root: Path, state: Dict[str, Any],
                  surface: Optional[Dict[str, str]] = None) -> List[str]:
    approved = (state.get("tests_approved") or {}).get("manifest")
    return surface_diff(approved, surface if surface is not None else test_surface(root))


def gate_problems(root: Path, state: Dict[str, Any]) -> List[str]:
    """What is missing to leave the current phase (empty list = gate passed)."""
    phase = int(state.get("phase", 0))
    problems: List[str] = []
    info = scan(root)

    def need_doc(name: str) -> Optional[Path]:
        p = doc_path(root, name)
        if not p.is_file() or p.stat().st_size < 200:
            problems.append(f"`.bioinfo/{name}` is missing or too short.")
            return None
        visible = re.sub(r"<!--.*?-->", "", p.read_text(encoding="utf-8", errors="replace"),
                         flags=re.DOTALL)
        if PLACEHOLDER in visible:
            problems.append(f"`.bioinfo/{name}` still contains “{PLACEHOLDER}”.")
        return p

    def need_doc_approval(name: str, what: str) -> None:
        if not doc_approved(root, state, phase, name):
            problems.append(
                f"User approval missing for {what} as it is now (the user must send a message "
                "starting with “approved” after its last edit).")

    def need_tests_approval() -> None:
        changes = tests_changes(root, state)
        if not state.get("tests_approved"):
            listed = ", ".join(c.rsplit(" (", 1)[0] for c in changes[:10]) or "none yet"
            problems.append("User approval missing for the tests (the user must send a "
                            f"message starting with “approved” after seeing them): {listed}.")
        elif changes:
            problems.append(
                "Tests changed since the user approved them: show the diff to the user and get "
                "a new “approved”. Changes: " + ", ".join(changes) + ".")

    def need_run(key: str, label: str) -> None:
        run = state.get(key)
        if not run or run.get("exit") != 0:
            problems.append(f"`{label}` is not green: run `{label}` until it passes.")
        elif not run_is_current(root, state, key):
            problems.append(f"Code changed since the last green `{label}`: run it again.")

    if phase in APPROVED_DOC:
        what = {0: "the specification", 1: "the plan", 5: "the scientific review"}[phase]
        if need_doc(APPROVED_DOC[phase]):
            need_doc_approval(APPROVED_DOC[phase], what)
    if phase == 2:
        if info["n_test_files"] == 0:
            problems.append("No test file found.")
        red = state.get("red_run")
        if not red:
            problems.append("No RED run recorded: run `test` and confirm the failure.")
        elif not run_is_current(root, state, "red_run", tests_only=True):
            problems.append("Tests changed since the last RED run: run `test` again.")
        need_tests_approval()
    elif phase == 3:
        need_run("last_test", "test")
    elif phase in (4, 6):
        need_run("last_check", "check")
    if phase >= 3:
        need_tests_approval()
    if phase == 5:
        dec = doc_path(root, "DECISIONS.md")
        dec_text = re.sub(r"<!--.*?-->", "", dec.read_text(encoding="utf-8", errors="replace"),
                          flags=re.DOTALL) if dec.is_file() else ""
        if not re.search(r"^###\s+D\d+", dec_text, re.MULTILINE):
            problems.append("`.bioinfo/DECISIONS.md` has no recorded decision (### D1 …).")
    if phase == 6:
        need_doc("REPRO.md")
        if need_doc("REPORT.md"):
            rep = state.get("report")
            if not rep or not (root / rep.get("path", "")).is_file():
                problems.append("HTML report not generated: run `report`.")
            elif rep.get("fingerprint") != report_fingerprint(root, code_fingerprints(root)[1]):
                problems.append("The HTML report is older than REPORT.md, the other "
                                ".bioinfo documents or the code: run `report` again.")
    return problems


# --------------------------------------------------------------------------
# Migration from state version 1 (file times) to version 2 (content fingerprints)
# --------------------------------------------------------------------------
def migrate_v1(root: Path, old: Dict[str, Any]) -> Dict[str, Any]:
    """Apply the version 1 time-based rules one last time, keep what they still accepted,
    and record it as content fingerprints."""
    info = scan(root)
    tests_mtime = info["tests_mtime"]
    code_mtime = max(tests_mtime, info["sources_mtime"])
    tests_fp, code_fp = code_fingerprints(root)
    surface = test_surface(root, info)
    state = dict(old)
    state["version"] = STATE_VERSION

    approvals: Dict[str, Any] = {}
    test_approval_ts = 0.0
    for k, t in (old.get("approvals") or {}).items():
        if isinstance(t, dict):
            approvals[k] = t
            continue
        ts = iso_to_ts(t)
        entry: Dict[str, Any] = {"time": t, "docs": {}}
        name = APPROVED_DOC.get(int(k))
        if name and doc_path(root, name).is_file() and \
                doc_path(root, name).stat().st_mtime <= ts + 1:
            entry["docs"][name] = doc_digest(root, name)
        if int(k) >= 2:
            test_approval_ts = max(test_approval_ts, ts)
        approvals[k] = entry
    state["approvals"] = approvals
    if test_approval_ts and tests_mtime <= test_approval_ts + 1:
        state["tests_approved"] = {"time": _dt.datetime.fromtimestamp(test_approval_ts)
                                   .astimezone().isoformat(timespec="seconds"),
                                   "manifest": surface}
    else:
        state["tests_approved"] = None

    for key, mtime in (("red_run", tests_mtime), ("last_test", code_mtime),
                       ("last_check", code_mtime)):
        run = old.get(key)
        if run:
            fresh = iso_to_ts(run.get("time")) + 1 >= mtime
            run = dict(run, fingerprint=code_fp if fresh else None,
                       tests_fingerprint=tests_fp if fresh else None)
        state[key] = run
    rep = old.get("report")
    if rep:
        path = Path(rep.get("path", ""))
        rel = path.relative_to(root).as_posix() if path.is_absolute() and \
            str(path).startswith(str(root)) else str(path)
        newest_doc = max((doc_path(root, n).stat().st_mtime for n in REPORT_INPUTS
                          if doc_path(root, n).is_file()), default=0.0)
        fresh = iso_to_ts(rep.get("time")) + 1 >= max(newest_doc, code_mtime)
        state["report"] = {"time": rep.get("time"), "path": rel,
                           "fingerprint": report_fingerprint(root, code_fp) if fresh else None}
    return state


# --------------------------------------------------------------------------
# Recorded command runs
# --------------------------------------------------------------------------
MISSING_TOOL_RE = re.compile(
    r"command not found|is not recognized as an internal or external command"
    r"|n'est pas reconnu en tant que commande|python was not found|python est introuvable"
    r"|^\S*sh(?:\.exe)?: (?:line )?\d*:? ?\S+: not found",
    re.IGNORECASE | re.MULTILINE)


def run_cmds(root: Path, cmds: List[str], timeout: int) -> Tuple[int, str]:
    worst = 0
    chunks: List[str] = []
    for cmd in cmds:
        try:
            proc = subprocess.run(cmd, shell=True, cwd=root, capture_output=True,
                                  encoding="utf-8", errors="replace", timeout=timeout)
            code = proc.returncode
            out = (proc.stdout or "") + (proc.stderr or "")
        except subprocess.TimeoutExpired:
            code, out = 124, f"TIMEOUT after {timeout} s"
        chunks.append(f"$ {cmd}\n[exit {code}]\n{out[-4000:]}")
        if code != 0 and worst == 0:
            worst = code
    return worst, "\n".join(chunks)


def tool_missing(code: int, output: str) -> bool:
    low = output.lower()
    return code in (126, 127, 9009) or "[exit 127]" in output or "[exit 9009]" in output \
        or MISSING_TOOL_RE.search(output) is not None \
        or any(f"no module named '{t}'" in low or f"no module named {t}" in low
               for t in PY_DEV_TOOLS)


def looks_like_no_tests(code: int, output: str) -> bool:
    low = output.lower()
    return code == 5 or tool_missing(code, output) or "no tests ran" in low \
        or "collected 0 items" in low


# --------------------------------------------------------------------------
# API used by the hooks
# --------------------------------------------------------------------------
def record_user_event(root: Path, kind: str, detail: str = "") -> str:
    state = load_state(root)
    phase = int(state.get("phase", 0))
    if kind == "approve":
        entry: Dict[str, Any] = {"time": now_iso(), "docs": {}}
        name = APPROVED_DOC.get(phase)
        if name and doc_digest(root, name):
            entry["docs"][name] = doc_digest(root, name)
        state.setdefault("approvals", {})[str(phase)] = entry
        msg = f"Approval recorded for phase {phase} ({PHASES[phase]})."
        if name:
            msg += f" It covers `.bioinfo/{name}` as it is now."
        if 2 <= phase < DONE:
            surface = test_surface(root)
            changes = tests_changes(root, state, surface)
            previous = state.get("tests_approved")
            state["tests_approved"] = {"time": entry["time"], "phase": phase,
                                       "manifest": surface}
            if previous is None:
                msg += f" Tests frozen as approved: {len(surface)} file(s)."
            elif changes:
                msg += " Test changes approved: " + ", ".join(changes) + "."
    elif kind == "override":
        state.setdefault("overrides", []).append(
            {"phase": phase, "reason": detail, "time": now_iso(), "used": False})
        msg = f"Override recorded for phase {phase}: {detail}"
    elif kind == "pause":
        state["paused"] = True
        msg = "Bioinfo mode paused (guardrails off until “bioinfo resume”)."
    elif kind == "resume":
        state["paused"] = False
        msg = "Bioinfo mode resumed."
    else:
        raise ValueError(kind)
    save_state(root, state)
    journal(root, msg)
    return msg


ALLOWED_NOW = {
    0: "Write only .bioinfo/SPEC.md (and config.json); run `setup` if tools are missing. "
       "No code, no tests.",
    1: "Write only .bioinfo/PLAN.md. No code, no tests.",
    2: "Write only tests and test data. No source code.",
    3: "Write the minimal code that makes the approved tests pass, then its developer doc "
       "in docs/dev/ (inputs, outputs, what it does, its tests). Log choices in DECISIONS.md.",
    4: "Fix lint/type/contract/documentation issues; run `check` again.",
    5: "Write .bioinfo/REVIEW.md (assumption audit, positive controls); complete DECISIONS.md.",
    6: "Pin the environment, write .bioinfo/REPRO.md and .bioinfo/REPORT.md, run `report` "
       "and `check`.",
}


def status_text(root: Path, state: Optional[Dict[str, Any]] = None, short: bool = False) -> str:
    state = state or load_state(root)
    phase = int(state.get("phase", 0))
    head = (f"[bioinfo] Task: {state.get('task', '?')} | Phase {phase}/{DONE} — {PHASES[phase]}"
            + (" | PAUSED" if state.get("paused") else ""))
    if phase == DONE:
        return head + "\nTask done. Start a new one with `new \"<task>\"`."
    problems = gate_problems(root, state)
    lines = [head]
    if problems:
        lines.append("To pass this phase's gate:")
        lines += [f"  - {p}" for p in problems]
    else:
        lines.append("Gate can be passed: run `advance`.")
    lines.append(f"State command: {script_cmd()} <status|setup|test|check|advance|report>"
                 + (" (in PowerShell, prefix it with `& `)" if os.name == "nt" else ""))
    if not short:
        lines.append(f"Allowed now: {ALLOWED_NOW[phase]}")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Environment setup (uv)
# --------------------------------------------------------------------------
def sh(cmd: List[str], cwd: Path) -> Tuple[int, str]:
    print("$ " + " ".join(cmd), flush=True)
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=1800)
    except FileNotFoundError as exc:
        return 127, str(exc)
    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0:
        print(out[-3000:])
    return proc.returncode, out


def missing_py_tools(root: Path) -> List[str]:
    py = venv_exe(root, "python")
    if not py.exists():
        return list(PY_DEV_TOOLS)
    missing = []
    for tool in PY_DEV_TOOLS:
        if subprocess.run([str(py), "-c", f"import {tool}"], capture_output=True).returncode:
            missing.append(tool)
    return missing


def has_project_table(root: Path) -> bool:
    pp = root / "pyproject.toml"
    return pp.is_file() and re.search(r"^\[project\]", pp.read_text(encoding="utf-8"),
                                      re.MULTILINE) is not None


def project_pins_python(root: Path) -> bool:
    if (root / ".python-version").is_file():
        return True
    pp = root / "pyproject.toml"
    return pp.is_file() and "requires-python" in pp.read_text(encoding="utf-8")


def setup_python(root: Path) -> List[str]:
    report: List[str] = []
    uv = shutil.which("uv")
    missing = missing_py_tools(root)
    if not missing:
        report.append("Python: .venv already has " + ", ".join(PY_DEV_TOOLS) + ".")
        return report
    if uv and not (root / ".venv").exists() and not project_pins_python(root):
        code, _ = sh([uv, "python", "pin", PROJECT_PYTHON], root)
        if code == 0:
            report.append(f"Python: project pinned to Python {PROJECT_PYTHON} "
                          "(.python-version); uv downloads it if needed.")
    if uv and has_project_table(root):
        code, _ = sh([uv, "add", "--dev", *missing], root)
        if code == 0:
            report.append(f"Python: `uv add --dev {' '.join(missing)}` → declared in "
                          "pyproject.toml, locked in uv.lock, installed in .venv.")
            return report
        report.append("Python: `uv add --dev` failed (see output); falling back to "
                      "`uv pip install`.")
    if uv:
        if not (root / ".venv").exists():
            sh([uv, "venv", ".venv"], root)
        code, _ = sh([uv, "pip", "install", "--python", str(venv_exe(root, "python")),
                      *missing], root)
        report.append(f"Python: {'installed' if code == 0 else 'FAILED to install'} "
                      f"{', '.join(missing)} in .venv with uv"
                      + ("" if has_project_table(root) else
                         " (no [project] in pyproject.toml, so nothing was locked; "
                         "consider `uv init --bare` then `bioinfo setup` again)."))
        return report
    report.append("Python: uv not found — falling back to venv + pip (slower, and the project "
                  f"uses this interpreter, Python {sys.version_info[0]}.{sys.version_info[1]}, "
                  f"instead of {PROJECT_PYTHON}). Install uv: "
                  "https://docs.astral.sh/uv/getting-started/installation/")
    if not (root / ".venv").exists():
        sh([sys.executable, "-m", "venv", ".venv"], root)
    code, _ = sh([str(venv_exe(root, "python")), "-m", "pip", "install", "-q", *missing], root)
    report.append(f"Python: {'installed' if code == 0 else 'FAILED to install'} "
                  f"{', '.join(missing)} in .venv with pip.")
    return report


def ensure_pytest_pythonpath(root: Path) -> Optional[str]:
    """With a src/ layout and no installed package, let pytest import from src/."""
    pp = root / "pyproject.toml"
    if not (root / "src").is_dir() or not pp.is_file():
        return None
    text = pp.read_text(encoding="utf-8")
    if "pythonpath" in text:
        return None
    if "[tool.pytest.ini_options]" in text:
        return ("pytest: add `pythonpath = [\"src\"]` under [tool.pytest.ini_options] in "
                "pyproject.toml if tests cannot import the package.")
    with open(pp, "a", encoding="utf-8", newline="\n") as fh:
        fh.write('\n[tool.pytest.ini_options]\npythonpath = ["src"]\ntestpaths = ["tests"]\n')
    return "pytest: added `pythonpath = [\"src\"]` to pyproject.toml (src/ layout)."


def check_tool(name: str, probe: List[str]) -> str:
    if shutil.which(probe[0]) is None:
        return f"{name}: `{probe[0]}` not found on PATH."
    code = subprocess.run(probe, capture_output=True).returncode
    return f"{name}: OK" if code == 0 else f"{name}: `{' '.join(probe)}` failed."


def ensure_gitignore(root: Path, entries: List[str]) -> None:
    gi = root / ".gitignore"
    text = gi.read_text(encoding="utf-8") if gi.exists() else ""
    add = [e for e in entries if e not in text.splitlines()]
    if add:
        with open(gi, "a", encoding="utf-8", newline="\n") as fh:
            if text and not text.endswith("\n"):
                fh.write("\n")
            fh.write("# bioinfo mode\n" + "\n".join(add) + "\n")


def point_config_at_venv(root: Path) -> bool:
    """Rewrite interpreter/tool prefixes of the recorded commands to the project .venv.
    Never removes or weakens a command."""
    cfg = load_config(root)
    new = python_cmds(root)
    py_new = new["test_cmds"][0][: -len(" -q")]          # "<python> -m pytest"
    ruff_new = new["lint_cmds"][0][: -len(" check .")]   # "<ruff>"
    mypy_new = new["type_cmds"][0].rsplit(" ", 1)[0]     # "<mypy>"
    rules = (("python3 -m pytest", py_new), ("python -m pytest", py_new),
             ("ruff ", ruff_new + " "), ("mypy ", mypy_new + " "))
    changed = False
    for key in ("test_cmds", "lint_cmds", "type_cmds"):
        cmds = cfg.get(key, [])
        for i, c in enumerate(cmds):
            for old, repl in rules:
                if c.startswith(old) and not c.startswith(repl):
                    cmds[i] = repl + c[len(old):]
                    changed = True
                    break
    if changed:
        save_config(root, cfg)
    return changed


def cmd_setup(root: Path) -> int:
    langs = detect_languages(root)
    report: List[str] = [f"Detected languages: {', '.join(langs)}"]
    if "python" in langs:
        report += setup_python(root)
        note = ensure_pytest_pythonpath(root)
        if note:
            report.append(note)
        ensure_gitignore(root, [".venv/", ".bioinfo/state.tmp"])
    if "r" in langs:
        report.append(check_tool("R testthat", ["Rscript", "-e", "library(testthat)"]))
        report.append(check_tool("R lintr", ["Rscript", "-e", "library(lintr)"])
                      + " (install with: Rscript -e \"install.packages(c('testthat', "
                        "'lintr'))\", or renv::install())")
    if "nextflow" in langs:
        report.append(check_tool("Nextflow", ["nextflow", "-version"]))
        report.append(check_tool("nf-test", ["nf-test", "version"]))
    if (root / STATE_DIR / CONFIG_FILE).exists() and "python" in langs \
            and point_config_at_venv(root):
        journal(root, "setup: config.json now uses the project .venv tools")
        report.append("config.json: commands now use the project .venv.")
    if (root / STATE_DIR).exists():
        journal(root, "setup run: " + " | ".join(report))
    print("\n[bioinfo] Setup report:")
    for line in report:
        print(f"  - {line}")
    failed = any("FAILED" in r or "not found on PATH" in r or r.endswith("failed.") for r in report)
    return 1 if failed else 0


# --------------------------------------------------------------------------
# CLI commands
# --------------------------------------------------------------------------
def copy_template(name: str, dest: Path) -> None:
    src = plugin_root() / "templates" / name
    if src.is_file() and not dest.exists():
        shutil.copyfile(src, dest)


def fresh_state(task: str) -> Dict[str, Any]:
    return {
        "version": STATE_VERSION, "task": task, "phase": 0, "created": now_iso(),
        "paused": False, "approvals": {}, "tests_approved": None, "overrides": [],
        "red_run": None, "last_test": None, "last_check": None, "report": None,
    }


TASK_DOCS = ("SPEC.md", "PLAN.md", "DECISIONS.md", "REVIEW.md", "REPRO.md", "REPORT.md")


def cmd_init(task: str, root: Path) -> int:
    bdir = root / STATE_DIR
    if (bdir / STATE_FILE).exists():
        print("Bioinfo mode is already active here. Use `status` or `new`.")
        return 1
    bdir.mkdir(exist_ok=True)
    save_state(root, fresh_state(task))
    if not (bdir / CONFIG_FILE).exists():
        save_config(root, detect_config(root))
    for doc in TASK_DOCS:
        copy_template(doc, bdir / doc)
    journal(root, f"Bioinfo mode activated — task: {task}")
    print(status_text(root))
    missing = missing_py_tools(root) if "python" in detect_languages(root) else []
    if missing:
        print(f"\n[bioinfo] Missing Python tools in .venv: {', '.join(missing)}. "
              f"Run `{script_cmd()} setup`.")
    return 0


def cmd_new(task: str, root: Path) -> int:
    state = load_state(root)
    phase = int(state.get("phase", 0))
    if phase != DONE:
        ovr = next((o for o in state.get("overrides", [])
                    if o["phase"] == phase and not o["used"]), None)
        if ovr is None:
            print("The current task is not done. Finish it, or ask the user: they can abandon "
                  "it by typing `override: <reason>`, then run `new` again.")
            return 1
        ovr["used"] = True
        state["abandoned"] = {"phase": phase, "reason": ovr["reason"], "time": now_iso()}
        save_state(root, state)
        journal(root, f"Task abandoned in phase {phase} by user override ({ovr['reason']}).")
    hist = root / STATE_DIR / "history" / _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    hist.mkdir(parents=True)
    for doc in (*TASK_DOCS, STATE_FILE):
        p = root / STATE_DIR / doc
        if p.exists():
            shutil.move(str(p), str(hist / doc))
    save_state(root, fresh_state(task))
    for doc in TASK_DOCS:
        copy_template(doc, root / STATE_DIR / doc)
    journal(root, f"New task: {task} (previous one archived in {hist.name})")
    print(status_text(root))
    return 0


def _record_run(root: Path, code: int, cmds: List[str], started: str) -> Dict[str, Any]:
    tests_fp, code_fp = code_fingerprints(root)  # after the run: snapshots it wrote included
    return {"time": started, "exit": code, "cmds": cmds, "fingerprint": code_fp,
            "tests_fingerprint": tests_fp}


def cmd_test(root: Path, full: bool = False) -> int:
    state = load_state(root)
    cfg = load_config(root)
    timeout = int(cfg.get("timeout_s", 1800))
    test_cmds = list(cfg.get("test_cmds", []))
    if not test_cmds:
        print("No test command configured in .bioinfo/config.json.")
        return 2
    started = now_iso()
    code, out = run_cmds(root, test_cmds, timeout)
    test_code, test_out = code, out
    extra: List[str] = []
    if full:
        extra = list(cfg.get("lint_cmds", [])) + list(cfg.get("type_cmds", []))
        ecode, eout = run_cmds(root, extra, timeout) if extra else (0, "")
        out = out + "\n" + eout
        code = code or ecode
        docs_cfg = cfg.get("docs", {"dev_dir": "docs/dev", "required": True})
        if docs_cfg.get("required", True):
            info = scan(root)
            dproblems, stats = docs_check.coverage(
                root, info["source_files"], info["test_files"], docs_cfg.get("dev_dir", "docs/dev"))
            lines = [f"$ developer documentation coverage ({docs_cfg.get('dev_dir', 'docs/dev')})",
                     f"[exit {1 if dproblems else 0}]",
                     f"{stats['documented']}/{stats['sources']} scripts documented, "
                     f"{stats['tests']} tests found"]
            lines += [f"  - {d}" for d in dproblems]
            out = out + "\n" + "\n".join(lines)
            if dproblems:
                code = code or 3
    state["last_test"] = _record_run(root, test_code, test_cmds, started)
    if full:
        state["last_check"] = _record_run(root, code, test_cmds + extra, started)
    print(out)
    missing = tool_missing(code, out)
    if not missing and re.search(r"no module named '?[\w.]+", out.lower()):
        print("\n[bioinfo] The project's own package cannot be imported by the tests. With a "
              "src/ layout, set `pythonpath = [\"src\"]` in [tool.pytest.ini_options] "
              f"(`{script_cmd()} setup` does it), or add a [build-system] so uv installs the "
              "package. In phase 2 this is an acceptable RED only if the module does not "
              "exist yet.")
    if missing:
        print("\n[bioinfo] A tool seems to be missing (command not found / module not found). "
              f"Run `{script_cmd()} setup`. If a command itself must change, only the user may "
              "edit .bioinfo/config.json after phase 0: tell them, do not work around it.")
    phase = int(state.get("phase", 0))
    if phase == 2 and not full:
        if test_code == 0:
            print("\n[bioinfo] WARNING: tests already pass in the RED phase. Either they test "
                  "nothing new or the code already exists. Fix them so they fail for the "
                  "right reason.")
        elif looks_like_no_tests(test_code, test_out):
            print("\n[bioinfo] This is not a valid RED (no test ran, or a tool is missing). "
                  "Fix the environment or the tests.")
        else:
            state["red_run"] = state["last_test"]
            print("\n[bioinfo] RED recorded. Check that each test fails for the expected "
                  "reason (missing feature), not because of a typo.")
    save_state(root, state)
    label = "check" if full else "test"
    journal(root, f"{label} → exit {code}")
    print(f"\n[bioinfo] {label}: {'GREEN' if code == 0 else 'RED'} (exit {code})")
    return code


def cmd_report(root: Path) -> int:
    state = load_state(root)
    cfg = load_config(root)
    rep = doc_path(root, "REPORT.md")
    if not rep.is_file():
        print("`.bioinfo/REPORT.md` is missing: write it first (see the bioinfo-report skill).")
        return 1
    if PLACEHOLDER in re.sub(r"<!--.*?-->", "", rep.read_text(encoding="utf-8"), flags=re.DOTALL):
        print(f"Note: REPORT.md still contains “{PLACEHOLDER}”; the gate will refuse it.")
    slug = re.sub(r"[^a-z0-9]+", "-", state.get("task", "analysis").lower()).strip("-")[:50]
    created = (state.get("created") or now_iso())[:10].replace("-", "")
    out = root / "reports" / f"{created}-{slug or 'analysis'}.html"
    info = scan(root)
    started = now_iso()
    report_html.build_report(root, state, cfg, info["test_files"], docs_check.test_names, out,
                             check_current=run_is_current(root, state, "last_check"))
    code_fp = code_fingerprints(root)[1]
    state["report"] = {"time": started, "path": out.relative_to(root).as_posix(),
                       "fingerprint": report_fingerprint(root, code_fp)}
    save_state(root, state)
    journal(root, f"HTML report generated: {out.relative_to(root).as_posix()}")
    print(f"[bioinfo] Report written: {out.relative_to(root).as_posix()} "
          f"({out.stat().st_size // 1024} KB, self-contained: images are embedded, it can be "
          "shared as a single file).")
    return 0


def cmd_advance(root: Path) -> int:
    state = load_state(root)
    phase = int(state.get("phase", 0))
    if phase == DONE:
        print("Task already done.")
        return 0
    problems = gate_problems(root, state)
    if problems:
        ovr = next((o for o in state.get("overrides", [])
                    if o["phase"] == phase and not o["used"]), None)
        if ovr is None:
            print(f"Gate of phase {phase} ({PHASES[phase]}) NOT passed:")
            for p in problems:
                print(f"  - {p}")
            return 1
        ovr["used"] = True
        journal(root, f"Gate {phase} passed by OVERRIDE ({ovr['reason']}) despite: "
                + " ; ".join(problems))
        print("[bioinfo] Gate passed by user override. Unmet items (to report in REVIEW.md):")
        for p in problems:
            print(f"  - {p}")
    state["phase"] = phase + 1
    save_state(root, state)
    journal(root, f"Phase {phase} → {phase + 1} ({PHASES[phase + 1]})")
    print(status_text(root))
    return 0


def main(argv: List[str]) -> int:
    try:
        return dispatch(argv)
    except StateWriteError as e:
        print(f"[bioinfo] Could not save the bioinfo state ({e}). Nothing was recorded: "
              "the tests may have run, but no gate counts this run. Make .bioinfo/ writable "
              "(a sandbox or read-only mount may block it), or let the user run this command "
              "outside it.")
        return 4


def dispatch(argv: List[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    if not argv or argv[0] in {"-h", "--help", "help"}:
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]
    if cmd == "init":
        if not args:
            print('Usage: init "<task description>"')
            return 2
        return cmd_init(" ".join(args), Path.cwd().resolve())
    if cmd == "setup":
        return cmd_setup(find_root() or Path.cwd().resolve())
    root = find_root()
    if root is None:
        print("Bioinfo mode is not active here (no .bioinfo/state.json). Run `init`.")
        return 2
    if cmd == "status":
        print(status_text(root))
        return 0
    if cmd == "test":
        return cmd_test(root)
    if cmd == "check":
        return cmd_test(root, full=True)
    if cmd == "advance":
        return cmd_advance(root)
    if cmd == "report":
        return cmd_report(root)
    if cmd == "new":
        if not args:
            print('Usage: new "<task description>"')
            return 2
        return cmd_new(" ".join(args), root)
    print(f"Unknown command: {cmd}. See `help`.")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
