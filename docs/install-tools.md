# Installing the tools a project needs

The plugin itself needs only Claude Code, Python ≥ 3.9 and a POSIX `sh` (Git Bash on
Windows). The tools that run **your project's tests** depend on its languages. This page says
how to get each of them on macOS, Linux and Windows.

**Start with `/bioinfo:doctor`** (or `bioinfo_state.py doctor`): it lists the tools that are
installed with their versions, the ones the current project needs (from the languages and
command-line tools in `.bioinfo/config.json`), and the exact command to install each missing
one on your system. It works outside a bioinfo project too, and its exit code is 1 when the
project misses a tool it needs. At session start, bioinfo mode also points to it when a needed
tool is missing.

| Tool | Used for | How it is installed | macOS | Linux | Windows |
|---|---|---|---|---|---|
| uv | Python project environments | `install.sh --with-uv` | ✔ | ✔ | ✔ |
| pytest, hypothesis, ruff, mypy, pandera, pydantic | Python tests and checks | `/bioinfo:setup`, with uv, in the project `.venv` | ✔ | ✔ | ✔ |
| R + testthat + lintr | R tests and lint | `install.sh --with-r` | ✔ (Homebrew) | ✔ (apt or dnf, needs sudo) | ✔ (winget) |
| Snakemake | Snakemake workflows (`snakemake --lint`, unit tests in `.tests/`) | `/bioinfo:setup`, with uv, in the project `.venv` | ✔ | ✔ | ✔ (rules that run shell commands need WSL2) |
| R packages of a renv project | R tests | `/bioinfo:setup` (`renv::install`, project library) | ✔ | ✔ | ✔ |
| Java ≥ 17, Nextflow, nf-test | Nextflow pipelines | `install.sh --with-nextflow` (home folder, no sudo) | ✔ | ✔ | WSL2 only |
| pixi | Command-line tools of a project | `install.sh --with-pixi` (home folder, no administrator rights) | ✔ | ✔ | ✔ |
| samtools, bedtools, seqkit… (conda-forge, bioconda) | Tools your code or tests call | `/bioinfo:setup --tools samtools=1.21`, with pixi, in the project `.pixi/` | ✔ (some tools have no Apple Silicon build) | ✔ | WSL2 for bioconda tools |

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

### `--with-pixi`

Installs [pixi](https://pixi.sh) with its official installer, in your home folder
(`~/.pixi/bin`), without administrator rights, on macOS, Linux and Windows. The installer adds
that folder to your `PATH`: open a new terminal afterwards (bioinfo mode also finds pixi in
`~/.pixi/bin`, or in `$PIXI_HOME/bin`, before that). The pixi installer sends an anonymous
installation ping to prefix.dev; set `PIXI_NO_TELEMETRY=1` before running it to opt out.

On Windows, the installer does not use winget: winget's pixi package is an MSI that waits for
an administrator prompt.

## Command-line tools in a project (pixi)

Tools such as samtools, bedtools, seqkit or bcftools are installed **in the project**, never
system-wide, so that the exact version that produced a result is recorded:

```text
/bioinfo:setup --tools samtools=1.21 bedtools
```

runs `STATE setup --tools samtools=1.21 bedtools`, which:

1. lists the tools in `.bioinfo/config.json` (`cli_tools`);
2. creates a pixi workspace if the project has none: `pixi.toml`, channels **conda-forge then
   bioconda** (the usual priority for bioconda), platforms: this machine and `linux-64` (so
   the lock also works on a Linux cluster);
3. runs `pixi add` (conda specs: `samtools=1.21`, `bedtools>=2.31`); the environment goes in
   `.pixi/` (git-ignored, never scanned as code) and the exact builds in `pixi.lock` (commit it);
4. prints the installed versions, to copy into `.bioinfo/REPRO.md`.

`STATE test` and `STATE check` then run with the project environment active (`pixi
shell-hook`, or its `bin` folders first on `PATH` when pixi is not on the machine), so the tests
find the tools. `STATE setup --tools` alone, or a plain `STATE setup`, reinstalls the listed
tools from the lock file (e.g. after a fresh clone).

What the gates check:

- from phase 2: each listed tool is installed in `.pixi/` (its `conda-meta` record);
- in phase 6: `pixi.lock` locks each listed tool, is up to date with `pixi.toml` (`pixi lock
  --check`, when pixi is installed), and `REPRO.md` has a line with each tool and its installed
  version (e.g. `samtools 1.21 (bioconda, pixi.lock)`).

A hook blocks system-wide installs run by Claude: `sudo apt/dnf install`, `brew install`,
`winget`/`choco install`, `conda`/`mamba install` or `create` outside a folder of the project
(`-p ./env` is allowed), `pip install` outside the project `.venv` (or with `--user`),
`uv pip install --system`, `uv tool install`, `pipx install`. You can still run them yourself,
and `bioinfo pause` lifts the block.

**Platforms.** bioconda publishes no native Windows builds: on Windows, work inside WSL2 for
bioinformatics tools (conda-forge tools such as ripgrep do install natively). Some bioconda
tools have no `osx-arm64` build yet; pixi then says that no candidate was found.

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
