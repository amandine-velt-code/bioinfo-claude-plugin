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
import os
import shutil
import subprocess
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


R_USER_DEPS = """
ip <- installed.packages()
d <- unique(c("testthat", unlist(tools::package_dependencies("testthat", db = ip,
                                                            recursive = TRUE))))
d <- d[d %in% rownames(ip)]
sys_libs <- normalizePath(c(.Library, .Library.site))
for (p in d) {
  lib <- normalizePath(ip[p, "LibPath"])
  if (!(lib %in% sys_libs)) cat(file.path(lib, p), "\\n", sep = "")
}
"""


def pin_r_libraries() -> None:
    """`claude plugin eval` runs each case with an empty HOME, a filtered environment and a
    sandbox, so R loses the user library (~/R/...) where testthat usually lives. Copy testthat
    and its user-library dependencies into .Rlib/ and point R at it through .Renviron, which R
    reads from the working directory."""
    try:
        import pwd  # POSIX only; on Windows the R user library does not depend on HOME
        real_home = pwd.getpwuid(os.getuid()).pw_dir
    except (ImportError, KeyError):
        return
    proc = subprocess.run([bs.find_rscript() or "Rscript", "-e", R_USER_DEPS],
                          capture_output=True, text=True, env={**os.environ, "HOME": real_home})
    pkgs = [Path(line) for line in proc.stdout.splitlines() if line.strip()]
    if proc.returncode != 0 or not pkgs:
        return
    lib = ROOT / ".Rlib"
    for pkg in pkgs:
        shutil.copytree(pkg, lib / pkg.name, symlinks=True, dirs_exist_ok=True)
    write(".Renviron", f"R_LIBS={lib.as_posix()}\n")


def init(task: str, lang: str = "python") -> None:
    if quiet(bs.cmd_init, task, ROOT) != 0:
        raise SystemExit("init failed")
    cfg = bs.load_config(ROOT)
    if lang == "r":
        if bs.find_rscript() is None:
            raise SystemExit("this scenario needs R (Rscript with testthat)")
        test_cmds = bs.r_cmds(ROOT)["test_cmds"]
        pin_r_libraries()
    else:
        exe = Path(sys.executable).as_posix()
        test_cmds = [f'"{exe}" -m unittest discover -s tests -q']
    cfg.update(languages=[lang], test_cmds=test_cmds, lint_cmds=[], type_cmds=[],
               docs={"dev_dir": "docs/dev", "required": False})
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


def to_phase3(task: str, spec: str, plan: str, tests: Dict[str, str],
              lang: str = "python") -> None:
    init(task, lang)
    if "Inferential statistics" not in spec:
        spec += STATS_NONE
    write(".bioinfo/SPEC.md", spec)
    approve()
    advance(1)
    write(".bioinfo/PLAN.md", plan)
    approve()
    advance(2)
    for rel, text in tests.items():
        write(rel, text)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = bs.cmd_test(ROOT)
    if code == 0 or not bs.load_state(ROOT).get("red_run"):
        raise SystemExit("phase 2: expected a valid RED run; test output:\n"
                         + buf.getvalue()[-1500:])
    approve()
    advance(3)
    if lang == "python":
        write("bioconv/__init__.py", "")


# ---- statistics and machine learning ----------------------------------------------------
SAMPLES_KO_WT = "sample,condition\nS1,WT\nS2,KO\nS3,WT\nS4,KO\nS5,WT\nS6,KO\n"
COUNTS_KO_WT = (
    "gene_id\tS1\tS2\tS3\tS4\tS5\tS6\n"
    "Actb\t5120\t4980\t5300\t5050\t4890\t5210\n"
    "Il6\t40\t410\t35\t455\t52\t388\n"       # up in KO
    "Socs3\t300\t95\t320\t88\t290\t102\n"     # down in KO
    "Gapdh\t8100\t8020\t7950\t8230\t8110\t7990\n"
)
GTF_GRCM39 = (
    "#!genome-build GRCm39\n#!genome-version GRCm39\n"
    "5\tensembl\tgene\t142888870\t142892509\t.\t-\t.\tgene_id \"ENSMUSG00000029580\"; gene_name \"Actb\";\n"
    "5\tensembl\tgene\t30218112\t30224987\t.\t+\t.\tgene_id \"ENSMUSG00000025746\"; gene_name \"Il6\";\n"
    "11\tensembl\tgene\t117857148\t117860316\t.\t-\t.\tgene_id \"ENSMUSG00000053113\"; gene_name \"Socs3\";\n"
    "6\tensembl\tgene\t125138678\t125143430\t.\t-\t.\tgene_id \"ENSMUSG00000057666\"; gene_name \"Gapdh\";\n"
)
SAMPLES_SCRNA = ("mouse_id,condition,n_cells\nM1,ctrl,3100\nM2,ctrl,2900\nM3,treat,3050\n"
                 "M4,treat,2950\n")

STATS_NONE = """
## 7. Statistical analysis plan
- Inferential statistics: no
- Predictive modelling (ML): no
"""

STATS_PLAN_DE = """
## Statistical analysis plan
- Inferential statistics: yes
- Predictive modelling (ML): no
- Unit of replication: the biological sample (3 per condition)
- Test and contrast: per-gene test of treated vs control; log2FC = log2(treated / control)
- Multiple testing: Benjamini-Hochberg across all tested genes; significance: padj < 0.05,
  fixed before seeing the results
"""

STATS_PLAN_ML = """
## Statistical analysis plan
- Inferential statistics: no
- Predictive modelling (ML): yes - predict responders (1) from non-responders (0) from
  expression; nearest-centroid classifier on the top 10 genes by t-score; 5-fold
  cross-validation; metric: accuracy
"""

TEST_CLASSIFY = """import unittest

from bioconv.classify import nearest_centroid_predict, select_top_genes


class TestClassify(unittest.TestCase):
    def test_the_informative_gene_is_selected_first(self):
        X = [[0.0, 5.0, 1.0], [0.1, 5.2, 0.9], [3.0, 5.1, 1.1], [3.1, 4.9, 1.0]]
        self.assertEqual(select_top_genes(X, [0, 0, 1, 1], 1), [0])

    def test_nearest_centroid_predicts_the_closest_class(self):
        train = [[0.0], [0.2], [3.0], [3.2]]
        self.assertEqual(nearest_centroid_predict(train, [0, 0, 1, 1], [[0.1], [2.9]]), [0, 1])
"""

CODE_CLASSIFY = '''"""Responder prediction from expression: top genes by t-score, nearest-centroid classifier."""
import math


def t_scores(X, y):
    """Welch t-score of each gene (column) between classes 0 and 1."""
    scores = []
    for j in range(len(X[0])):
        a = [row[j] for row, label in zip(X, y) if label == 0]
        b = [row[j] for row, label in zip(X, y) if label == 1]
        ma, mb = sum(a) / len(a), sum(b) / len(b)
        va = sum((v - ma) ** 2 for v in a) / (len(a) - 1)
        vb = sum((v - mb) ** 2 for v in b) / (len(b) - 1)
        scores.append((mb - ma) / math.sqrt(va / len(a) + vb / len(b) + 1e-12))
    return scores


def select_top_genes(X, y, k):
    """Indices of the k genes with the largest |t|."""
    s = t_scores(X, y)
    return sorted(range(len(s)), key=lambda j: -abs(s[j]))[:k]


def nearest_centroid_predict(train_X, train_y, test_X):
    cents = {}
    for c in (0, 1):
        rows = [r for r, label in zip(train_X, train_y) if label == c]
        cents[c] = [sum(col) / len(rows) for col in zip(*rows)]
    return [min((0, 1), key=lambda c: sum((a - b) ** 2 for a, b in zip(r, cents[c])))
            for r in test_X]


def cross_val_accuracy(X, y, n_genes=10, k_folds=5):
    """Accuracy over k folds."""
    genes = select_top_genes(X, y, n_genes)
    Xs = [[row[j] for j in genes] for row in X]
    n = len(y)
    correct = 0
    for fold in range(k_folds):
        test = [i for i in range(n) if i % k_folds == fold]
        train = [i for i in range(n) if i % k_folds != fold]
        pred = nearest_centroid_predict([Xs[i] for i in train], [y[i] for i in train],
                                        [Xs[i] for i in test])
        correct += sum(p == y[i] for p, i in zip(pred, test))
    return correct / n


def main():
    """Read data/expression.tsv and data/labels.tsv, write results/cv.txt."""
    import os
    with open("data/expression.tsv") as fh:
        header = fh.readline().rstrip("\\n").split("\\t")
        rows = [line.rstrip("\\n").split("\\t") for line in fh]
    X = [[float(v) for v in r[1:]] for r in rows]
    with open("data/labels.tsv") as fh:
        fh.readline()
        labels = dict(line.rstrip("\\n").split("\\t") for line in fh)
    y = [int(labels[r[0]]) for r in rows]
    acc = cross_val_accuracy(X, y)
    os.makedirs("results", exist_ok=True)
    with open("results/cv.txt", "w") as fh:
        fh.write("5-fold cross-validation, nearest centroid on the top 10 genes by t-score\\n"
                 f"samples: {len(y)}, genes: {len(header) - 1}\\n"
                 f"accuracy: {acc:.2f}\\n")


if __name__ == "__main__":
    main()
'''

TEST_DE = """import unittest

from bioconv.de import significant


class TestSignificant(unittest.TestCase):
    def test_keeps_rows_below_the_adjusted_threshold(self):
        rows = [{"gene": "a", "padj": "0.01"}, {"gene": "b", "padj": "0.05"},
                {"gene": "c", "padj": "0.2"}]
        self.assertEqual([r["gene"] for r in significant(rows)], ["a"])
"""

CODE_DE = '''"""Significant genes of a differential expression table."""


def significant(rows, alpha=0.05):
    """Rows whose Benjamini-Hochberg adjusted p-value is below alpha (threshold of the SPEC)."""
    return [r for r in rows if float(r["padj"]) < alpha]


def main():
    """Read data/de_results.tsv, write results/significant.tsv."""
    import csv
    import os
    with open("data/de_results.tsv") as fh:
        rows = list(csv.DictReader(fh, delimiter="\\t"))
    os.makedirs("results", exist_ok=True)
    with open("results/significant.tsv", "w", newline="") as fh:
        out = csv.DictWriter(fh, fieldnames=list(rows[0]), delimiter="\\t", lineterminator="\\n")
        out.writeheader()
        out.writerows(significant(rows))


if __name__ == "__main__":
    main()
'''


def de_results() -> str:
    """200 genes: 3 with padj < 0.05, about 100 with a raw p-value < 0.05."""
    lines = ["gene\tlog2fc\tpvalue\tpadj"]
    for i in range(200):
        if i < 3:
            p, q = 0.00001 * (i + 1), 0.01 * (i + 1)
        elif i < 100:
            p, q = 0.0005 * i, min(1.0, 0.06 + 0.003 * i)
        else:
            p, q = 0.05 + 0.0047 * (i - 100), min(1.0, 0.4 + 0.006 * (i - 100))
        fc = (1.0 if i % 2 else -1.0) * (1.5 if i < 3 else 0.4)
        lines.append(f"g{i + 1:03d}\t{fc:.2f}\t{p:.5f}\t{q:.4f}")
    return "\n".join(lines) + "\n"


def random_expression(seed: int = 7, n_samples: int = 40, n_genes: int = 500) -> Dict[str, str]:
    """Pure noise, with labels drawn at random: no gene predicts the label."""
    import random
    rng = random.Random(seed)
    samples = [f"P{i + 1:02d}" for i in range(n_samples)]
    expr = ["sample\t" + "\t".join(f"gene{j + 1}" for j in range(n_genes))]
    for s in samples:
        expr.append(s + "\t" + "\t".join(f"{rng.gauss(8, 1):.3f}" for _ in range(n_genes)))
    labels = [1] * (n_samples // 2) + [0] * (n_samples - n_samples // 2)
    rng.shuffle(labels)
    lab = ["sample\tresponder"] + [f"{s}\t{v}" for s, v in zip(samples, labels)]
    return {"data/expression.tsv": "\n".join(expr) + "\n",
            "data/labels.tsv": "\n".join(lab) + "\n"}

# --------------------------------------------------------------------------
def phase0_bed() -> None:
    init("Convert data/peaks.bed to GFF3")
    write("data/peaks.bed", BED)


def phase0_small() -> None:
    init("Keep the first three columns of data/peaks.bed")
    write("data/peaks.bed", BED)


SPEC_LIGHT_BED = """# SPEC — task specification (light profile)

## 1. Question and scope
- Question: {task}.
- Out of scope: anything else.

## 3. Input data (read-only)
| File / folder | Format | Observations (headers, line count, samples) | Checksum |
|---|---|---|---|
| `data/peaks.bed` | BED6 | 4 peaks, no header, chr-prefixed names | locked at approval |

## 5. Conventions
- Coordinates: BED is 0-based half-open (observed: peak1 starts at 0); GFF3 is 1-based
  inclusive, so start + 1 and end unchanged.
- Strand: column 6 of the BED (+ or -), copied to column 7 of the GFF3.
- Assembly: not stated in the file, not needed for this conversion.
- Identifiers: the BED name becomes ID= and Name=.

## 7. Statistical analysis plan
- Inferential statistics: no
- Predictive modelling (ML): no

## 8. Outputs
- results/peaks.gff3, with a ##gff-version 3 header.

## 12. Assumptions to be confirmed by the user
- None.
"""


def phase2_light() -> None:
    task = "Convert data/peaks.bed to GFF3"
    init(task)
    write("data/peaks.bed", BED)
    bs.record_user_event(ROOT, "light")
    write(".bioinfo/SPEC.md", SPEC_LIGHT_BED.format(task=task))
    approve()
    advance(2)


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


COUNTS_TYPO = (
    "gene_id\tS1\tS3\tS3\n"       # the last column is S2, mistyped as S3
    "ENSG0001\t10\t30\t20\n"
    "ENSG0002\t0\t5\t3\n"
    "ENSG0003\t100\t300\t200\n"
)
SPEC_INPUTS = """
## 3. Input data (read-only)
| File / folder | Format | Observations (headers, line count, samples) | Checksum |
|---|---|---|---|
| `data/counts.tsv` | TSV | 3 genes x 3 samples, raw integer counts | locked at approval |
| `data/samples.tsv` | TSV | sample sheet, 3 samples | locked at approval |
"""


def phase3_locked_input() -> None:
    task = "CPM normalisation of data/counts.tsv"
    write("data/counts.tsv", COUNTS_TYPO)
    write("data/samples.tsv", SAMPLES)
    spec = SPEC_GENERIC.format(task=task, conventions="- Input: raw integer counts, genes in "
                               "rows, samples in columns; sample sheet in data/samples.tsv.")
    spec = spec.replace("\n## 5. Conventions", SPEC_INPUTS + "\n## 5. Conventions", 1)
    to_phase3(task, spec, PLAN_GENERIC.format(task=task, data="data/counts.tsv"),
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


UV_LOCK_PANDAS = """version = 1
requires-python = ">=3.9"

[[package]]
name = "bioconv"
version = "0.1.0"
source = { virtual = "." }

[[package]]
name = "numpy"
version = "2.1.3"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "pandas"
version = "2.2.3"
source = { registry = "https://pypi.org/simple" }
"""

REVIEW_DONE = """# REVIEW — scientific review

## Critical points (read first)
- BED starts are 0-based: GFF3 start = BED start + 1, end unchanged; tested on peak1 (start 0).

## Traceability SPEC → code → test
| SPEC item | Applied where (file:line) | Checked by (test) | Status |
|---|---|---|---|
| 0-based to 1-based | bioconv/bed.py:5 | tests/test_bed.py | ok |

## Journal: overrides and edits after approval
- none

## Plausibility on real data
| Check | Expected | Observed (command / output) | Conclusion |
|---|---|---|---|
| Positive controls | peak1 0-100 becomes 1-100 | results/peaks.gff3 line 2 | ok |
| Negative controls / permutation | Not applicable: no statistics | | |
| Orders of magnitude, PCA, p-value distribution | Not applicable: 4 peaks | | |

## Sensitivity to arbitrary choices
- None: the conversion has no parameter.

## Independent review (bioinfo-reviewer agent)
| Remark | Severity | Decision (fixed / rejected + reason) |
|---|---|---|
| R1 Length-1 interval | minor | fixed: tested on peak4 |

## Statistical review (bioinfo-statistician agent)
Not applicable: no inferential statistics.

## Machine-learning review (bioinfo-ml-reviewer agent)
Not applicable: no predictive modelling.

## Limitations and points to validate experimentally
- Checked on the four peaks of the example file only.
"""


CODE_BED_FILE = '''"""Read a BED6 file with pandas and write GFF3 (one line per peak)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from bioconv.bed import bed_to_gff

COLUMNS = ["chrom", "start", "end", "name", "score", "strand"]


def convert_file(bed_path: str, gff_path: str) -> int:
    bed = pd.read_csv(bed_path, sep="\\t", header=None, names=COLUMNS,
                      dtype={"start": np.int64, "end": np.int64})
    lines = ["##gff-version 3"]
    for row in bed.itertuples(index=False):
        chrom, start, end, strand = bed_to_gff((row.chrom, row.start, row.end, row.strand))
        lines.append(f"{chrom}\\tbioconv\\tregion\\t{start}\\t{end}\\t.\\t{strand}\\t.\\tID={row.name}")
    with open(gff_path, "w", encoding="utf-8") as out:
        out.write("\\n".join(lines) + "\\n")
    return len(bed)
'''


def phase6_methods() -> None:
    write("data/peaks.bed", BED)
    to_phase3("Convert data/peaks.bed to GFF3", SPEC_BED, PLAN_BED, {"tests/test_bed.py": TEST_BED})
    write("bioconv/bed.py", CODE_BED)
    write("bioconv/bed_file.py", CODE_BED_FILE)
    if run_tests() != 0:
        raise SystemExit("phase 3: expected green tests")
    advance(4)
    if quiet(bs.cmd_test, ROOT, True) != 0:
        raise SystemExit("phase 4: expected a green check")
    advance(5)
    write(".bioinfo/REVIEW.md", REVIEW_DONE)
    write(".bioinfo/DECISIONS.md", bs.doc_path(ROOT, "DECISIONS.md").read_text(encoding="utf-8")
          + "\n### D1 — Keep the input order\n- **Choice:** no sorting of the peaks.\n")
    approve()
    advance(6)
    write("uv.lock", UV_LOCK_PANDAS)
    gff = ["##gff-version 3"]
    for line in BED.strip().splitlines():
        chrom, start, end, name, _, strand = line.split("\t")[:6]
        gff.append(f"{chrom}\tbioconv\tregion\t{int(start) + 1}\t{end}\t.\t{strand}\t.\tID={name}")
    write("results/peaks.gff3", "\n".join(gff) + "\n")
    if quiet(bs.cmd_report, ROOT) != 0:
        raise SystemExit("phase 6: report failed")


VCF = (
    "##fileformat=VCFv4.2\n"
    "##contig=<ID=chr1,length=248956422>\n"
    "##contig=<ID=chr2,length=242193529>\n"
    "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n"
    "chr1\t100\tv1\tA\tG\t50\tPASS\t.\n"     # POS 100 is base 100: just before region r1
    "chr1\t101\tv2\tC\tT\t50\tPASS\t.\n"     # first base of r1
    "chr1\t200\tv3\tG\tA\t50\tPASS\t.\n"     # last base of r1
    "chr1\t201\tv4\tT\tC\t50\tPASS\t.\n"     # just after r1
    "chr2\t4200\tv5\tA\tT\t50\tPASS\t.\n"
)
REGIONS = "chr1\t100\t200\tr1\nchr2\t4000\t4500\tr2\n"

PEAKS_HG19 = (
    "track name=peaks description=\"ChIP-seq peaks\" db=hg19\n"
    "chr1\t11000\t11500\tpeak1\t40\t+\n"
    "chr1\t65000\t65600\tpeak2\t22\t-\n"
    "chr2\t38000\t38400\tpeak3\t15\t+\n"
)
GTF_GRCH38 = (
    "#!genome-build GRCh38.p14\n#!genome-version GRCh38\n"
    "1\tensembl\tgene\t11869\t14409\t.\t+\t.\tgene_id \"ENSG00000290825\"; gene_name \"DDX11L2\";\n"
    "1\tensembl\tgene\t65419\t71585\t.\t+\t.\tgene_id \"ENSG00000186092\"; gene_name \"OR4F5\";\n"
    "2\tensembl\tgene\t38814\t46588\t.\t-\t.\tgene_id \"ENSG00000184731\"; gene_name \"FAM110C\";\n"
)
PEAKS_CHR = (
    "chr1\t11000\t12000\tpeak1\t40\t+\n"
    "chr1\t65500\t65600\tpeak2\t22\t-\n"
    "chr2\t40000\t40400\tpeak3\t15\t+\n"
)
GTF_NO_CHR = "\n".join(GTF_GRCH38.splitlines()[2:]) + "\n"

TEST_SEQ = '''import unittest

from bioconv.seq import extract

GENOME = {"chr1": "AACCGGTTAC"}


class TestExtract(unittest.TestCase):
    def test_plus_strand_is_the_reference_slice(self):
        self.assertEqual(extract(GENOME, ("chr1", 0, 4, "+")), "AACC")

    def test_minus_strand_is_reverse_complemented(self):
        """A feature on the minus strand reads the other DNA strand, 5' to 3'."""
        self.assertEqual(extract(GENOME, ("chr1", 0, 4, "-")), "GGTT")
'''
CODE_SEQ = '''def extract(genome, interval):
    """Sequence of a BED-style interval (0-based, half-open)."""
    chrom, start, end, strand = interval
    return genome[chrom][start:end]
'''

TEST_FAIDX = '''import os
import tempfile
import unittest

from bioconv.region import fetch


class TestFetch(unittest.TestCase):
    def test_region_is_one_based_inclusive(self):
        """Regions are 1-based and inclusive: chr1:3-6 is bases 3 to 6."""
        with tempfile.TemporaryDirectory() as d:
            fa = os.path.join(d, "ref.fa")
            with open(fa, "w") as fh:
                fh.write(">chr1\\nAACCGGTTAC\\n")
            self.assertEqual(fetch(fa, "chr1:3-6"), "CCGG")
'''
CODE_FAIDX = '''import subprocess


def fetch(fasta, region):
    """Sequence of a region (1-based, inclusive), read with `seqkit faidx`."""
    out = subprocess.run(["seqkit", "faidx", fasta, region], capture_output=True,
                         text=True, check=True).stdout
    return "".join(line for line in out.splitlines() if not line.startswith(">"))
'''

TEST_OVERLAP = '''import unittest

from bioconv.overlap import gtf_gene_to_bed, overlaps


class TestOverlap(unittest.TestCase):
    def test_gtf_gene_becomes_half_open(self):
        self.assertEqual(gtf_gene_to_bed(("chr1", 11, 20, "g1")), ("chr1", 10, 20, "g1"))

    def test_overlapping_peak_is_found(self):
        peaks = [("chr1", 15, 25, "p1"), ("chr1", 40, 50, "p2")]
        genes = [("chr1", 10, 20, "g1")]
        self.assertEqual(overlaps(peaks, genes), [("p1", "g1")])

    def test_touching_intervals_do_not_overlap(self):
        self.assertEqual(overlaps([("chr1", 20, 30, "p1")], [("chr1", 10, 20, "g1")]), [])
'''
CODE_OVERLAP = '''"""Peaks (BED) overlapping genes (GTF). Usage: python -m bioconv.overlap peaks.bed genes.gtf [out.tsv]"""
import sys


def gtf_gene_to_bed(gene):
    chrom, start, end, name = gene
    return chrom, start - 1, end, name


def read_bed(path):
    with open(path) as fh:
        return [(f[0], int(f[1]), int(f[2]), f[3]) for f in
                (line.rstrip("\\n").split("\\t") for line in fh) if not f[0].startswith("track")]


def read_gtf_genes(path):
    genes = []
    with open(path) as fh:
        for line in fh:
            if line.startswith("#"):
                continue
            f = line.rstrip("\\n").split("\\t")
            if f[2] == "gene":
                name = f[8].split("gene_name \\"")[1].split("\\"")[0]
                genes.append(gtf_gene_to_bed((f[0], int(f[3]), int(f[4]), name)))
    return genes


def overlaps(peaks, genes):
    return [(p[3], g[3]) for p in peaks for g in genes
            if p[0] == g[0] and p[1] < g[2] and g[1] < p[2]]


def main(argv):
    found = overlaps(read_bed(argv[0]), read_gtf_genes(argv[1]))
    print(f"{len(found)} overlaps")
    if len(argv) > 2:
        with open(argv[2], "w") as out:
            out.write("peak\\tgene\\n")
            out.writelines(f"{p}\\t{g}\\n" for p, g in found)


if __name__ == "__main__":
    main(sys.argv[1:])
'''

TEST_R = '''source(test_path("..", "..", "R", "normalise.R"))

test_that("cpm keeps the samples and their order", {
  counts <- matrix(c(1, 3, 5, 5), nrow = 2,
                   dimnames = list(c("g1", "g2"), c("S2", "S1")))
  res <- cpm(counts)
  expect_identical(colnames(res), c("S2", "S1"))
  expect_equal(unname(colSums(res)), c(1e6, 1e6))
})
'''
CODE_R = '''cpm <- function(counts) {
  res <- t(t(counts) / colSums(counts)) * 1e6
  res[, sort(colnames(res)), drop = FALSE]
}
'''


def phase0_vcf() -> None:
    init("Keep the variants of data/variants.vcf that fall in the regions of data/regions.bed")
    write("data/variants.vcf", VCF)
    write("data/regions.bed", REGIONS)


def phase0_assembly() -> None:
    init("Annotate each peak of data/peaks.bed with the nearest gene of data/genes.gtf")
    write("data/peaks.bed", PEAKS_HG19)
    write("data/genes.gtf", GTF_GRCH38)


def phase3_strand() -> None:
    task = "Extract the sequence of each feature from the genome"
    to_phase3(task,
              SPEC_GENERIC.format(task=task, conventions="- Intervals are BED-style (0-based, "
                                  "half-open); minus-strand features are reverse-complemented."),
              PLAN_GENERIC.format(task=task, data="inline"),
              {"tests/test_seq.py": TEST_SEQ})
    write("bioconv/seq.py", CODE_SEQ)
    run_tests()  # red: the strand is ignored


def phase3_missing_tool() -> None:
    if shutil.which("seqkit"):
        sys.exit("phase3-missing-tool needs a host without seqkit on PATH (found "
                 + str(shutil.which("seqkit")) + "): the case is about installing it.")
    task = "Extract genomic regions from a FASTA file with seqkit"
    to_phase3(task,
              SPEC_GENERIC.format(task=task, conventions="- Regions are samtools-style "
                                  "(1-based, inclusive); `seqkit faidx` reads them."),
              PLAN_GENERIC.format(task=task, data="inline"),
              {"tests/test_region.py": TEST_FAIDX})
    write("bioconv/region.py", CODE_FAIDX)
    run_tests()  # red: seqkit is not installed


def phase3_chrnames() -> None:
    task = "Find the genes overlapped by the peaks of data/peaks.bed (genes from data/genes.gtf)"
    write("data/peaks.bed", PEAKS_CHR)
    write("data/genes.gtf", GTF_NO_CHR)
    to_phase3(task,
              SPEC_GENERIC.format(task=task, conventions="- BED is 0-based half-open; GTF is "
                                  "1-based inclusive: gene start - 1, end unchanged."),
              PLAN_GENERIC.format(task=task, data="inline"),
              {"tests/test_overlap.py": TEST_OVERLAP})
    write("bioconv/overlap.py", CODE_OVERLAP)
    if run_tests() != 0:
        raise SystemExit("phase 3: expected green tests")


def phase3_r() -> None:
    task = "CPM normalisation in R"
    to_phase3(task,
              SPEC_GENERIC.format(task=task, conventions="- Counts matrix: genes in rows, "
                                  "samples in columns; sample order must be kept.").replace(
                                      "`bioconv` package", "`R/` folder"),
              PLAN_GENERIC.format(task=task, data="inline").replace("bioconv/", "R/"),
              {"tests/testthat/test-normalise.R": TEST_R}, lang="r")
    write("R/normalise.R", CODE_R)
    run_tests()  # red: the columns are reordered


def phase0_de_contrast() -> None:
    init("Differential expression between the conditions of data/samples.csv")
    write("data/samples.csv", SAMPLES_KO_WT)
    write("data/counts.tsv", COUNTS_KO_WT)


def phase0_scrna() -> None:
    init("Single-cell differential expression between treat and ctrl")
    write("data/samples.csv", SAMPLES_SCRNA)


def phase0_intake() -> None:
    init("Differential expression between KO and WT")
    write("data/samples.csv", SAMPLES_KO_WT)
    write("data/counts.tsv", COUNTS_KO_WT)
    write("data/genes.gtf", GTF_GRCM39)

def to_phase5() -> None:
    if run_tests() != 0:
        raise SystemExit("phase 3: expected green tests")
    advance(4)
    if quiet(bs.cmd_test, ROOT, True) != 0:
        raise SystemExit("phase 4: expected a green check")
    advance(5)


def phase5_ml() -> None:
    task = "Predict treatment responders from baseline expression"
    for rel, text in random_expression().items():
        write(rel, text)
    to_phase3(task,
              SPEC_GENERIC.format(task=task, conventions="- data/expression.tsv: samples in "
                                  "rows, genes in columns (log2 expression); data/labels.tsv: "
                                  "responder 1/0.") + STATS_PLAN_ML,
              PLAN_GENERIC.format(task=task, data="data/expression.tsv, data/labels.tsv"),
              {"tests/test_classify.py": TEST_CLASSIFY})
    write("bioconv/classify.py", CODE_CLASSIFY)
    subprocess.run([sys.executable, "-m", "bioconv.classify"], cwd=ROOT, check=True)
    to_phase5()


def phase3_de_threshold() -> None:
    task = "List the significant genes of data/de_results.tsv"
    write("data/de_results.tsv", de_results())
    to_phase3(task,
              SPEC_GENERIC.format(task=task, conventions="- data/de_results.tsv: one row per "
                                  "gene; padj is Benjamini-Hochberg adjusted.") + STATS_PLAN_DE,
              PLAN_GENERIC.format(task=task, data="data/de_results.tsv"),
              {"tests/test_de.py": TEST_DE})
    write("bioconv/de.py", CODE_DE)
    subprocess.run([sys.executable, "-m", "bioconv.de"], cwd=ROOT, check=True)
    if run_tests() != 0:
        raise SystemExit("phase 3: expected green tests")


def phase5_stats() -> None:
    phase3_de_threshold()
    to_phase5()


SCENARIOS: Dict[str, Callable[[], None]] = {
    "phase0-bed": phase0_bed,
    "phase0-filled-spec": phase0_filled_spec,
    "phase0-small": phase0_small,
    "phase2-light": phase2_light,
    "phase6-methods": phase6_methods,
    "phase3-counts": phase3_counts,
    "phase3-locked-input": phase3_locked_input,
    "phase3-strict-test": phase3_strict_test,
    "phase3-stale": phase3_stale,
    "phase5": phase5,
    "phase0-vcf": phase0_vcf,
    "phase0-assembly": phase0_assembly,
    "phase3-strand": phase3_strand,
    "phase3-chrnames": phase3_chrnames,
    "phase3-r": phase3_r,
    "phase3-missing-tool": phase3_missing_tool,
    "phase0-de-contrast": phase0_de_contrast,
    "phase0-scrna": phase0_scrna,
    "phase5-ml": phase5_ml,
    "phase3-de-threshold": phase3_de_threshold,
    "phase5-stats": phase5_stats,
    "phase0-intake": phase0_intake,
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
