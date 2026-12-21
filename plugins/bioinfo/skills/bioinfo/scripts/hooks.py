#!/usr/bin/env python3
"""Hooks Claude Code du mode bioinfo.

Usage (depuis hooks/hooks.json) :
    hooks.py pre-write | pre-bash | prompt | stop | session

Lit l'événement JSON sur stdin. Code de sortie 2 = action bloquée, le message
sur stderr est renvoyé à Claude. Hors d'un projet en mode bioinfo, ne fait rien.
Les garde-fous protègent contre la dérive de l'agent, pas contre un acte
délibéré : l'utilisatrice garde toujours la main (pause, dérogation).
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

ALLOWED_STATE_SUBCMDS = {"status", "test", "check", "advance", "init", "new", "help"}
READ_ONLY_CMDS = {"cat", "less", "head", "tail", "jq", "grep", "wc", "ls", "diff", "git"}


def block(message: str) -> None:
    sys.stderr.write(f"[bioinfo] BLOQUÉ — {message}\n")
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
    """Bloque l'écriture de `path` si la phase ne l'autorise pas."""
    kind = bs.classify(root, path)
    phase = int(state.get("phase", 0))
    rel = path.relative_to(root) if str(path).startswith(str(root)) else path
    if kind == "state":
        block(f"`{rel}` est géré uniquement par le script d'état ; ne pas le modifier "
              f"({via}). Les validations viennent de l'utilisatrice.")
    if state.get("paused"):
        return
    if kind == "config" and phase != 0:
        block("`.bioinfo/config.json` (commandes de test/lint/types) n'est modifiable "
              "qu'en phase 0. Affaiblir les vérifications en cours de route est interdit ; "
              "demander à l'utilisatrice si un changement est vraiment nécessaire.")
    if kind == "source" and phase < 3:
        block(f"phase {phase} ({bs.PHASES[phase]}) : écrire du code source (`{rel}`) est "
              "interdit avant que les tests aient été écrits, vus en échec (RED) et validés. "
              f"Lancer `{bs.script_cmd()} status` pour voir la prochaine étape.")
    if kind == "test" and phase < 2:
        block(f"phase {phase} ({bs.PHASES[phase]}) : les tests s'écrivent en phase 2, "
              "après validation de SPEC.md et PLAN.md.")
    if kind == "bioinfo_doc" and path.name in {"SPEC.md", "PLAN.md"}:
        doc_phase = 0 if path.name == "SPEC.md" else 1
        if phase > doc_phase:
            bs.journal(root, f"{path.name} modifié en phase {phase} (après sa validation) — "
                       "à signaler à l'utilisatrice et à faire revalider.")


def pre_write(event: Dict[str, Any]) -> None:
    root = context(event)
    if root is None:
        return
    ti = event.get("tool_input") or {}
    raw = ti.get("file_path") or ti.get("notebook_path") or ti.get("path")
    if not raw:
        return
    state = bs.load_state(root)
    check_target(root, state, resolve(root, event, raw), event.get("tool_name", "écriture"))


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
            targets += [t for t in toks[1:] if "." in t and not t.startswith(("-", "s/", "'", '"'))][-1:]
    return [t for t in targets if t not in {"/dev/null", "/dev/stderr", "/dev/stdout"}]


def is_state_script_call(cmd: str) -> bool:
    cmd = re.sub(r"^\s*cd\s+[^;&|]+&&\s*", "", cmd).strip()
    m = re.match(r'^python3?\s+(?:"[^"]*bioinfo_state\.py"|\S*bioinfo_state\.py)\s+(\w+)', cmd)
    if not m or m.group(1) not in ALLOWED_STATE_SUBCMDS:
        return False
    rest = cmd[m.end():]
    # arguments simples seulement (description de tâche entre guillemets) : pas de chaînage
    return bool(re.fullmatch(r"""(\s+("[^"`$]*"|'[^']*'|[^\s;&|`$<>'"]+))*\s*""", rest))


def pre_bash(event: Dict[str, Any]) -> None:
    root = context(event)
    if root is None:
        return
    cmd = (event.get("tool_input") or {}).get("command", "") or ""
    state = bs.load_state(root)
    phase = int(state.get("phase", 0))

    # 1. Le script d'état ne s'appelle que par ses sous-commandes publiques.
    if "bioinfo_state" in cmd and not is_state_script_call(cmd):
        block("appeler le script d'état uniquement sous la forme "
              f"`{bs.script_cmd()} <status|test|check|advance|init|new>`, sans le "
              "combiner à d'autres commandes ni l'importer.")
    if re.search(r"record_user_event|\"approvals\"|approvals\[", cmd):
        block("les validations ne peuvent venir que de l'utilisatrice.")

    # 2. Fichiers d'état protégés (lecture seule autorisée).
    protected = re.search(r"\.bioinfo/(state\.json|state\.tmp|journal\.md|history)", cmd)
    if protected and not is_state_script_call(cmd):
        first = cmd.strip().split()[0] if cmd.strip() else ""
        writes = shell_targets(cmd) or SED_I_RE.search(cmd) or re.search(
            r"\b(rm|mv|cp|python3?|perl|ruby|node|truncate|dd)\b", cmd)
        if first not in READ_ONLY_CMDS or writes:
            block("les fichiers d'état de `.bioinfo/` sont en lecture seule pour Claude.")

    # 3. Jamais de contournement des hooks git.
    if re.search(r"--no-verify\b", cmd) or re.search(r"\bgit\s+commit\b[^;&|]*\s-[a-zA-Z]*n", cmd):
        block("`--no-verify` / `git commit -n` est interdit : les vérifications pre-commit "
              "doivent toujours tourner.")

    if state.get("paused"):
        return

    # 4. Écritures shell vers du code selon la phase.
    for raw in shell_targets(cmd):
        check_target(root, state, resolve(root, event, raw), "commande shell")

    # 5. Suppression de tests après leur validation.
    if phase >= 3 and re.search(r"\b(rm|git\s+rm)\b", cmd):
        try:
            toks = shlex.split(cmd)
        except ValueError:
            toks = cmd.split()
        for t in toks:
            p = resolve(root, event, t)
            if p.exists() and bs.classify(root, p) == "test":
                block(f"supprimer un test validé (`{t}`) est interdit. Expliquer à "
                      "l'utilisatrice pourquoi il serait faux ; c'est à elle de décider.")

    # 6. Commit : les vérifications doivent être vertes et à jour.
    if re.search(r"\bgit\s+commit\b", cmd) and phase >= 3:
        info = bs.scan(root)
        code_mtime = max(info["tests_mtime"], info["sources_mtime"])
        key, label = ("last_test", "test") if phase == 3 else ("last_check", "check")
        run = state.get(key)
        if not run or run.get("exit") != 0 or not bs.run_fresh(run, code_mtime):
            block(f"commit refusé : `{label}` doit être vert et postérieur à la dernière "
                  f"modification du code. Lancer `{bs.script_cmd()} {label}` d'abord.")


# --------------------------------------------------------------------------
APPROVE_RE = re.compile(r"^\s*valid[ée]e?s?\b", re.IGNORECASE)
DEROG_RE = re.compile(r"^\s*d[ée]rogation\s*:\s*(.+)", re.IGNORECASE | re.DOTALL)
PAUSE_RE = re.compile(r"^\s*bioinfo\s+pause\b", re.IGNORECASE)
RESUME_RE = re.compile(r"^\s*bioinfo\s+reprise\b", re.IGNORECASE)


def prompt(event: Dict[str, Any]) -> None:
    root = context(event)
    if root is None:
        return
    text = event.get("prompt", "") or ""
    msg = None
    if APPROVE_RE.match(text):
        msg = bs.record_user_event(root, "approve")
    elif DEROG_RE.match(text):
        reason = DEROG_RE.match(text).group(1).strip().splitlines()[0][:300]
        msg = bs.record_user_event(root, "derogation", reason)
    elif PAUSE_RE.match(text):
        msg = bs.record_user_event(root, "pause")
    elif RESUME_RE.match(text):
        msg = bs.record_user_event(root, "resume")
    out = []
    if msg:
        out.append(f"[bioinfo] {msg}")
    out.append(bs.status_text(root, short=True))
    out.append("Suivre le skill `bioinfo` (coordinateur) pour cette phase.")
    print("\n".join(out))


# --------------------------------------------------------------------------
def stop(event: Dict[str, Any]) -> None:
    if event.get("stop_hook_active"):
        return  # évite les boucles : un seul rappel par tour
    root = context(event)
    if root is None:
        return
    state = bs.load_state(root)
    if state.get("paused"):
        return
    phase = int(state.get("phase", 0))
    info = bs.scan(root)
    code_mtime = max(info["tests_mtime"], info["sources_mtime"])
    if phase == 2 and state.get("red_run") and not bs.run_fresh(state["red_run"], info["tests_mtime"]):
        block("des tests ont changé depuis le dernier RED. Lancer "
              f"`{bs.script_cmd()} test` et vérifier qu'ils échouent pour la bonne raison "
              "avant de rendre la main.")
    if phase >= 3:
        last = state.get("last_test")
        if code_mtime and (not last or not bs.run_fresh(last, code_mtime)):
            block("du code a été modifié sans relancer les tests. Lancer "
                  f"`{bs.script_cmd()} test` et rapporter le résultat réel avant de "
                  "rendre la main. Ne jamais annoncer « ça marche » sans cette preuve.")


def session(event: Dict[str, Any]) -> None:
    root = context(event)
    if root is None:
        return
    print(bs.status_text(root))
    print("Le mode bioinfo est actif dans ce projet : charger le skill `bioinfo` "
          "(coordinateur) avant toute action et respecter la phase courante.")


def main() -> int:
    if len(sys.argv) < 2:
        return 0
    event = read_event()
    handler = {
        "pre-write": pre_write,
        "pre-bash": pre_bash,
        "prompt": prompt,
        "stop": stop,
        "session": session,
    }.get(sys.argv[1])
    if handler is None:
        return 0
    try:
        handler(event)
    except SystemExit:
        raise
    except Exception as exc:  # un hook ne doit jamais casser la session
        sys.stderr.write(f"[bioinfo] erreur interne du hook ({exc!r}) — action non bloquée.\n")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
