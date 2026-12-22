# SPEC — task specification (light profile)

<!-- Light profile: for a small task (one script, one figure). Short, but every line below is
still required: the conventions are where the silent bugs of bioinformatics hide. -->

## 1. Question and scope
- Question (one or two sentences): TO FILL IN
- Out of scope: TO FILL IN

## 3. Input data (read-only)
<!-- One row per input file, folder or pattern, path between backticks. When the user approves
this SPEC, every file listed here is fingerprinted and becomes read-only for Claude. -->
| File / folder | Format | Observations (headers, line count, samples) | Checksum |
|---|---|---|---|
| TO FILL IN | | | |

## 5. Conventions
<!-- Each with its source: "observed in file X", "stated by the user" or "ASSUMPTION TO
CONFIRM". Write "Not applicable — reason" when a line does not apply. -->
- Coordinates (0-based half-open / 1-based inclusive) at each format boundary: TO FILL IN
- Strand: TO FILL IN
- Assembly and annotation (exact versions), chromosome naming: TO FILL IN
- Identifiers and units: TO FILL IN

## 7. Statistical analysis plan
- Inferential statistics (any test, p-value or confidence interval): TO FILL IN (yes / no)
- Predictive modelling (ML: any classifier or regression model meant to predict): TO FILL IN (yes / no)
- If yes: test or model, correction, thresholds, fixed now: TO FILL IN

## 8. Outputs
- Files, formats, columns, where they are written: TO FILL IN

## 12. Assumptions to be confirmed by the user
- TO FILL IN (or "none")
