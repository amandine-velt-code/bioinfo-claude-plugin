"""Methods paragraph and citations of the tools a project uses.

The tools and their versions come from the project's lock files and environments: `uv.lock`
(Python), `renv.lock` (R and its packages) and the pixi environment (command-line tools). Those
known to the plugin's citation registry (`bioinfo-report/references/citations.json`, every
DOI resolved on doi.org) are cited by key; other command-line tools need a citation added by
hand in `.bioinfo/METHODS.md`.

Standard library only (Python >= 3.9).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

REGISTRY = Path(__file__).resolve().parents[2] / "bioinfo-report" / "references" / "citations.json"
PARAGRAPH = "## Methods paragraph"
BY_HAND = "## Citations added by hand"
SOFTWARE = "## Software (generated, do not edit)"


def load_registry() -> Dict[str, Dict[str, Any]]:
    try:
        return json.loads(REGISTRY.read_text(encoding="utf-8"))["tools"]
    except (OSError, ValueError, KeyError):
        return {}


def _aliases(registry: Dict[str, Dict[str, Any]]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for key, entry in registry.items():
        for alias in entry.get("aliases", []):
            out.setdefault(alias.lower(), key)
    return out


def uv_packages(root: Path) -> Dict[str, str]:
    lock = root / "uv.lock"
    if not lock.is_file():
        return {}
    out: Dict[str, str] = {}
    for block in lock.read_text(encoding="utf-8", errors="replace").split("[[package]]")[1:]:
        name = re.search(r'(?m)^name\s*=\s*"([^"]+)"', block)
        version = re.search(r'(?m)^version\s*=\s*"([^"]+)"', block)
        local = re.search(r'(?m)^source\s*=\s*\{\s*(virtual|editable|directory)\s*=', block)
        if name and version and not local:
            out[name.group(1)] = version.group(1)
    return out


def renv_packages(root: Path) -> Dict[str, str]:
    lock = root / "renv.lock"
    try:
        data = json.loads(lock.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out = {name: str(p.get("Version", "?")) for name, p in (data.get("Packages") or {}).items()
           if isinstance(p, dict)}
    if isinstance(data.get("R"), dict) and data["R"].get("Version"):
        out["R"] = str(data["R"]["Version"])
    return out


def project_tools(root: Path, cli_versions: Dict[str, str]) -> List[Dict[str, Any]]:
    """One row per tool: key (registry id, or None), name, version, source."""
    registry = load_registry()
    alias = _aliases(registry)
    rows: List[Dict[str, Any]] = []
    seen = set()
    sources = [("pixi", cli_versions, True), ("uv.lock", uv_packages(root), False),
               ("renv.lock", renv_packages(root), False)]
    for source, packages, keep_unknown in sources:
        for pkg, version in sorted(packages.items(), key=lambda kv: kv[0].lower()):
            key = alias.get(pkg.lower())
            if key is None and not keep_unknown:
                continue
            ident = key or pkg.lower()
            if ident in seen:
                continue
            seen.add(ident)
            rows.append({"key": key, "name": registry[key]["name"] if key else pkg,
                         "version": version, "source": source})
    return rows


def section(text: str, heading: str) -> str:
    m = re.search(rf"(?ms)^{re.escape(heading)}[^\n]*\n(.*?)(?=^## |\Z)", text)
    return m.group(1) if m else ""


def hand_citations(text: str) -> Dict[str, str]:
    body = re.sub(r"<!--.*?-->", "", section(text, BY_HAND), flags=re.DOTALL)
    out: Dict[str, str] = {}
    for m in re.finditer(r"(?m)^\s*[-*]\s*`?([\w.+-]+)`?\s*:\s*(.+?)\s*$", body):
        out[m.group(1).lower()] = m.group(2)
    return out


def short_reference(entry: Dict[str, Any]) -> str:
    authors = re.search(r"author = \{([^,}]+)", entry.get("bibtex", ""))
    first = authors.group(1).strip("{} ") if authors else entry["name"]
    year = entry.get("year")
    where = f"https://doi.org/{entry['doi']}" if entry.get("doi") else entry.get("url", "")
    return f"{first} et al.{f' ({year})' if year else ''}, {where}".strip(", ")


def software_table(rows: List[Dict[str, Any]], hand: Dict[str, str]) -> str:
    registry = load_registry()
    lines = ["| Tool | Version | Citation | Found in |", "|---|---|---|---|"]
    for r in rows:
        if r["key"]:
            cite = f"[@{r['key']}] {short_reference(registry[r['key']])}"
        elif r["name"].lower() in hand:
            cite = f"{hand[r['name'].lower()]} (added by hand)"
        else:
            cite = f"not in the registry: add it under “{BY_HAND[3:]}”"
        lines.append(f"| {r['name']} | {r['version']} | {cite} | {r['source']} |")
    if not rows:
        lines.append("| (no tool found in uv.lock, renv.lock or the pixi environment) | | | |")
    return "\n".join(lines) + "\n"


def bibliography(rows: List[Dict[str, Any]]) -> str:
    registry = load_registry()
    keys = sorted({r["key"] for r in rows if r["key"]})
    return "\n\n".join(registry[k]["bibtex"] for k in keys) + ("\n" if keys else "")


def update_methods(methods_md: Path, template: Path, bib: Path,
                   rows: List[Dict[str, Any]]) -> None:
    """Create METHODS.md from the template if needed, regenerate its Software section and
    references.bib; the paragraph and the hand citations are kept."""
    if not methods_md.exists() and template.is_file():
        methods_md.write_text(template.read_text(encoding="utf-8"), encoding="utf-8")
    text = methods_md.read_text(encoding="utf-8") if methods_md.exists() else ""
    if SOFTWARE not in text:
        text = text.rstrip("\n") + f"\n\n{SOFTWARE}\n"
    head = text[:text.index(SOFTWARE) + len(SOFTWARE)]
    methods_md.write_text(head + "\n" + software_table(rows, hand_citations(text)),
                          encoding="utf-8")
    bib.write_text(bibliography(rows), encoding="utf-8")


def methods_problems(methods_md: Path, rows: List[Dict[str, Any]]) -> List[str]:
    """What the phase 6 gate (full profile) refuses about METHODS.md."""
    if not rows:
        return []
    if not methods_md.is_file():
        return ["`.bioinfo/METHODS.md` is missing: run `report`, which drafts it, then write "
                "its Methods paragraph."]
    text = methods_md.read_text(encoding="utf-8")
    problems: List[str] = []
    paragraph = re.sub(r"<!--.*?-->", "", section(text, PARAGRAPH), flags=re.DOTALL)
    if "TO FILL IN" in paragraph or len(paragraph.strip()) < 20:
        problems.append("`.bioinfo/METHODS.md`: write the Methods paragraph (it is still empty "
                        "or contains “TO FILL IN”).")
    else:
        uncited = [f"{r['name']} [@{r['key']}]" for r in rows
                   if r["key"] and f"[@{r['key']}]" not in paragraph]
        if uncited:
            problems.append("`.bioinfo/METHODS.md`: the Methods paragraph does not cite: "
                            + ", ".join(uncited) + " (cite each tool with its key and version).")
    hand = hand_citations(text)
    missing = [r["name"] for r in rows if not r["key"] and r["name"].lower() not in hand]
    if missing:
        problems.append("`.bioinfo/METHODS.md`: no citation for " + ", ".join(missing)
                        + ": add “- <tool>: <DOI>” (resolved on doi.org) or “- <tool>: no "
                        "citation — <reason>” under “Citations added by hand”.")
    if section(text, SOFTWARE).strip() != software_table(rows, hand).strip():
        problems.append("`.bioinfo/METHODS.md`: the Software table does not match the "
                        "installed versions: run `report` again.")
    return problems


def references_html(rows: List[Dict[str, Any]], escape: Any) -> Optional[str]:
    registry = load_registry()
    keys = sorted({r["key"] for r in rows if r["key"]})
    if not keys:
        return None
    items = []
    for k in keys:
        e = registry[k]
        link = f"https://doi.org/{e['doi']}" if e.get("doi") else e.get("url", "")
        items.append(f'<li id="ref-{escape(k)}"><code>[@{escape(k)}]</code> '
                     f"{escape(short_reference(e).rsplit(', ', 1)[0])}. {escape(e['title'])}. "
                     f'<a href="{escape(link)}">{escape(link)}</a></li>')
    return "<ul>" + "".join(items) + "</ul>"
