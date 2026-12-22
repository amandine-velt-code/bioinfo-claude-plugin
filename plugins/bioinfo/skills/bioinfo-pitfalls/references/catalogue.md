# Detailed pitfall catalogue

For each pitfall: symptom, how to detect it, how to test it.

## 1. Coordinates

| Format / tool | System | Example: first 10 bases of chr1 |
|---|---|---|
| BED, bedGraph, narrowPeak, UCSC (internal), pysam, BAM binary, Python slicing | 0-based, half-open `[start, end)` | `chr1 0 10` |
| GFF3/GTF, VCF, SAM text, Ensembl, IGV, samtools region `chr1:1-10` | 1-based, inclusive `[start, end]` | `chr1 1 10` |

- BED → GFF: `start + 1`, `end` unchanged. GFF → BED: `start - 1`, `end` unchanged.
- Length: BED `end - start`; GFF `end - start + 1`.
- Essential tests: an interval starting at the first base of the chromosome, a length-1 interval, a property-based round trip.
- Variants: indel representation (VCF anchor base), normalisation (`bcftools norm -f ref.fa -m -any`) before any comparison.

## 2. Strand

- On the minus strand, the biological start (TSS, start codon) is the **largest** genomic coordinate. Promoter = upstream of `end`, not of `start`.
- Sequence: reverse complement; exon order reversed to rebuild the transcript.
- Stranded RNA-seq libraries: `fr-firststrand` (dUTP, most current kits) vs `fr-secondstrand`; a wrong counting parameter (`-s 1` vs `-s 2` in featureCounts, `--stranded` in HTSeq) halves counts or counts antisense. Check with Salmon's inference (`lib_format_counts.json`) or RSeQC `infer_experiment.py`.
- Test: a minus-strand gene in the reference data, with the expected value computed by hand.

## 3. References and versions

- Most organisms have several assemblies and annotations with different identifier systems: human GRCh37/hg19 vs GRCh38 vs T2T-CHM13, mouse GRCm38 vs GRCm39, grapevine PN40024 12X.v0 vs 12X.v2 vs T2T, and so on. Conversion tables are not one-to-one. Always write the exact version and source in SPEC.md; never mix.
- Naming: `chr1`/`1`/`chr01`/`Chr1`; tools do not always warn (an empty intersection is a "valid" result with zero rows). Test: check that the sequence names of FASTA, GTF, BAM and VCF actually overlap.
- Unplaced (`chrUn`, `random`), mitochondrial (`chrM`/`MT`) and plastid (`chrC`/`Pt`) sequences: explicit inclusion decision.
- Indexes built on another version of the FASTA: compare checksums.

## 4. Samples, identifiers, files

- Matrix column order ≠ sample sheet order: DESeq2 in R does NOT align by name; `DESeqDataSetFromMatrix` assumes `colnames(counts)` match the rows of `colData`. Always `stopifnot(identical(colnames(counts), rownames(coldata)))`.
- Spreadsheet software turns some identifiers into dates or numbers (e.g. SEPT2, MARCH1; leading zeros lost, scientific notation) and may change the decimal separator depending on locale. Never pass tables through a spreadsheet; read CSVs with explicit `sep`, `decimal`, `dtype`.
- Sample names with trailing spaces, dashes vs underscores, case.
- R1/R2: pair by name, not by `ls` order. Check same read count and same read IDs.
- Phred+33 (current) vs Phred+64 (old Illumina data).
- Duplicate gene IDs after stripping the version suffix (`.1`, `.2`).

## 5. Differential RNA-seq

- DESeq2/edgeR/limma-voom expect **raw counts**. With Salmon/kallisto: use tximport (R) or equivalent, not rounded TPMs.
- Low-expression filtering: before the model, with a criterion independent of the condition (e.g. at least N counts in at least k samples, k = size of the smallest group).
- `design = ~ batch + condition`: variable of interest last; explicit `relevel` of the reference level. log2FC is condition / reference: check it on a gene whose direction is known (positive control, e.g. a stress-response gene known to be induced in the treated condition).
- `lfcShrink` for ranking or plotting; the estimator (apeglm, ashr, normal) and coefficient must match the contrast.
- NA padj in DESeq2: independent filtering or Cook's outliers, not "non-significant" values to set to 1 without thought.
- Batch confounded with condition: cannot be corrected statistically; report it.
- Pseudo-replication: several wells, leaves or technical runs from the same individual ≠ independent biological replicates.

## 6. Enrichment

- Universe = genes actually tested (after filtering), not the whole genome: otherwise enrichment is inflated.
- Transcript length bias in RNA-seq (goseq corrects it).
- For non-model organisms, GO/KEGG annotations are often inferred by homology with partial coverage; state the source and version.
- ORA vs GSEA: ORA depends on the chosen threshold; GSEA uses the full ranking (preferably a signed statistic).

## 7. Metabolomics and multi-omics integration

Metabolomics in depth (blanks, QC drift, adducts, identification levels, PLS-DA validation, NMR): `metabolomics.md`.

- Missing values: often below the detection limit (MNAR) → impute with a small value (half-minimum, QRILC) rather than mean or kNN, which assume MCAR. Justify.
- Order of steps: filtering → imputation → drift correction (pooled QCs) → normalisation (sum, PQN, internal standard) → log transform → scaling. Document it.
- Analytical drift and injection order: check pooled QCs.
- Integration (mixOmics `block.splsda` / DIABLO, MOFA…): same samples in the same order in every block; number of components and `keepX` tuned by repeated cross-validation; preprocessing (variable selection, imputation, scaling) learned **inside** each fold, otherwise information leaks and performance is overestimated.
- Small sample sizes: classification performance is unstable; report the variability across repeats.

## 8. Computing and HPC

- Never write into raw data; make input folders read-only if possible (`chmod -R a-w`).
- Atomic writes (temporary file + `mv`) so that partial files left by a killed job (OOM, Slurm time limit) are not picked up as complete by `-resume` or an `if exists` check.
- `set -euo pipefail` in every Bash script; otherwise an error in the middle of a pipe goes unnoticed (`zcat f.gz | head` makes zcat exit with an error: handle that case).
- Sorting: `LC_ALL=C sort` for reproducible behaviour; `sort -k1,1 -k2,2n` for BED.
- Floating point: compare with a tolerance, and document the tolerance.
- Parallelism: results independent of execution order and thread count (per-task seeds).
- Nextflow: `-resume` reuses the cache based on declared inputs and the script; a change in a file read without being declared as an input does not invalidate the cache.
