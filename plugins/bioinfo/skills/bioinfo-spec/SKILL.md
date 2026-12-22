---
name: bioinfo-spec
description: Phase 0 of bioinfo mode - write .bioinfo/SPEC.md before any code. Use to scope a bioinformatics analysis or tool - scientific question, input data and formats, reference versions (assembly, annotation), coordinate and strand conventions, experimental design, the statistical analysis plan (tests, unit of replication, contrasts, multiple testing, thresholds, machine-learning validation) fixed before any result, expected outputs and measurable success criteria.
---

# Scoping: SPEC.md

Goal: no implicit scientific or technical decision stays in Claude's head. Everything that can change the result is written down, sourced, and approved by the user.

## Method

1. **Inspect before writing, then ask little.** Actually look at the data (without modifying it): `head`, `zcat | head`, line counts, headers, `samtools view -H`, `bcftools view -h`, first lines of a GTF, chromosome names, sample sheet columns, `md5sum`. For a table: dimensions, types, NAs, duplicate IDs. Record what was observed and how. Then run the intake of the coordinator ("Talking with the user"): state the observed facts, and ask only what the data cannot tell, at most 4 questions at a time, each with a recommended answer and its reason (AskUserQuestion when available). Wait for the answers before filling in SPEC.md, unless the user asks for the SPEC now: then fill it in at once with each recommended answer marked "ASSUMPTION TO CONFIRM", and ask the questions in the same message.
2. **Fill in `.bioinfo/SPEC.md`** (template created by `init`), section by section. In section 3, list **every** input (file, folder or pattern) with its path between backticks: the approval locks exactly these files (read-only, fingerprinted). Every "TO FILL IN" must go: replace it with a value, or with "Not applicable — reason".
3. **Separate verified from assumed.** Every convention has a source: "observed in file X", "stated by the user", or "ASSUMPTION TO CONFIRM". Assumptions are listed first in the approval summary.
4. **Check `.bioinfo/config.json`**: test, lint and type commands suited to the project (Python/pytest, R/testthat, Nextflow/nf-test). If tools are missing, run the `setup` skill. Claude can edit this file only in phase 0; mention it in the summary.
5. **Statistical analysis plan (section 7), decided now.** Answer the two first lines with **yes** or **no**: inferential statistics (any test, p-value or confidence interval), predictive modelling (any classifier or regression model meant to predict). The gate refuses any other answer; each "yes" makes an independent reviewer agent required in phase 5 (`bioinfo-statistician`, `bioinfo-ml-reviewer`). Then fill the plan:
   - **Unit of replication**: what n counts (patient, animal, culture), never cells, reads or technical replicates; give n per group. Several cells or measures of one individual are pseudo-replicates: plan a pseudobulk per individual or a mixed model.
   - **Contrasts and sign**: the reference level is set explicitly (R and DESeq2 otherwise take the alphabetically first level) and the meaning of a positive effect is written (e.g. log2FC = log2(KO / WT), positive = higher in KO).
   - **Test, multiple testing and thresholds**: which test or model, its assumptions, the correction (BH, Holm) and its scope, the significance and effect-size thresholds. They are fixed now: changing them after seeing the results is a SPEC change the user approves, reported as a deviation.
   - **Missing values, outliers, exclusions**: rules decided before the results.
   - **Power**: with this n, what effect can be detected; say it when the design cannot support the claim.
   - **Machine learning**: split unit (patient, not sample), held-out test set, cross-validation scheme, every data-dependent step (normalisation, feature selection, tuning) fitted inside the training folds, metric, baseline to beat.
   For a confirmatory analysis or a non-trivial model, launch the `bioinfo-statistician` (or `bioinfo-ml-reviewer`) agent on the draft SPEC and the sample sheet before asking for approval, and show the user its remarks.
6. **Measurable success criteria.** Not "the analysis works" but "on the test set, control genes X, Y, Z have log2FC > 1", "the output has exactly N samples", "the pipeline reproduces the counts of the previous version exactly".
7. **Write PLAN.md too** (small steps, each with the test that proves it), so that one approval covers the scoping: present SPEC and PLAN together on one screen (decisions, assumptions to confirm first, the steps), and ask for approval (see the coordinator). The approval freezes the statistical analysis plan and the plan.

## Points to cover (when relevant)

- **Question**: biological and technical, in one or two sentences. What is out of scope.
- **Organism and references**: species/strain/cultivar, exact assembly (e.g. GRCh38 vs GRCh37/hg19, T2T-CHM13, GRCm39, a plant reference such as PN40024 12X.v2 or T2T — give version and source), exact annotation (version, source, date), chromosome naming (`chr1` vs `1` vs `chr01`), unplaced/organellar sequences included or not.
- **Data**: paths, formats, compression, checksums, number of samples, R1/R2 pairing, quality encoding, library (strandedness, single/paired-end, read length), who produced it.
- **Experimental design**: factors, levels, reference level, biological vs technical replicates, batches and whether they are confounded with the condition, pairing.
- **Conventions**: coordinate system (0-based half-open / 1-based inclusive) at every format boundary, strand, identifiers (with or without version suffix, transcripts vs genes), units (raw counts, TPM, CPM), direction of log2FC (condition / reference).
- **Methods**: tools and target versions, non-default parameters and why, filters and their justification (statistical thresholds go in the statistical analysis plan).
- **Outputs**: files, formats, columns, where they are written; inputs must never be modified (read-only).
- **Constraints**: HPC (Slurm, memory, time), containers, network access, sensitive data.
- **Success criteria and controls**: known positive and negative controls (expected marker genes, control sample), reference results to reproduce.

Also load `bioinfo-pitfalls` to go through the domain pitfall checklist and copy into SPEC.md those relevant to the task.
