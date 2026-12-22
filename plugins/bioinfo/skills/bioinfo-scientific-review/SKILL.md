---
name: bioinfo-scientific-review
description: Phase 5 of bioinfo mode - scientific audit before delivery, recorded in .bioinfo/REVIEW.md. Use to check that the specification's assumptions are applied in the code, that results are biologically plausible (positive and negative controls, orders of magnitude), to test sensitivity to arbitrary choices and document limitations, with independent reviews by the bioinfo-reviewer agent and, when the SPEC declares inferential statistics or predictive modelling, the bioinfo-statistician and bioinfo-ml-reviewer agents.
---

# Scientific review

Tests prove the code does what was specified. The review checks that **what was specified and obtained makes biological sense**, and that nothing drifted along the way.

## Steps

1. **Read SPEC.md line by line** and, for each convention, assumption or parameter, point to the code that applies it (file:line) and the test that checks it. Report any assumption without a test.
2. **Read the journal** (`.bioinfo/journal.md`): overrides, documents modified after approval. Each must appear in REVIEW.md with its impact. Check that `.bioinfo/DECISIONS.md` records every choice that affects the results (add the missing ones, marked as recorded late).
3. **Plausibility on real data** (read-only):
   - Orders of magnitude: assigned reads (%), expressed genes, differential genes, variants; compare with what is expected for this kind of experiment and report extreme values (0, or unexpected thousands).
   - **Positive controls**: genes or metabolites with a known response — direction and magnitude.
   - Negative controls: stable housekeeping genes, label permutation (the signal should disappear).
   - Diagnostics: PCA/MDS (grouping by condition vs by batch), p-value distribution (peak at 0 expected, not U-shaped), dispersion, MA plot.
   - Domain checks: go through the `bioinfo-pitfalls` checklist and, for single-cell, variant-calling or metabolomics work, its matching domain reference (`single-cell.md`, `variant-calling.md` or `metabolomics.md`, in the references folder of that skill); record in REVIEW.md how each relevant item is handled.
4. **Sensitivity**: re-run with a reasonable variation of the arbitrary choices (filtering threshold, imputation method, seed) and state whether the main conclusions hold.
5. **Independent reviews**: `STATE status` lists the reviewer agents to launch. Launch them **in parallel, in a single message** (one Agent call each), each with: the path of SPEC.md, the list of code and test files, the main outputs and the sample sheet:
   - `bioinfo-reviewer`: always (scientific and technical review);
   - `bioinfo-statistician`: **required** when the SPEC answers "yes" to inferential statistics (design, unit of replication, contrasts, tests, multiple testing, thresholds);
   - `bioinfo-ml-reviewer`: **required** when the SPEC answers "yes" to predictive modelling (leakage, split unit, validation, baselines, metrics).
   The completion of each agent is recorded automatically (a hook, not Claude); the gate refuses phase 5 without the required ones, even if the user is in a hurry: only the user can skip them, with `override: <reason>`. Do not write a statistical or machine-learning review yourself in place of the agent.
   Copy each agent's remarks into its section of REVIEW.md, one table row per remark (S1, S2... for the statistician, M1, M2... for machine learning), with a **decision** for each: `fixed` (where), `justified` (why it does not apply), `deferred` (to what) or `rejected` (why). The gate checks that every remark has one. If a code fix is needed, say so: get back to green tests before asking for approval again.
6. **Limitations**: what the analysis cannot conclude, unverifiable assumptions, points to validate experimentally.
7. Write REVIEW.md (template created by `init`), present critical points first, ask for "approved". In the light profile, REVIEW.md is the short template: the `bioinfo-reviewer` review (always required, remarks R1, R2... each with a decision) replaces the user's approval; present the critical points all the same.

## Rules

- Report problems found even if they call the work into question; never downplay them.
- Distinguish "verified (command + output)" from "assumed".
- Never change a result or a threshold to get a more interesting conclusion.
