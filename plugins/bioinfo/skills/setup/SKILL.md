---
name: setup
description: Prepare a project for bioinfo mode. Use when the user types /bioinfo:setup or asks to install, check or fix the project's test toolchain (pytest, hypothesis, ruff, mypy, pandera, pydantic, R testthat and lintr, Snakemake, nf-test), or command-line tools such as samtools, bedtools or seqkit, or when a new language appears in the project. Creates or completes a fast uv-managed environment in the project's .venv, sets or extends the languages tested by bioinfo mode, and points the test commands at the project tools. Installs command-line tools in the project with pixi (`setup --tools`).
---

# Project setup for bioinfo mode

1. Find the state script: `scripts/bioinfo_state.py` in the `bioinfo` skill folder (`../bioinfo/scripts/bioinfo_state.py` from this skill). Below, `STATE` means the exact command printed on the hooks' "State command" line: `"<python>" -X utf8 "<absolute path>/bioinfo_state.py"` (the interpreter that runs the plugin; in PowerShell, prefix it with `& `). You may append `2>&1 | tail -n 50`; any other chaining is blocked.
2. Go to the project root (the git root if there is one).
3. Check that `uv` is installed (`uv --version`). If it is missing, tell the user and propose the official installer (`curl -LsSf https://astral.sh/uv/install.sh | sh` on Linux/macOS/WSL, `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"` on Windows, or `pipx install uv`); install it only with their consent. Without uv, `setup` falls back to `python -m venv` + `pip` with the plugin's own interpreter (slower, and no Python 3.12 pin).
4. Run `STATE setup`, or `STATE setup <languages>` (`python`, `r`, `snakemake`, `nextflow`) when the SPEC says which languages the task uses and the project has no code yet. It:
   - detects the languages from the project's files, wherever the code lives (`R/`, `scripts/`, `analysis/`, `.Rmd`/`.qmd`, `*.Rproj`, `renv.lock`, `Snakefile`, `workflow/rules/*.smk`…); an empty project is taken as Python;
   - in phase 0, explicit languages **set** the test, lint and type commands of `.bioinfo/config.json`; afterwards, `setup` only **adds** the commands of a language found in the project (journaled) and never removes one: only the user can decide to drop a command;
   - if the project pins no Python version (no `.python-version`, no `requires-python`) and has no `.venv` yet, pins **Python 3.12** with `uv python pin 3.12` (uv downloads it if needed); an existing pin is always respected;
   - Python: if `pyproject.toml` has a `[project]` table, runs `uv add --dev pytest hypothesis ruff mypy pandera pydantic` (declared in the project and locked in `uv.lock`, reproducible); otherwise `uv venv .venv` + `uv pip install` of the same tools; installs only what is missing; adds `.venv/` to `.gitignore`;
   - R: finds `Rscript` even when R is not on PATH (Windows installs it under `%ProgramFiles%\R`), writes its full path in the commands if needed, and checks testthat and lintr; if the project uses **renv** (`renv.lock`), installs the missing packages in the project library with `renv::install`, otherwise prints the commands to install them; tests run with `testthat::test_local()` for an R package (`DESCRIPTION`), `testthat::test_dir('tests/testthat')` otherwise;
   - Snakemake: installs `snakemake` in `.venv` with the Python tools; lint is `snakemake --lint`, and the single pytest run also collects `.tests/` (Snakemake's unit tests, which pytest would skip as a dot-folder);
   - Nextflow: checks nextflow and nf-test and prints how to install what is missing;
   - when a tool itself is missing (R, Java, Nextflow), points to the plugin installer options described in `docs/install-tools.md` of the plugin repository;
   - if bioinfo mode is active, rewrites the interpreter paths in `.bioinfo/config.json` so `test` and `check` use `.venv` (it never removes or weakens a command).
5. Command-line tools (samtools, bedtools, seqkit, bcftools…): run `STATE setup --tools samtools=1.21 bedtools` (conda specs; pin the version the SPEC or PLAN names). It:
   - lists the tools in `.bioinfo/config.json` (`cli_tools`); from phase 2 the gates refuse to move on while a listed tool is not installed in the project, and in phase 6 they require it locked in `pixi.lock` and its version written in `REPRO.md`;
   - creates a pixi workspace if there is none (`pixi.toml`, channels conda-forge then bioconda, platforms: this machine and linux-64) and runs `pixi add`; the environment lives in `.pixi/` (git-ignored) and the exact builds in `pixi.lock` (commit it);
   - prints the installed versions: copy them into `REPRO.md`;
   - `STATE setup --tools` with nothing after it (and a plain `STATE setup`) reinstalls the listed tools from the lock file;
   - `test` and `check` then run with the project environment active, so the tests find the tools.
   If pixi is missing, tell the user to run the plugin installer with `--with-pixi` (no administrator rights). bioconda has no native Windows builds: on Windows, most bioinformatics tools only install inside WSL2. A system-wide install (`sudo apt`, `brew`, `conda install` in base, `pip install` outside `.venv`) is blocked by a hook: never try to work around it, explain that the tool's version would not be recorded, and if the user still wants one, they run it themselves.
6. Report the setup summary to the user. If the project has no `pyproject.toml` and is meant to be a reusable Python project, suggest `uv init --bare` followed by `STATE setup` again, so the tools are locked.
7. Never install into the user's global Python or conda base environment, and never use `sudo`.

If bioinfo mode is not active yet and the user wants it, continue with the `bioinfo` skill (`STATE init "<task>"`).
