---
name: report
description: Build the self-contained HTML analysis report of the bioinfo-mode task. Use only when the user types /bioinfo:report.
disable-model-invocation: true
---

# Build the HTML report

1. Run `STATE status` to know the phase.
2. If `.bioinfo/REPORT.md` is still the template (it contains "TO FILL IN"), follow the `bioinfo-report` skill to write it first, from the SPEC, the decisions, the review and the actual outputs. Never invent a result: every number must come from an output file or a recorded run.
3. Run `STATE report` and give the user the path of the HTML file it prints.
4. Say what the report's banners say (verification out of date, skipped tests, overrides, inputs changed after the lock): they tell the reader how far to trust it.
