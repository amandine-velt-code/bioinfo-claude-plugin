# SPEC — task specification

<!--
Replace every "TO FILL IN" with a value, or with "Not applicable — reason".
Give the source of each convention: (observed: file/command), (user), or ASSUMPTION TO CONFIRM.
-->

## 1. Question and scope
- Biological / technical question: TO FILL IN
- Expected deliverable: TO FILL IN
- Out of scope: TO FILL IN

## 2. Organism and references
- Species / strain / cultivar: TO FILL IN
- Assembly (exact version, source, checksum): TO FILL IN
- Annotation (exact version, source, date): TO FILL IN
- Chromosome naming; unplaced / organellar sequences included?: TO FILL IN

## 3. Input data (read-only)
<!-- One row per input file, folder or pattern, path between backticks (`data/counts.tsv`,
`data/fastq/`, `data/*.vcf.gz`, or an absolute path). When the user approves this SPEC, every
file listed here is fingerprinted and becomes read-only for Claude; a later change blocks the
gates until the user approves the new version. -->
| File / folder | Format | Observations (headers, line count, samples) | Checksum |
|---|---|---|---|
| TO FILL IN | | | |

- Library (single/paired-end, strandedness and type, read length, quality encoding): TO FILL IN

## 4. Experimental design
- Factors and levels; reference level: TO FILL IN
- Biological / technical replicates: TO FILL IN
- Batches, confounded with the condition?: TO FILL IN

## 5. Conventions
- Coordinate system at every format boundary: TO FILL IN
- Strand: TO FILL IN
- Identifiers (genes/transcripts, with or without version): TO FILL IN
- Units (raw counts, TPM…); direction of log2FC: TO FILL IN

## 6. Methods
- Tools and target versions: TO FILL IN
- Non-default parameters and justification: TO FILL IN
- Filters (low counts, QC) fixed before seeing results: TO FILL IN
- Random seeds: TO FILL IN

## 7. Statistical analysis plan
<!--
Decided now, before any result is seen; the approval of this SPEC freezes it. Answer the two
first lines with yes or no: each "yes" adds a required independent review in phase 5
(bioinfo-statistician, bioinfo-ml-reviewer). Write "Not applicable — reason" for the lines
that do not apply.
-->
- Inferential statistics (tests, p-values, confidence intervals), yes or no: TO FILL IN
- Predictive modelling (machine learning), yes or no: TO FILL IN
- Hypotheses; confirmatory or exploratory: TO FILL IN
- Unit of replication (what n counts: patient, animal, culture — not cells or reads) and n per group: TO FILL IN
- Design / model formula, covariates, batch: TO FILL IN
- Contrasts: reference level and meaning of the sign (e.g. log2FC = log2(KO / WT), positive = higher in KO): TO FILL IN
- Test or model, its assumptions and how they are checked: TO FILL IN
- Multiple testing: method and scope (which tests are corrected together): TO FILL IN
- Significance and effect-size thresholds, fixed before seeing results: TO FILL IN
- Missing values, outliers, exclusions (rules decided now): TO FILL IN
- Power, or smallest effect the design can detect: TO FILL IN
- Machine learning: unit of the split (e.g. patient, not sample), train / validation / test, cross-validation scheme, every data-dependent step (normalisation, feature selection, tuning) fitted inside the training folds (no leakage), metric, baseline to beat, external validation: TO FILL IN

## 8. Outputs
- Files, formats, columns, location: TO FILL IN

## 9. Computing constraints
- Machine / cluster (Slurm, memory, time), containers, network: TO FILL IN

## 10. Success criteria and controls
- Measurable criteria: TO FILL IN
- Expected positive / negative controls: TO FILL IN
- Reference result to reproduce (if any): TO FILL IN

## 11. Relevant pitfalls (bioinfo-pitfalls) and check commands (.bioinfo/config.json)
- TO FILL IN

## 12. Assumptions to be confirmed by the user
- TO FILL IN
