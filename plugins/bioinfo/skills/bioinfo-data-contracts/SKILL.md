---
name: bioinfo-data-contracts
description: Validate data at the boundaries of a bioinformatics script or pipeline and make the code fail loudly on any anomaly. Use before the first code that reads input data (count matrices, sample sheets, metadata, AnnData, VCF, MS runs, interval files), even when the user says the data is clean, to audit the inputs and report every anomaly, and to write schemas for sample sheets, count matrices, metadata tables, GTF/BED/VCF with pandera or pydantic in Python and stopifnot or checkmate in R, and to enforce invariants (matched samples, non-negative integer counts, lossless joins).
---

# Data contracts

A bioinformatics script must **refuse** inconsistent data rather than produce a result. Validate at every boundary: reading inputs, between two steps, before writing outputs.

## First look: audit, then report

Before writing code that reads the inputs, inspect them yourself (format, headers or keys, a few records, dimensions) and **report every finding to the user**, even one that does not break the current step. "The data is clean" from the user is not a check.

1. **Find the entities and their identifiers**, whatever the layout: samples, genes, cells, spectra, peaks, variants, regions. They may be columns of a matrix or rows of it, a long table (one row per sample × feature), `obs`/`var` of an AnnData object, sample columns of a VCF, run names in mass-spectrometry files, one file per sample, or file names listed in a sample sheet.
2. **Wherever two inputs describe the same entities, compare their identifiers**: same set (missing, extra, spelling or case differences, version suffixes) **and** same order. A different order is a finding even when the current step does not depend on it: any later step that pairs records by position instead of by identifier (a design table, a merge by position, an annotation track) silently mislabels them. Say it, and align by identifier in the code.
3. **Within each input**: duplicated identifiers, missing values, impossible values (negative counts, end before start), unexpected categories. Count them and list them.
4. **Ask before resolving anything ambiguous** (duplicates: sum, drop, keep?; unmatched samples: exclude?); never resolve it silently.
5. **Never fix an input in place.** The inputs of SPEC section 3 are locked (fingerprinted at the approval, writes blocked): handle the problem in the code, or write a corrected copy under `results/` with the correction logged in DECISIONS.md, and tell the user.

## Always check

- **Samples**: same IDs, same order, across sample sheet, matrix, metadata and omics blocks (RNA-seq ↔ metabolomics). Check equality of the sets **and** of the order; reorder explicitly, never implicitly.
- **Identifiers**: unique, no trailing spaces, expected format (regex), consistent versions (with/without `.1` suffix).
- **Values**: raw counts are non-negative integers (never give TPM to DESeq2), no unexpected NAs, plausible ranges, units.
- **Joins and filters**: row counts before/after, logged; a join that loses rows must be intended and justified.
- **Files**: exist, non-empty, expected compression, headers, chromosome naming compatible with the reference.

## Python

```python
import pandera.pandas as pa  # pandera >= 0.24; otherwise `import pandera as pa`
from pydantic import BaseModel, field_validator
from pathlib import Path

class Sample(BaseModel):
    sample: str
    condition: str
    replicate: int
    fastq_1: Path
    fastq_2: Path | None = None

    @field_validator("fastq_1", "fastq_2")
    @classmethod
    def exists(cls, p: Path | None) -> Path | None:
        if p is not None and not p.is_file():
            raise ValueError(f"file not found: {p}")
        return p

counts_schema = pa.DataFrameSchema(
    columns={r".+": pa.Column(int, pa.Check.ge(0), regex=True)},
    index=pa.Index(str, unique=True, name="gene_id"),
    strict=False,
    coerce=False,
)

def check_alignment(counts, samples: list[Sample]) -> None:
    expected = [s.sample for s in samples]
    if list(counts.columns) != expected:
        missing = set(expected) - set(counts.columns)
        extra = set(counts.columns) - set(expected)
        raise ValueError(f"samples not aligned; missing={missing}, extra={extra}, "
                         "or different order")

def merge_strict(left, right, on, how="inner"):
    out = left.merge(right, on=on, how=how, validate="one_to_one", indicator=True)
    lost = len(left) - (out["_merge"] != "right_only").sum()
    if lost:
        raise ValueError(f"join: {lost} left rows lost on {on}")
    return out.drop(columns="_merge")
```

Check the installed pandera version before writing the import (the API changed): `python -c "import pandera; print(pandera.__version__)"`.

## R

```r
check_counts <- function(counts, coldata) {
  stopifnot(
    "non-numeric matrix" = is.numeric(counts),
    "negative counts" = all(counts >= 0, na.rm = TRUE),
    "NA in counts" = !anyNA(counts),
    "non-integer counts (TPM?)" = all(counts == round(counts)),
    "duplicated genes" = !anyDuplicated(rownames(counts)),
    "samples not aligned" = identical(colnames(counts), rownames(coldata))
  )
  invisible(counts)
}
```

`checkmate` (`assert_data_frame`, `assert_names`, `assert_integerish`) gives richer messages if the package is available.

## Nextflow

Validate the sample sheet with `nf-schema` (`samplesheetToList` + `assets/schema_input.json`): required columns, path patterns, unique samples. Validate `params` with `nextflow_schema.json`.

## Style

- Explicit errors with useful context (which sample, which line, which file).
- No `except Exception: pass`, no `na.rm = TRUE` hiding a problem that is not understood, no `fillna(0)` without a written justification.
- Log sizes at each step (number of genes after filtering, samples, variants).
