---
name: doctor
description: Check which tools bioinfo mode needs, which are installed and how to install the missing ones. Use only when the user types /bioinfo:doctor.
disable-model-invocation: true
---

# Check the tools

1. Run the state script's `doctor` subcommand. In a bioinfo project, use the exact "State command" the hooks print, followed by `doctor`. Elsewhere, run `python3 "${CLAUDE_PLUGIN_ROOT}/skills/bioinfo/scripts/bioinfo_state.py" doctor` (`python` instead of `python3` on Windows).
2. Show the user its table as it is, then sum up: what this project needs and is missing (exit code 1), and the install command printed for each.
3. Do not install anything system-wide yourself. Tools of the project go through `/bioinfo:setup` (Python tools, R packages) or `setup --tools` (command-line tools, pixi); the installer commands printed by `doctor` are for the user to run, or for you to run only with their explicit consent.
