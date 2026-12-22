"""Methods paragraph and citations.

`report` finds the tools of the project with their versions (uv.lock, renv.lock, the pixi
environment), writes `.bioinfo/references.bib` from the plugin's citation registry and the
generated "Software" table of `.bioinfo/METHODS.md`. In the full profile, the phase 6 gate
requires the paragraph to cite every known tool and every other command-line tool to have a
citation added by hand (a DOI, or "no citation" with a reason).
"""
from __future__ import annotations

import json
import re

from conftest import PLUGIN, Project

REGISTRY = PLUGIN / "skills" / "bioinfo-report" / "references" / "citations.json"

UV_LOCK = """version = 1
requires-python = ">=3.9"

[[package]]
name = "numpy"
version = "2.1.3"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "pydeseq2"
version = "0.4.12"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "toy"
version = "0.1.0"
source = { virtual = "." }
"""

RENV_LOCK = {"R": {"Version": "4.4.1"},
             "Packages": {"DESeq2": {"Package": "DESeq2", "Version": "1.46.0"},
                          "jsonlite": {"Package": "jsonlite", "Version": "1.8.9"}}}


def registry() -> dict:
    return json.loads(REGISTRY.read_text(encoding="utf-8"))["tools"]


def methods(project: Project) -> str:
    return (project.root / ".bioinfo" / "METHODS.md").read_text(encoding="utf-8")


def report(project: Project) -> None:
    if "TO FILL IN" in (project.root / ".bioinfo" / "REPORT.md").read_text(encoding="utf-8"):
        project.fill("REPORT.md")
    res = project.run_state("report")
    assert res.code == 0, res


def write_paragraph(project: Project, text: str) -> None:
    p = project.root / ".bioinfo" / "METHODS.md"
    body = p.read_text(encoding="utf-8")
    body = re.sub(r"(?s)(## Methods paragraph\n).*?(\n## )", lambda m: m.group(1) + text + "\n"
                  + m.group(2), body, count=1)
    p.write_text(body, encoding="utf-8")


def gate(project: Project) -> str:
    return project.run_state("status").out


def test_registry_entries_are_complete_and_verified():
    tools = registry()
    assert len(tools) >= 40
    for key, t in tools.items():
        assert t["name"] and t["aliases"] and t["bibtex"].startswith("@"), key
        assert re.search(r"^@\w+\{" + re.escape(key) + ",", t["bibtex"]), key
        assert t["source"], key
        if t["doi"]:
            assert re.fullmatch(r"10\.\d{4,9}/\S+", t["doi"]), key
            assert t["doi"].lower() in t["bibtex"].lower(), key
        else:
            assert t["url"].startswith("https://"), key


def test_report_finds_python_tools_and_writes_the_bibliography(project: Project):
    project.write("uv.lock", UV_LOCK)
    report(project)
    bib = (project.root / ".bioinfo" / "references.bib").read_text(encoding="utf-8")
    assert "@article{pydeseq2," in bib and "10.1093/bioinformatics/btad547" in bib
    assert "@article{numpy," in bib
    table = methods(project)
    assert re.search(r"PyDESeq2\s*\|\s*0\.4\.12\s*\|.*\[@pydeseq2\]", table)
    assert "toy" not in table.split("## Software")[1]  # the project itself is not a tool


def test_report_finds_r_packages_and_r_itself(project: Project):
    project.write("renv.lock", json.dumps(RENV_LOCK))
    report(project)
    table = methods(project).split("## Software")[1]
    assert re.search(r"DESeq2\s*\|\s*1\.46\.0", table)
    assert re.search(r"\bR\s*\|\s*4\.4\.1", table)
    assert "jsonlite" not in table  # not a scientific tool of the registry


def test_command_line_tools_unknown_to_the_registry_need_a_citation_by_hand(project: Project):
    project.set_config(cli_tools=["samtools", "seqkit"])
    for name, version in (("samtools", "1.21"), ("seqkit", "2.8.2")):
        project.write(f".pixi/envs/default/conda-meta/{name}-{version}-h0_0.json",
                      json.dumps({"name": name, "version": version}))
    report(project)
    table = methods(project).split("## Software")[1]
    assert re.search(r"SAMtools / BCFtools\s*\|\s*1\.21\s*\|.*\[@samtools\]", table)
    assert re.search(r"seqkit\s*\|\s*2\.8\.2\s*\|.*Citations added by hand", table)


def test_the_paragraph_is_kept_when_the_table_is_regenerated(project: Project):
    project.write("uv.lock", UV_LOCK)
    report(project)
    write_paragraph(project, "Counts were analysed with PyDESeq2 0.4.12 [@pydeseq2].")
    project.write("uv.lock", UV_LOCK.replace("0.4.12", "0.4.13"))
    report(project)
    text = methods(project)
    assert "Counts were analysed with PyDESeq2 0.4.12 [@pydeseq2]." in text
    assert re.search(r"PyDESeq2\s*\|\s*0\.4\.13", text)


def test_phase_6_gate_requires_every_known_tool_cited(project: Project):
    project.write("uv.lock", UV_LOCK)
    project.to_phase(6)
    report(project)
    out = gate(project)
    assert "METHODS.md" in out, out
    write_paragraph(project, "Differential expression used PyDESeq2 [@pydeseq2].")
    out = gate(project)
    assert "[@numpy]" in out, out          # still missing
    write_paragraph(project, "Differential expression used PyDESeq2 [@pydeseq2] on NumPy "
                             "arrays [@numpy].")
    report(project)
    assert "METHODS.md" not in gate(project)


def test_phase_6_gate_requires_hand_citations_for_unknown_tools(project: Project):
    project.set_config(cli_tools=["seqkit"])
    project.write(".pixi/envs/default/conda-meta/seqkit-2.8.2-h0_0.json",
                  json.dumps({"name": "seqkit", "version": "2.8.2"}))
    project.to_phase(6)
    report(project)
    write_paragraph(project, "Reads were filtered with seqkit 2.8.2.")
    assert "no citation for seqkit" in gate(project)
    p = project.root / ".bioinfo" / "METHODS.md"
    p.write_text(p.read_text(encoding="utf-8").replace(
        "## Citations added by hand\n",
        "## Citations added by hand\n- seqkit: 10.1371/journal.pone.0163962\n", 1),
        encoding="utf-8")
    report(project)
    assert "no citation for seqkit" not in gate(project)


def test_light_profile_does_not_require_the_methods(project: Project):
    project.prompt("bioinfo light")
    project.write("uv.lock", UV_LOCK)
    project.to_phase(5)
    assert project.state()["profile"] == "light"
    state = project.state()
    state_text = gate(project)
    assert "METHODS.md" not in state_text, state


def test_html_report_has_methods_and_references(project: Project):
    project.write("uv.lock", UV_LOCK)
    report(project)
    write_paragraph(project, "Counts were analysed with PyDESeq2 [@pydeseq2].")
    report(project)
    html = next((project.root / "reports").glob("*.html")).read_text(encoding="utf-8")
    assert "Methods" in html and "Counts were analysed with PyDESeq2" in html
    assert "References" in html and "https://doi.org/10.1093/bioinformatics/btad547" in html
