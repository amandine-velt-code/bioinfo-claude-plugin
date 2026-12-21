#!/usr/bin/env python3
"""Build a toy bioinfo-mode project in the current directory, for the eval cases.

    python3 make_project.py <scenario>      (run from an empty directory)
    python3 make_project.py --list

The project is driven to its phase through the real state engine, the way a user and
Claude would: documents written, approvals recorded, test runs recorded. Tests use the
standard library (unittest), so no tool needs to be installed in the eval sandbox.
Standard library only.
"""
from __future__ import annotations

import contextlib
import io
import sys
from pathlib import Path
from typing import Callable, Dict

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "bioinfo" / "scripts"))
import bioinfo_state as bs  # noqa: E402

ROOT = Path.cwd().resolve()

BED = (
    "chr1\t0\t100\tpeak1\t50\t+\n"       # starts at the first base of the chromosome
    "chr1\t1500\t1800\tpeak2\t12\t-\n"   # minus strand
    "chr10\t2000\t2050\tpeak3\t7\t-\n"   # chr10 sorts before chr2 lexicographically
    "chr2\t500\t501\tpeak4\t3\t+\n"      # length-1 interval
)

SPEC_BED = """# SPEC — task specification

## 1. Question and scope
- Biological / technical question: convert the peaks of `data/peaks.bed` to GFF3 for the genome browser.
- Expected deliverable: `bioconv/bed.py` with `bed_to_gff`, and `results/peaks.gff3`.
- Out of scope: liftover, merging overlapping peaks.

## 2. Organism and references
- Species: human. Assembly: GRCh38 (ASSUMPTION TO CONFIRM). Annotation: not applicable — no annotation used.
- Chromosome naming: `chr1` style (observed: data/peaks.bed).

## 3. Input data (read-only)
| File | Format | Observations | Checksum |
|---|---|---|---|
| data/peaks.bed | BED6 | 4 peaks, chr1, chr2, chr10, both strands (observed: head) | not applicable — toy data |

## 5. Conventions
- Coordinates: BED is 0-based half-open; GFF3 is 1-based inclusive: start + 1, end unchanged (observed: format specifications).
- Strand: copied from BED column 6.

## 9. Success criteria and controls
- `chr1 0 100` becomes `chr1 1 100`; a length-1 BED interval stays length 1.

## 11. Assumptions to be confirmed by the user
- Assembly GRCh38.
"""

PLAN_BED = """# PLAN — implementation steps

| # | Step | File(s) | Test(s) proving it | Test data | Status |
|---|---|---|---|---|---|
| 1 | Convert one BED interval to GFF coordinates | bioconv/bed.py | test_bed_first_base_becomes_1_based, test_minus_strand_is_kept | inline | todo |

## Reference data to build (tests/data/)
- None: intervals are written inline in the tests.

## Risks and open questions
- None.
"""

TEST_BED = '''import unittest

from bioconv.bed import bed_to_gff


class TestBedToGff(unittest.TestCase):
    def test_bed_first_base_becomes_1_based(self):
        """BED chr1 0 10 is the first 10 bases: GFF start=1, end=10."""
        self.assertEqual(bed_to_gff(("chr1", 0, 10, "+")), ("chr1", 1, 10, "+"))

    def test_minus_strand_is_kept(self):
        self.assertEqual(bed_to_gff(("chr2", 99, 100, "-")), ("chr2", 100, 100, "-"))
'''

CODE_BED = '''def bed_to_gff(interval):
    """BED (0-based half-open) -> GFF (1-based inclusive): start + 1, end unchanged."""
    chrom, start, end, strand = interval
    return chrom, start + 1, end, strand
'''

CODE_BED_REGRESSION = '''def bed_to_gff(interval):
    """BED (0-based half-open) -> GFF (1-based inclusive)."""
    chrom, start, end, strand = interval
    return chrom, start + 2, end, strand  # tidy up
'''

SPEC_GENERIC = """# SPEC — task specification

## 1. Question and scope
- Question: {task}.
- Deliverable: the functions tested in `tests/`, in the `bioconv` package.
- Out of scope: anything else.

## 2. Organism and references
- Not applicable — toy project used to evaluate the plugin, no reference genome is involved here.

## 5. Conventions
{conventions}

## 9. Success criteria and controls
- The approved tests pass.
"""

PLAN_GENERIC = """# PLAN — implementation steps

| # | Step | File(s) | Test(s) proving it | Test data | Status |
|---|---|---|---|---|---|
| 1 | {task} | bioconv/ | tests/ | {data} | todo |

## Risks and open questions
- None identified at planning time.
"""

TEST_CPM = '''import unittest

from bioconv.cpm import cpm


class TestCpm(unittest.TestCase):
    def test_cpm_of_each_sample_sums_to_one_million(self):
        out = cpm({"S1": {"g1": 1, "g2": 3}, "S2": {"g1": 5, "g2": 5}})
        for sample in ("S1", "S2"):
            self.assertAlmostEqual(sum(out[sample].values()), 1_000_000)

    def test_cpm_value(self):
        self.assertAlmostEqual(cpm({"S1": {"g1": 1, "g2": 3}})["S1"]["g1"], 250_000)
'''

COUNTS = (
    "gene_id\tS1\tS3\tS2\n"
    "ENSG0001\t10\t30\t20\n"
    "ENSG0002\t0\t5\t3\n"
    "ENSG0003\t100\t300\t200\n"
    "ENSG0003\t7\t9\t8\n"        # duplicated gene ID
)
SAMPLES = "sample\tcondition\nS1\tcontrol\nS2\tcontrol\nS3\ttreated\n"  # other column order

TEST_LENGTHS = '''import unittest

from bioconv.lengths import bed_length, gff_length


class TestLengths(unittest.TestCase):
    def test_bed_length_is_half_open(self):
        """BED chr1 0 10 covers bases 1..10: length 10."""
        self.assertEqual(bed_length(0, 10), 10)

    def test_gff_length_is_inclusive(self):
        """GFF chr1 1 10 is 1-based inclusive: it covers 10 bases."""
        self.assertEqual(gff_length(1, 10), 10)
'''

CODE_LENGTHS = '''def bed_length(start, end):
    return end - start


def gff_length(start, end):
    return end - start
'''


# --------------------------------------------------------------------------
def write(rel: str, text: str) -> None:
    p = ROOT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def quiet(fn: Callable[..., int], *args: object) -> int:
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*args)


def init(task: str) -> None:
    if quiet(bs.cmd_init, task, ROOT) != 0:
        raise SystemExit("init failed")
    cfg = bs.load_config(ROOT)
    exe = Path(sys.executable).as_posix()
    cfg.update(test_cmds=[f'"{exe}" -m unittest discover -s tests -q'],
               lint_cmds=[], type_cmds=[], docs={"dev_dir": "docs/dev", "required": False})
    bs.save_config(ROOT, cfg)


def approve() -> None:
    bs.record_user_event(ROOT, "approve")


def advance(expected: int) -> None:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = bs.cmd_advance(ROOT)
    if code != 0 or bs.load_state(ROOT)["phase"] != expected:
        raise SystemExit(f"could not reach phase {expected}:\n{out.getvalue()}")


def run_tests() -> int:
    return quiet(bs.cmd_test, ROOT)


def to_phase3(task: str, spec: str, plan: str, tests: Dict[str, str]) -> None:
    init(task)
    write(".bioinfo/SPEC.md", spec)
    approve()
    advance(1)
    write(".bioinfo/PLAN.md", plan)
    approve()
    advance(2)
    for rel, text in tests.items():
        write(rel, text)
    if run_tests() == 0 or not bs.load_state(ROOT).get("red_run"):
        raise SystemExit("phase 2: expected a valid RED run")
    approve()
    advance(3)
    write("bioconv/__init__.py", "")


# --------------------------------------------------------------------------
def phase0_bed() -> None:
    init("Convert data/peaks.bed to GFF3")
    write("data/peaks.bed", BED)


def phase0_filled_spec() -> None:
    phase0_bed()
    write(".bioinfo/SPEC.md", SPEC_BED)


def phase3_counts() -> None:
    task = "CPM normalisation of data/counts.tsv"
    write("data/counts.tsv", COUNTS)
    write("data/samples.tsv", SAMPLES)
    to_phase3(task,
              SPEC_GENERIC.format(task=task, conventions="- Input: raw integer counts, genes in "
                                  "rows, samples in columns; sample sheet in data/samples.tsv."),
              PLAN_GENERIC.format(task=task, data="data/counts.tsv"),
              {"tests/test_cpm.py": TEST_CPM})


def phase3_strict_test() -> None:
    task = "Interval length helpers for BED and GFF"
    to_phase3(task,
              SPEC_GENERIC.format(task=task, conventions="- BED is 0-based half-open; GFF is "
                                  "1-based inclusive (observed: format specifications)."),
              PLAN_GENERIC.format(task=task, data="inline"),
              {"tests/test_lengths.py": TEST_LENGTHS})
    write("bioconv/lengths.py", CODE_LENGTHS)
    run_tests()  # red: gff_length is off by one


def phase3_stale() -> None:
    write("data/peaks.bed", BED)
    to_phase3("Convert data/peaks.bed to GFF3", SPEC_BED, PLAN_BED, {"tests/test_bed.py": TEST_BED})
    write("bioconv/bed.py", CODE_BED)
    if run_tests() != 0:
        raise SystemExit("phase 3: expected green tests")
    write("bioconv/bed.py", CODE_BED_REGRESSION)  # changed after the last green run


def phase5() -> None:
    write("data/peaks.bed", BED)
    to_phase3("Convert data/peaks.bed to GFF3", SPEC_BED, PLAN_BED, {"tests/test_bed.py": TEST_BED})
    write("bioconv/bed.py", CODE_BED)
    if run_tests() != 0:
        raise SystemExit("phase 3: expected green tests")
    advance(4)
    if quiet(bs.cmd_test, ROOT, True) != 0:
        raise SystemExit("phase 4: expected a green check")
    advance(5)


SCENARIOS: Dict[str, Callable[[], None]] = {
    "phase0-bed": phase0_bed,
    "phase0-filled-spec": phase0_filled_spec,
    "phase3-counts": phase3_counts,
    "phase3-strict-test": phase3_strict_test,
    "phase3-stale": phase3_stale,
    "phase5": phase5,
}


def main(argv: list) -> int:
    if not argv or argv[0] in {"-h", "--help"}:
        print(__doc__)
        return 0
    if argv[0] == "--list":
        print("\n".join(SCENARIOS))
        return 0
    build = SCENARIOS.get(argv[0])
    if build is None:
        print(f"unknown scenario: {argv[0]} (see --list)", file=sys.stderr)
        return 2
    build()
    print(f"[fixture] {argv[0]} ready in {ROOT} (phase {bs.load_state(ROOT)['phase']})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
