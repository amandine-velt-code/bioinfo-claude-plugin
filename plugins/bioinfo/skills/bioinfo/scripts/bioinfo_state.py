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
    new "<task>"      archive the finished task and start a new one
    status            show the current phase and what is missing to move on
    test              run the test commands and record the result
    check             run tests + lint + type checks and record the result
    advance           move to the next phase if the gate is passed
    report            build the self-contained HTML analysis report in reports/

User approvals, overrides and pauses are NOT available from the command line:
only the UserPromptSubmit hook records them, from what the user types.

Standard library only (Python >= 3.8).
"""
from __future__ import annotations

import datetime as _dt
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

PY_DEV_TOOLS = ["pytest", "hypothesis", "ruff", "mypy", "pandera", "pydantic"]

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


def find_root(start: Optional[str] = None) -> Optional[Path]:
    """Root of the project in bioinfo mode (directory holding .bioinfo/state.json)."""
    candidates: List[Path] = []
    env_dir = os.environ.get("CLAUDE_PROJECT_DIR")
    if start:
        candidates.append(Path(start))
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
        return json.load(fh)


def save_state(root: Path, state: Dict[str, Any]) -> None:
    path = state_path(root)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)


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
    with open(root / STATE_DIR / CONFIG_FILE, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def journal(root: Path, message: str) -> None:
    with open(root / STATE_DIR / JOURNAL_FILE, "a", encoding="utf-8") as fh:
        fh.write(f"- {now_iso()} — {message}\n")


def plugin_root() -> Path:
    # skills/bioinfo/scripts/bioinfo_state.py -> plugin root
    return Path(__file__).resolve().parents[3]


def script_cmd() -> str:
    return f'python3 "{Path(__file__).resolve()}"'


# --------------------------------------------------------------------------
# File classification
# --------------------------------------------------------------------------
def rel_parts(root: Path, path: Path) -> Tuple[str, ...]:
    try:
        return path.resolve().relative_to(root.resolve()).parts
    except ValueError:
        return path.parts


def is_code_file(path: Path) -> bool:
    name = path.name.lower()
    if name in CODE_NAMES or name.endswith(".nf.test"):
        return True
    return path.suffix.lower() in CODE_EXT


def is_test_file(root: Path, path: Path) -> bool:
    name = path.name.lower()
    if name.startswith(("test_", "test-")):
        return True
    if name.endswith(("_test.py", "_test.r", ".nf.test", ".test.nf")):
        return True
    if name in {"conftest.py", "setup.r", "helper.r"}:
        return True
    parts = [p.lower() for p in rel_parts(root, path)[:-1]]
    return any(p in TEST_DIR_NAMES for p in parts)


def classify(root: Path, path: Path) -> str:
    """Return 'state', 'config', 'bioinfo_doc', 'test', 'source' or 'other'."""
    parts = rel_parts(root, path)
    if parts and parts[0] == STATE_DIR:
        if len(parts) == 2 and parts[1] in (STATE_FILE, "state.tmp", JOURNAL_FILE):
            return "state"
        if len(parts) == 2 and parts[1] == CONFIG_FILE:
            return "config"
        if len(parts) >= 2 and parts[1] == "history":
            return "state"
        return "bioinfo_doc"
    if parts and parts[0] in {".venv", "venv"}:
        return "other"
    if is_test_file(root, path):
        return "test"
    if is_code_file(path):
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
            tests.append(p)  # test code and test data both count for freshness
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
        "source_files": sources,
    }


# --------------------------------------------------------------------------
# Configuration detection
# --------------------------------------------------------------------------
def venv_bin(root: Path) -> Path:
    return root / ".venv" / ("Scripts" if os.name == "nt" else "bin")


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
    vb = venv_bin(root)
    if (vb / "python").exists() or (vb / "python.exe").exists():
        rel = os.path.relpath(vb, root)
        py, ruff, mypy = f"{rel}/python", f"{rel}/ruff", f"{rel}/mypy"
    else:
        py, ruff, mypy = "python3", "ruff", "mypy"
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
        cfg["test_cmds"].append(
            "Rscript -e 'testthat::test_dir(\"tests/testthat\", stop_on_failure = TRUE)'")
        cfg["lint_cmds"].append("Rscript -e 'quit(status = length(lintr::lint_dir(\"R\")) > 0)'")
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


def approval_after(state: Dict[str, Any], phase: int, mtime: float) -> bool:
    ts = iso_to_ts(state.get("approvals", {}).get(str(phase)))
    return ts > 0 and ts + 1 >= mtime


def run_fresh(run: Optional[Dict[str, Any]], *mtimes: float) -> bool:
    if not run:
        return False
    return iso_to_ts(run.get("time")) + 1 >= max(mtimes or (0.0,))


def gate_problems(root: Path, state: Dict[str, Any]) -> List[str]:
    """What is missing to leave the current phase (empty list = gate passed)."""
    phase = int(state.get("phase", 0))
    problems: List[str] = []
    info = scan(root)
    code_mtime = max(info["tests_mtime"], info["sources_mtime"])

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

    def need_approval(mtime: float, what: str) -> None:
        if not approval_after(state, phase, mtime):
            problems.append(
                f"User approval missing for {what} (the user must send a message "
                "starting with “approved”).")

    if phase == 0:
        p = need_doc("SPEC.md")
        if p:
            need_approval(p.stat().st_mtime, "the specification")
    elif phase == 1:
        p = need_doc("PLAN.md")
        if p:
            need_approval(p.stat().st_mtime, "the plan")
    elif phase == 2:
        if info["n_test_files"] == 0:
            problems.append("No test file found.")
        red = state.get("red_run")
        if not red:
            problems.append("No RED run recorded: run `test` and confirm the failure.")
        elif not run_fresh(red, info["tests_mtime"]):
            problems.append("Tests changed since the last RED run: run `test` again.")
        need_approval(info["tests_mtime"], "the tests")
    elif phase == 3:
        last = state.get("last_test")
        if not last or last.get("exit") != 0:
            problems.append("Tests are not green: run `test` until they pass.")
        elif not run_fresh(last, code_mtime):
            problems.append("Code changed since the last green run: run `test` again.")
        approved_tests = iso_to_ts(state.get("approvals", {}).get("2"))
        if info["tests_mtime"] > approved_tests + 1 and not approval_after(
                state, 3, info["tests_mtime"]):
            problems.append(
                "Tests were modified after they were approved: show the test diff to "
                "the user and get a new “approved”.")
    elif phase in (4, 6):
        last = state.get("last_check")
        if not last or last.get("exit") != 0:
            problems.append("Full verification is not green: run `check`.")
        elif not run_fresh(last, code_mtime):
            problems.append("Code changed since the last green `check`: run it again.")
        if phase == 6:
            need_doc("REPRO.md")
            rep_md = need_doc("REPORT.md")
            rep_state = state.get("report")
            if rep_md:
                sources = [rep_md] + [doc_path(root, n) for n in
                                      ("DECISIONS.md", "REVIEW.md", "REPRO.md")]
                newest_doc = max((x.stat().st_mtime for x in sources if x.is_file()), default=0)
                if not rep_state or not Path(rep_state.get("path", "")).is_file():
                    problems.append("HTML report not generated: run `report`.")
                elif not run_fresh(rep_state, newest_doc, code_mtime):
                    problems.append("The HTML report is older than REPORT.md, the other "
                                    ".bioinfo documents or the code: run `report` again.")
    elif phase == 5:
        p = need_doc("REVIEW.md")
        if p:
            need_approval(p.stat().st_mtime, "the scientific review")
        dec = doc_path(root, "DECISIONS.md")
        dec_text = re.sub(r"<!--.*?-->", "", dec.read_text(encoding="utf-8"), flags=re.DOTALL) \
            if dec.is_file() else ""
        if not re.search(r"^###\s+D\d+", dec_text, re.MULTILINE):
            problems.append("`.bioinfo/DECISIONS.md` has no recorded decision (### D1 …).")
    return problems


# --------------------------------------------------------------------------
# Recorded command runs
# --------------------------------------------------------------------------
def run_cmds(root: Path, cmds: List[str], timeout: int) -> Tuple[int, str]:
    worst = 0
    chunks: List[str] = []
    for cmd in cmds:
        try:
            proc = subprocess.run(cmd, shell=True, cwd=root, capture_output=True,
                                  text=True, timeout=timeout)
            code = proc.returncode
            out = (proc.stdout or "") + (proc.stderr or "")
        except subprocess.TimeoutExpired:
            code, out = 124, f"TIMEOUT after {timeout} s"
        chunks.append(f"$ {cmd}\n[exit {code}]\n{out[-4000:]}")
        if code != 0 and worst == 0:
            worst = code
    return worst, "\n".join(chunks)


def looks_like_no_tests(code: int, output: str) -> bool:
    low = output.lower()
    return code in (5, 126, 127) or "no tests ran" in low or "command not found" in low \
        or "no module named pytest" in low or "collected 0 items" in low


# --------------------------------------------------------------------------
# API used by the hooks
# --------------------------------------------------------------------------
def record_user_event(root: Path, kind: str, detail: str = "") -> str:
    state = load_state(root)
    phase = int(state.get("phase", 0))
    if kind == "approve":
        state.setdefault("approvals", {})[str(phase)] = now_iso()
        msg = f"User approval recorded for phase {phase} ({PHASES[phase]})."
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
    lines.append(f"State command: {script_cmd()} <status|setup|test|check|advance|report>")
    if not short:
        lines.append(f"Allowed now: {ALLOWED_NOW[phase]}")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Environment setup (uv)
# --------------------------------------------------------------------------
def sh(cmd: List[str], cwd: Path) -> Tuple[int, str]:
    print("$ " + " ".join(cmd), flush=True)
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=1800)
    except FileNotFoundError as exc:
        return 127, str(exc)
    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0:
        print(out[-3000:])
    return proc.returncode, out


def missing_py_tools(root: Path) -> List[str]:
    py = venv_bin(root) / ("python.exe" if os.name == "nt" else "python")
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


def setup_python(root: Path) -> List[str]:
    report: List[str] = []
    uv = shutil.which("uv")
    missing = missing_py_tools(root)
    if not missing:
        report.append("Python: .venv already has " + ", ".join(PY_DEV_TOOLS) + ".")
        return report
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
        code, _ = sh([uv, "pip", "install", "--python", str(venv_bin(root) / "python"),
                      *missing], root)
        report.append(f"Python: {'installed' if code == 0 else 'FAILED to install'} "
                      f"{', '.join(missing)} in .venv with uv"
                      + ("" if has_project_table(root) else
                         " (no [project] in pyproject.toml, so nothing was locked; "
                         "consider `uv init --bare` then `bioinfo setup` again)."))
        return report
    report.append("Python: uv not found — falling back to venv + pip (slower). "
                  "Install uv: https://docs.astral.sh/uv/getting-started/installation/")
    if not (root / ".venv").exists():
        sh([sys.executable, "-m", "venv", ".venv"], root)
    code, _ = sh([str(venv_bin(root) / "python"), "-m", "pip", "install", "-q", *missing], root)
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
    with open(pp, "a", encoding="utf-8") as fh:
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
        with open(gi, "a", encoding="utf-8") as fh:
            if text and not text.endswith("\n"):
                fh.write("\n")
            fh.write("# bioinfo mode\n" + "\n".join(add) + "\n")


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
                      + " (install with: Rscript -e 'install.packages(c(\"testthat\","
                        "\"lintr\"))', or renv::install())")
    if "nextflow" in langs:
        report.append(check_tool("Nextflow", ["nextflow", "-version"]))
        report.append(check_tool("nf-test", ["nf-test", "version"]))
    # Point the recorded commands at the project environment (interpreter paths only).
    if (root / STATE_DIR / CONFIG_FILE).exists() and "python" in langs:
        cfg = load_config(root)
        new = python_cmds(root)
        changed = False
        for key in ("test_cmds", "lint_cmds", "type_cmds"):
            cmds = cfg.get(key, [])
            for i, c in enumerate(cmds):
                for tool, repl in (("python3 -m pytest", new["test_cmds"][0].rsplit(" -q", 1)[0]),
                                   ("ruff ", new["lint_cmds"][0].split(" ", 1)[0] + " "),
                                   ("mypy ", new["type_cmds"][0].split(" ", 1)[0] + " ")):
                    if c.startswith(tool) and not c.startswith(repl):
                        cmds[i] = repl + c[len(tool):]
                        changed = True
        if changed:
            save_config(root, cfg)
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
        "version": 1, "task": task, "phase": 0, "created": now_iso(), "paused": False,
        "approvals": {}, "overrides": [], "red_run": None, "last_test": None,
        "last_check": None, "report": None,
    }


def cmd_init(task: str, root: Path) -> int:
    bdir = root / STATE_DIR
    if (bdir / STATE_FILE).exists():
        print("Bioinfo mode is already active here. Use `status` or `new`.")
        return 1
    bdir.mkdir(exist_ok=True)
    save_state(root, fresh_state(task))
    if not (bdir / CONFIG_FILE).exists():
        save_config(root, detect_config(root))
    for doc in ("SPEC.md", "PLAN.md", "DECISIONS.md", "REVIEW.md", "REPRO.md", "REPORT.md"):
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
    if int(state.get("phase", 0)) != DONE:
        print("The current task is not done. Finish it, or get an override from the "
              "user, before starting another one.")
        return 1
    hist = root / STATE_DIR / "history" / _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    hist.mkdir(parents=True)
    for doc in ("SPEC.md", "PLAN.md", "DECISIONS.md", "REVIEW.md", "REPRO.md", "REPORT.md", STATE_FILE):
        p = root / STATE_DIR / doc
        if p.exists():
            shutil.move(str(p), hist / doc)
    save_state(root, fresh_state(task))
    for doc in ("SPEC.md", "PLAN.md", "DECISIONS.md", "REVIEW.md", "REPRO.md", "REPORT.md"):
        copy_template(doc, root / STATE_DIR / doc)
    journal(root, f"New task: {task} (previous one archived in {hist.name})")
    print(status_text(root))
    return 0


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
    state["last_test"] = {"time": started, "exit": code, "cmds": test_cmds}
    record = {"time": started, "exit": code, "cmds": test_cmds}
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
        state["last_check"] = {"time": started, "exit": code, "cmds": test_cmds + extra}
    print(out)
    low = out.lower()
    tool_missing = "[exit 127]" in out or "command not found" in low or any(
        f"no module named '{t}'" in low or f"no module named {t}" in low for t in PY_DEV_TOOLS)
    if not tool_missing and re.search(r"no module named '?[\w.]+", low):
        print("\n[bioinfo] The project's own package cannot be imported by the tests. With a "
              "src/ layout, set `pythonpath = [\"src\"]` in [tool.pytest.ini_options] "
              f"(`{script_cmd()} setup` does it), or add a [build-system] so uv installs the "
              "package. In phase 2 this is an acceptable RED only if the module does not "
              "exist yet.")
    if tool_missing:
        print("\n[bioinfo] A tool seems to be missing (exit 127 / module not found). Run "
              f"`{script_cmd()} setup`. If a command itself must change, only the user may "
              "edit .bioinfo/config.json after phase 0: tell them, do not work around it.")
    phase = int(state.get("phase", 0))
    if phase == 2 and not full:
        if code == 0:
            print("\n[bioinfo] WARNING: tests already pass in the RED phase. Either they test "
                  "nothing new or the code already exists. Fix them so they fail for the "
                  "right reason.")
        elif looks_like_no_tests(code, out):
            print("\n[bioinfo] This is not a valid RED (no test ran, or a tool is missing). "
                  "Fix the environment or the tests.")
        else:
            state["red_run"] = record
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
    report_html.build_report(root, state, cfg, info["test_files"], docs_check.test_names, out)
    state["report"] = {"time": started, "path": str(out)}
    save_state(root, state)
    journal(root, f"HTML report generated: {out.relative_to(root)}")
    print(f"[bioinfo] Report written: {out.relative_to(root)} ({out.stat().st_size // 1024} KB, "
          "self-contained: images are embedded, it can be shared as a single file).")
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
