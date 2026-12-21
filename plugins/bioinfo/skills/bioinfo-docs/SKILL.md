---
name: bioinfo-docs
description: Developer documentation and decision log for bioinfo mode. Use whenever a script, module, R function file or Nextflow process is written or changed, to write or update its page in docs/dev/ (purpose, inputs, outputs, usage, how it works, tests and what each one checks), and whenever a non-trivial choice is made, to record it in .bioinfo/DECISIONS.md.
---

# Developer documentation and decision log

The people who will use, review or take over this code may not have watched Claude write it. The documentation must let them understand **what each script does, what it expects, what it produces, and how we know it works**, without reading the code first.

## One page per script (enforced by `check`)

- Location: `docs/dev/<path of the script>.md` — e.g. `src/mypkg/coords.py` → `docs/dev/src/mypkg/coords.py.md`, `bin/count.R` → `docs/dev/bin/count.R.md`, `modules/align/main.nf` → `docs/dev/modules/align/main.nf.md`. Empty files, `__init__.py` and `conftest.py` are exempt.
- Start from the template `templates/DEV_DOC.md` of the plugin (`../../templates/DEV_DOC.md` from this skill).
- Write the page **in English**. Required sections, with these exact English headings (`check` looks for them): **Purpose, Inputs, Outputs, Usage, Tests**. Recommended: How it works, Errors and edge cases, Limitations.
- **Inputs / Outputs**: format, required columns or fields, units, coordinate convention, example file (a test data file is ideal).
- **Usage**: a command that actually runs (copy it from a test or a real run).
- **Tests**: a table listing **every test** covering this script by its exact name (`test_…` function, `test_that("…")` description, nf-test `test("…")` name), with what it checks and why it matters, in plain words. `check` fails if a test name does not appear in any page of `docs/dev/`.
- Keep it in sync: `check` fails if a page is older than its script. Update the page in the same step as the code, never "at the end".
- Write for a bioinformatician who knows the field but not this project. Short sentences, concrete examples, no marketing.

When to write: in phase 3, right after a PLAN step turns green, write or update the page(s) of the scripts touched by that step. Tests are documented in the page of the script they cover.

## Decision log: `.bioinfo/DECISIONS.md`

Record each non-trivial choice **when it is made**, in any phase: reference version, normalisation, thresholds, filters, imputation, statistical model, tool choice, handling of outliers or missing data, any deviation from the SPEC.

Format (one block per decision, numbered D1, D2, …):

```markdown
### D3 — Filter low-count genes before DESeq2
- **Phase / date:** phase 3, 2026-01-15
- **Context:** 40% of genes have < 10 reads in total; they add noise and multiple-testing burden.
- **Options considered:** A) no filter  B) ≥ 10 reads in ≥ 3 samples (smallest group)  C) CPM > 1 in ≥ 3 samples
- **Choice:** B
- **Why:** independent of the condition, standard practice, keeps 18 412 genes (command: …)
- **Decided by:** Claude (proposed) + user (approved)
- **Impact if wrong:** a few weakly expressed genes could be missed as differential.
```

- Choices with a scientific impact are proposed to the user, not made silently. Mark who decided.
- The phase 5 gate requires at least one recorded decision; the HTML report shows the log in an appendix and summarises the important ones.
- Reference decision IDs in code comments and dev docs where they are implemented (`# D3: low-count filter`).
