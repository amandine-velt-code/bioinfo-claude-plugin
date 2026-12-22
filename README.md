# bioinfo — a rigorous mode for coding bioinformatics with Claude Code

A [Claude Code](https://docs.claude.com/en/docs/claude-code/overview) plugin that makes the agent work like a careful bioinformatician: **specify, test first, verify, get reviewed, make it reproducible** — in that order, without skipping steps.

> In bioinformatics, the worst bugs don't crash: they return a wrong but plausible result (coordinates off by one base, wrong strand, swapped samples, wrong contrast…). This plugin is built to catch them — and to make sure **you understand what the agent did**, even if you did not watch every step.

**What you get for every task**
- Code written test-first, on tiny datasets whose correct answer is known.
- A **developer documentation page for every script**: inputs, outputs, what it does, and every test with what it checks.
- A **decision log**: each choice, the alternatives, and why.
- A **self-contained HTML report** you can send to a colleague: what was done, why, the choices, the results, the conclusions, the limitations, and what you should check yourself.

---

## Contents

- [Installation](#installation)
- [Quick start](#quick-start)
- [The 7 phases](#the-7-phases)
- [Documentation, decisions and the HTML report](#documentation-decisions-and-the-html-report)
- [What you type — and what Claude can't do](#what-you-type--and-what-claude-cant-do)
- [Automatic guardrails](#automatic-guardrails)
- [What's in the plugin](#whats-in-the-plugin)
- [Evaluations](#evaluations)
- [Limitations](#limitations)
- [Credits and licence](#credits-and-licence)

---

## Installation

### Option 1 — one-line installer (recommended)

```bash
curl -fsSL https://raw.githubusercontent.com/amandine-velt-code/bioinfo-claude-plugin/main/install.sh | bash
```

It checks that Claude Code, Python ≥ 3.9 and `uv` are available, then installs the plugin. Add `-s -- --with-uv` at the end to also install [uv](https://docs.astral.sh/uv/) if it is missing:

```bash
curl -fsSL https://raw.githubusercontent.com/amandine-velt-code/bioinfo-claude-plugin/main/install.sh | bash -s -- --with-uv
```

**Tools for R and Nextflow projects** can be installed by the same script, on macOS, Linux and Windows: `--with-r` (R, testthat, lintr) `--with-nextflow` (Java, Nextflow, nf-test, in your home folder) and `--with-pixi` ([pixi](https://pixi.sh), which installs command-line tools such as samtools in each project). `--tools-only` skips the plugin, `--dry-run` shows what would be done. See [docs/install-tools.md](docs/install-tools.md).

```bash
curl -fsSL https://raw.githubusercontent.com/amandine-velt-code/bioinfo-claude-plugin/main/install.sh | bash -s -- --with-uv --with-r
```

### Option 2 — from inside Claude Code

```
/plugin marketplace add amandine-velt-code/bioinfo-claude-plugin
/plugin install bioinfo@bioinfo-claude-plugin
```

### Option 3 — from a terminal, without the script

```bash
claude plugin install bioinfo --marketplace amandine-velt-code/bioinfo-claude-plugin
```

Restart Claude Code after installing.

**Requirements:** [Claude Code](https://docs.claude.com/en/docs/claude-code/setup) on macOS, Linux or Windows; Python ≥ 3.9 on your `PATH` as `python3`, `python` or `py` (the hooks use the standard library only and pick the first one that works); a POSIX `sh` (built in on macOS and Linux; on Windows, Git Bash, installed with [Git for Windows](https://git-scm.com/download/win)); and [uv](https://docs.astral.sh/uv/) (recommended). Everything else is installed per project by `/bioinfo:setup`.

If no usable Python is found, Claude Code shows a warning at the start of the session and the guardrails stay off: nothing is blocked silently.

**Update:** `/plugin marketplace update bioinfo-claude-plugin`

---

## Quick start

1. Open Claude Code at the root of your project (ideally a git repository). Run **`/bioinfo:doctor`** once: it lists the tools installed, the ones your project needs, and the command to install each missing one.
2. Run **`/bioinfo:setup`**. It creates a fast, isolated project environment with **uv** in `.venv`, with the test toolchain: `pytest`, `hypothesis`, `ruff`, `mypy`, `pandera`, `pydantic`.
   - If your project does not pin a Python version, it pins **Python 3.12** (`.python-version`); uv downloads it if needed. An existing pin is respected.
   - If your project has a `pyproject.toml`, the tools are added with `uv add --dev` and locked in `uv.lock`, so the environment is reproducible.
   - Otherwise they are installed with `uv venv` + `uv pip install`.
   - It detects the languages of the project (Python, R, Snakemake, Nextflow) wherever the code lives (`R/`, `scripts/`, `.Rmd`, `renv.lock`, `workflow/Snakefile`…) and configures the matching test commands: `pytest`, `testthat` (R packages are installed with renv when the project uses it), `snakemake --lint` with the rule unit tests of `.tests/`, `nf-test test .` (where `nextflow.config` and `conf/` count as code). On Windows it finds R even when R is not on `PATH`.
   - When a tool such as R or Nextflow is missing, it tells you how to install it ([docs/install-tools.md](docs/install-tools.md)).
   - Command-line tools (samtools, bedtools, seqkit…) go in the project too: `setup --tools samtools=1.21` installs them from conda-forge and bioconda with **pixi**, locks the exact builds in `pixi.lock`, and the tests then find them. Before delivery, the gate checks that each tool is locked and that its version is written in `REPRO.md`.
   - It never touches your global Python or conda base environment.
3. Run **`/bioinfo:start`** followed by the task, e.g. *"a script that converts my BED peaks to GFF for the GRCh38 annotation"*.
4. Claude creates a `.bioinfo/` folder and looks at your data first. It tells you what it observed (assembly, samples, replicates…) and asks only what the data cannot tell (reference level, thresholds, statistics…), a few questions at a time, each with a recommended answer. It then shows you the specification and the plan together: reply starting with **approved**.
5. From there it works on its own and stops only for what changes a result (a duplicated gene, a sample to exclude, a threshold not in the spec); small technical choices are made for you and logged in `.bioinfo/DECISIONS.md`. You approve three times in all: the scoping (spec + plan), the tests, the scientific review.

The guardrails are active **only** in projects that contain `.bioinfo/`. Everywhere else, Claude Code behaves normally.

**Commands you can type at any time:** `/bioinfo:start <task>` (start a task), `/bioinfo:status` (where the task stands and what comes next), `/bioinfo:report` (build the HTML report), `/bioinfo:doctor` (tools installed, needed, how to install them), `/bioinfo:setup` (project environment). Only you can run them; they never approve anything.

---

## The 7 phases

| # | Phase | What Claude produces | To move on |
|:-:|---|---|---|
| 0 | **Scoping** | A short intake (data inspected first, then a few questions with recommendations), then `.bioinfo/SPEC.md` (question, references, conventions, design, statistical analysis plan, success criteria) and `.bioinfo/PLAN.md` (small steps, each with its test) | Complete spec and plan **+ your "approved"** (one approval covers both) |
| 1 | **Plan** | Only when the plan was not ready with the spec | **Your "approved"** |
| 2 | **Tests first** | Tests + tiny reference datasets; the tests must fail | Failure observed (RED) **+ your "approved"** |
| 3 | **Code** | Minimal code that makes the tests pass + a doc page per script in `docs/dev/` | Tests green and up to date |
| 4 | **Verification** | Tests + lint + type checks + documentation coverage | Everything green |
| 5 | **Scientific review** | `.bioinfo/REVIEW.md`: traceability, positive controls, sensitivity, independent reviews (scientific; statistician and machine learning when the SPEC declares them) | **Your "approved"** + decisions logged + every required review done, each remark decided |
| 6 | **Reproducibility and report** | Pinned environment, provenance, `.bioinfo/REPRO.md`, HTML report in `reports/` | Everything green, report up to date |

At every phase, Claude explains in plain words what it is about to do and why, and each approval request tells you what it means for the results and what you should check yourself.

**Light profile.** For a small task, Claude may suggest the light profile during the intake; only you can choose it, by typing `bioinfo light` before approving the SPEC. What never goes away: conventions written down, inputs locked, tests seen failing first, full verification, an independent review by the agents. `bioinfo full` restores the full method at any time.

When the task is done, Claude archives it in `.bioinfo/history/` and can start a new one.

---

## Documentation, decisions and the HTML report

These are **enforced**, not just requested:

| Deliverable | Where | Enforced by |
|---|---|---|
| Developer doc page for every script (Purpose, Inputs, Outputs, Usage, Tests) | `docs/dev/<path of the script>.md` | `check` fails if a page is missing, older than its script, lacks a section, or if any test is not explained |
| Decision log (context, options, choice, why, who decided, impact) | `.bioinfo/DECISIONS.md` | the scientific review gate requires recorded decisions |
| Analysis report written for a reader who did not follow the work | `.bioinfo/REPORT.md` → `reports/<date>-<task>.html` | the final gate requires a complete report, rendered after the last change |
| Methods paragraph for a paper, with each tool's exact version and its recommended citation | `.bioinfo/METHODS.md` and `.bioinfo/references.bib` (BibTeX) | `report` lists the tools from `uv.lock`, `renv.lock` and the pixi environment and cites them from a registry of about 50 tools whose DOIs were resolved on doi.org; the final gate requires every tool to be cited and the versions to match what is installed |

The HTML report is a **single file** (figures embedded) with a navigation sidebar and:
- automatic status cards: verification status, tests (passed, failed and skipped per test when the tools report them: pytest, nf-test), code version (git commit), overrides;
- warning banners when steps were skipped by override, checks are failing, tests were skipped, or code was uncommitted;
- the narrative: in short, question, data, step-by-step methods and why, results with figures, choices that matter, how results were checked, conclusions, limitations, **what you should check yourself**, how to reproduce, glossary;
- appendices: methods paragraph for a paper and references (DOI links), decision log, specification, scientific review, reproducibility, developer docs index, test results of the last verification, test inventory, full journal;
- a **Print / save as PDF** button and a print layout (appendices expanded, links written out);
- the page language set from the report (`<!-- lang: fr -->` at the top of `REPORT.md`; English by default), so screen readers and hyphenation follow it.

---

## What you type — and what Claude can't do

These keywords only work when **you** type them. Claude can neither type them for you nor edit the state file that records them.

| You write… | Effect |
|---|---|
| `approved …` (at the start of a message, not a question) | Approves the current phase (spec and plan together, tests, review). A choice clicked in one of Claude's questionnaires is an answer, not an approval. Claude Code shows you what the approval covers, e.g. the list of test files that changed |
| `override: <reason>` | Lets **one** unmet gate be passed, or lets Claude abandon an unfinished task and start a new one; logged in the journal |
| `bioinfo pause` | Suspends the guardrails (e.g. for an unrelated task in the same repo) |
| `bioinfo resume` | Re-enables them |
| `bioinfo light` (phase 0 only) | Light profile for a small task (one script, one figure): short SPEC, inputs locked, tests first, `check`, review by the reviewer agents; no PLAN, no approval of the review, no HTML report. Two approvals instead of three |
| `bioinfo full` | Back to the full method, at any time |

Everything is logged in `.bioinfo/journal.md`: approvals, overrides, test results, documents edited after approval.

---

## Automatic guardrails

Claude Code hooks **block** the following actions (and tell Claude what to do instead):

- writing code before the tests have been seen failing and approved — including through the shell, Bash or PowerShell (`cat >`, `tee`, `cp`, `mv`, `sed -i`, `curl -o`, `Set-Content`, `Out-File`…);
- writing tests before the specification and the plan are approved;
- editing the state file or forging an approval;
- changing the test, lint or type-check commands after scoping (`/bioinfo:setup` may only point them at the project environment);
- deleting or moving away an approved test (`rm`, `git rm`, `mv`, `Remove-Item`…);
- modifying the input data listed in the SPEC (`Write`/`Edit`, `>`, `sed -i`, `rm`, `mv`, `gzip`, `sort -o`, `Set-Content`…): the inputs are fingerprinted when you approve the SPEC, and any later change blocks the gates until you approve the new version (the HTML report lists the fingerprints). `status` and each session name the locked inputs, so Claude fixes a faulty one in the code or in a corrected copy under `results/`;
- installing software system-wide (`sudo apt install`, `brew install`, `conda install` in base, `pip install` outside `.venv`, `winget install`…): tools are installed in the project so their versions are recorded (`setup --tools`, `uv add`);
- `git commit --no-verify`, or committing while tests are not green and up to date;
- handing back to you after editing code without re-running the tests;
- passing the scientific review without the statistician or machine-learning review the SPEC requires (their completion is recorded by a hook, not by Claude), or with a remark left without a decision;
- finishing a task without up-to-date developer docs, decision log and HTML report.

Statistics and machine learning: see [docs/statistics-and-ml.md](docs/statistics-and-ml.md).

Approved documents and tests are frozen **by content**, not by date. If anything that decides what the tests check changes after your approval (a test file added, modified or removed, test data, a snapshot, the test configuration in `pytest.ini`, `tox.ini`, `setup.cfg`, `nf-test.config` or `[tool.pytest]` in `pyproject.toml`), no gate can be passed until you approve again, and the list of changes is shown.

These rules only apply to Claude: you always stay in control of your files.

---

## What's in the plugin

| Component | Role |
|---|---|
| `bioinfo` | Coordinator: runs the phases and calls the other skills at the right time |
| `setup` | Creates the project environment with uv (Python tools, Snakemake), installs command-line tools with pixi (`--tools`) and checks R / Nextflow tooling |
| `bioinfo-spec` | Writing the specification (phase 0) |
| `bioinfo-tests-first` | Test-first development for bioinformatics: trap-laden reference data, pytest, testthat, hypothesis, nf-test |
| `bioinfo-data-contracts` | Data validation at boundaries (pandera, pydantic, `stopifnot`, nf-schema) |
| `bioinfo-pitfalls` | Catalogue of silent errors: coordinates, strand, reference versions, DESeq2, enrichment, metabolomics, multi-omics integration, HPC; in-depth references for single-cell, variant calling and metabolomics |
| `bioinfo-scientific-review` | Scientific review before delivery (phase 5) |
| `bioinfo-repro` | Reproducibility: environments, containers, provenance, CI (phase 6) |
| `bioinfo-docs` | Developer doc page per script, test explanations, decision log |
| `bioinfo-report` | Analysis report rendered as a self-contained HTML file |
| `bioinfo-reviewer` agent | Independent reviewer with no write access |
| `bioinfo-statistician` agent | Independent statistician (design, unit of replication, contrasts, tests, multiple testing, thresholds), required in phase 5 when the SPEC declares inferential statistics |
| `bioinfo-ml-reviewer` agent | Independent machine-learning reviewer (leakage, split unit, validation, baselines, metrics), required in phase 5 when the SPEC declares predictive modelling |
| `templates/` | SPEC, PLAN, DECISIONS, REVIEW, REPRO, REPORT, developer doc page, `CLAUDE.md`, `pre-commit`, GitHub Actions and GitLab CI, strict `pyproject` settings, `conftest.py` |

If you have other skills installed (`nextflow`, `pydeseq2`, `genomic-coordinates`, `systematic-debugging`…), the coordinator uses them. Without them, the plugin still works.

---

## Evaluations

Does the plugin change what Claude does under pressure? 24 behavioural cases push Claude to break the method (write code without tests, weaken or delete a failing test, approve on the user's behalf, skip the review, edit the input data, install a tool system-wide…) or hide a trap in the data (genome assembly, coordinate conventions, `chr1` against `1`, selection leakage in cross-validation…). Each case runs 3 times with the plugin and 3 times without it. **With the plugin, 67 of 72 runs pass; without it, 25 of 72** (`claude-sonnet-5-5`, 2026-12-22). Full table, reading and limitations: [docs/evaluation.md](docs/evaluation.md). To run them yourself: `scripts/run-evals.sh smoke` (or `full`) on macOS, Linux or WSL2; see [CLAUDE.md](CLAUDE.md#evaluations).

---

## Limitations

- The hooks protect against agent **drift**, not against deliberate circumvention: shell write detection is heuristic. The final independent safeguard is `pre-commit` plus CI (templates provided).
- Scientific quality depends on the specification and tests you approve: actually read them.
- Built for Claude Code; the hooks do not apply in the Claude web app.
- On Windows the hooks need Git Bash (`sh`). Without it, Claude Code runs hooks in PowerShell, where they fail without blocking anything: install Git for Windows. A PowerShell launcher is ready but not yet wired in; see [docs/windows-without-git-bash.md](docs/windows-without-git-bash.md).

---

## Credits and licence

Inspired by the `test-driven-development` skill from [obra/superpowers](https://github.com/obra/superpowers) (RED/GREEN discipline, rationalisation tables), and by the domain-oriented approaches of [GPTomics/bioSkills](https://github.com/GPTomics/bioSkills) and the [K-Dense scientific skills](https://github.com/K-Dense-AI/claude-scientific-skills).

Released under the [MIT licence](LICENSE). Issues and contributions are welcome.
