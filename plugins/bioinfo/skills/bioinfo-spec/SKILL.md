---
name: bioinfo-spec
description: Phase 0 of bioinfo mode - write .bioinfo/SPEC.md before any code. Use to scope a bioinformatics analysis or tool - scientific question, input data and formats, reference versions (assembly, annotation), coordinate and strand conventions, experimental design, expected outputs and measurable success criteria.
---

# Scoping: SPEC.md

Goal: no implicit scientific or technical decision stays in Claude's head. Everything that can change the result is written down, sourced, and approved by the user.

## Method

1. **Inspect before writing.** Actually look at the data (without modifying it): `head`, `zcat | head`, line counts, headers, `samtools view -H`, `bcftools view -h`, first lines of a GTF, chromosome names, sample sheet columns, `md5sum`. For a table: dimensions, types, NAs, duplicate IDs. Record what was observed and how.
2. **Fill in `.bioinfo/SPEC.md`** (template created by `init`), section by section. Every "TO FILL IN" must go: replace it with a value, or with "Not applicable — reason".
3. **Separate verified from assumed.** Every convention has a source: "observed in file X", "stated by the user", or "ASSUMPTION TO CONFIRM". Assumptions are listed first in the approval summary.
4. **Check `.bioinfo/config.json`**: test, lint and type commands suited to the project (Python/pytest, R/testthat, Nextflow/nf-test). If tools are missing, run the `setup` skill. Claude can edit this file only in phase 0; mention it in the summary.
5. **Measurable success criteria.** Not "the analysis works" but "on the test set, control genes X, Y, Z have log2FC > 1", "the output has exactly N samples", "the pipeline reproduces the counts of the previous version exactly".
6. Ask for approval (see the coordinator), presenting the assumptions to confirm first.

## Points to cover (when relevant)

- **Question**: biological and technical, in one or two sentences. What is out of scope.
- **Organism and references**: species/strain/cultivar, exact assembly (e.g. GRCh38 vs GRCh37/hg19, T2T-CHM13, GRCm39, a plant reference such as PN40024 12X.v2 or T2T — give version and source), exact annotation (version, source, date), chromosome naming (`chr1` vs `1` vs `chr01`), unplaced/organellar sequences included or not.
- **Data**: paths, formats, compression, checksums, number of samples, R1/R2 pairing, quality encoding, library (strandedness, single/paired-end, read length), who produced it.
- **Experimental design**: factors, levels, reference level, biological vs technical replicates, batches and whether they are confounded with the condition, pairing.
- **Conventions**: coordinate system (0-based half-open / 1-based inclusive) at every format boundary, strand, identifiers (with or without version suffix, transcripts vs genes), units (raw counts, TPM, CPM), direction of log2FC (condition / reference).
- **Methods**: tools and target versions, non-default parameters and why, thresholds (padj, |log2FC|, expression filters) and their justification.
- **Outputs**: files, formats, columns, where they are written; inputs must never be modified (read-only).
- **Constraints**: HPC (Slurm, memory, time), containers, network access, sensitive data.
- **Success criteria and controls**: known positive and negative controls (expected marker genes, control sample), reference results to reproduce.

Also load `bioinfo-pitfalls` to go through the domain pitfall checklist and copy into SPEC.md those relevant to the task.
