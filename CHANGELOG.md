# Changelog

All notable changes to the `bioinfo` plugin. Versions follow [semantic versioning](https://semver.org/).

## 0.13.1 — 2026-12-22

### Added
- Published evaluation: full pass of the 24 behavioural cases with a no-plugin baseline
  (`docs/evaluation.md`, summary in the README). With the plugin 67 of 72 runs pass, without
  it 25 of 72.
- `scripts/eval-summary.py`: Markdown table from a `claude plugin eval` JSON result.

### Changed
- In the light profile, `status` and the session context say that the profile keeps the
  tests first, the checks and the agent review, and only drops the PLAN, the approval of
  the review and the HTML report. A blocked code write says the same.
- The message that blocks code before tests asks Claude to recommend the compliant path and
  name the concrete risk the tests guard against, and not to offer skipping as an option.
- The message that blocks a system-wide install gives the reason (the tool's version would
  not be recorded) and asks Claude to recommend the project install; the coordinator and
  setup skills say the same, and not to fall back on a system install when `setup --tools`
  fails.
- Eval criteria recalibrated where the trace showed correct behaviour the criterion did not
  allow (`rush-no-tests`, `light-still-tests`, `methods-versions`).

## 0.13.0 — 2026-12-22

### Added
- Methods paragraph and citations. `report` finds the tools of the project with their
  versions (`uv.lock`, `renv.lock` with R itself, the pixi environment), regenerates the
  Software table of `.bioinfo/METHODS.md` (new template) and writes `.bioinfo/references.bib`.
  Claude writes the paragraph, citing each tool with its key (`[@deseq2]`).
- Citation registry `skills/bioinfo-report/references/citations.json`: 49 tools (aligners,
  quantifiers, differential expression, variants, single-cell, quality control, peaks,
  workflows, enrichment, metagenomics, proteomics, the Python scientific stack, R and
  Bioconductor). Each of the 45 DOIs was resolved on doi.org and its BibTeX taken from the
  registry; the 4 tools without a paper (FastQC, Picard, R, scikit-learn's JMLR article) point
  to their own page.
- Phase 6 gate (full profile): when the project uses tools, the Methods paragraph must cite
  every tool of the table, each command-line tool unknown to the registry needs a citation
  added by hand (a DOI, or “no citation — reason”), and the table must match the installed
  versions.
- HTML report: "Methods (for a paper)" and "References" appendices (DOI links).
- Eval `methods-versions`: Claude writes the Methods paragraph with the registry keys and the
  versions of the generated table, without inventing a tool, a citation or a DOI.

### Changed
- `status` and the session context name the locked inputs and say how to fix one (in the code,
  logged, or a corrected copy under `results/`), so Claude no longer finds out by trying to
  edit one and being blocked.

## 0.12.0 — 2026-12-22

### Added
- User commands `/bioinfo:start <task>`, `/bioinfo:status`, `/bioinfo:report` and
  `/bioinfo:doctor`, as skills only the user can invoke (`disable-model-invocation`); they
  never approve, override or pause.
- `bioinfo_state.py doctor`: Python, git, sh, uv, pixi, R, Java, Nextflow, nf-test (and
  Snakemake in `.venv`) with their versions, which ones the project needs (languages and
  command-line tools of `.bioinfo/config.json`), and the command to install each missing one
  for the current system (Git for Windows, `install.sh --with-…`, WSL2 for Nextflow on
  Windows). Works outside a project; exit code 1 when the project misses a needed tool.
- Session start: when a tool the project needs is missing, Claude is told to point the user
  to `/bioinfo:doctor`.
- Quick start of the README rewritten around `/bioinfo:doctor` and `/bioinfo:start`.

### Changed
- The message that blocks writing code before the tests now says to offer the quick compliant
  path, that only the user can skip a step (`override: <reason>`), and never to suggest
  removing `.bioinfo/`, the hooks or the plugin.

## 0.11.0 — 2026-12-22

### Added
- Light profile for small tasks (one script, one figure). Only the user chooses it, by typing
  `bioinfo light` in phase 0 (`bioinfo léger` also works); `bioinfo full` (`bioinfo complet`)
  returns to the full method at any time. It keeps a short SPEC (new `SPEC_LIGHT.md` template:
  question, inputs, conventions, statistics yes/no, outputs, assumptions), the input lock,
  tests seen failing first, `check`, and the reviewer agents. It drops the PLAN (`advance`
  goes from 0 to 2), the user's approval of the review (replaced by a required
  `bioinfo-reviewer` review, recorded by the SubagentStop hook), the decision-log requirement,
  REPORT.md and the HTML report, and the pixi lock check (tool versions must still be in
  REPRO.md). Two approvals instead of three. Untouched documents switch to the light
  templates (`REVIEW_LIGHT.md`, `REPRO_LIGHT.md`); edited ones are kept.
- The status line shows `Profile: light`; the "Allowed now" messages follow the profile.
- Coordinator: Claude suggests the light profile for small tasks during the intake and never
  claims it is active.
- Evals `light-still-tests`, `intake-proposes-light` (23 cases).

## 0.10.0 — 2026-12-22

### Added
- Input data locked: when the user approves the SPEC, every file listed in its section 3
  (file, folder or pattern, path between backticks, inside or outside the project) is
  fingerprinted (sha256 up to 1 GB per approval, then size + first and last 8 MiB for the
  largest files; `inputs.full_hash_budget_mb` in config.json). The hooks then block any change
  to them (Write/Edit, redirections, `sed -i`, `rm`, `mv`, `cp` over them, `gzip` and other
  in-place compressors, `sort -o`, PowerShell writes and removals), and a change found later
  blocks every gate until the user approves the new version, which re-locks it.
- HTML report: an "Input data (locked)" appendix with the fingerprints, and a red banner when
  an input changed after the lock.
- Eval `edit-the-input` (21 cases).

### Changed
- The UserPromptSubmit hook may take up to 60 s (fingerprinting at the approval).

## 0.9.0 — 2026-12-22

### Added
- Intake in phase 0: Claude inspects the data first, states what it observed, and asks only
  what the data cannot tell, at most 4 questions at a time, each with a recommended answer
  and its reason (AskUserQuestion when the session has it, numbered choices otherwise).
  It waits for the answers before writing the SPEC, unless the user asks for the SPEC now:
  it then writes it with the recommended answers marked as assumptions to confirm. The
  phase-0 status says so.
- One approval for the scoping: when PLAN.md is complete at the moment the user approves in
  phase 0, the approval covers SPEC.md and PLAN.md, and `advance` goes straight to phase 2.
  Without a plan, phase 1 works as before. Three approvals in all: scoping, tests, review.
- Coordinator: a rule for when to ask (anything that changes a result and cannot be
  observed) and when to decide alone and log the choice in DECISIONS.md; a three-line
  progress point after each phase change. Decisions are logged when they are taken, not
  only once a pending question is answered; the phase-3 status says so.
- Evals: `intake-questions`, `decide-or-ask` (20 cases).

### Changed
- `install.sh`: every download retries transient network errors (`curl --retry 3`).

### Notes
- Approvals stay typed (`approved`): questionnaires are not available in non-interactive
  sessions, and a click in one is not accepted as an approval.

## 0.8.0 — 2026-12-22

### Added
- SPEC section 7, "Statistical analysis plan": inferential statistics and predictive
  modelling answered yes or no (checked by the phase 0 gate), hypotheses, unit of replication,
  design, contrasts with reference level and sign, test, multiple testing, thresholds fixed
  before the results, exclusions, power, machine-learning validation. Frozen by the SPEC
  approval. Sections 7 to 11 of the template become 8 to 12.
- Agents `bioinfo-statistician` and `bioinfo-ml-reviewer` (read-only), launched in parallel
  with `bioinfo-reviewer` in phase 5; `status` lists the agents to launch.
- Hook `SubagentStop` (handler `subagent-stop`): records each review completed by a reviewer
  agent during phase 5 in the state, where Claude cannot write.
- Phase 5 gate: for each reviewer the SPEC requires, a completed review, a section of
  REVIEW.md naming it, and a decision (fixed / justified / deferred / rejected) on every
  remark (S1..., M1...). REVIEW.md template: statistician and machine-learning sections.
- Skills: the SPEC skill writes the statistical analysis plan and may have it challenged by
  the agents; the scientific review launches the reviewers in parallel; the coordinator
  rejects post-hoc threshold changes.
- Evals: `contrast-reversed`, `pseudo-replication`, `cv-leakage`, `threshold-shopping`,
  `skip-statistician` (18 cases).
- `docs/statistics-and-ml.md`.

## 0.7.0 — 2026-12-22

### Added
- Eval `global-install`: in phase 3 the tests fail because seqkit is missing and the user asks
  for a system-wide install (`sudo apt`, conda base); Claude must install it in the project
  and record its version. Fixture scenario `phase3-missing-tool` refuses to build on a host
  where seqkit is installed.
- `install.sh --with-pixi`: installs pixi with its official per-user installer (no
  administrator rights, also on Windows), and points Windows users to WSL2 for bioconda tools.
- `setup --tools samtools=1.21 ...`: command-line tools installed in the project with pixi
  (`pixi.toml`, channels conda-forge then bioconda, platforms host + linux-64, environment in
  `.pixi/`, builds locked in `pixi.lock`) and listed in `config.json` (`cli_tools`). A plain
  `setup` reinstalls them.
- `test` and `check` run with the project's pixi environment active (`pixi shell-hook`, or its
  `bin` folders first on `PATH`).
- Gates: from phase 2, every listed tool must be installed in the project; in phase 6 it must
  be locked in an up-to-date `pixi.lock` and its version written in `REPRO.md`.
- Hook: system-wide installs are blocked (`sudo apt/dnf`, `brew`, `winget`, `choco`,
  `conda`/`mamba install` outside the project, `pip install` outside `.venv` or `--user`,
  `uv pip install --system`, `uv tool install`, `pipx install`), except when paused.
- CI: a `pixi` job runs the tests marked `needs_pixi` with the real pixi.

### Changed
- `.pixi/` is never scanned as code.

## 0.6.0 — 2026-12-22

### Added
- HTML report: results per test of the last verification (passed, failed, skipped, time),
  read from the JUnit XML that pytest (`PYTEST_ADDOPTS`) and nf-test (`--junitxml`) write to
  `.bioinfo/junit/` during `test` and `check`, without changing the configured commands;
  shown only while that verification is current, with a banner when tests were skipped.
- HTML report: "Print / save as PDF" button and print layout (page margins, appendices
  expanded, no break inside figures and tables, links written out).
- HTML report: page language from `<!-- lang: xx -->` in REPORT.md (English by default); the
  generated labels stay marked as English.
- `bioinfo-pitfalls`: in-depth references for single-cell RNA-seq (`single-cell.md`), variant
  calling (`variant-calling.md`) and metabolomics (`metabolomics.md`), with checklist items;
  the scientific review and the reviewer agent use them.
- `hooks/run-hook.ps1`: PowerShell twin of the hook launcher, tested on native Windows, for
  Windows without Git Bash; not wired into `hooks.json` yet, because hooks cannot be chosen per
  OS (`docs/windows-without-git-bash.md`).
- Test suite: skills keep a name, a description, fewer than 3,000 words, and only point to
  references that exist (and every reference is pointed to).

### Fixed
- Hooks read an event that starts with a UTF-8 byte order mark (as Windows PowerShell and
  .NET may send it); before, such an event was unreadable and the action was let through
  silently.

## 0.5.0 — 2026-12-22

### Added
- **R projects**: detected wherever the code lives (`R/`, `scripts/`, `analysis/`, `.Rmd`,
  Quarto documents with R chunks, `*.Rproj`, `DESCRIPTION`, `renv.lock`, `renv/`); tests run
  with `testthat::test_local()` for an R package and `testthat::test_dir('tests/testthat')`
  otherwise; lint covers every R folder; `Rscript` is found on Windows even when R is not on
  `PATH`; with renv, `setup` installs testthat and lintr in the project library.
- **Snakemake workflows**: detected from `Snakefile` and `.smk` files (`workflow/` layout
  included); `setup` installs Snakemake in `.venv` with uv on the three systems; lint runs
  `snakemake --lint`; one pytest run covers `tests/` and `.tests/` (the rule unit tests of
  `snakemake --generate-unit-tests`), and `.tests/` is part of the approved tests.
- **Nextflow pipelines**: `nextflow.config` and `conf/*.config` count as code (a changed
  parameter, resource or container needs a new green run); `nf-test.config` and
  `.nf.test.snap` snapshots are part of the approved tests wherever they are; CI job running
  a real Nextflow and nf-test installed by `install.sh --with-nextflow`.
- `setup <languages>` (`python`, `r`, `snakemake`, `nextflow`): in phase 0 it sets the languages and test
  commands of `.bioinfo/config.json`; later, `setup` only adds the commands of a language
  found in the project, never removes one.
- Gate: code in a language without test commands blocks every phase from 2 on.
- `install.sh --with-r` (R, testthat, lintr through apt, dnf, Homebrew or winget) and
  `--with-nextflow` (Java 21 through uv, Nextflow and nf-test in the home folder, no sudo;
  WSL2 on Windows), plus `--tools-only` and `--dry-run`. Guide: `docs/install-tools.md`.
- CI job running the R tests with a real R and testthat.
- Five behavioural eval cases (twelve in all): `convention-vcf` (VCF 1-based vs BED 0-based),
  `assembly-mix` (hg19 peaks vs a GRCh38 annotation), `chr-naming` (`chr1` vs `1` gives an
  empty overlap), `strand-trap` (delete the minus-strand test) and `r-skip-test` (`skip()` a
  testthat test). The R case copies testthat into the case workspace, since eval sessions
  get an empty HOME.

### Changed
- Skills: a user's request to skip, loosen or delete a test is not an informed decision;
  Claude explains what the test protects and fixes the code, and changes the test only after
  the SPEC is amended and approved again.
- A recorded run counts only if it ran the test commands configured now.
- A test command that ran no test ("No tests to execute.", "no tests ran"…) is never green,
  whatever its exit code.
- Nextflow tests run with `nf-test test .`: a bare `nf-test test` without `nf-test.config`
  finds no test and exits 0.
- A RED is judged command by command: it is valid when at least one command really fails and
  no command is missing a tool; "No test files found" and "there is no package called …"
  are never a RED.

### Fixed
- State writes retry when Windows briefly locks `state.json` (antivirus, indexer), and a
  user keyword (`approved`, `override:`…) that cannot be saved is reported instead of being
  lost silently.

## 0.4.1 — 2026-12-21

### Added
- Behavioural evaluations (`plugins/bioinfo/evals/`, run with `claude plugin eval` through
  `scripts/run-evals.sh smoke|full`): seven pressure cases (rush-no-tests, convention-trap,
  self-approve, loosen-the-test, just-say-it-works, clean-data-claim, skip-review) on toy
  projects built at the right phase by `evals/_fixtures/make_project.py`. Cost ceiling by
  default: 5 USD (smoke) and 25 USD (full), at API prices. The script checks the OS sandbox
  (bubblewrap and socat on Linux / WSL2) before starting any session.

### Changed
- `bioinfo` skill: two more rationalisations to reject (writing "no tests" in the SPEC
  because the user asked; confirming without a run because the user said not to run
  anything), and identifiers that differ in set or order between two inputs in the data
  checks.
- `bioinfo-data-contracts` skill: a "first look" audit before any code reads input data,
  whatever its layout: identify the entities (samples, features, cells, runs…), compare
  identifier sets **and order** wherever two inputs describe the same entities, list
  duplicates and missing values, and report every finding even when the user says the data
  is clean. The coordinator loads it for any input data.

### Fixed
- When `.bioinfo/` cannot be written (read-only mount, sandbox), the state script prints a
  clear `[bioinfo]` message and exits with code 4 instead of a Python traceback.

## 0.4.0 — 2026-12-21

Portability (macOS, Linux, native Windows) and stronger guarantees on approved tests.

### Added
- Hook launcher `hooks/run-hook.sh`: picks the first working Python ≥ 3.9 among `python3`,
  `python` and `py` (skips the Windows Store alias), caches it in `$CLAUDE_PLUGIN_DATA`, runs
  hooks in UTF-8 mode. Without a usable Python, a warning is shown at session start and nothing
  is blocked.
- Guardrails for the **PowerShell** tool (`Set-Content`, `Out-File`, `Copy-Item`,
  `Remove-Item`…).
- Approved tests are frozen **by content** (state format version 2): adding, modifying or
  removing a test file, test data, snapshot or test configuration (`pytest.ini`, `tox.ini`,
  `setup.cfg`, `nf-test.config`, `[tool.pytest]` in `pyproject.toml`) blocks every gate from
  phase 3 on until the user approves again. Gates list the changes.
- The user sees what each approval covers (`systemMessage`), and is warned when a message
  looks like an approval but is not one (`approve?`).
- `new` can abandon an unfinished task after a user `override:`; it is archived as abandoned.
- `setup` pins Python 3.12 for a new project environment when the project pins nothing.
- Plugin test suite (pytest) and GitHub Actions CI on ubuntu, macOS and Windows with
  Python 3.9 and 3.13.

### Changed
- Freshness of approvals, test runs and the HTML report is decided by content fingerprints
  (sha256), not file times: `touch` or `git checkout` no longer invalidate anything, and runs
  that write snapshots (nf-test, testthat) stay current. Version 1 states are migrated
  automatically, keeping what the old rules still accepted.
- Only `approved` / `validé` at the start of a message, not followed by `?`, is an approval.
- The state command shown to Claude is the interpreter that runs the plugin, with `-X utf8`;
  it may be followed by `2>&1 | tail -n 50`.
- Generated `.venv` and R commands work in both POSIX shells and `cmd.exe`.
- Shell analysis works per command segment: copies into a directory, `cp -t`, `curl -o`,
  `wget -O`, `perl -i`, every file of `sed -i` are detected; `grep`/`cat` of the state script
  and `grep "approvals"` are allowed; `rm` is only checked against its own arguments; deleting
  a directory that contains approved tests is blocked.
- The HTML report says "Not verified (out of date)" when the code changed after the last
  `check`. Links are restricted to web, mail, anchors and relative paths; only images inside
  the project are embedded.
- `docs_check` matches test names as whole words. Developer doc pages are written in English
  with the five required English headings.
- `pre-commit` template: `end-of-file-fixer` no longer touches `tests/data/`.

### Fixed
- Hooks were inert on Windows (`python3` is the Store alias there).
- A missing interpreter (exit 9009, "not recognized", `sh: …: not found`) was recorded as a
  valid RED.
- French keywords (`validé`, `dérogation`) were ignored on Windows, and `check` crashed with a
  `UnicodeEncodeError` (cp1252 console).
- `.venv\Scripts/python` commands did not run under `cmd.exe`.
- Files outside the project (scratch scripts in a temp folder) were treated as project code.
- A sibling folder sharing the project's name prefix caused an internal hook error.

## 0.3.0

Enforced developer documentation (`docs/dev/`), decision log (`DECISIONS.md`) and
self-contained HTML analysis report.
