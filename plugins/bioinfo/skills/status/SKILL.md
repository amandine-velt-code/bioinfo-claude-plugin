---
name: status
description: Show where the bioinfo-mode task stands. Use only when the user types /bioinfo:status.
disable-model-invocation: true
---

# Where the task stands

1. Run `STATE status` (the exact "State command" the hooks print; outside a bioinfo project, say that bioinfo mode is not active here and suggest /bioinfo:start).
2. Tell the user, in plain words and in at most six lines:
   - the task, the phase and the profile (full or light);
   - what is already done (approvals, last test or check run and its result);
   - what is missing to pass this phase's gate, and what you will do next;
   - what the user will be asked to approve, if anything.
3. Do not change anything: this command only reports.
