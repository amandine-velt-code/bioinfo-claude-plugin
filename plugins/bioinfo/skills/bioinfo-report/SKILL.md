---
name: bioinfo-report
description: Write the analysis report of bioinfo mode and render it as a single self-contained HTML file. Use in phase 6, or whenever the user asks for a report, a summary of the analysis, or something to show to colleagues or a supervisor - what was done, which analyses, why, the choices made, the results with figures, the conclusions, the limitations and what the reader should check.
---

# HTML analysis report

The report is for someone who **did not follow the work**: a colleague who will reuse the results, a supervisor, or the user in six months. After reading it they must know what was done, why, what was found, how confident to be, and what they should verify themselves.

## Steps

1. **Figures first.** Produce the key figures with code (scripts that are themselves tested and documented), save them under `reports/figures/` as PNG or SVG. Each figure must be reproducible by a command recorded in REPRO.md.
2. **Write `.bioinfo/REPORT.md`** from the template (created by `init`). Replace every "TO FILL IN". Sections:
   - **In short**: 3–5 plain-language sentences: question, approach, main answer, level of confidence.
   - **Question and context**, **Data** (samples, conditions, replicates, reference versions).
   - **What was done, step by step**: for each step, what, with which script (link to its page in `docs/dev/`), and **why the step is needed**.
   - **Results**: figures (`![caption](../reports/figures/x.png)` — paths are relative to `.bioinfo/`) and tables, each followed by one sentence on how to read it.
   - **Choices that matter**: the decisions from DECISIONS.md with the largest impact, with alternatives and reasons.
   - **How the results were checked**: tests, positive/negative controls, sensitivity, independent review — including what failed or remains uncertain.
   - **Conclusions**, **Limitations** (including any override recorded in the journal).
   - **What you should check yourself**: a concrete checklist for the reader.
   - **How to reproduce**, **Glossary** of the technical terms used.
3. Commit the code and the `.bioinfo` documents first (otherwise the report shows the code version as modified), then run `STATE report`. It renders `reports/<date>-<task>.html`, a single file with embedded images, a navigation sidebar, automatic status cards (verification status, tests passed/failed/skipped, code version, overrides), warning banners (overrides, failing checks, skipped tests, uncommitted code), and appendices: decision log, SPEC, REVIEW, REPRO, developer docs index, test results per test (from the JUnit XML that pytest and nf-test write during `STATE check`), test inventory, full journal. It has a "Print / save as PDF" button and a print layout.
4. **Methods paragraph for a paper.** `STATE report` also finds the tools of the project with their versions (`uv.lock`, `renv.lock`, the pixi environment), regenerates the Software table of `.bioinfo/METHODS.md` and writes `.bioinfo/references.bib` from the plugin's citation registry (`references/citations.json`, every DOI resolved on doi.org). Write the "Methods paragraph" of METHODS.md in a journal's style: each step, the tool, its **exact version from the table**, non-default parameters, the statistical plan, and each tool cited with its key (`[@deseq2]`). For a command-line tool the registry does not know, add `- tool: <DOI>` under "Citations added by hand" only after resolving the DOI (`https://doi.org/<DOI>` must lead to the tool's paper), or `- tool: no citation — <reason>`. **Never write a citation, a DOI or a version from memory.** Run `STATE report` again. The phase 6 gate (full profile) refuses a paragraph that misses a tool of the table, a tool without citation, or a table older than the installed versions.
5. Open the HTML (or describe its sections) and check it reads well: no broken image, no unexplained jargon, every number traceable to an output. Fix REPORT.md and run `STATE report` again; the phase 6 gate requires the report to be more recent than REPORT.md, the other `.bioinfo` documents and the code.
6. Tell the user where the file is and suggest committing it (or attaching it to a lab notebook / sharing it).

## Writing rules

- Plain language first, technical detail second; define every technical term in the glossary.
- Every claim about results comes from an actual output of this project; never round, extrapolate or "improve" numbers. Say "not tested" when something was not tested.
- State uncertainty honestly: small sample size, unverified assumptions, overrides, failed sensitivity checks.
- Do not hide negative or null results.
- Answer in the user's language unless they ask otherwise; the template headings can be translated. When the report is not in English, put `<!-- lang: xx -->` (BCP 47 code: `fr`, `de`, `pt-BR`…) on the first line of REPORT.md so the page declares its language.
