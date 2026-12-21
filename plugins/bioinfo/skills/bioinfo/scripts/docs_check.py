#!/usr/bin/env python3
"""Developer documentation coverage for bioinfo mode (standard library only).

Rules (checked by `bioinfo_state.py check`):
  * every source file has a doc page at <dev_dir>/<relative path>.md
    (e.g. src/mypkg/coords.py -> docs/dev/src/mypkg/coords.py.md);
  * the page is at least as recent as the source file;
  * the page has the sections Purpose, Inputs, Outputs, Usage, Tests;
  * every test (pytest function, testthat block, nf-test case) is named in some
    page of <dev_dir>, so that each test is explained somewhere.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Tuple

REQUIRED_SECTIONS = ["purpose", "inputs", "outputs", "usage", "tests"]
SKIP_NAMES = {"__init__.py", "conftest.py", "__main__.py"}

PY_TEST_RE = re.compile(r"^\s*(?:async\s+)?def\s+(test_\w+)\s*\(", re.MULTILINE)
R_TEST_RE = re.compile(r"test_that\(\s*[\"']([^\"']+)[\"']")
NF_TEST_RE = re.compile(r"\btest\(\s*[\"']([^\"']+)[\"']")


def doc_path_for(root: Path, src: Path, dev_dir: str) -> Path:
    rel = src.resolve().relative_to(root.resolve())
    return root / dev_dir / (str(rel) + ".md")


def test_names(path: Path) -> List[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    name = path.name.lower()
    if name.endswith(".py"):
        return PY_TEST_RE.findall(text)
    if name.endswith(".r"):
        return R_TEST_RE.findall(text)
    if name.endswith(".nf.test"):
        return NF_TEST_RE.findall(text)
    return []


def headings(text: str) -> List[str]:
    return [h.strip().lower() for h in re.findall(r"^#{1,6}\s+(.+)$", text, re.MULTILINE)]


def coverage(root: Path, sources: List[Path], tests: List[Path],
             dev_dir: str = "docs/dev") -> Tuple[List[str], Dict[str, int]]:
    """Return (problems, stats)."""
    problems: List[str] = []
    documented = 0
    real_sources = []
    for src in sources:
        if src.name in SKIP_NAMES:
            continue
        try:
            if src.stat().st_size == 0:
                continue
        except OSError:
            continue
        real_sources.append(src)
        doc = doc_path_for(root, src, dev_dir)
        rel_src = src.resolve().relative_to(root.resolve())
        rel_doc = doc.relative_to(root)
        if not doc.is_file():
            problems.append(f"missing developer doc for `{rel_src}` → create `{rel_doc}`")
            continue
        if doc.stat().st_mtime + 1 < src.stat().st_mtime:
            problems.append(f"`{rel_doc}` is older than `{rel_src}`: update it")
        heads = headings(doc.read_text(encoding="utf-8", errors="replace"))
        missing = [s for s in REQUIRED_SECTIONS
                   if not any(h.startswith(s) for h in heads)]
        if missing:
            problems.append(f"`{rel_doc}` lacks section(s): {', '.join(missing)}")
        else:
            documented += 1

    all_docs = ""
    ddir = root / dev_dir
    if ddir.is_dir():
        all_docs = "\n".join(p.read_text(encoding="utf-8", errors="replace")
                             for p in ddir.rglob("*.md"))
    n_tests = 0
    for t in tests:
        for name in test_names(t):
            n_tests += 1
            if not re.search(r"(?<![\w])" + re.escape(name) + r"(?![\w])", all_docs):
                rel_t = t.resolve().relative_to(root.resolve())
                problems.append(f"test `{name}` ({rel_t}) is not explained in any page of "
                                f"`{dev_dir}/`")
    return problems, {"sources": len(real_sources), "documented": documented,
                      "tests": n_tests}
