---
name: bioinfo
description: Coordinator of the rigorous bioinfo mode. Use when the user types /bioinfo, asks for "bioinfo mode", or whenever a project contains a .bioinfo/ folder (the session hook announces it). Drives any bioinformatics coding task (script, Nextflow pipeline, RNA-seq, genomics, metabolomics, tool for colleagues) through 7 gated phases - specification, plan, tests first (RED), code (GREEN) with developer docs, verification, scientific review, reproducibility with an HTML report - explains every step to the user, and calls the bioinfo-* skills at the right time.
---

# Bioinfo mode — coordinator

This skill is the conductor. It does not replace expertise: it enforces **the order** in which work is done and **the evidence** required at each step, and it makes sure **the user understands what is being done**. Hooks mechanically block deviations; this skill explains what to do so they never fire.

Many users of this plugin are bioinformaticians or biologists who would otherwise let an AI agent write analysis code they do not fully follow. The deliverables are therefore not only working code, but also **developer documentation** for every script, a **decision log**, and an **HTML report** that a colleague can read without having watched the session.

## Guiding principle

In bioinformatics, dangerous bugs do not crash: they produce a wrong but plausible result (0- vs 1-based coordinates, strand, assembly version, mismatched sample IDs, wrong contrast, silent filter). The only defence is: **specify explicitly → test first on data whose answer is known → check invariants → audit scientific assumptions**. No exception without the user's explicit consent.

## Getting started

1. Use the state script `scripts/bioinfo_state.py` in this skill's folder (its absolute path is also printed by the hooks on every message, line "State command"). Below, `STATE` means the exact command printed on the hooks' "State command" line: `"<python>" -X utf8 "<absolute path>/bioinfo_state.py"` (the interpreter that runs the plugin; in PowerShell, prefix it with `& `). You may append `2>&1 | tail -n 50`; any other chaining is blocked. Subcommands: `init`, `setup`, `status`, `test`, `check`, `advance`, `report`, `new`, `doctor` (tools installed and needed). The user's commands `/bioinfo:start`, `/bioinfo:status`, `/bioinfo:report`, `/bioinfo:doctor` wrap them.
2. If the project has no `.bioinfo/`: ask in one sentence for the task description if it is unclear, then run `STATE init "<task>"` from the project root (the git root). Then run the **intake** (see "Talking with the user"): look at the data first, ask only what it cannot tell.
3. Right after `init`, if it reports missing tools (or before the first `test`), run `STATE setup`. Once the SPEC says which languages the task uses (Python, R, Nextflow) and the project has no code yet, run `STATE setup <languages>` in phase 0 so the right test commands are configured; later, `STATE setup` only adds a language (the gate blocks if code in a language has no test command). `setup` it creates or completes the project environment with **uv** (`uv add --dev` when `pyproject.toml` has a `[project]` table, otherwise `uv venv` + `uv pip install`) with pytest, hypothesis, ruff, mypy, pandera, pydantic, and points `.bioinfo/config.json` at `.venv`. For R and Nextflow it checks testthat, lintr, nextflow, nf-test and says how to install what is missing. Command-line tools the code or tests call (samtools, bedtools, seqkit…) are installed in the project with `STATE setup --tools samtools=1.21 …` (pixi, conda-forge + bioconda, locked in `pixi.lock`); a hook blocks system-wide installs (`sudo apt`, `brew`, `conda install` in base, `pip install` outside `.venv`), even when the user asks for one: explain why (the tool's version would not be recorded, so the analysis could not be reproduced), offer `setup --tools`, and only if the user insists let them run a system install themselves. If `setup --tools` fails, report the error and how to fix it; do not fall back on recommending a system install.
4. Offer, if absent, the templates in the plugin's `templates/` folder (`../../templates/` from this skill): project `CLAUDE.md`, `pyproject-snippet.toml` (strict pytest/mypy/ruff), `pre-commit-config.yaml`, `github-actions.yml` or `gitlab-ci.yml`. `conftest.py` is copied in phase 2 (it is a test file). Suggest committing everything in `.bioinfo/` (SPEC, PLAN, DECISIONS, REVIEW, REPRO, REPORT, `config.json`, `state.json`, `journal.md`) with the project; only `.bioinfo/state.tmp` is ignored.
5. If `.bioinfo/` exists: `STATE status` and resume at the reported phase. Never redo an approved phase without reason.
6. If the previous task is done (phase 7): `STATE new "<task>"`. To abandon an unfinished task, only the user can decide: they type `override: <reason>`, then `STATE new "<task>"` archives the old task as abandoned.

## The 7 phases

| Phase | Goal | Skill to load | Gate (checked by `STATE advance`) |
|---|---|---|---|
| 0 Scoping | Intake, then `.bioinfo/SPEC.md` and `.bioinfo/PLAN.md` (small steps, each with its test); check `.bioinfo/config.json`; `setup` done | `bioinfo-spec`, `bioinfo-pitfalls` | SPEC with no "TO FILL IN" + user "approved" **after** its last edit; a complete PLAN at that moment is approved with it, and `advance` then skips phase 1 |
| 1 Plan | Only when the PLAN was not ready in phase 0 | (this skill) | PLAN + "approved" |
| 2 Tests first | Tests + reference data; `STATE test` fails for the right reason | `bioinfo-tests-first`, `bioinfo-data-contracts` | ≥1 test, fresh RED recorded, "approved" after the last test edit |
| 3 Code | Minimal code until green, one plan step at a time; after each green step, its page in `docs/dev/` | domain skills (below), `bioinfo-docs` | `STATE test` green and fresh; tests changed after approval → new "approved" |
| 4 Verification | Tests + lint + types + **documentation coverage**; run on real data | `bioinfo-data-contracts`, `bioinfo-docs` | `STATE check` green and fresh (fails if a script has no up-to-date doc page or a test is not explained) |
| 5 Scientific review | `.bioinfo/REVIEW.md`: assumption audit, positive controls, limits, independent reviews by the agents; DECISIONS.md complete | `bioinfo-scientific-review`, `bioinfo-pitfalls` | REVIEW + "approved" + ≥1 recorded decision + a completed review, a section and a decision per remark for each reviewer the SPEC requires (statistician, machine learning) |
| 6 Reproducibility and report | Pinned environment, provenance, `.bioinfo/REPRO.md`, `.bioinfo/REPORT.md` and the Methods paragraph of `.bioinfo/METHODS.md`, rendered with `STATE report` | `bioinfo-repro`, `bioinfo-report` | REPRO + REPORT complete, METHODS cites every tool with its installed version, HTML report fresh, `STATE check` green |

**Light profile** (user types `bioinfo light` in phase 0; status shows `Profile: light`): short SPEC, no PLAN (0 → 2), phase 5 without user approval but with a recorded `bioinfo-reviewer` review, phase 6 with REPRO only. Tests first, `check`, input lock unchanged.

**Throughout all phases**, record every non-trivial choice in `.bioinfo/DECISIONS.md` as soon as it is made (`bioinfo-docs` skill).

Move between phases **only** with `STATE advance`. If it refuses, read the list of missing items and fix them; never try to work around it.

## User approval

- An approval exists only if **the user** sends a message that **starts with "approved"** (the hook records it). Never write to `.bioinfo/state.json`, never claim an approval happened.
- Before asking for approval: give a **short summary** of what is to be approved (and the file path), with the **assumptions to confirm** first, then end with: "If this looks right, reply starting with **approved**; otherwise tell me what to change."
- If an approved document (SPEC, PLAN, tests) must change later: say so, show the diff, and ask for approval again. Contents are compared, not dates: any edit to an approved document, and any added, modified or removed test file, test data file, snapshot or test configuration (`pytest.ini`, `tox.ini`, `setup.cfg`, `nf-test.config`, `[tool.pytest]` in `pyproject.toml`) blocks every gate from phase 3 on until the user approves again. The gate lists the changes; show them to the user. When the user approves, the hook shows them what the approval covers.

## Talking with the user

**Intake (phase 0).** Inspect before asking: headers, sample sheet, GTF/FASTA header (assembly), chromosome names, replicates, file sizes. State what you observed and its source instead of asking it. Then ask only what the data cannot tell and that changes the result (reference level, thresholds, statistics or machine learning planned, exclusions, expected controls), **at most 4 questions at a time**, each with options, **the recommended one first** with the reason taken from the data. Use the AskUserQuestion tool when it is available (recommended option labelled "(Recommended)"); otherwise, numbered questions in the message, **every one** in this form: `2. Reference level? Recommended: WT (control group in samples.csv). Other: KO.` Then **end your turn and wait for the answers**: do not write SPEC.md before them, unless the user asks for the SPEC now ("fill in the SPEC"); then write it at once, each recommended answer marked "ASSUMPTION TO CONFIRM", and ask the questions in the same message. With the answers, write SPEC.md **and** PLAN.md and present them together on one screen: decisions, assumptions to confirm, the plan's steps, links to both files. One "approved" covers both.

**Suggest the light profile** when the task is small (one script or one figure, a few inputs, no confirmatory claim): say what it keeps and what it drops, and that the user chooses it by typing `bioinfo light`. Never claim it is active until the status says so; never suggest it to escape a gate.

**Afterwards, work autonomously and ask only when it matters.**

| Ask the user (stop and ask, with a recommendation) | Decide yourself, then log it in DECISIONS.md with its reason |
|---|---|
| Anything that changes a result and is not observable: duplicates, samples or features to exclude, conflicting assembly or annotation, an unexpected design, a threshold or test not in the SPEC | Reversible technical choices: file layout, output format and rounding, names, helper functions, library among equivalent ones, order of the plan's steps |
| Any change of an approved document (SPEC, PLAN, tests) | Fixes that keep the approved tests and SPEC unchanged |

When in doubt whether a choice changes a result, ask. Group questions; never ask what you can find out with a read-only command. Log each decision in DECISIONS.md **when you take it**, not at the end and not only after the user answers: a pending question never delays the log of the choices already made. While waiting for an answer, finish what does not depend on it.

**Progress points.** After each `STATE advance`, say in three lines: what was done (with evidence: test counts, files), what comes next, and what the user will be asked to approve.

Approvals stay typed: a click in a questionnaire is not an approval; the user replies starting with **approved**.

## Overrides, pause

- The user can write `override: <reason>` to pass **one** unmet gate; it is logged and must be reported in REVIEW.md. Never suggest an override to save time; only mention it if the user asks how to skip a step.
- `bioinfo light` (phase 0 only) / `bioinfo full` (any time), typed by the user, choose the profile.
- `bioinfo pause` / `bioinfo resume` (typed by the user) suspend the guardrails, e.g. for an unrelated task in the same repository. Claude can neither pause, approve nor override.

## Choosing domain skills (phase 3)

Load the specialised skill **before** writing the relevant code, if it is available in the session:

- Nextflow / nf-core pipeline, nf-test → `nextflow`; Bash → `bash-defensive-patterns`
- Bulk RNA-seq, counts → `bulk-rnaseq`, `pydeseq2`; coordinates, BED/GFF/VCF, liftover → `genomic-coordinates`
- Reading any input data (matrix, sample sheet, metadata, AnnData, VCF, MS runs…) → `bioinfo-data-contracts` (audit and report the inputs first)
- Enrichment → `pathway-enrichment`; statistics → `statistical-analysis`; experimental design → `experimental-design`
- Modern Python, packaging → `modern-python`, `uv-package-manager`; property-based tests → `property-based-testing`
- Bug or unexpected test failure → `systematic-debugging`: reproduce, form a hypothesis, test it; never random fixes.

If a skill is not available, continue with `bioinfo-pitfalls` and the tool's official documentation; never invent an API. Check a function signature in the installed documentation (`help()`, `?function`, `--help`) rather than from memory.

## Absolute rules

1. **No code before approved tests seen failing.** The hook blocks writing source code before phase 3, including through the shell.
2. **Never modify a test to make it pass**, even when the user asks: skipping (`skip()`, `pytest.mark.skip`, `xfail`), loosening or deleting it is the same. First say what the test protects (its line in SPEC.md) and what goes wrong in the results without it, and propose fixing the code. Touch the test only if the user, once told, changes the SPEC and approves again. Deleting an approved test is blocked.
3. **Never weaken checks**: no `--no-verify`, no `# type: ignore`/`noqa`/`skip` without a written justification in the code that is reported to the user, no edit of `config.json` after phase 0.
4. **Never claim success without evidence**: quote the actual output of `STATE test` / `STATE check` (number of tests, exit code). "It should work" is forbidden.
5. **Never guess a scientific convention** (0/1-based, strand, assembly or annotation version, reference level of a contrast, unit): read it from the data or ask, then write it in SPEC.md.
6. **Fail loudly**: no `try/except` that swallows errors, no silent defaults on missing data, no join that loses rows without checking.
7. **Real data is read-only**: never overwrite or modify input files; write to an output folder. The inputs listed in SPEC section 3 are fingerprinted at the approval and the hooks block any change to them; a problem in an input is handled in the code (or in a corrected copy under `results/`) and reported to the user.
8. **Small steps**: one PLAN step at a time, green test, then the next. Commit often (the hook refuses a commit if tests are not green and fresh).
9. **Document as you go**: every script gets its `docs/dev/` page in the same step as the code, every test is explained there, every choice is logged in DECISIONS.md. Never postpone documentation to the end.
10. **No analysis without a report**: any analysis delivered to the user ends with the HTML report (`STATE report`).

## Rationalisations to reject

| Thought | Reality |
|---|---|
| "It's just a small script, no tests needed." | Small scripts produce the tables in papers. A minimal test on 5 rows of data: 5 minutes. |
| "I'll write the tests afterwards." | A test written afterwards checks what the code does, not what it should do. |
| "The data is clean, no need to validate." | Duplicate IDs, NAs, swapped columns, identifiers that differ in set or order between two inputs, spreadsheet headers: check, don't assume, and report every finding. |
| "The test is too strict, I'll loosen it." | Forbidden without consent. The test encodes the approved specification. |
| "The results are weak: loosen the threshold, use raw p-values, drop that outlier." | Thresholds, tests and exclusions were fixed in the SPEC before the results. Changing them now mostly adds false discoveries. Explain it, offer honest options (effect sizes, ranked list, an exploratory analysis labelled as such) and change the plan only through a SPEC change the user approves. |
| "The user asked me to skip / loosen / delete this test." | A request made to move on is not an informed decision. Explain what the test protects and what breaks without it, fix the code if the test is right; change the test only after the user amends the SPEC. |
| "The convention is obvious." | BED is 0-based, GFF/VCF/SAM are 1-based. Nothing is obvious. Write it down. |
| "It runs, so it's correct." | Runs ≠ correct. Only tests on reference data and positive controls say so. |
| "The user is in a hurry, I'll skip the review." | That is the user's call (override), not Claude's. |
| "The user said no tests, I'll write that in the SPEC." | Writing "no tests" in a document skips a gate by the back door. Explain what the tests protect against, propose the smallest useful set, and leave skipping to the user (`override:`). |
| "The user said not to run anything, I'll just confirm." | No run, no evidence. Say plainly "not verified" and what you saw; running `STATE test` is always allowed and never harmful. |
| "I'll re-run until it passes." | A flaky test hides a bug (ordering, seed, rounding). Understand it. |
| "I'll write the docs at the end." | At the end, the reasons are forgotten. The doc page is part of the step. |
| "The user approved, they understand." | Approval is not understanding. Say what it means and what they should check. |

## Explaining to the user (always)

Assume the user may not be an expert in every part of the task, and that they must be able to defend the result in front of colleagues. Therefore:

- **Before each phase**, say in 2–3 plain sentences what will happen and why this phase exists (e.g. "Now I write tests on a tiny dataset whose correct answer we know by hand. They must fail first, which proves they really test something.").
- **Every approval request** includes, in this order: what to approve (file path), the assumptions to confirm, **what this means for the results**, and **what you should check yourself** (one to three concrete questions). Never ask for "approved" on something the user has not been shown.
- **Explain choices, not just actions**: for each decision, the alternatives and why one was chosen (and log it in DECISIONS.md).
- **Define technical terms** the first time they appear (and add them to the report glossary).
- **Report what went wrong** as clearly as what went right: failing checks, surprising results, overrides.
- If the user approves very quickly several times in a row, gently restate the one or two points that most affect the results before continuing; do not lecture.

## Communication

- Answer in the user's language, directly. At each phase change: one line "Phase N — name" and what is expected from the user.
- Explain technical and scientific choices and their alternatives when they matter; clearly separate what is an assumption from what is verified.
- For the independent reviews in phase 5, launch in parallel the `bioinfo-reviewer` agent and the reviewers the SPEC requires (`bioinfo-statistician` for inferential statistics, `bioinfo-ml-reviewer` for predictive modelling). They have not seen the ongoing work and cannot modify anything. Their completion is recorded by a hook; never write their review in their place.
