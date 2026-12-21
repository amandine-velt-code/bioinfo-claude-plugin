---
name: bioinfo-data-contracts
description: Validate data at the boundaries of a bioinformatics script or pipeline and make the code fail loudly on any anomaly. Use to write schemas for sample sheets, count matrices, metadata tables, GTF/BED/VCF with pandera or pydantic in Python and stopifnot or checkmate in R, and to enforce invariants (matched samples, non-negative integer counts, lossless joins).
---

# Data contracts

A bioinformatics script must **refuse** inconsistent data rather than produce a result. Validate at every boundary: reading inputs, between two steps, before writing outputs.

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
