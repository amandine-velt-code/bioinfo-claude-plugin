# Statistics and machine learning in bioinfo mode

The worst statistical errors do not crash either: a reversed contrast, cells counted as
replicates, a threshold loosened after seeing the results, a feature selection that leaks the
labels into cross-validation. Bioinfo mode handles them in two places: a **statistical
analysis plan** written and approved before any result, and **independent reviews** in
phase 5 that the gate requires.

## 1. The statistical analysis plan (SPEC, section 7)

Claude fills it in phase 0, from the data and from what you say. Its first two lines must be
answered with **yes** or **no**; the gate refuses anything else:

```text
- Inferential statistics (tests, p-values, confidence intervals), yes or no: yes
- Predictive modelling (machine learning), yes or no: no
```

The rest of the plan:

| Item | What it prevents |
|---|---|
| Hypotheses, confirmatory or exploratory | presenting an exploration as a confirmation |
| Unit of replication and n per group | pseudo-replication: 12,000 cells from 2 mice are n = 2, not 12,000 |
| Design formula, covariates, batch | a batch confounded with the condition |
| Contrasts: reference level and meaning of the sign | a reversed log2FC (R and DESeq2 take the alphabetically first level as reference: `KO` before `WT`) |
| Test or model, assumptions | a t-test on raw counts, a test that cannot reach significance with n = 3 |
| Multiple testing: method and scope | raw p-values over thousands of tests |
| Thresholds, fixed before the results | threshold shopping until "enough" genes pass |
| Missing values, outliers, exclusions | excluding the samples that do not fit |
| Power | claims the design cannot support |
| Machine learning: split unit, validation, where each data-dependent step is fitted, metric, baseline | information leakage, optimistic metrics |

When you approve the SPEC, the plan is frozen like the rest of the SPEC. Changing a threshold,
a test or an exclusion afterwards is a SPEC change: Claude must show it to you, you approve it
again, and the report must present it as a deviation from the plan.

## 2. The reviewer agents

Three read-only agents review the work in phase 5. None of them has seen the work being done,
and none can modify a file:

| Agent | Required when | Looks at |
|---|---|---|
| `bioinfo-reviewer` | always launched (not gated) | SPEC → code → tests traceability, silent errors, domain pitfalls |
| `bioinfo-statistician` | the SPEC answers **yes** to inferential statistics | unit of replication, design and contrasts, tests and assumptions, multiple testing, thresholds, exclusions, power, diagnostics |
| `bioinfo-ml-reviewer` | the SPEC answers **yes** to predictive modelling | leakage, unit of the split, validation design, baselines, metrics, shuffled-label check |

Claude launches them in parallel. In phase 0, it may also ask the statistician or the
machine-learning reviewer to challenge a draft plan before you approve it.

## 3. What the phase 5 gate checks

For each reviewer the SPEC requires:

1. **The agent really ran during phase 5.** A `SubagentStop` hook records it when the agent
   finishes; Claude cannot write that record or fake it. `status` lists the agents to launch.
2. **REVIEW.md has a section for it** (a heading naming the agent).
3. **Every remark has a decision.** One table row per remark, numbered `S1, S2...` for the
   statistician and `M1, M2...` for machine learning, whose last column starts with `fixed`,
   `justified`, `deferred` or `rejected`, followed by where or why. "No remark." is accepted
   when the agent found nothing.

```text
## Statistical review (bioinfo-statistician agent)
| # | Remark | Severity | Decision |
|---|---|---|---|
| S1 | Cells used as replicates (2 mice per group) | Blocking | fixed: pseudobulk per mouse, src/de.py:40 |
| S2 | No power statement | Important | justified: pilot study, stated in REPORT.md limitations |
```

Only you can skip a required review: type `override: <reason>`. The override is logged and
shown in the HTML report.

## 4. Projects started before version 0.8.0

The yes/no answers are checked when leaving phase 0. A project already past phase 0 with an
older SPEC has no answers, so no extra reviewer is required. To require them, add the two
lines to SPEC.md: the phase 5 gate reads the SPEC as it is.
