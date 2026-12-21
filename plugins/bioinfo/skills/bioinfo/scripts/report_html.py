#!/usr/bin/env python3
"""Self-contained HTML analysis report for bioinfo mode (standard library only).

Builds one HTML file (images embedded) from:
  .bioinfo/REPORT.md      narrative written for readers (main body)
  .bioinfo/DECISIONS.md   decision log            (appendix)
  .bioinfo/SPEC.md        specification           (appendix)
  .bioinfo/REVIEW.md      scientific review       (appendix)
  .bioinfo/REPRO.md       reproducibility         (appendix)
  docs/dev/**.md          developer docs index    (appendix)
  tests                   test inventory          (appendix)
  .bioinfo/journal.md     full journal            (appendix)
"""
from __future__ import annotations

import base64
import datetime as _dt
import html
import mimetypes
import re
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

# --------------------------------------------------------------------------
# Minimal Markdown → HTML
# --------------------------------------------------------------------------
LIST_RE = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
SAFE_HREF_RE = re.compile(r"^(?:https?:|mailto:|#|[^:]*$)", re.IGNORECASE)


def _unescape(text: str) -> str:
    return html.unescape(text)


def _attr(text: str) -> str:
    """Escape a value for a double-quoted attribute (input may already contain entities)."""
    return html.escape(html.unescape(text), quote=True)


def _safe_href(url: str) -> str:
    """Only web, mail, anchor and relative links: no javascript:, data:, file: …"""
    return url if SAFE_HREF_RE.match(url.strip()) else "#"


def _inline(text: str, img: Callable[[str], str]) -> str:
    codes: List[str] = []

    def keep_code(m: re.Match) -> str:
        codes.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00{len(codes) - 1}\x00"

    text = re.sub(r"`([^`]+)`", keep_code, text)
    text = html.escape(text, quote=False)
    # `text` is already HTML-escaped (quote=False): attribute values get quotes escaped too.
    text = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^)]*\")?\)",
                  lambda m: f'<img alt="{_attr(m.group(1))}" src="{_attr(img(_unescape(m.group(2))))}">',
                  text)
    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)",
                  lambda m: f'<a href="{_attr(_safe_href(_unescape(m.group(2))))}">{m.group(1)}</a>',
                  text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<em>\1</em>", text)
    text = re.sub(r"(?<!\w)_([^_\n]+)_(?!\w)", r"<em>\1</em>", text)
    text = re.sub(r"^\[ \]\s", '<input type="checkbox" disabled> ', text)
    text = re.sub(r"^\[[xX]\]\s", '<input type="checkbox" checked disabled> ', text)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], text)


def markdown_to_html(md: str, img: Callable[[str], str] = lambda s: s,
                     heading_ids: Optional[List[tuple]] = None, shift: int = 0) -> str:
    md = re.sub(r"<!--.*?-->", "", md, flags=re.DOTALL)
    lines = md.splitlines()
    out: List[str] = []
    para: List[str] = []
    list_stack: List[tuple] = []  # (indent, tag)
    i = 0

    def flush_para() -> None:
        if para:
            out.append("<p>" + _inline(" ".join(s.strip() for s in para), img) + "</p>")
            para.clear()

    def close_lists(to_indent: int = -1) -> None:
        while list_stack and list_stack[-1][0] > to_indent:
            out.append(f"</li></{list_stack.pop()[1]}>")

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("```"):
            flush_para(); close_lists()
            lang = stripped[3:].strip()
            buf = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(lines[i]); i += 1
            cls = f' class="lang-{html.escape(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>{html.escape(chr(10).join(buf))}</code></pre>")
            i += 1
            continue
        if not stripped:
            flush_para()
            if list_stack and i + 1 < len(lines) and LIST_RE.match(lines[i + 1] or ""):
                i += 1
                continue
            close_lists()
            i += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if m:
            flush_para(); close_lists()
            level = min(6, len(m.group(1)) + shift)
            text = m.group(2).strip()
            hid = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or f"h{i}"
            if heading_ids is not None and level == 2:
                heading_ids.append((hid, text))
            out.append(f'<h{level} id="{hid}">{_inline(text, img)}</h{level}>')
            i += 1
            continue
        if re.match(r"^(-{3,}|\*{3,})$", stripped):
            flush_para(); close_lists(); out.append("<hr>"); i += 1
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(
                r"^\s*\|?\s*:?-{2,}", lines[i + 1]):
            flush_para(); close_lists()
            def cells(row: str) -> List[str]:
                return [c.strip() for c in row.strip().strip("|").split("|")]
            head = cells(line)
            rows = []
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(cells(lines[i])); i += 1
            t = ["<table><thead><tr>"] + [f"<th>{_inline(h, img)}</th>" for h in head]
            t.append("</tr></thead><tbody>")
            for r in rows:
                t.append("<tr>" + "".join(f"<td>{_inline(c, img)}</td>" for c in r) + "</tr>")
            t.append("</tbody></table>")
            out.append("".join(t))
            continue
        if stripped.startswith(">"):
            flush_para(); close_lists()
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip()[1:].strip()); i += 1
            out.append("<blockquote>" + markdown_to_html("\n".join(buf), img) + "</blockquote>")
            continue
        lm = LIST_RE.match(line)
        if lm:
            flush_para()
            indent = len(lm.group(1).expandtabs(4))
            tag = "ol" if lm.group(2)[0].isdigit() else "ul"
            if not list_stack or indent > list_stack[-1][0]:
                out.append(f"<{tag}><li>")
                list_stack.append((indent, tag))
            else:
                close_lists(indent)
                if list_stack and list_stack[-1][0] == indent:
                    out.append("</li><li>")
                else:
                    out.append(f"<{tag}><li>")
                    list_stack.append((indent, tag))
            out.append(_inline(lm.group(3), img))
            i += 1
            continue
        if list_stack and line.startswith(" "):
            out.append(" " + _inline(stripped, img))
            i += 1
            continue
        close_lists()
        para.append(line)
        i += 1
    flush_para(); close_lists()
    return "\n".join(out)


# --------------------------------------------------------------------------
# Report assembly
# --------------------------------------------------------------------------
CSS = """
:root{--fg:#1f2328;--muted:#59636e;--line:#d1d9e0;--bg:#fff;--soft:#f6f8fa;--acc:#0b6e4f;
--warn:#9a6700;--warnbg:#fff8c5;--bad:#cf222e;--badbg:#ffebe9;--ok:#1a7f37;--okbg:#dafbe1}
*{box-sizing:border-box}
body{margin:0;font:16px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif;
color:var(--fg);background:var(--bg)}
.wrap{display:grid;grid-template-columns:260px minmax(0,1fr);max-width:1200px;margin:0 auto}
nav{position:sticky;top:0;align-self:start;height:100vh;overflow:auto;padding:28px 18px;
border-right:1px solid var(--line);font-size:14px}
nav a{display:block;color:var(--muted);text-decoration:none;padding:3px 0}
nav a:hover{color:var(--acc)}
nav .t{font-weight:600;color:var(--fg);margin:14px 0 6px}
main{padding:32px 48px 80px;min-width:0}
header h1{font-size:30px;line-height:1.25;margin:0 0 6px}
header .meta{color:var(--muted);font-size:14px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:22px 0}
.card{border:1px solid var(--line);border-radius:8px;padding:12px 14px;background:var(--soft)}
.card .k{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
.card .v{font-size:18px;font-weight:600;margin-top:2px}
.ok{color:var(--ok)}.bad{color:var(--bad)}.warn{color:var(--warn)}
.banner{border-radius:8px;padding:12px 16px;margin:16px 0;border:1px solid}
.banner.warn{background:var(--warnbg);border-color:#d4a72c;color:#4d3800}
.banner.bad{background:var(--badbg);border-color:#ff8182;color:#82071e}
h2{font-size:22px;margin:40px 0 12px;padding-bottom:6px;border-bottom:1px solid var(--line)}
h3{font-size:18px;margin:26px 0 8px} h4{font-size:16px;margin:20px 0 6px}
table{border-collapse:collapse;margin:14px 0;display:block;overflow-x:auto;font-size:14px}
th,td{border:1px solid var(--line);padding:6px 10px;text-align:left;vertical-align:top}
th{background:var(--soft)}
code{background:var(--soft);padding:1px 5px;border-radius:4px;font-size:90%}
pre{background:var(--soft);padding:12px 14px;border-radius:8px;overflow:auto;font-size:13px}
pre code{background:none;padding:0}
blockquote{margin:12px 0;padding:4px 16px;border-left:4px solid var(--line);color:var(--muted)}
img{max-width:100%;height:auto;border:1px solid var(--line);border-radius:6px;margin:8px 0}
details{border:1px solid var(--line);border-radius:8px;margin:12px 0;padding:0 16px}
details>summary{cursor:pointer;font-weight:600;padding:12px 0}
details[open]>summary{border-bottom:1px solid var(--line);margin-bottom:8px}
footer{margin-top:48px;color:var(--muted);font-size:13px}
@media (max-width:900px){.wrap{grid-template-columns:1fr}nav{display:none}main{padding:24px 18px}}
@media print{nav{display:none}.wrap{display:block}details{border:none}details>summary{display:none}
details>*{display:block!important}}
"""


def _git(root: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                              timeout=10).stdout.rstrip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _embedder(root: Path, *bases: Path) -> Callable[[str], str]:
    """Embed local images as data URIs, only from inside the project (the report is shared)."""
    root = root.resolve()

    def img(src: str) -> str:
        if re.match(r"^(https?:|data:image/)", src):
            return src
        for base in bases:
            p = (base / src).resolve()
            try:
                p.relative_to(root)
            except ValueError:
                continue
            if p.is_file():
                mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
                return f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()
        return src
    return img


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""


def _drop_h1(text: str) -> str:
    """Drop the document's own top-level title (the report supplies its own headings)."""
    return re.sub(r"\A(\s*<!--.*?-->)*\s*#\s+[^\n]*\n", "", text, count=1, flags=re.DOTALL)


def _first_paragraph_after(text: str, heading: str) -> str:
    m = re.search(rf"^#+\s*{heading}\b.*?$\n+(.+?)(?:\n\s*\n|\n#|\Z)", text,
                  re.IGNORECASE | re.MULTILINE | re.DOTALL)
    return m.group(1).strip() if m else ""


def build_report(root: Path, state: Dict[str, Any], cfg: Dict[str, Any],
                 tests: List[Path], test_names: Callable[[Path], List[str]],
                 out_path: Path, check_current: bool = False) -> Path:
    bdir = root / ".bioinfo"
    img = _embedder(root, bdir, root)
    toc: List[tuple] = []
    body = markdown_to_html(_drop_h1(_read(bdir / "REPORT.md")), img, toc)

    task = state.get("task", "Analysis")
    in_repo = _git(root, "rev-parse", "--is-inside-work-tree") == "true"
    commit = (_git(root, "rev-parse", "--short", "HEAD") or "no commit yet") if in_repo \
        else "not a git repository"
    ignored = (".bioinfo/state.json", ".bioinfo/state.tmp", ".bioinfo/journal.md", "reports/")
    changed = [ln[3:].strip('"') for ln in _git(root, "status", "--porcelain").splitlines()]
    dirty = in_repo and any(not c.startswith(ignored) for c in changed if c)
    last_check = state.get("last_check") or {}
    check_green = last_check.get("exit") == 0
    check_ok = check_green and check_current
    overrides = state.get("overrides", [])
    n_tests = sum(len(test_names(t)) for t in tests)
    now = _dt.datetime.now().astimezone()

    banners = []
    if overrides:
        items = "".join(f"<li>Phase {o['phase']}: {html.escape(o['reason'])}</li>"
                        for o in overrides)
        banners.append(f'<div class="banner warn"><strong>Steps skipped by user override '
                       f'({len(overrides)}).</strong> The usual safeguards were not fully applied '
                       f'here:<ul>{items}</ul></div>')
    if check_green and not check_current:
        banners.append('<div class="banner bad"><strong>The last full verification is out of '
                       'date:</strong> the code or the tests changed after it. Treat the results '
                       'below as provisional.</div>')
    elif not check_ok:
        banners.append('<div class="banner bad"><strong>The last full verification is not '
                       'green.</strong> Treat the results below as provisional.</div>')
    if dirty:
        banners.append('<div class="banner warn">The code had uncommitted changes when this '
                       'report was generated: the commit below does not fully describe it.</div>')

    cards = [
        ("Status", "Verified" if check_ok else
         ("Not verified (out of date)" if check_green else "Not verified"),
         "ok" if check_ok else "bad"),
        ("Tests", str(n_tests), ""),
        ("Last check", (last_check.get("time") or "never")[:16].replace("T", " "), ""),
        ("Code version", commit + (" (modified)" if dirty else ""), "warn" if dirty else ""),
        ("Overrides", str(len(overrides)), "warn" if overrides else "ok"),
    ]
    cards_html = "".join(f'<div class="card"><div class="k">{k}</div>'
                         f'<div class="v {c}">{html.escape(v)}</div></div>' for k, v, c in cards)

    # Appendices
    appendices = []
    for title, name in (("Decision log", "DECISIONS.md"), ("Specification", "SPEC.md"),
                        ("Scientific review", "REVIEW.md"), ("Reproducibility", "REPRO.md")):
        text = _read(bdir / name)
        if text.strip():
            appendices.append((title, markdown_to_html(_drop_h1(text), img, shift=1)))

    dev_dir = root / cfg.get("docs", {}).get("dev_dir", "docs/dev")
    if dev_dir.is_dir():
        rows = []
        for p in sorted(dev_dir.rglob("*.md")):
            text = _read(p)
            purpose = _first_paragraph_after(text, "purpose")
            rows.append(f"<tr><td><code>{html.escape(str(p.relative_to(root)))}</code></td>"
                        f"<td>{html.escape(purpose)}</td></tr>")
        if rows:
            appendices.append(("Developer documentation", "<table><thead><tr><th>Page</th>"
                               "<th>Purpose</th></tr></thead><tbody>" + "".join(rows)
                               + "</tbody></table>"))
    if tests:
        rows = []
        for t in sorted(tests):
            for n in test_names(t):
                rows.append(f"<tr><td><code>{html.escape(str(t.relative_to(root)))}</code></td>"
                            f"<td><code>{html.escape(n)}</code></td></tr>")
        if rows:
            appendices.append(("Test inventory", "<table><thead><tr><th>File</th><th>Test</th>"
                               "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>"))
    journal = _read(bdir / "journal.md")
    if journal:
        appendices.append(("Full journal", markdown_to_html(journal, img)))

    app_html = "".join(
        f'<details id="app-{i}"><summary>{html.escape(t)}</summary>{h}</details>'
        for i, (t, h) in enumerate(appendices))
    nav = "".join(f'<a href="#{hid}">{html.escape(t)}</a>' for hid, t in toc)
    nav_app = "".join(f'<a href="#app-{i}">{html.escape(t)}</a>'
                      for i, (t, _) in enumerate(appendices))

    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(task)} — analysis report</title><style>{CSS}</style></head>
<body><div class="wrap">
<nav><div class="t">Report</div>{nav}<div class="t">Appendices</div>{nav_app}</nav>
<main>
<header><h1>{html.escape(task)}</h1>
<div class="meta">Analysis report · generated {now:%Y-%m-%d %H:%M %Z} · bioinfo mode for Claude Code</div>
</header>
<div class="cards">{cards_html}</div>
{''.join(banners)}
{body}
<h2 id="appendices">Appendices</h2>
{app_html}
<footer>Generated by the bioinfo plugin for Claude Code. The narrative was written by the
AI agent and approved step by step by the user; the status cards, banners and appendices are
produced automatically from the recorded state and files.</footer>
</main></div></body></html>
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(page, encoding="utf-8")
    return out_path
