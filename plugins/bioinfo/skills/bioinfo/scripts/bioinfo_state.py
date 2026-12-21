#!/usr/bin/env python3
"""Moteur d'état du mode bioinfo.

Le mode est actif dans un projet dès qu'il contient un dossier `.bioinfo/`
avec un `state.json`. Ce script gère les phases, les portes (gates) et
l'exécution enregistrée des tests et vérifications.

Commandes (à lancer depuis la racine du projet) :
    init "<tâche>"      active le mode et crée .bioinfo/
    new "<tâche>"       archive la tâche terminée et en démarre une nouvelle
    status              affiche la phase et ce qui manque pour avancer
    test                lance la commande de tests et enregistre le résultat
    check               lance tests + lint + types et enregistre le résultat
    advance             passe à la phase suivante si la porte est franchie

Les validations utilisateur, dérogations et pauses ne sont PAS accessibles
en ligne de commande : seul le hook UserPromptSubmit les enregistre, à partir
de ce que l'utilisatrice tape elle-même.

Stdlib uniquement (Python >= 3.8).
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

STATE_DIR = ".bioinfo"
STATE_FILE = "state.json"
CONFIG_FILE = "config.json"
JOURNAL_FILE = "journal.md"

PHASES = [
    "Cadrage (SPEC.md)",
    "Plan (PLAN.md)",
    "Tests d'abord (RED)",
    "Implémentation (GREEN)",
    "Vérification complète",
    "Revue scientifique (REVIEW.md)",
    "Reproductibilité et livraison (REPRO.md)",
    "Terminé",
]
DONE = len(PHASES) - 1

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
TEST_DIR_NAMES = {"tests", "test", "testthat", "testdata", "fixtures"}


# --------------------------------------------------------------------------
# Utilitaires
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
    """Racine du projet en mode bioinfo (dossier contenant .bioinfo/state.json)."""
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


def journal(root: Path, message: str) -> None:
    with open(root / STATE_DIR / JOURNAL_FILE, "a", encoding="utf-8") as fh:
        fh.write(f"- {now_iso()} — {message}\n")


def plugin_root() -> Path:
    # skills/bioinfo/scripts/bioinfo_state.py -> racine du plugin
    return Path(__file__).resolve().parents[3]


def script_cmd() -> str:
    return f'python3 "{Path(__file__).resolve()}"'


# --------------------------------------------------------------------------
# Classification des fichiers
# --------------------------------------------------------------------------
def rel_parts(root: Path, path: Path) -> Tuple[str, ...]:
    try:
        return path.resolve().relative_to(root.resolve()).parts
    except ValueError:
        return path.parts


def is_code_file(path: Path) -> bool:
    name = path.name.lower()
    if name in CODE_NAMES:
        return True
    if name.endswith(".nf.test"):
        return True
    return path.suffix.lower() in CODE_EXT


def is_test_file(root: Path, path: Path) -> bool:
    name = path.name.lower()
    if name.startswith("test_") or name.startswith("test-"):
        return True
    if name.endswith(("_test.py", "_test.r", ".nf.test", ".test.nf")):
        return True
    if name in {"conftest.py", "setup.r", "helper.r"}:
        return True
    parts = [p.lower() for p in rel_parts(root, path)[:-1]]
    return any(p in TEST_DIR_NAMES for p in parts)


def classify(root: Path, path: Path) -> str:
    """Retourne 'state', 'config', 'bioinfo_doc', 'test', 'source' ou 'other'."""
    parts = rel_parts(root, path)
    if parts and parts[0] == STATE_DIR:
        if len(parts) == 2 and parts[1] in (STATE_FILE, STATE_FILE.replace(".json", ".tmp")):
            return "state"
        if len(parts) == 2 and parts[1] == CONFIG_FILE:
            return "config"
        if len(parts) >= 2 and parts[1] == JOURNAL_FILE:
            return "state"
        if len(parts) >= 2 and parts[1] == "history":
            return "state"
        return "bioinfo_doc"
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
            if in_tests and not d.startswith("."):
                return True  # tout ce qui est sous tests/ (y compris tests/data) est suivi
            return d not in ignore and not d.startswith(".")

        dirnames[:] = [d for d in dirnames if keep(d)]
        for f in filenames:
            yield Path(dirpath) / f


def scan(root: Path) -> Dict[str, Any]:
    cfg = load_config(root)
    tests: List[Path] = []
    sources: List[Path] = []
    for p in iter_tracked(root, cfg.get("ignore_dirs", [])):
        kind = classify(root, p)
        if kind == "test" and is_code_file(p):
            tests.append(p)
        elif kind == "test":
            # données de test, fixtures : comptent pour la fraîcheur
            tests.append(p)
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

    test_code = [p for p in tests if is_code_file(p)]
    return {
        "n_test_files": len(test_code),
        "n_source_files": len(sources),
        "tests_mtime": newest(tests),
        "sources_mtime": newest(sources),
    }


# --------------------------------------------------------------------------
# Détection de la configuration
# --------------------------------------------------------------------------
def detect_config(root: Path) -> Dict[str, Any]:
    has = lambda *names: any((root / n).exists() for n in names)  # noqa: E731
    py = has("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt") or any(
        root.glob("*.py")
    ) or (root / "src").is_dir()
    r = has("DESCRIPTION", "renv.lock") or any(root.glob("*.R")) or (root / "tests" / "testthat").is_dir()
    nf = has("main.nf", "nextflow.config")

    test_cmds: List[str] = []
    lint_cmds: List[str] = []
    type_cmds: List[str] = []
    languages: List[str] = []
    if py or not (r or nf):
        languages.append("python")
        test_cmds.append("python3 -m pytest -q")
        lint_cmds.append("ruff check .")
        type_cmds.append("mypy src" if (root / "src").is_dir() else "mypy .")
    if r:
        languages.append("r")
        test_cmds.append("Rscript -e 'testthat::test_dir(\"tests/testthat\", stop_on_failure = TRUE)'")
        lint_cmds.append("Rscript -e 'quit(status = length(lintr::lint_dir(\"R\")) > 0)'")
    if nf:
        languages.append("nextflow")
        test_cmds.append("nf-test test")
        lint_cmds.append("nextflow lint .")
    return {
        "languages": languages,
        "test_cmds": test_cmds,
        "lint_cmds": lint_cmds,
        "type_cmds": type_cmds,
        "ignore_dirs": [],
        "timeout_s": 1800,
        "_note": (
            "Modifiable uniquement en phase 0 (cadrage). Toute commande vide "
            "ou neutralisée doit être justifiée dans SPEC.md et validée."
        ),
    }


# --------------------------------------------------------------------------
# Portes (gates)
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
    """Liste de ce qui manque pour quitter la phase courante (vide = OK)."""
    phase = int(state.get("phase", 0))
    problems: List[str] = []
    info = scan(root)
    code_mtime = max(info["tests_mtime"], info["sources_mtime"])

    def need_doc(name: str) -> Optional[Path]:
        p = doc_path(root, name)
        if not p.is_file() or p.stat().st_size < 200:
            problems.append(f"`.bioinfo/{name}` absent ou trop court.")
            return None
        if "À COMPLÉTER" in p.read_text(encoding="utf-8", errors="replace"):
            problems.append(f"`.bioinfo/{name}` contient encore des « À COMPLÉTER ».")
        return p

    def need_approval(mtime: float, what: str) -> None:
        if not approval_after(state, phase, mtime):
            problems.append(
                f"Validation de l'utilisatrice manquante pour {what} "
                "(elle doit écrire un message commençant par « validé »)."
            )

    if phase == 0:
        p = need_doc("SPEC.md")
        if p:
            need_approval(p.stat().st_mtime, "la spécification")
    elif phase == 1:
        p = need_doc("PLAN.md")
        if p:
            need_approval(p.stat().st_mtime, "le plan")
    elif phase == 2:
        if info["n_test_files"] == 0:
            problems.append("Aucun fichier de test trouvé.")
        red = state.get("red_run")
        if not red:
            problems.append("Aucun échec RED enregistré : lancer `test` et constater l'échec.")
        elif not run_fresh(red, info["tests_mtime"]):
            problems.append("Les tests ont changé depuis le dernier RED : relancer `test`.")
        need_approval(info["tests_mtime"], "les tests")
    elif phase == 3:
        last = state.get("last_test")
        if not last or last.get("exit") != 0:
            problems.append("Les tests ne sont pas verts : lancer `test` jusqu'au vert.")
        elif not run_fresh(last, code_mtime):
            problems.append("Du code a changé depuis le dernier passage vert : relancer `test`.")
        approved_tests = iso_to_ts(state.get("approvals", {}).get("2"))
        if info["tests_mtime"] > approved_tests + 1 and not approval_after(
            state, 3, info["tests_mtime"]
        ):
            problems.append(
                "Des tests ont été modifiés après leur validation : montrer le diff "
                "des tests à l'utilisatrice et obtenir un « validé »."
            )
    elif phase in (4, 6):
        last = state.get("last_check")
        if not last or last.get("exit") != 0:
            problems.append("La vérification complète n'est pas verte : lancer `check`.")
        elif not run_fresh(last, code_mtime):
            problems.append("Du code a changé depuis le dernier `check` vert : le relancer.")
        if phase == 6:
            need_doc("REPRO.md")
    elif phase == 5:
        p = need_doc("REVIEW.md")
        if p:
            need_approval(p.stat().st_mtime, "la revue scientifique")
    return problems


# --------------------------------------------------------------------------
# Exécution des commandes enregistrées
# --------------------------------------------------------------------------
def run_cmds(root: Path, cmds: List[str], timeout: int) -> Tuple[int, str]:
    worst = 0
    chunks: List[str] = []
    for cmd in cmds:
        try:
            proc = subprocess.run(
                cmd, shell=True, cwd=root, capture_output=True, text=True,
                timeout=timeout,
            )
            code = proc.returncode
            out = (proc.stdout or "") + (proc.stderr or "")
        except subprocess.TimeoutExpired:
            code, out = 124, f"TIMEOUT après {timeout} s"
        chunks.append(f"$ {cmd}\n[exit {code}]\n{out[-4000:]}")
        if code != 0 and worst == 0:
            worst = code
    return worst, "\n".join(chunks)


def looks_like_no_tests(code: int, output: str) -> bool:
    low = output.lower()
    return code in (5, 126, 127) or "no tests ran" in low or "command not found" in low \
        or "no module named pytest" in low or "collected 0 items" in low


# --------------------------------------------------------------------------
# API utilisée par les hooks
# --------------------------------------------------------------------------
def record_user_event(root: Path, kind: str, detail: str = "") -> str:
    state = load_state(root)
    phase = int(state.get("phase", 0))
    if kind == "approve":
        state.setdefault("approvals", {})[str(phase)] = now_iso()
        msg = f"Validation utilisatrice enregistrée pour la phase {phase} ({PHASES[phase]})."
    elif kind == "derogation":
        state.setdefault("derogations", []).append(
            {"phase": phase, "reason": detail, "time": now_iso(), "used": False}
        )
        msg = f"Dérogation enregistrée pour la phase {phase} : {detail}"
    elif kind == "pause":
        state["paused"] = True
        msg = "Mode bioinfo en pause (garde-fous désactivés jusqu'à « bioinfo reprise »)."
    elif kind == "resume":
        state["paused"] = False
        msg = "Mode bioinfo réactivé."
    else:
        raise ValueError(kind)
    save_state(root, state)
    journal(root, msg)
    return msg


def status_text(root: Path, state: Optional[Dict[str, Any]] = None, short: bool = False) -> str:
    state = state or load_state(root)
    phase = int(state.get("phase", 0))
    head = (
        f"[bioinfo] Tâche : {state.get('task', '?')} | Phase {phase}/{DONE} — {PHASES[phase]}"
        + (" | EN PAUSE" if state.get("paused") else "")
    )
    if phase == DONE:
        return head + "\nTâche terminée. Nouvelle tâche : `new \"<tâche>\"`."
    problems = gate_problems(root, state)
    lines = [head]
    if problems:
        lines.append("Pour franchir la porte de cette phase :")
        lines += [f"  - {p}" for p in problems]
    else:
        lines.append("Porte franchissable : lancer `advance`.")
    lines.append(f"Commande d'état : {script_cmd()} <status|test|check|advance>")
    if short:
        return "\n".join(lines)
    allowed = {
        0: "Écrire seulement .bioinfo/SPEC.md (et config.json). Aucun code, aucun test.",
        1: "Écrire seulement .bioinfo/PLAN.md. Aucun code, aucun test.",
        2: "Écrire seulement des tests et des données de test. Aucun code source.",
        3: "Écrire le code minimal pour faire passer les tests validés.",
        4: "Corriger lint/types/contrats ; relancer `check`.",
        5: "Rédiger .bioinfo/REVIEW.md (audit des hypothèses, contrôles positifs).",
        6: "Figer l'environnement, documenter, rédiger .bioinfo/REPRO.md, `check`.",
    }[phase]
    lines.append(f"Autorisé maintenant : {allowed}")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Commandes CLI
# --------------------------------------------------------------------------
def copy_template(name: str, dest: Path) -> None:
    src = plugin_root() / "templates" / name
    if src.is_file() and not dest.exists():
        shutil.copyfile(src, dest)


def fresh_state(task: str) -> Dict[str, Any]:
    return {
        "version": 1,
        "task": task,
        "phase": 0,
        "created": now_iso(),
        "paused": False,
        "approvals": {},
        "derogations": [],
        "red_run": None,
        "last_test": None,
        "last_check": None,
    }


def cmd_init(task: str, root: Path) -> int:
    bdir = root / STATE_DIR
    if (bdir / STATE_FILE).exists():
        print("Le mode bioinfo est déjà actif ici. Utiliser `status` ou `new`.")
        return 1
    bdir.mkdir(exist_ok=True)
    save_state(root, fresh_state(task))
    cfg_path = bdir / CONFIG_FILE
    if not cfg_path.exists():
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump(detect_config(root), fh, indent=2, ensure_ascii=False)
            fh.write("\n")
    for doc in ("SPEC.md", "PLAN.md", "REVIEW.md", "REPRO.md"):
        copy_template(doc, bdir / doc)
    journal(root, f"Mode bioinfo activé — tâche : {task}")
    print(status_text(root))
    return 0


def cmd_new(task: str, root: Path) -> int:
    state = load_state(root)
    if int(state.get("phase", 0)) != DONE:
        print("La tâche courante n'est pas terminée. Terminer ou faire valider une "
              "dérogation avant d'en démarrer une autre.")
        return 1
    hist = root / STATE_DIR / "history" / _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    hist.mkdir(parents=True)
    for doc in ("SPEC.md", "PLAN.md", "REVIEW.md", "REPRO.md", STATE_FILE):
        p = root / STATE_DIR / doc
        if p.exists():
            shutil.move(str(p), hist / doc)
    save_state(root, fresh_state(task))
    for doc in ("SPEC.md", "PLAN.md", "REVIEW.md", "REPRO.md"):
        copy_template(doc, root / STATE_DIR / doc)
    journal(root, f"Nouvelle tâche : {task} (précédente archivée dans {hist.name})")
    print(status_text(root))
    return 0


def cmd_test(root: Path, full: bool = False) -> int:
    state = load_state(root)
    cfg = load_config(root)
    timeout = int(cfg.get("timeout_s", 1800))
    test_cmds = list(cfg.get("test_cmds", []))
    if not test_cmds:
        print("Aucune commande de test configurée dans .bioinfo/config.json.")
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
        state["last_check"] = {"time": started, "exit": code, "cmds": test_cmds + extra}
    print(out)
    if "[exit 127]" in out or "command not found" in out.lower() or "no module named" in out.lower():
        print("\n[bioinfo] Un outil de vérification semble absent (exit 127 / module introuvable). "
              "L'installer dans l'environnement du projet. Si la commande elle-même doit changer, "
              "c'est à l'utilisatrice de modifier .bioinfo/config.json (verrouillé pour Claude "
              "après la phase 0) : le lui signaler, ne pas contourner.")
    phase = int(state.get("phase", 0))
    if phase == 2 and not full:
        if code == 0:
            print("\n[bioinfo] ATTENTION : les tests passent déjà en phase RED. Soit ils ne "
                  "testent rien de nouveau, soit le code existe déjà. Les corriger pour "
                  "qu'ils échouent pour la bonne raison.")
        elif looks_like_no_tests(code, out):
            print("\n[bioinfo] Ceci n'est pas un RED valable (aucun test exécuté ou outil "
                  "absent). Corriger l'environnement ou les tests.")
        else:
            state["red_run"] = record
            print("\n[bioinfo] RED enregistré. Vérifier que chaque test échoue pour la "
                  "raison attendue (fonctionnalité absente), pas à cause d'une faute de frappe.")
    save_state(root, state)
    journal(root, f"{'check' if full else 'test'} → exit {code}")
    label = "check" if full else "test"
    print(f"\n[bioinfo] {label} : {'VERT' if code == 0 else 'ROUGE'} (exit {code})")
    return code


def cmd_advance(root: Path) -> int:
    state = load_state(root)
    phase = int(state.get("phase", 0))
    if phase == DONE:
        print("Tâche déjà terminée.")
        return 0
    problems = gate_problems(root, state)
    if problems:
        derog = next(
            (d for d in state.get("derogations", []) if d["phase"] == phase and not d["used"]),
            None,
        )
        if derog is None:
            print(f"Porte de la phase {phase} ({PHASES[phase]}) NON franchie :")
            for p in problems:
                print(f"  - {p}")
            return 1
        derog["used"] = True
        journal(root, f"Porte {phase} franchie par DÉROGATION ({derog['reason']}) malgré : "
                + " ; ".join(problems))
        print("[bioinfo] Porte franchie par dérogation de l'utilisatrice. Points non "
              "satisfaits (à mentionner dans REVIEW.md) :")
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
            print('Usage : init "<description de la tâche>"')
            return 2
        return cmd_init(" ".join(args), Path.cwd().resolve())
    root = find_root()
    if root is None:
        print("Mode bioinfo inactif ici (pas de .bioinfo/state.json). Lancer `init`.")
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
    if cmd == "new":
        if not args:
            print('Usage : new "<description de la tâche>"')
            return 2
        return cmd_new(" ".join(args), root)
    print(f"Commande inconnue : {cmd}. Voir `help`.")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
