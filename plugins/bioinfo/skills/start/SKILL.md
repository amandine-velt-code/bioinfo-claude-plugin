---
name: start
description: Start a bioinfo-mode task in the current project. Use only when the user types /bioinfo:start, optionally followed by the task.
argument-hint: "<task, e.g. differential expression KO vs WT>"
disable-model-invocation: true
---

# Start a task in bioinfo mode

Task given by the user: $ARGUMENTS

1. Load the `bioinfo` skill (coordinator) and follow its "Getting started".
2. If `.bioinfo/` already exists, do not start over: run `STATE status` and tell the user where the current task stands (phase, what is missing). Starting another task is `STATE new "<task>"`, only once the current one is done or the user typed `override: <reason>`.
3. Otherwise, if the task above is empty or unclear, ask for it in one sentence. Then run `STATE init "<task>"` from the project root (the git root). The state script is `${CLAUDE_PLUGIN_ROOT}/skills/bioinfo/scripts/bioinfo_state.py`, run with `python3` (`python` on Windows); after `init`, use the exact "State command" the hooks print.
4. Run the intake: inspect the data first, state what you observed, then ask at most 4 questions with a recommended answer each, and wait for the answers. For a small task, suggest the light profile (the user types `bioinfo light`).
