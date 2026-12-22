# Installing the tools a project needs

The plugin itself needs only Claude Code, Python ≥ 3.9 and a POSIX `sh` (Git Bash on
Windows). The tools that run **your project's tests** depend on its languages. This page says
how to get each of them on macOS, Linux and Windows.

| Tool | Used for | How it is installed | macOS | Linux | Windows |
|---|---|---|---|---|---|
| uv | Python project environments | `install.sh --with-uv` | ✔ | ✔ | ✔ |
| pytest, hypothesis, ruff, mypy, pandera, pydantic | Python tests and checks | `/bioinfo:setup`, with uv, in the project `.venv` | ✔ | ✔ | ✔ |
| R + testthat + lintr | R tests and lint | `install.sh --with-r` | ✔ (Homebrew) | ✔ (apt or dnf, needs sudo) | ✔ (winget) |
| Snakemake | Snakemake workflows (`snakemake --lint`, unit tests in `.tests/`) | `/bioinfo:setup`, with uv, in the project `.venv` | ✔ | ✔ | ✔ (rules that run shell commands need WSL2) |
| R packages of a renv project | R tests | `/bioinfo:setup` (`renv::install`, project library) | ✔ | ✔ | ✔ |
| Java ≥ 17, Nextflow, nf-test | Nextflow pipelines | `install.sh --with-nextflow` (home folder, no sudo) | ✔ | ✔ | WSL2 only |

## The installer options

```bash
# plugin + tools
curl -fsSL https://raw.githubusercontent.com/amandine-velt-code/bioinfo-claude-plugin/main/install.sh | bash -s -- --with-uv --with-r
# tools only (the plugin is already installed)
curl -fsSL https://raw.githubusercontent.com/amandine-velt-code/bioinfo-claude-plugin/main/install.sh | bash -s -- --tools-only --with-nextflow
# see what would be done, without doing it
bash install.sh --tools-only --with-r --with-nextflow --dry-run
```

On Windows, run these commands in **Git Bash**. A tool that is already installed is kept.

### `--with-r`

1. If R is missing, it is installed with the system package manager:
   - **Linux**: `sudo apt-get install -y r-base-core r-cran-testthat r-cran-lintr` (Debian,
     Ubuntu, WSL) or `sudo dnf install -y R-core R-core-devel` (Fedora, RHEL); this asks for
     your password;
   - **macOS**: `brew install r` ([Homebrew](https://brew.sh));
   - **Windows**: `winget install --id RProject.R -e`.

   Without a supported package manager, the installer points to <https://cloud.r-project.org>.
2. `testthat` and `lintr` are then installed in your **user** R library if they are missing.

The Windows R installer does not add R to `PATH`: bioinfo mode finds `Rscript` in
`%ProgramFiles%\R\R-<version>\bin` by itself and writes its full path in
`.bioinfo/config.json`.

**Projects that use renv** (`renv.lock`): `/bioinfo:setup` installs the missing test packages
in the project library with `renv::install(...)`; record them with `renv::snapshot()`.

### `--with-nextflow`

Nothing is installed system-wide and no password is asked:

1. **Java**: if no Java ≥ 17 is found, a Java 21 runtime is downloaded into
   `~/.local/share/bioinfo-tools/jdk` (through uv and the `install-jdk` package, so uv is
   needed: add `--with-uv`).
2. **Nextflow** and **nf-test** are downloaded into `~/.local/share/bioinfo-tools`, with
   launchers in `~/.local/bin` that point them at that Java. Add `~/.local/bin` to your `PATH`
   if the installer says so.

Nextflow does not run on native Windows: install it inside WSL2 (open the Ubuntu terminal and
run the installer there).

### What bioinfo mode checks in a Nextflow project

- Tests run with `nf-test test .`: the `.` makes nf-test search the whole project
  (`tests/`, `modules/**/tests/`…). A bare `nf-test test` without an `nf-test.config` finds
  nothing, prints "No tests to execute." and exits 0; bioinfo mode never counts a run that
  executed no test as green.
- Lint runs `nextflow lint .` (Nextflow 25.04 or later).
- `nextflow.config` and the files of `conf/` are treated as code: a change to a parameter, a
  resource or a container version needs a new green run, like a change to `main.nf`.
- `nf-test.config`, the `.nf.test` files and their `.nf.test.snap` snapshots are part of the
  approved tests, wherever they are.

## Choosing the languages of a project

`/bioinfo:setup` detects the languages from the project's files: `.py` files and
`pyproject.toml` for Python; `.R`, `.Rmd`, Quarto documents with R chunks, `*.Rproj`,
`DESCRIPTION` or `renv.lock` for R (wherever they are: `R/`, `scripts/`, `analysis/`…);
`Snakefile` or `.smk` files for Snakemake (for example `workflow/Snakefile`,
`workflow/rules/*.smk`); `main.nf`, `nextflow.config` or `.nf` files for Nextflow. An empty
project is taken as Python.

### Snakemake

Snakemake is a Python package, so `setup` installs it with uv in the project `.venv`, next to
pytest, on macOS, Linux and Windows; no installer option is needed. The checks are:

- `snakemake --lint` (in the lint commands);
- pytest on `tests/` **and** `.tests/`: the unit tests that
  `snakemake --generate-unit-tests` writes to `.tests/unit/` (one test per rule, run on small
  input and expected output files). pytest skips folders whose name starts with a dot, so the
  test command names them: `python -m pytest -q -o "testpaths=tests .tests"`.

Everything under `.tests/`, data included, is part of the approved tests: changing it after
phase 2 needs a new approval, like `tests/`. On native Windows, Snakemake itself runs, but
rules with `shell:` commands usually need a POSIX shell: use WSL2 for those workflows.

When the project has no code yet, Claude runs `setup` with the languages written in the SPEC
(for example `setup r`) during phase 0. After phase 0, `setup` can only **add** the test
commands of a new language, never remove one, and the gate blocks if code in a language has
no test command.
