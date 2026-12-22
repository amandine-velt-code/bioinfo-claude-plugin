---
name: bioinfo-tests-first
description: Phase 2 of bioinfo mode - write tests before code (TDD adapted to bioinformatics). Use to design tiny reference datasets whose answer is known by hand, pytest or testthat unit tests, invariants, property-based tests (hypothesis), regression tests and nf-test pipeline tests, then confirm the failure (RED) before any implementation.
---

# Tests first

Iron rule: **production code exists only to make an approved test pass that was seen failing.** A test never seen failing proves nothing.

## Cycle

1. For each PLAN step, write the corresponding test(s) (only test files and test data are allowed in phase 2; the hook blocks everything else).
2. Run `STATE test`. It must fail **for the right reason**: missing function, result different from the expected one. A syntax error, a broken import inside the test itself, or a missing tool is not a valid RED: fix and re-run. If tools are missing, run the `setup` skill.
3. Present the tests to the user: what each one checks in one line, the expected values and **how they were computed** (by hand, with a reference tool, from the literature). Ask for "approved". Snapshot files (nf-test `.snap`, testthat `_snaps/`) and test configuration are part of the approved tests: show them too.
4. In phase 3: write the **minimal** code to go green, one step at a time. Refactor only when everything is green.
5. Document each test, by its exact name, in the `Tests` table of the developer doc page of the script it covers (`bioinfo-docs` skill): what it checks and why it matters. Give each test a descriptive name and a one-line docstring or comment so the page and the code tell the same story. `check` fails if a test is not explained in `docs/dev/`.

## Reference data (the heart of the approach)

- **Tiny and computable by hand**: 3 genes × 4 samples, 10 reads, a 5-variant VCF, a 2-gene GTF with one gene on the minus strand. Put it in `tests/data/`.
- **Built to catch traps**: a minus-strand gene, an interval at the start of a chromosome (0/1-based), a duplicate ID, a missing value, samples in a different order in the sample sheet and the matrix, a `chr10` chromosome (lexicographic sort), a compressed file, Windows line endings.
- **Expected value independent of the code**: computed by hand or with a reference tool (samtools, bedtools, the official DESeq2 in R), never by running the code under test and copying its output.
- Small excerpts of real data are fine (a few KB), with their provenance in `tests/data/README.md`.

## Test types to combine

| Type | Purpose | Tool |
|---|---|---|
| Example | Tiny input → exact known output | pytest, testthat |
| Invariant | Always-true property: counts ≥ 0, same samples in and out, conserved sums, no duplicate IDs | assertions in tests and in code (`bioinfo-data-contracts`) |
| Property | On thousands of generated inputs: BED↔GFF round trip, idempotent normalisation, sample order has no effect | `hypothesis` (Python) |
| Error | Invalid input → explicit error with a clear message, not a silent result | `pytest.raises`, `expect_error` |
| Regression | Output of a small run compared with a frozen reference (md5 or numeric tolerance) | pytest + expected file, `nf-test` snapshots |
| Pipeline | The full workflow runs on the tiny dataset and produces the expected files | `nf-test` (test profile, containers) |

## Examples

```python
# tests/test_coords.py
import pytest
from hypothesis import given, strategies as st
from mypkg.coords import bed_to_gff, gff_to_bed

def test_bed_chromosome_start_becomes_1_based():
    # BED chr1 0 10 = first 10 bases; in GFF: start=1, end=10
    assert bed_to_gff(("chr1", 0, 10)) == ("chr1", 1, 10)

@given(start=st.integers(0, 10**9), length=st.integers(1, 10**6))
def test_bed_gff_round_trip(start, length):
    iv = ("chr1", start, start + length)
    assert gff_to_bed(bed_to_gff(iv)) == iv

def test_empty_interval_rejected():
    with pytest.raises(ValueError, match="empty"):
        bed_to_gff(("chr1", 5, 5))
```

```r
# tests/testthat/test-normalisation.R
test_that("normalisation keeps samples and their order", {
  counts <- matrix(c(10, 0, 5, 20, 3, 7), nrow = 3,
                   dimnames = list(paste0("g", 1:3), c("s1", "s2")))
  res <- normalise_counts(counts)
  expect_identical(colnames(res), colnames(counts))
  expect_true(all(res >= 0))
})
```

R notes: use testthat edition 3 (`local_edition(3)` or `Config/testthat/edition: 3`); put shared fixtures in `tests/testthat/helper-*.R`; outside a package, load the code under test with `source(test_path("..", "..", "R", "file.R"))`. Snapshots (`expect_snapshot()`, `tests/testthat/_snaps/`) hold expected values: they are part of the approved tests, so a new or changed snapshot needs the user's approval like any test.

```groovy
// tests/main.nf.test
nextflow_pipeline {
    name "Full pipeline on the tiny dataset"
    script "../main.nf"
    profile "test"
    test("produces a matrix with the 4 samples") {
        when { params { outdir = "$outputDir" } }
        then {
            assert workflow.success
            def header = path("$outputDir/counts/matrix.tsv").readLines()[0].split("\t")
            assert header[1..-1] == ["S1", "S2", "S3", "S4"]
        }
    }
}
```

Nextflow notes: tests run with `nf-test test .` (the whole project). A snapshot (`snapshot(...).match()`) is written by the first run, from what the code produced: before approval, check every value of a new `.nf.test.snap` by hand or against an independent tool, and prefer explicit assertions (`assert ... == ...`) for the values that matter; a snapshot alone only proves that nothing changed. `nextflow.config` and `conf/*.config` count as code.

Snakemake notes: test the logic of a rule's script with pytest like any Python code (`tests/`), and test each rule end to end in `.tests/unit/test_<rule>.py`: a tiny input in `.tests/unit/<rule>/data/`, the expected output written **by hand** in `.tests/unit/<rule>/expected/`, and a test that runs `snakemake <target> --cores 1 --directory <tmp>` and compares. `snakemake --generate-unit-tests` can create this layout from a run, but then the expected files are what the code produced: check every one by hand before presenting them, or they test nothing. A dry run (`snakemake -n`) proves the DAG builds, not that the result is right.

## Forbidden

- Testing the implementation (internal calls, mocking the science) instead of the behaviour.
- Weak assertions alone: `assert result is not None`, `expect_true(nrow(x) > 0)`.
- Numeric tolerances chosen to make a test pass: justify them (floating point precision, variability of a stochastic algorithm with a fixed seed).
- Marking a test `skip`/`xfail` (R: `skip()`) to move on: a request to move on is not consent. Explain what the test protects first; only an amended, re-approved SPEC changes a test.
- Modifying or deleting an approved test to make the code pass. Deleting is blocked; any change to the approved tests (code, data, snapshots, test configuration) is detected by content and blocks every gate from phase 3 on until the user approves it again.
