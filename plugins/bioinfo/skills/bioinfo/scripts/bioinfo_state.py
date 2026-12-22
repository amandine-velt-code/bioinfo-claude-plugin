#!/usr/bin/env python3
"""State engine for bioinfo mode.

Bioinfo mode is active in a project as soon as it contains `.bioinfo/state.json`.
This script manages phases, gates, recorded test/check runs and the project
toolchain setup.

Commands (run from the project root):
    init "<task>"     activate bioinfo mode and create .bioinfo/
    setup [lang ...]  create/complete the project toolchain: Python tools with uv in .venv,
                      R packages with renv when the project uses it, Snakemake in .venv,
                      checks for R and Nextflow tools. Languages (python, r, snakemake,
                      nextflow): given explicitly in
                      phase 0 they set the commands of .bioinfo/config.json; otherwise, or
                      after phase 0, missing languages are only ever added.
    setup --tools <spec ...>
                      install command-line tools (samtools=1.21, bedtools...) in the project
                      with pixi (conda-forge, bioconda; locked in pixi.lock) and list them in
                      config.json; without specs, reinstall the listed ones
    new "<task>"      archive the finished (or abandoned by override) task and start a new one
    status            show the current phase and what is missing to move on
    doctor            which tools are installed, which ones the project needs, and how to
                      install the rest (works outside a project too)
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
import fnmatch
import glob as _glob
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docs_check  # noqa: E402
import methods  # noqa: E402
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
REPORT_INPUTS = ("REPORT.md", "DECISIONS.md", "REVIEW.md", "REPRO.md", "METHODS.md")

PY_DEV_TOOLS = ["pytest", "hypothesis", "ruff", "mypy", "pandera", "pydantic"]
PROJECT_PYTHON = "3.12"  # default for a new project .venv when the project pins nothing

LANGUAGES = ("python", "r", "snakemake", "nextflow")
LANG_LABEL = {"python": "Python", "r": "R", "snakemake": "Snakemake", "nextflow": "Nextflow"}
R_TEST_DIR = "testthat::test_dir('tests/testthat', stop_on_failure = TRUE)"
R_TEST_PKG = "testthat::test_local(stop_on_failure = TRUE)"
R_LINT = "quit(status = length(lintr::lint_dir('.', exclusions = list('renv', 'packrat'))) > 0)"

CODE_EXT = {
    ".py", ".pyx", ".r", ".rmd", ".qmd", ".nf", ".smk", ".sh", ".bash",
    ".pl", ".rs", ".c", ".cpp", ".h", ".jl", ".sql", ".awk", ".ipynb",
}
CODE_NAMES = {"snakefile", "makefile"}
DEFAULT_IGNORE_DIRS = {
    ".git", STATE_DIR, "work", "results", ".nextflow", "node_modules", ".venv",
    "venv", "env", "__pycache__", ".snakemake", "renv", ".mypy_cache",
    ".ruff_cache", ".pytest_cache", "site-packages", "build", "dist", ".tox",
    ".nf-test", "data", "raw", "output", "outputs", ".pixi",
}
CACHE_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".hypothesis",
              ".nf-test", ".Rproj.user"}
TEST_DIR_NAMES = {"tests", "test", "testthat", "testdata", "fixtures", ".tests"}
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
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                # Windows: an antivirus or indexer may hold state.json open for a moment.
                if attempt == 5:
                    raise
                time.sleep(0.05 * 2 ** attempt)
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


def is_pipeline_config(parts: Tuple[str, ...]) -> bool:
    """Nextflow configuration (params, resources, containers): it changes the results like
    code does, so it is fingerprinted with the code, but needs no docs/dev/ page."""
    name = parts[-1].lower()
    return name == "nextflow.config" or (
        name.endswith(".config") and len(parts) >= 2 and parts[-2].lower() == "conf")


def _is_test_parts(parts: Tuple[str, ...]) -> bool:
    name = parts[-1].lower()
    if name.startswith(("test_", "test-")):
        return True
    if name.endswith(("_test.py", "_test.r", ".nf.test", ".test.nf", ".nf.test.snap")):
        return True
    if name in {"conftest.py", "setup.r", "helper.r", "nf-test.config"}:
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
    if is_code_file(Path(parts[-1])) or is_pipeline_config(parts):  # type: ignore[arg-type]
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
            if d.lower() == ".tests":
                return True  # Snakemake's unit and integration tests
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


def expected_cmds(root: Path, key: str) -> List[str]:
    cfg = load_config(root)
    cmds = list(cfg.get("test_cmds", []))
    if key == "last_check":
        cmds += list(cfg.get("lint_cmds", [])) + list(cfg.get("type_cmds", []))
    return cmds


def run_cmds_current(root: Path, run: Dict[str, Any], key: str) -> bool:
    """A run counts only if it ran the commands configured now (runs recorded before
    commands were stored are accepted)."""
    return "cmds" not in run or run["cmds"] == expected_cmds(root, key)


def run_is_current(root: Path, state: Dict[str, Any], key: str, tests_only: bool = False,
                   any_exit: bool = False) -> bool:
    """True if the recorded run `key` exists, is green (unless any_exit, or for red_run),
    and ran on exactly the current code (or the current tests, with tests_only)."""
    run = state.get(key)
    if not run:
        return False
    if key != "red_run" and not any_exit and run.get("exit") != 0:
        return False
    if key != "red_run" and not run_cmds_current(root, run, key):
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


def file_language(path: Path) -> Optional[str]:
    """Language of one code file, from its name (and, for Quarto, its chunks)."""
    name = path.name.lower()
    suffix = path.suffix.lower()
    if suffix in (".py", ".pyx", ".ipynb"):
        return "python"
    if suffix in (".r", ".rmd"):
        return "r"
    if suffix == ".nf" or name.endswith(".nf.test"):
        return "nextflow"
    if suffix == ".smk" or name == "snakefile":
        return "snakemake"
    if suffix == ".qmd":
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        if re.search(r"```\{r\b", text):
            return "r"
        if re.search(r"```\{python\b", text):
            return "python"
    return None


def code_languages(root: Path) -> List[str]:
    """Languages the project's files show (no default), in LANGUAGES order."""
    found = set()
    if any((root / n).exists() for n in ("pyproject.toml", "setup.py", "setup.cfg",
                                          "requirements.txt")):
        found.add("python")
    if any((root / n).exists() for n in ("DESCRIPTION", "renv.lock", "renv")) or any(
            root.glob("*.Rproj")):
        found.add("r")
    if any((root / n).exists() for n in ("main.nf", "nextflow.config")):
        found.add("nextflow")
    for p in iter_tracked(root, load_config(root).get("ignore_dirs", [])):
        lang = file_language(p)
        if lang:
            found.add(lang)
    return [lang for lang in LANGUAGES if lang in found]


def detect_languages(root: Path) -> List[str]:
    """Languages of the project; an empty project is taken as Python."""
    return code_languages(root) or ["python"]


def language_example(root: Path, lang: str) -> str:
    for p in iter_tracked(root, load_config(root).get("ignore_dirs", [])):
        if file_language(p) == lang:
            return display_path(root, p)
    return "project files"


def find_rscript(which: Any = shutil.which, env: Optional[Dict[str, str]] = None,
                 windows: Optional[bool] = None) -> Optional[str]:
    """`Rscript` if it is on PATH, else its full path in the usual install places (R is
    not added to PATH by the Windows installer), else None."""
    env = dict(os.environ) if env is None else env
    windows = (os.name == "nt") if windows is None else windows
    if which("Rscript"):
        return "Rscript"
    if not windows:
        for c in ("/Library/Frameworks/R.framework/Resources/bin/Rscript",
                  "/opt/homebrew/bin/Rscript", "/usr/local/bin/Rscript"):
            if Path(c).is_file():
                return c
        return None
    bases = [Path(env[k]) / "R" for k in ("ProgramFiles", "ProgramW6432") if env.get(k)]
    if env.get("LOCALAPPDATA"):
        bases.append(Path(env["LOCALAPPDATA"]) / "Programs" / "R")
    found: List[Tuple[Tuple[int, ...], Path]] = []
    for base in bases:
        for d in base.glob("R-*"):
            exe = d / "bin" / "Rscript.exe"
            if exe.is_file():
                version = tuple(int(x) for x in re.findall(r"\d+", d.name))
                found.append((version, exe))
    return str(max(found)[1]) if found else None


def r_cmds(root: Path, rscript: Optional[str] = None) -> Dict[str, List[str]]:
    exe = rscript or find_rscript() or "Rscript"
    run = "Rscript" if exe == "Rscript" else f'"{exe}"'
    test = R_TEST_PKG if (root / "DESCRIPTION").is_file() else R_TEST_DIR
    return {"test_cmds": [f'{run} -e "{test}"'], "lint_cmds": [f'{run} -e "{R_LINT}"'],
            "type_cmds": []}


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


def lang_cmds(root: Path, lang: str) -> Dict[str, List[str]]:
    if lang == "python":
        return python_cmds(root)
    if lang == "r":
        return r_cmds(root)
    if lang == "snakemake":
        sm = venv_exe(root, "snakemake")
        run = os.path.relpath(sm, root) if sm.exists() else "snakemake"
        # pytest skips dot-folders, so name .tests/ (Snakemake's unit tests) explicitly;
        # testpaths that do not exist are ignored.
        pytest = python_cmds(root)["test_cmds"][0] + ' -o "testpaths=tests .tests"'
        return {"test_cmds": [pytest], "lint_cmds": [f"{run} --lint"], "type_cmds": []}
    if lang == "nextflow":
        return {"test_cmds": ["nf-test test ."], "lint_cmds": ["nextflow lint ."],
                "type_cmds": []}
    return {"test_cmds": [], "lint_cmds": [], "type_cmds": []}


def detect_config(root: Path, langs: Optional[List[str]] = None) -> Dict[str, Any]:
    langs = list(langs) if langs else detect_languages(root)
    cfg: Dict[str, Any] = {"languages": langs, "test_cmds": [], "lint_cmds": [], "type_cmds": []}
    for lang in langs:
        for k, v in lang_cmds(root, lang).items():
            cfg[k] += [c for c in v if c not in cfg[k]]
    if "snakemake" in langs:  # one pytest run, the one that also collects .tests/
        plain = python_cmds(root)["test_cmds"][0]
        cfg["test_cmds"] = [c for c in cfg["test_cmds"] if c != plain]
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
    """The document as it is now was approved in this phase (the plan may also have been
    approved together with the SPEC, in phase 0)."""
    phases = [phase] + ([0] if phase == 1 and name == "PLAN.md" else [])
    for ph in phases:
        entry = state.get("approvals", {}).get(str(ph))
        if isinstance(entry, dict) and entry.get("docs", {}).get(name) == doc_digest(root, name):
            return True
    return False


def doc_complete(root: Path, name: str) -> bool:
    """Long enough and without placeholder (the test the gates apply)."""
    p = doc_path(root, name)
    return p.is_file() and p.stat().st_size >= 200 and PLACEHOLDER not in visible_text(p)


LIGHT_TEMPLATES = (("SPEC.md", "SPEC_LIGHT.md"), ("REVIEW.md", "REVIEW_LIGHT.md"),
                   ("REPRO.md", "REPRO_LIGHT.md"))


def is_light(state: Dict[str, Any]) -> bool:
    return state.get("profile") == "light"


def swap_templates(root: Path, to_light: bool) -> List[str]:
    """Replace the untouched task documents by the other profile's templates; returns the
    documents kept because they were already edited."""
    kept: List[str] = []
    for doc, light_tpl in LIGHT_TEMPLATES:
        dest = doc_path(root, doc)
        old_tpl, new_tpl = (doc, light_tpl) if to_light else (light_tpl, doc)
        src_old = plugin_root() / "templates" / old_tpl
        src_new = plugin_root() / "templates" / new_tpl
        if not src_new.is_file():
            continue
        if not dest.exists() or (src_old.is_file() and dest.read_bytes() == src_old.read_bytes()):
            shutil.copyfile(src_new, dest)
        elif dest.read_bytes() != src_new.read_bytes():
            kept.append(doc)
    return kept


# --------------------------------------------------------------------------
# Input data, locked when the user approves the SPEC
# --------------------------------------------------------------------------
INPUT_HASH_BUDGET_MB = 1024   # full sha256 up to this many MB per approval (hook time limit)
FAST_CHUNK = 8 * 1024 * 1024  # beyond: size + sha256 of the first and last 8 MiB
GLOB_CHARS = ("*", "?", "[")


def _looks_like_path(token: str) -> bool:
    return bool(token) and ("/" in token or "\\" in token or any(c in token for c in GLOB_CHARS)
                            or re.search(r"\.[A-Za-z0-9]{1,8}$", token) is not None)


def spec_input_entries(root: Path) -> List[str]:
    """Paths, folders or patterns listed in the first column of SPEC section 3."""
    spec = doc_path(root, "SPEC.md")
    if not spec.is_file():
        return []
    m = re.search(r"(?ms)^##\s*3\.[^\n]*\n(.*?)(?=^##\s|\Z)", visible_text(spec))
    if not m:
        return []
    out: List[str] = []
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        first = line.strip("|").split("|")[0].strip()
        if re.fullmatch(r"[-:\s]*", first) or first.lower().startswith("file /"):
            continue
        tokens = re.findall(r"`([^`]+)`", first) or [first]
        out += [t.strip() for t in tokens if _looks_like_path(t.strip()) and t.strip() not in out]
    return out


def _input_base(root: Path, entry: str) -> Path:
    p = Path(native_path(entry)).expanduser()
    return p if p.is_absolute() else root / p


def input_key(root: Path, path: Path) -> str:
    """Project-relative POSIX path when inside the project, absolute POSIX path otherwise."""
    rp = Path(os.path.abspath(str(path)))
    try:
        return rp.relative_to(Path(os.path.abspath(str(root)))).as_posix()
    except ValueError:
        return rp.as_posix()


def resolve_input(root: Path, entry: str) -> List[Path]:
    base = _input_base(root, entry)
    if any(c in entry for c in GLOB_CHARS):
        matches = [Path(x) for x in _glob.glob(str(base), recursive=True)]
    else:
        matches = [base] if base.exists() else []
    files: List[Path] = []
    for m in matches:
        if m.is_dir():
            files += sorted(f for f in m.rglob("*") if f.is_file())
        elif m.is_file():
            files.append(m)
    return files


def input_fingerprint(path: Path, full: bool) -> str:
    h = hashlib.sha256()
    size = path.stat().st_size
    with open(path, "rb") as f:
        if full:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
            return "sha256:" + h.hexdigest()
        h.update(f.read(FAST_CHUNK))
        if size > FAST_CHUNK:
            f.seek(max(FAST_CHUNK, size - FAST_CHUNK))
            h.update(f.read(FAST_CHUNK))
    return f"fast:{size}:{h.hexdigest()}"


def lock_inputs(root: Path, state: Dict[str, Any]) -> str:
    """Fingerprint the inputs of SPEC section 3 into the state; returns a message."""
    entries = spec_input_entries(root)
    budget = load_config(root).get("inputs", {}).get("full_hash_budget_mb", INPUT_HASH_BUDGET_MB)
    budget_bytes = int(float(budget) * 1024 * 1024)
    paths: Dict[str, Path] = {}
    missing: List[str] = []
    for e in entries:
        found = resolve_input(root, e)
        if not found:
            missing.append(e)
        for f in found:
            paths.setdefault(input_key(root, f), f)
    files: Dict[str, Dict[str, Any]] = {}
    used, fast = 0, 0
    for key, p in sorted(paths.items(), key=lambda kv: kv[1].stat().st_size):
        st = p.stat()
        full = used + st.st_size <= budget_bytes
        used += st.st_size if full else 0
        fast += 0 if full else 1
        files[key] = {"fp": input_fingerprint(p, full), "size": st.st_size,
                      "mtime_ns": st.st_mtime_ns}
    state["inputs"] = {"time": now_iso(), "entries": entries, "files": files}
    if not entries:
        return ("No input data listed in SPEC section 3: nothing locked (list each input file "
                "or folder there, between backticks).")
    msg = f"{len(files)} input file(s) locked (read-only from now on)"
    if fast:
        msg += (f", {fast} of them by a fast fingerprint (size + first and last 8 MiB) "
                "because of their size")
    msg += "."
    if missing:
        msg += " Listed but not found, not locked: " + ", ".join(missing) + "."
    return msg


def input_changes(root: Path, state: Dict[str, Any]) -> List[str]:
    """Locked inputs modified, missing or added since the lock (empty: unchanged)."""
    rec = state.get("inputs") or {}
    files = rec.get("files") or {}
    if not files:
        return []
    changes: List[str] = []
    for key, meta in files.items():
        p = _input_base(root, key)
        if not p.is_file():
            changes.append(f"{key} (missing)")
            continue
        st = p.stat()
        if st.st_size == meta.get("size") and st.st_mtime_ns == meta.get("mtime_ns"):
            continue
        full = str(meta.get("fp", "")).startswith("sha256:")
        if st.st_size != meta.get("size") or input_fingerprint(p, full) != meta.get("fp"):
            changes.append(f"{key} (modified)")
    current = {input_key(root, f) for e in rec.get("entries", []) for f in resolve_input(root, e)}
    changes += [f"{k} (added)" for k in sorted(current - set(files))]
    return changes


def locked_input(root: Path, state: Dict[str, Any], path: Path) -> Optional[str]:
    """The locked input (file, folder or pattern) that `path` belongs to, if any."""
    rec = state.get("inputs") or {}
    if not rec.get("files"):
        return None
    def norm(text: str) -> str:  # keys use "/"; only the case differs on Windows
        return text.lower() if os.name == "nt" else text

    key = input_key(root, path)
    if norm(key) in {norm(k) for k in rec["files"]}:
        return key
    for e in rec.get("entries", []):
        ekey = input_key(root, _input_base(root, e))
        if any(c in e for c in GLOB_CHARS):
            if fnmatch.fnmatchcase(norm(key), norm(ekey)):
                return key
        elif _input_base(root, e).is_dir() and norm(key).startswith(norm(ekey.rstrip("/")) + "/"):
            return key
    return None


REVIEW_AGENTS = ("bioinfo-reviewer", "bioinfo-statistician", "bioinfo-ml-reviewer")
STATS_QUESTIONS = (("Inferential statistics", "bioinfo-statistician", "S"),
                   ("Predictive modelling", "bioinfo-ml-reviewer", "M"))
DECISION_RE = re.compile(r"^\W*(fixed|justified|deferred|rejected|accepted)\b", re.IGNORECASE)


def visible_text(path: Path) -> str:
    """A document without its HTML comments ("" if it does not exist)."""
    if not path.is_file():
        return ""
    return re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8", errors="replace"),
                  flags=re.DOTALL)


def stats_answer(spec_text: str, question: str) -> Optional[str]:
    """"yes" or "no" for a question of the SPEC's statistical analysis plan, else None."""
    m = re.search(rf"^\s*[-*]\s*\**{re.escape(question)}\b[^:\n]*:\**\s*\**\s*(yes|no)\b",
                  spec_text, re.IGNORECASE | re.MULTILINE)
    return m.group(1).lower() if m else None


def required_reviewers(root: Path) -> List[str]:
    """Reviewer agents the SPEC makes required in phase 5 (one per "yes")."""
    spec = visible_text(doc_path(root, "SPEC.md"))
    return [agent for question, agent, _ in STATS_QUESTIONS if stats_answer(spec, question) == "yes"]


def review_section(review_text: str, agent: str) -> Optional[str]:
    """Body of the REVIEW.md section whose heading names the agent."""
    m = re.search(rf"^#{{2,3}}[^\n]*{re.escape(agent)}[^\n]*\n(.*?)(?=^#{{1,3}} |\Z)",
                  review_text, re.MULTILINE | re.DOTALL)
    return m.group(1) if m else None


def undecided_remarks(section: str, prefix: str) -> List[str]:
    """Remark ids (S1, M2...) of a review table whose Decision cell is not a decision."""
    out = []
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and re.fullmatch(rf"{prefix}\d+", cells[0]):
            if not DECISION_RE.match(cells[-1]):
                out.append(cells[0])
    return out


def has_remarks(section: str, prefix: str) -> bool:
    return any(re.match(rf"^\|?\s*{prefix}\d+\s*\|", line.strip())
               for line in section.splitlines())


def record_review(root: Path, agent: str) -> Optional[str]:
    """Called by the SubagentStop hook only: a reviewer agent finished during phase 5."""
    state = load_state(root)
    phase = int(state.get("phase", 0))
    if agent not in REVIEW_AGENTS or phase != 5:
        return None
    state.setdefault("reviews", []).append({"agent": agent, "time": now_iso(), "phase": phase})
    save_state(root, state)
    msg = f"Review completed by the {agent} agent (phase {phase})."
    journal(root, msg)
    return msg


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
        elif not run_cmds_current(root, run, key):
            problems.append(f"The test commands changed since the last green `{label}` "
                            f"(.bioinfo/config.json): run `{label}` again.")
        elif not run_is_current(root, state, key):
            problems.append(f"Code changed since the last green `{label}`: run it again.")

    changed = input_changes(root, state)
    if changed:
        problems.append("Input data changed since it was locked at the user's approval: "
                        + ", ".join(changed) + ". Inputs are read-only: restore them from their "
                        "source, or, if the change is intended, tell the user; their next "
                        "“approved” locks the new version.")
    if phase == 0 and doc_path(root, "SPEC.md").is_file():
        spec = visible_text(doc_path(root, "SPEC.md"))
        for question, agent, _ in STATS_QUESTIONS:
            if stats_answer(spec, question) is None:
                problems.append(f"`.bioinfo/SPEC.md`, statistical analysis plan: answer "
                                f"“{question}” with yes or no (a yes makes the {agent} review "
                                "required in phase 5).")
    light = is_light(state)
    if phase in APPROVED_DOC:
        what = {0: "the specification", 1: "the plan", 5: "the scientific review"}[phase]
        if need_doc(APPROVED_DOC[phase]) and not (light and phase == 5):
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
    if phase >= 2:
        cfg = load_config(root)
        if "languages" in cfg:
            for lang in code_languages(root):
                if lang not in cfg["languages"]:
                    label = LANG_LABEL[lang]
                    problems.append(
                        f"{label} code found ({language_example(root, lang)}) but "
                        f".bioinfo/config.json does not test {label}: run `setup` to add its "
                        "test commands.")
    tools = list(load_config(root).get("cli_tools", [])) if phase >= 2 else []
    if tools:
        versions = cli_tool_versions(root)
        absent = [t for t in tools if t not in versions]
        if absent:
            problems.append("Command-line tool(s) listed in .bioinfo/config.json but not "
                            f"installed in the project environment (.pixi): {', '.join(absent)}. "
                            "Run `setup --tools` to install them.")
        if phase == 6:  # light profile: versions recorded, environment lock not required
            lock = root / "pixi.lock"
            lock_text = lock.read_text(encoding="utf-8", errors="replace") if lock.is_file() else ""
            unlocked = [t for t in tools if not re.search(rf"/{re.escape(t)}-\d", lock_text)]
            if unlocked and not light:
                problems.append("pixi.lock is missing or does not lock " + ", ".join(unlocked)
                                + ": run `setup --tools` (or `pixi lock`) so the exact builds "
                                "are recorded.")
            elif not light and (root / "pixi.toml").is_file() and pixi_exe():
                try:
                    stale = subprocess.run([str(pixi_exe()), "lock", "--check"], cwd=root,
                                           capture_output=True, timeout=120).returncode != 0
                except (OSError, subprocess.SubprocessError):
                    stale = False
                if stale:
                    problems.append("pixi.lock is not up to date with pixi.toml: run `pixi lock` "
                                    "(or `setup --tools`).")
            repro = doc_path(root, "REPRO.md")
            repro_text = repro.read_text(encoding="utf-8", errors="replace") \
                if repro.is_file() else ""
            unrecorded = [f"{t} {v}" for t, v in versions.items()
                          if not re.search(rf"\b{re.escape(t)}\b[^\n]*?{re.escape(v)}",
                                           repro_text, re.IGNORECASE)]
            if unrecorded:
                problems.append("REPRO.md does not record the installed version of: "
                                + ", ".join(unrecorded) + " (tool and version on one line).")
    if phase == 5:
        review = visible_text(doc_path(root, "REVIEW.md"))
        done = {r.get("agent") for r in state.get("reviews", []) if r.get("phase") == 5}
        needed = [(f"the SPEC answers yes to “{q}”", a, pre) for q, a, pre in STATS_QUESTIONS
                  if a in required_reviewers(root)]
        if light:
            needed.insert(0, ("light profile: the agent's review replaces the user's approval",
                              "bioinfo-reviewer", "R"))
        for why, agent, prefix in needed:
            if agent not in done:
                problems.append(f"The {agent} agent has not reviewed the work in phase 5 ({why}): "
                                "launch it and wait for its report; its completion is recorded "
                                "automatically.")
            section = review_section(review, agent)
            if section is None:
                problems.append(f"`.bioinfo/REVIEW.md` has no section for the {agent} agent: "
                                f"add one (heading naming {agent}) with its remarks.")
            elif not has_remarks(section, prefix) and not re.search(r"no remark", section,
                                                                    re.IGNORECASE):
                problems.append(f"`.bioinfo/REVIEW.md`, {agent} section: list its remarks "
                                f"({prefix}1, {prefix}2...) in the table, or write “No remark.”")
            else:
                pending = undecided_remarks(section, prefix)
                if pending:
                    problems.append(f"`.bioinfo/REVIEW.md`, {agent} section: no decision for "
                                    f"{', '.join(pending)} (fixed / justified / deferred / "
                                    "rejected, with where or why).")
        dec = doc_path(root, "DECISIONS.md")
        dec_text = re.sub(r"<!--.*?-->", "", dec.read_text(encoding="utf-8", errors="replace"),
                          flags=re.DOTALL) if dec.is_file() else ""
        if not light and not re.search(r"^###\s+D\d+", dec_text, re.MULTILINE):
            problems.append("`.bioinfo/DECISIONS.md` has no recorded decision (### D1 …).")
    if phase == 6:
        need_doc("REPRO.md")
        if not light:
            problems += methods.methods_problems(doc_path(root, "METHODS.md"), tool_rows(root))
        if not light and need_doc("REPORT.md"):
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
# Command-line tools of the project (pixi: conda-forge, then bioconda)
# --------------------------------------------------------------------------
PIXI_ENV = Path(".pixi") / "envs" / "default"
PIXI_CHANNELS = ("conda-forge", "bioconda")


def pixi_exe() -> Optional[str]:
    """pixi on PATH, or where its installer puts it ($PIXI_HOME/bin, default ~/.pixi/bin):
    a terminal opened before the installation does not have it on PATH yet."""
    found = shutil.which("pixi")
    if found:
        return found
    home = Path(os.environ.get("PIXI_HOME") or Path.home() / ".pixi")
    for name in ("pixi.exe", "pixi") if os.name == "nt" else ("pixi",):
        if (home / "bin" / name).is_file():
            return str(home / "bin" / name)
    return None


def host_platform() -> str:
    machine = platform.machine().lower()
    arm = machine in ("arm64", "aarch64")
    if sys.platform == "darwin":
        return "osx-arm64" if arm else "osx-64"
    if os.name == "nt":
        return "win-arm64" if arm else "win-64"
    return "linux-aarch64" if arm else "linux-64"


def tool_name(spec: str) -> str:
    """Package name of a conda spec: samtools=1.21, bedtools>=2.31, bioconda::seqkit."""
    return re.split(r"[=<>!~ \[]", spec.split("::")[-1], maxsplit=1)[0].strip().lower()


def tool_rows(root: Path) -> List[Dict[str, Any]]:
    """Tools of the project with their versions and citation keys (see methods.py)."""
    return methods.project_tools(root, cli_tool_versions(root))


def cli_tool_versions(root: Path) -> Dict[str, str]:
    """Installed version of each listed tool, read from the environment's conda-meta."""
    meta = root / PIXI_ENV / "conda-meta"
    versions: Dict[str, str] = {}
    for name in load_config(root).get("cli_tools", []) if (root / STATE_DIR).is_dir() else []:
        for f in sorted(meta.glob(f"{name}-*.json")) if meta.is_dir() else []:
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if data.get("name") == name:
                versions[name] = str(data.get("version", "?"))
    return versions


def env_bin_dirs(prefix: Path) -> List[Path]:
    if os.name == "nt":
        return [prefix, prefix / "Library" / "mingw-w64" / "bin", prefix / "Library" / "usr" / "bin",
                prefix / "Library" / "bin", prefix / "Scripts", prefix / "bin"]
    return [prefix / "bin"]


def tool_env(root: Path) -> Optional[Dict[str, str]]:
    """Environment for test commands: the project's pixi environment activated (pixi
    shell-hook), or at least its bin folders first on PATH. None without one."""
    prefix = root / PIXI_ENV
    if not prefix.is_dir():
        return None
    pixi = pixi_exe()
    if pixi and (root / "pixi.toml").is_file():
        try:
            proc = subprocess.run([pixi, "shell-hook", "--json", "--frozen"], cwd=root,
                                  capture_output=True, encoding="utf-8", errors="replace",
                                  timeout=300)
            if proc.returncode == 0:
                variables = json.loads(proc.stdout).get("environment_variables") or {}
                return {**os.environ, **{k: str(v) for k, v in variables.items()}}
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    dirs = [str(d) for d in env_bin_dirs(prefix) if d.is_dir()]
    return {**os.environ, "PATH": os.pathsep.join(dirs + [os.environ.get("PATH", "")]),
            "CONDA_PREFIX": str(prefix)}


def setup_cli_tools(root: Path, specs: List[str]) -> List[str]:
    """`setup --tools spec...`: list the tools in config.json and install them with pixi in
    the project. Without specs: (re)install the listed ones from pixi.toml / pixi.lock."""
    report: List[str] = []
    names = [tool_name(s) for s in specs if tool_name(s)]
    has_cfg = (root / STATE_DIR / CONFIG_FILE).exists()
    if names and has_cfg:
        cfg = load_config(root)
        listed = sorted(set(cfg.get("cli_tools", [])) | set(names))
        if listed != cfg.get("cli_tools"):
            cfg["cli_tools"] = listed
            save_config(root, cfg)
    wanted = names or (load_config(root).get("cli_tools", []) if has_cfg else [])
    if not wanted:
        return ["Command-line tools: none listed. Add some with `setup --tools samtools=1.21 "
                "bedtools` (conda-forge and bioconda packages)."]
    pixi = pixi_exe()
    if pixi is None:
        return [f"Command-line tools ({', '.join(wanted)}): pixi not found. FAILED. Install it "
                "with the plugin installer option --with-pixi (no administrator rights; see "
                "docs/install-tools.md), then run `setup --tools` again."]
    ensure_gitignore(root, [".pixi/"])
    if not (root / "pixi.toml").is_file():
        cmd = [pixi, "init"]
        for ch in PIXI_CHANNELS:
            cmd += ["--channel", ch]
        for plat in dict.fromkeys([host_platform(), "linux-64"]):
            cmd += ["--platform", plat]
        code, _ = sh(cmd + ["--format", "pixi", "."], root)
        if code != 0:
            return report + ["pixi init FAILED (see the output above)."]
        report.append("pixi workspace created (pixi.toml; channels conda-forge then bioconda; "
                      f"platforms {', '.join(dict.fromkeys([host_platform(), 'linux-64']))}).")
    code, out = sh([pixi, "add", *specs] if specs else [pixi, "install"], root)
    if code != 0:
        report.append(f"pixi {'add' if specs else 'install'} FAILED for "
                      f"{', '.join(specs or wanted)} (see the output above).")
        if os.name == "nt" and "no candidates" in out.lower():
            report.append("bioconda publishes no native Windows builds: most bioinformatics "
                          "tools only install inside WSL2 (see docs/install-tools.md).")
        return report
    versions = cli_tool_versions(root)
    report.append("Command-line tools installed in the project (.pixi, locked in pixi.lock): "
                  + ", ".join(f"{n} {versions.get(n, '?')}" for n in wanted)
                  + ". Record these versions in REPRO.md.")
    return report


# --------------------------------------------------------------------------
# Recorded command runs
# --------------------------------------------------------------------------
MISSING_TOOL_RE = re.compile(
    r"command not found|is not recognized as an internal or external command"
    r"|there is no package called"
    r"|n'est pas reconnu en tant que commande|python was not found|python est introuvable"
    r"|^\S*sh(?:\.exe)?: (?:line )?\d*:? ?\S+: not found",
    re.IGNORECASE | re.MULTILINE)


def run_cmds(root: Path, cmds: List[str], timeout: int) -> Tuple[int, str]:
    worst, out, _ = run_cmds_each(root, cmds, timeout)
    return worst, out


JUNIT_DIR = STATE_DIR + "/junit"


def junit_request(cmd: str, index: int) -> Tuple[str, Dict[str, str]]:
    """Ask the test tool for a JUnit XML file, without changing the configured command:
    pytest through PYTEST_ADDOPTS, nf-test through --junitxml. Other tools: nothing."""
    path = f"{JUNIT_DIR}/cmd-{index}.xml"
    if "pytest" in cmd:
        opts = (os.environ.get("PYTEST_ADDOPTS", "") + f" --junitxml={path}").strip()
        return cmd, {"PYTEST_ADDOPTS": opts}
    if re.match(r'^\s*"?[^"\s]*nf-test(\.exe)?"?\s+test\b', cmd):
        return f"{cmd} --junitxml {path}", {}
    return cmd, {}


def run_cmds_each(root: Path, cmds: List[str], timeout: int, junit: bool = False
                  ) -> Tuple[int, str, List[Tuple[int, str]]]:
    """Run each command; return (first non-zero exit, combined output, per-command
    (exit, output)). With junit, test tools also write .bioinfo/junit/cmd-<i>.xml."""
    worst = 0
    chunks: List[str] = []
    each: List[Tuple[int, str]] = []
    base = tool_env(root) if cmds else None
    for i, cmd in enumerate(cmds):
        run, extra = junit_request(cmd, i) if junit else (cmd, {})
        env = {**(base or os.environ), **extra} if (extra or base) else None
        try:
            proc = subprocess.run(run, shell=True, cwd=root, capture_output=True, env=env,
                                  encoding="utf-8", errors="replace", timeout=timeout)
            code = proc.returncode
            out = (proc.stdout or "") + (proc.stderr or "")
        except subprocess.TimeoutExpired:
            code, out = 124, f"TIMEOUT after {timeout} s"
        chunks.append(f"$ {cmd}\n[exit {code}]\n{out[-4000:]}")
        each.append((code, out))
        if code != 0 and worst == 0:
            worst = code
    return worst, "\n".join(chunks), each


def valid_red(each: List[Tuple[int, str]]) -> bool:
    """A RED counts if at least one command fails for real (tests ran and failed) and no
    command is missing a tool."""
    if any(tool_missing(c, o) for c, o in each):
        return False
    return any(c != 0 and not looks_like_no_tests(c, o) for c, o in each)


def tool_missing(code: int, output: str) -> bool:
    low = output.lower()
    return code in (126, 127, 9009) or "[exit 127]" in output or "[exit 9009]" in output \
        or MISSING_TOOL_RE.search(output) is not None \
        or any(f"no module named '{t}'" in low or f"no module named {t}" in low
               for t in py_tools(["snakemake"]))


def looks_like_no_tests(code: int, output: str) -> bool:
    low = output.lower()
    return code == 5 or tool_missing(code, output) or "no tests ran" in low \
        or "collected 0 items" in low or "no test files found" in low \
        or "no tests to execute" in low \
        or re.search(r"\bran 0 tests\b", low) is not None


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
        together = phase == 0 and doc_complete(root, "PLAN.md")
        if together:
            entry["docs"]["PLAN.md"] = doc_digest(root, "PLAN.md")
        state.setdefault("approvals", {})[str(phase)] = entry
        msg = f"Approval recorded for phase {phase} ({PHASES[phase]})."
        if together:
            msg += (" It covers `.bioinfo/SPEC.md` and `.bioinfo/PLAN.md` as they are now: "
                    "the plan is approved together with the specification.")
        elif name:
            msg += f" It covers `.bioinfo/{name}` as it is now."
        rec = state.get("inputs")
        changed = input_changes(root, state) if rec else []
        if phase == 0 or rec is None or changed \
                or (rec or {}).get("entries") != spec_input_entries(root):
            lock_msg = lock_inputs(root, state)
            if changed:
                msg += (" Input data re-locked in its new version (the user accepted the "
                        "change of: " + ", ".join(changed) + "). " + lock_msg)
            else:
                msg += " " + lock_msg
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
    elif kind == "light":
        if phase != 0:
            msg = ("The light profile can only be chosen in phase 0 (scoping), before the SPEC "
                   "is approved: nothing changed.")
            journal(root, msg)
            return msg
        state["profile"] = "light"
        kept = swap_templates(root, to_light=True)
        msg = ("Light profile chosen: short SPEC (inputs locked), tests first, `check`, review "
               "by the reviewer agents; no PLAN, no approval of the review, no HTML report "
               "(two approvals: scoping and tests). `bioinfo full` returns to the full method.")
        if kept:
            msg += (" Already edited, kept as they are: " + ", ".join(kept) + " (remove what "
                    "does not apply, or write “Not applicable — light profile”).")
    elif kind == "full":
        was_light = is_light(state)
        state["profile"] = "full"
        kept = swap_templates(root, to_light=False) if was_light else []
        msg = "Full profile: the whole method applies from now on."
        if was_light and phase > 0:
            msg += " Steps already passed stay passed; the next gates follow the full method."
        if kept:
            msg += " Kept as they are: " + ", ".join(kept) + "."
    else:
        raise ValueError(kind)
    save_state(root, state)
    journal(root, msg)
    return msg


ALLOWED_NOW = {
    0: "Start with the intake: inspect the data, state what you observed, ask at most 4 "
       "questions the data cannot answer, each with a recommended answer and its reason, and "
       "wait for the answers, unless the user asks for the SPEC now: then write it with "
       "each recommended answer marked ASSUMPTION TO CONFIRM and ask the questions in the "
       "same message. Then write .bioinfo/SPEC.md (and config.json) and "
       ".bioinfo/PLAN.md: one “approved” covers both together. Run `setup` if tools are "
       "missing. No code, no tests.",
    1: "Write only .bioinfo/PLAN.md. No code, no tests.",
    2: "Write only tests and test data. No source code.",
    3: "Write the minimal code that makes the approved tests pass, then its developer doc "
       "in docs/dev/ (inputs, outputs, what it does, its tests). Log each choice you make "
       "yourself in .bioinfo/DECISIONS.md as you make it (one D<n> entry with its reason); "
       "ask the user only about what changes a result.",
    4: "Fix lint/type/contract/documentation issues; run `check` again.",
    5: "Write .bioinfo/REVIEW.md (assumption audit, positive controls, independent reviews by "
       "the reviewer agents, a decision on each remark); complete DECISIONS.md.",
    6: "Pin the environment (uv.lock, renv.lock, pixi.lock for command-line tools), write "
       ".bioinfo/REPRO.md (with each tool's version) and .bioinfo/REPORT.md, run `report` and "
       "`check`.",
}


ALLOWED_LIGHT = {
    0: "Light profile. Write the short .bioinfo/SPEC.md (question, inputs, conventions, "
       "statistics yes/no, outputs, assumptions) after the intake; one “approved”, no PLAN. "
       "No code, no tests.",
    5: "Light profile: launch the reviewer agents, write their remarks and a decision on each "
       "in .bioinfo/REVIEW.md; no user approval needed.",
    6: "Light profile: write .bioinfo/REPRO.md (lock file, each tool's version, re-run "
       "command); no HTML report required.",
}


def status_text(root: Path, state: Optional[Dict[str, Any]] = None, short: bool = False) -> str:
    state = state or load_state(root)
    phase = int(state.get("phase", 0))
    head = (f"[bioinfo] Task: {state.get('task', '?')} | Phase {phase}/{DONE} — {PHASES[phase]}"
            + (" | Profile: light" if is_light(state) else "")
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
    lines.append(f"State command: {script_cmd()} <status|setup|test|check|advance|report|doctor>"
                 + (" (in PowerShell, prefix it with `& `)" if os.name == "nt" else ""))
    if not short:
        allowed = ALLOWED_LIGHT.get(phase, ALLOWED_NOW[phase]) if is_light(state) \
            else ALLOWED_NOW[phase]
        lines.append(f"Allowed now: {allowed}")
        if is_light(state):
            lines.append("The light profile keeps the tests first, the checks and the agent "
                         "review; it only drops the PLAN, the approval of the review and the "
                         "HTML report.")
        rec = state.get("inputs") or {}
        if rec.get("files") and not state.get("paused"):
            entries = list(rec.get("entries") or [])
            shown = ", ".join(entries[:8]) + (f" and {len(entries) - 8} more" if
                                              len(entries) > 8 else "")
            lines.append(f"Locked inputs (read-only, never edit them): {shown}. To fix one, "
                         "handle it in the code and log it in DECISIONS.md, or write a "
                         "corrected copy under results/; only the user changes the original.")
        if phase == 5:
            agents = ["bioinfo-reviewer"] + required_reviewers(root)
            lines.append("Reviewer agents to launch (in parallel, one message): "
                         + ", ".join(agents) + ".")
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


def py_tools(langs: Iterable[str]) -> List[str]:
    """Python packages `setup` installs in the project .venv for these languages."""
    return list(PY_DEV_TOOLS) + (["snakemake"] if "snakemake" in langs else [])


def missing_py_tools(root: Path, tools: Optional[List[str]] = None) -> List[str]:
    tools = list(PY_DEV_TOOLS) if tools is None else tools
    py = venv_exe(root, "python")
    if not py.exists():
        return list(tools)
    missing = []
    for tool in tools:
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


def setup_python(root: Path, tools: Optional[List[str]] = None) -> List[str]:
    report: List[str] = []
    uv = shutil.which("uv")
    tools = list(PY_DEV_TOOLS) if tools is None else tools
    missing = missing_py_tools(root, tools)
    if not missing:
        report.append("Python: .venv already has " + ", ".join(tools) + ".")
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
    rules = [("python3 -m pytest", py_new), ("python -m pytest", py_new),
             ("ruff ", ruff_new + " "), ("mypy ", mypy_new + " ")]
    sm = venv_exe(root, "snakemake")
    if sm.exists():
        rules.append(("snakemake ", os.path.relpath(sm, root) + " "))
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


def update_config_languages(root: Path, wanted: List[str], explicit: bool) -> List[str]:
    """Set (phase 0, explicit) or extend the languages of config.json. Returns report lines."""
    path = root / STATE_DIR / CONFIG_FILE
    if not path.exists():
        return []
    cfg = load_config(root)
    current = list(cfg.get("languages", []))
    phase = int(load_state(root).get("phase", 0)) if state_path(root).exists() else 0
    report: List[str] = []
    if explicit and phase == 0:
        if wanted != current:
            fresh = detect_config(root, wanted)
            for k in ("languages", "test_cmds", "lint_cmds", "type_cmds"):
                cfg[k] = fresh[k]
            save_config(root, cfg)
            msg = (f"config.json languages set to {', '.join(wanted)} (was "
                   f"{', '.join(current) or 'none'}); commands rebuilt.")
            journal(root, "setup: " + msg)
            report.append(msg)
        return report
    if explicit and set(current) - set(wanted):
        report.append("Languages can only be removed in phase 0 (scoping); nothing was "
                      "removed. Only the user can decide to drop a test command later.")
    added = [lang for lang in wanted if lang not in current]
    for lang in added:
        cmds = lang_cmds(root, lang)
        if lang == "snakemake":  # widen the existing pytest run rather than add a second
            plain = python_cmds(root)["test_cmds"][0]
            cfg["test_cmds"] = [c for c in cfg.get("test_cmds", []) if c != plain]
        new: List[str] = []
        for k in ("test_cmds", "lint_cmds", "type_cmds"):
            fresh = [c for c in cmds[k] if c not in cfg.get(k, [])]
            cfg[k] = list(cfg.get(k, [])) + fresh
            new += fresh
        current.append(lang)
        msg = (f"added {LANG_LABEL[lang]} commands to config.json: "
               + ("; ".join(new) or "none needed"))
        journal(root, "setup: " + msg)
        report.append(msg[0].upper() + msg[1:] + ".")
    if added:
        cfg["languages"] = current
        save_config(root, cfg)
    return report


def setup_r(root: Path) -> List[str]:
    rscript = find_rscript()
    if rscript is None:
        return ["R not found (Rscript is neither on PATH nor in the usual install folders): "
                "install R, e.g. by re-running the plugin installer with --with-r "
                "(see docs/install-tools.md). FAILED."]
    report = [f"R: {rscript}"]
    missing = [pkg for pkg in ("testthat", "lintr")
               if subprocess.run([rscript, "-e", f"library({pkg})"],
                                 capture_output=True).returncode != 0]
    if missing and (root / "renv.lock").is_file():
        pkgs = ", ".join(f"'{m}'" for m in missing)
        proc = subprocess.run([rscript, "-e", f"renv::install(c({pkgs}))"], cwd=root,
                              capture_output=True, encoding="utf-8", errors="replace")
        if proc.returncode == 0:
            report.append(f"R packages installed in the project's renv library: "
                          f"{', '.join(missing)} (record them with renv::snapshot()).")
            missing = []
        else:
            report.append("renv::install failed: " + (proc.stdout + proc.stderr)[-300:])
    if missing:
        pkgs = ", ".join(f"'{m}'" for m in missing)
        report.append(f"R packages missing: {', '.join(missing)}. FAILED. Install them in the "
                      f"project with renv (Rscript -e \"renv::init(); renv::install(c({pkgs}))\")"
                      f" or for the user with Rscript -e \"install.packages(c({pkgs}))\".")
    else:
        report.append("R testthat and lintr: OK")
    return report


def cmd_setup(root: Path, args: Optional[List[str]] = None, tools_done: bool = False
              ) -> int:
    args = list(args or [])
    if "--tools" in args:
        i = args.index("--tools")
        specs = args[i + 1:]
        langs_args = args[:i]
        report = setup_cli_tools(root, specs)
        if langs_args:
            code = cmd_setup(root, langs_args, tools_done=True)
        else:
            code = 0
            if (root / STATE_DIR).exists():
                journal(root, "setup --tools: " + " | ".join(report))
            print("\n[bioinfo] Setup report:")
            for line in report:
                print(f"  - {line}")
        return 1 if any("FAILED" in r for r in report) else code
    args = [a.lower() for a in args]
    unknown = [a for a in args if a not in LANGUAGES]
    if unknown:
        print(f"Unknown language(s): {', '.join(unknown)}. Use: {', '.join(LANGUAGES)}.")
        return 2
    report: List[str] = []
    wanted = args or code_languages(root)
    report += update_config_languages(root, wanted, explicit=bool(args))
    cfg = load_config(root) if (root / STATE_DIR / CONFIG_FILE).exists() else {}
    langs = list(cfg.get("languages") or wanted or detect_languages(root))
    report.insert(0, f"Languages: {', '.join(langs)}")
    if "python" in langs or "snakemake" in langs:
        report += setup_python(root, py_tools(langs))
        note = ensure_pytest_pythonpath(root)
        if note:
            report.append(note)
        ensure_gitignore(root, [".venv/", ".bioinfo/state.tmp"])
    if "r" in langs:
        report += setup_r(root)
    if "nextflow" in langs:
        nf = [check_tool("Nextflow", ["nextflow", "-version"]),
              check_tool("nf-test", ["nf-test", "version"])]
        if any("not found" in r or r.endswith("failed.") for r in nf):
            nf.append("Install Java, Nextflow and nf-test without sudo with the plugin installer "
                      "option --with-nextflow (macOS, Linux, WSL2; see docs/install-tools.md).")
        report += nf
    if cfg.get("cli_tools") and not tools_done:
        report += setup_cli_tools(root, [])
    if (root / STATE_DIR / CONFIG_FILE).exists() and ("python" in langs or "snakemake" in langs) \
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
# --------------------------------------------------------------------------
# doctor: tools installed, tools needed, how to install the rest
# --------------------------------------------------------------------------
INSTALLER = ("curl -fsSL https://raw.githubusercontent.com/amandine-velt-code/"
             "bioinfo-claude-plugin/main/install.sh | bash -s -- --tools-only")
# name, purpose, version probe, install.sh flag (None: installed another way)
DOCTOR_TOOLS = (
    ("git", "version control, commits checked by the hooks", ["--version"], None),
    ("sh", "runs the plugin's hooks (Git Bash on Windows)", None, None),
    ("uv", "Python environment of the project (.venv)", ["--version"], "--with-uv"),
    ("pixi", "command-line tools of the project (samtools...)", ["--version"], "--with-pixi"),
    ("Rscript", "R projects", ["--version"], "--with-r"),
    ("java", "Nextflow", ["-version"], "--with-nextflow"),
    ("nextflow", "Nextflow pipelines", ["-version"], "--with-nextflow"),
    ("nf-test", "Nextflow tests", ["version"], "--with-nextflow"),
)


def doctor_os() -> str:
    return os.environ.get("BIOINFO_OS") or platform.system()


def needed_tools(root: Optional[Path]) -> Dict[str, str]:
    """Tool -> why this project needs it."""
    need = {"git": "always", "sh": "always"}
    if root is None:
        return need
    cfg = load_config(root)
    langs = cfg.get("languages") or detect_languages(root)
    if "python" in langs or "snakemake" in langs:
        need["uv"] = "Python/Snakemake project"
    if "r" in langs:
        need["Rscript"] = "R project"
    if "nextflow" in langs:
        for t in ("java", "nextflow", "nf-test"):
            need[t] = "Nextflow project"
    if cfg.get("cli_tools"):
        need["pixi"] = "command-line tools in config.json"
    return need


def find_tool(name: str) -> Optional[str]:
    if name == "pixi":
        return pixi_exe()
    if name == "Rscript":
        found = find_rscript()
        return shutil.which(found) if found == "Rscript" else found
    return shutil.which(name)


def tool_version(exe: str, probe: Optional[List[str]]) -> str:
    if not probe:
        return "found"
    try:
        proc = subprocess.run([exe] + probe, capture_output=True, text=True, timeout=30,
                              encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return "found (version unknown)"
    text = (proc.stdout or "") + (proc.stderr or "")
    m = re.search(r"\d+\.\d+(?:\.\d+)?(?:[-.\w]*)", text)
    return m.group(0) if m else "found (version unknown)"


def install_hint(name: str, flag: Optional[str], system: str) -> str:
    windows = system == "Windows"
    if name in ("git", "sh"):
        return ("install Git for Windows (it provides Git Bash and sh): "
                "https://git-scm.com/download/win" if windows else
                "install git with your package manager (apt install git, brew install git...)")
    if windows and flag == "--with-nextflow":
        return "Nextflow runs in WSL2 on Windows: open WSL and run there: " + INSTALLER + " " + flag
    return f"{INSTALLER} {flag}" + (" (in Git Bash)" if windows else "")


def cmd_doctor(root: Optional[Path]) -> int:
    system = doctor_os()
    need = needed_tools(root)
    print(f"[bioinfo] doctor — {system}, Python {platform.python_version()} "
          f"({'ok' if sys.version_info >= (3, 9) else 'too old: 3.9 or later needed'})"
          + (f", project {root}" if root else ", outside a bioinfo project"))
    rows, hints, missing_required = [], [], []
    for name, purpose, probe, flag in DOCTOR_TOOLS:
        exe = find_tool(name)
        required = name in need
        status = tool_version(exe, probe) if exe else ("missing, required" if required
                                                       else "missing")
        why = f"required: {need[name]}" if required else "optional"
        rows.append((name, status, f"{purpose} ({why})"))
        if not exe:
            hint = install_hint(name, flag, system)
            same = next((i for i, h in enumerate(hints) if h.endswith(": " + hint)), None)
            if same is None:
                hints.append(f"  {name}: {hint}")
            else:
                hints[same] = hints[same].replace(":", f", {name}:", 1)
            if required:
                missing_required.append(name)
    if root is not None and "snakemake" in (load_config(root).get("languages") or []):
        found = venv_exe(root, "snakemake").exists()
        rows.append(("snakemake", "found in .venv" if found else "missing, required",
                     "Snakemake workflows (required: Snakemake project)"))
        if not found:
            hints.append(f"  snakemake: run `{script_cmd()} setup` (installs it in .venv)")
            missing_required.append("snakemake")
    width = max(len(r[0]) for r in rows) + 2
    swidth = max(len(r[1]) for r in rows) + 2
    for name, status, what in rows:
        print(f"  {name.ljust(width)}{status.ljust(swidth)}{what}")
    if hints:
        print("To install what is missing:")
        print("\n".join(hints))
    if missing_required:
        print("[bioinfo] Missing for this project: " + ", ".join(missing_required) + ".")
        return 1
    print("[bioinfo] Everything this " + ("project" if root else "setup")
          + " needs is installed.")
    return 0


def missing_needed_tools(root: Path) -> List[str]:
    """Fast check for the session start (no version probe)."""
    return [t for t in needed_tools(root) if not find_tool(t)]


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


TASK_DOCS = ("SPEC.md", "PLAN.md", "DECISIONS.md", "REVIEW.md", "REPRO.md", "REPORT.md",
             "METHODS.md")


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
    jdir = root / JUNIT_DIR
    try:  # results per test, for the report; never needed for a gate
        shutil.rmtree(jdir, ignore_errors=True)
        jdir.mkdir(parents=True, exist_ok=True)
        want_junit = True
    except OSError:
        want_junit = False
    code, out, each = run_cmds_each(root, test_cmds, timeout, junit=want_junit)
    junit = report_html.parse_junit(sorted(jdir.glob("cmd-*.xml"))) if want_junit else None
    empty = [cmd for cmd, (c, o) in zip(test_cmds, each) if c == 0 and looks_like_no_tests(c, o)]
    if empty:  # e.g. nf-test: "No tests to execute." with exit 0
        code = 5
        out += ("\n[bioinfo] A test command ran no test (" + "; ".join(empty) + "): this is not "
                "green. Write the tests, or check where the tool looks for them (pytest "
                "testpaths, nf-test.config testsDir).")
    test_code = code
    extra: List[str] = []
    if full:
        extra = list(cfg.get("lint_cmds", [])) + list(cfg.get("type_cmds", []))
        ecode, eout = run_cmds(root, extra, timeout) if extra else (0, "")
        out = out + "\n" + eout
        code = code or ecode
        docs_cfg = cfg.get("docs", {"dev_dir": "docs/dev", "required": True})
        if docs_cfg.get("required", True):
            info = scan(root)
            scripts = [p for p in info["source_files"] if is_code_file(p)]
            dproblems, stats = docs_check.coverage(
                root, scripts, info["test_files"], docs_cfg.get("dev_dir", "docs/dev"))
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
    for key in ("last_test", "last_check") if full else ("last_test",):
        if junit:
            state[key]["junit"] = junit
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
        elif not valid_red(each):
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
    rows = tool_rows(root)
    methods.update_methods(doc_path(root, "METHODS.md"), plugin_root() / "templates" / "METHODS.md",
                           doc_path(root, "references.bib"), rows)
    report_html.build_report(root, state, cfg, info["test_files"], docs_check.test_names, out,
                             check_current=run_is_current(root, state, "last_check"),
                             input_changes=input_changes(root, state), tools=rows)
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
    if phase == 0 and is_light(state):
        state["phase"] = 2
        save_state(root, state)
        journal(root, "Phase 1 → 2: no PLAN in the light profile.")
        print("[bioinfo] Light profile: no PLAN, phase 1 skipped.")
    elif phase == 0 and not gate_problems(root, state):
        state["phase"] = 2
        save_state(root, state)
        journal(root, "Phase 1 → 2: SPEC and PLAN were approved together in phase 0.")
        print("[bioinfo] The plan was approved together with the specification: phase 1 "
              "passed.")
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
        return cmd_setup(find_root() or Path.cwd().resolve(), args)
    if cmd == "doctor":
        return cmd_doctor(find_root())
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
