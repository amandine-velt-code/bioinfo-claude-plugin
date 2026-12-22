# Variant calling pitfalls (germline and somatic, short variants)

Read when the task involves alignments to a reference and VCF/BCF files (GATK, DeepVariant,
bcftools, FreeBayes, Mutect2, Strelka2…), or the annotation and comparison of variants.
Each item gives the symptom, how to detect it and how to test it.

## 1. The reference

- The FASTA used for calling must be the one used for alignment: same assembly, same contig
  names, same contig **order** (GATK refuses mismatched dictionaries, other tools may not).
  Keep the `.fai` and `.dict` next to it and record its checksum in SPEC.md.
- GRCh38 comes in flavours (with or without ALT contigs, decoys, HLA, masked regions): an
  analysis set without ALT contigs avoids reads with MAPQ 0 in duplicated regions.
- hg19 and b37 are not interchangeable: besides `chr1` vs `1`, the mitochondrial sequence
  differs (`chrM` of hg19 is not the rCRS used by `MT` in b37), so mitochondrial positions
  cannot be converted by renaming.
- **Test**: the contig names and order of the BAM header, the FASTA index and the VCF header
  are compared at start-up; a mismatch stops the pipeline.

## 2. Samples and read groups

- The sample name in the VCF comes from the `SM` field of the read groups, not from the file
  name. Two files with the same `SM` are merged into one sample; a wrong `SM` swaps samples
  silently.
- Detect swaps and contamination: sex inferred from chrX heterozygosity and chrY coverage
  against the sample sheet; relatedness between samples (somalier, peddy, KING); expected
  identity between tumour and normal of the same patient.
- **Test**: the `SM` of every BAM equals the sample ID of the sample sheet row it comes from.

## 3. Representation of variants

- The same indel can be written at different positions (left- vs right-aligned in a repeat),
  and several alleles can share one line (multi-allelic sites). Normalise before any comparison,
  annotation or merge: `bcftools norm -f ref.fa -m -any`.
- VCF `POS` is 1-based; for indels, `POS` is the anchor base before the event (`REF` = anchor +
  deleted bases). A BED interval built from a VCF record must account for both.
- **Test**: a tiny VCF with an indel in a homopolymer written in two ways gives one variant after
  normalisation; a multi-allelic site is split into one line per alternate allele.

## 4. Missing is not reference

- In a merged VCF, `./.` (no call: no coverage or low quality) is not `0/0` (confident
  reference). Merging single-sample VCFs (`bcftools merge`) cannot tell them apart: a site absent
  from one sample's VCF becomes missing, whereas the sample may be homozygous reference. Joint
  genotyping from gVCFs (GATK `GenotypeGVCFs`, GLnexus) answers the question.
- Allele frequencies and association tests that treat missing as reference are biased.
- Report the callable regions (enough depth and quality) with the results: "no variant found"
  only holds where the genome was callable.
- **Test**: a sample without coverage at a site gets a missing genotype, not `0/0`.

## 5. Filters

- The `FILTER` column says whether a record passed (`PASS`), failed (a filter name) or was
  not filtered (`.`). Counting or annotating records without looking at it mixes in failed
  calls. Hard filters and VQSR/CNN scores have different meanings: record which ones were
  applied.
- **Test**: a record with `FILTER=LowQual` is excluded from the counts.

## 6. Ploidy and organism

- Callers assume diploidy by default. Wrong for chrX and chrY in males, mitochondria,
  haploid organisms, pooled samples and polyploid plants (GATK `-ploidy`, FreeBayes `-p`,
  `--ploidy-file` in bcftools).
- Somatic calling is not germline calling: tumour fractions are not 50 %/100 %; use a somatic
  caller with a matched normal or a panel of normals, and never swap tumour and normal.
- **Test**: a male sample's chrX non-PAR variants are called haploid (or the limitation is
  written in SPEC.md).

## 7. Annotation

- The annotation database (VEP cache, snpEff database, ANNOVAR tables) must match the
  assembly and the annotation release; record both.
- The consequence depends on the transcript chosen (MANE Select, canonical, all transcripts):
  state which one is reported. HGVS notation depends on it too.
- Population frequencies (gnomAD) differ between releases and between exomes and genomes.

## 8. Evaluation and sanity checks

- Compare call sets with haplotype-aware tools (hap.py, RTG `vcfeval`) against a truth set
  (Genome in a Bottle) inside its confident regions, not by matching positions.
- Sanity checks on human germline calls: transition/transversion ratio around 2.0–2.1 for
  genomes and higher (about 3) in exomes; a heterozygous/homozygous-alternate ratio far from
  the expected range suggests contamination or a ploidy problem.
- Duplicate marking (PCR or optical duplicates) before calling; for amplicon panels,
  duplicates are expected and marking them discards the data: use UMIs if available.
