---
name: bioinfo-pitfalls
description: Catalogue of silent bioinformatics errors (0- vs 1-based coordinates, strand, assembly and annotation versions, chromosome naming, identifiers, sample matching, counts vs TPM, contrasts and log2FC direction, multiple testing, batch effects, enrichment universe, missing values in metabolomics, multi-omics integration, cross-validation leakage, HPC/Slurm). Use when scoping, while writing genomics or transcriptomics analysis code, and during scientific review.
---

# Bioinformatics pitfalls

These errors do not crash the code: they change the result. For each task, go through the list, keep the relevant items in SPEC.md (phase 0), turn them into tests (phase 2), and confirm they are handled in REVIEW.md (phase 5). Details and remedies are in `references/catalogue.md`: read it in full when scoping and when reviewing.

## Quick checklist

**Coordinates and references**
- [ ] 0-based half-open (BED, BAM internals, pysam, UCSC) vs 1-based inclusive (GFF/GTF, VCF, SAM text, IGV, Ensembl): explicit conversion at every boundary.
- [ ] Strand: minus-strand coordinates and sequences (reverse complement, exon order, "start" = genomic 3′ end).
- [ ] Same assembly and same annotation everywhere (exact version); identical chromosome naming across FASTA, GTF, BAM, VCF.
- [ ] Chromosome sorting (`chr10` before `chr2` in lexicographic order); indexes and files sorted consistently.

**Samples and identifiers**
- [ ] Samples matched and in the same order across sample sheet, matrix, metadata and omics blocks.
- [ ] Unique identifiers, consistent gene versions, genes vs transcripts.
- [ ] No round trip through spreadsheets (gene names turned into dates, lost leading zeros, decimal separators).
- [ ] R1/R2 pairing, quality encoding, stranded or unstranded library (check it, e.g. library type inferred by Salmon).

**Statistics**
- [ ] Raw counts for DESeq2/edgeR (not TPM/FPKM/normalised); no log before a count model.
- [ ] Explicit design formula and reference level; log2FC direction checked on a known gene.
- [ ] Real biological replicates (no pseudo-replication); batch not confounded with condition.
- [ ] Multiple testing correction (padj, FDR); thresholds fixed before looking at results.
- [ ] Enrichment: correct universe (tested genes, not the whole genome), length bias, ontology suited to the organism.
- [ ] Random seeds fixed and recorded.

**Metabolomics and integration**
- [ ] Missing values: MNAR (below detection limit) ≠ MCAR; justified imputation.
- [ ] Transformation (log), scaling, per-sample normalisation: order and justification.
- [ ] Integration (mixOmics, DIABLO, MOFA…): same samples in the same order in each block; number of components and variable selection chosen by cross-validation without leakage (preprocessing learned on the training fold only).

**Computing**
- [ ] Input data read-only; outputs in a dedicated folder.
- [ ] Absolute paths or paths relative to the project root; `$TMPDIR` / cluster scratch for temporary files.
- [ ] Explicit Slurm resources; a job killed for lack of memory can leave partial files: atomic writes (temporary file then rename).
- [ ] Compressed files read as such; Windows line endings; encoding.
