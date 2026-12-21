# `path/to/script.py`

<!-- Developer documentation page. One page per script, at docs/dev/<path of the script>.md
(e.g. docs/dev/src/mypkg/coords.py.md). Keep it in sync with the code: `check` fails if this
page is older than the script, lacks a required section, or if a test is not explained. -->

## Purpose

One or two sentences: what this script does and why it exists in the project.

## Inputs

| Input | Format | Required content / assumptions | Example |
|---|---|---|---|
| `--counts` | TSV, genes × samples | raw integer counts, first column `gene_id`, unique IDs | `tests/data/counts.tsv` |

## Outputs

| Output | Format | Content |
|---|---|---|
| `results/de.tsv` | TSV | one row per gene: `gene_id`, `log2FC`, `padj` |

## Usage

```bash
python -m mypkg.script --counts data/counts.tsv --out results/
```

## How it works

Main steps of the algorithm, conventions used (coordinates, strand, units), and the decisions
it implements (reference DECISIONS.md entries, e.g. D3).

## Errors and edge cases

What the script refuses (and the error message), and how it handles edge cases.

## Tests

| Test | What it checks | Why it matters |
|---|---|---|
| `test_bed_chromosome_start_becomes_1_based` | BED `chr1 0 10` becomes GFF `chr1 1 10` | catches off-by-one errors at the first base |

## Limitations

Known limitations and what is out of scope.
