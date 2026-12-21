---
name: setup
description: Prepare a project for bioinfo mode. Use when the user types /bioinfo:setup or asks to install, check or fix the project's test toolchain (pytest, hypothesis, ruff, mypy, pandera, pydantic, testthat, nf-test). Creates or completes a fast uv-managed environment in the project's .venv and points the bioinfo test commands at it.
---

# Project setup for bioinfo mode

1. Find the state script: `scripts/bioinfo_state.py` in the `bioinfo` skill folder (`../bioinfo/scripts/bioinfo_state.py` from this skill). Below, `STATE` means the exact command printed on the hooks' "State command" line: `"<python>" -X utf8 "<absolute path>/bioinfo_state.py"` (the interpreter that runs the plugin; in PowerShell, prefix it with `& `). You may append `2>&1 | tail -n 50`; any other chaining is blocked.
2. Go to the project root (the git root if there is one).
3. Check that `uv` is installed (`uv --version`). If it is missing, tell the user and propose the official installer (`curl -LsSf https://astral.sh/uv/install.sh | sh` on Linux/macOS/WSL, `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"` on Windows, or `pipx install uv`); install it only with their consent. Without uv, `setup` falls back to `python -m venv` + `pip` with the plugin's own interpreter (slower, and no Python 3.12 pin).
4. Run `STATE setup`. It:
   - detects the languages of the project (Python, R, Nextflow);
   - if the project pins no Python version (no `.python-version`, no `requires-python`) and has no `.venv` yet, pins **Python 3.12** with `uv python pin 3.12` (uv downloads it if needed); an existing pin is always respected;
   - Python: if `pyproject.toml` has a `[project]` table, runs `uv add --dev pytest hypothesis ruff mypy pandera pydantic` (declared in the project and locked in `uv.lock`, reproducible); otherwise `uv venv .venv` + `uv pip install` of the same tools; installs only what is missing; adds `.venv/` to `.gitignore`;
   - R / Nextflow: checks testthat, lintr, nextflow and nf-test, and prints how to install what is missing;
   - if bioinfo mode is active, rewrites the interpreter paths in `.bioinfo/config.json` so `test` and `check` use `.venv` (it never removes or weakens a command).
5. Report the setup summary to the user. If the project has no `pyproject.toml` and is meant to be a reusable Python project, suggest `uv init --bare` followed by `STATE setup` again, so the tools are locked.
6. Never install into the user's global Python or conda base environment, and never use `sudo`.

If bioinfo mode is not active yet and the user wants it, continue with the `bioinfo` skill (`STATE init "<task>"`).
