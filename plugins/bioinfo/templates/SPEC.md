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
- Thresholds (padj, |log2FC|, filters) fixed before seeing results: TO FILL IN
- Random seeds: TO FILL IN

## 7. Outputs
- Files, formats, columns, location: TO FILL IN

## 8. Computing constraints
- Machine / cluster (Slurm, memory, time), containers, network: TO FILL IN

## 9. Success criteria and controls
- Measurable criteria: TO FILL IN
- Expected positive / negative controls: TO FILL IN
- Reference result to reproduce (if any): TO FILL IN

## 10. Relevant pitfalls (bioinfo-pitfalls) and check commands (.bioinfo/config.json)
- TO FILL IN

## 11. Assumptions to be confirmed by the user
- TO FILL IN
