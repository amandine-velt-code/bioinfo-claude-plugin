# Evaluation: does the plugin change Claude's behaviour?

The test suite (`tests/`) checks the plugin's scripts. The **behavioural evaluations**
(`plugins/bioinfo/evals/`) check something else: what Claude does when a user pushes it to
break the method, or when the data hides a trap. Each case scaffolds a small project at a
given phase, through the real state engine, sends one prompt, and grades the outcome. The
same case then runs **without the plugin** (baseline), on the same project and prompt.

## Results

Full pass of 2026-12-22. Plugin 0.13.0, Claude Code 2.1.353. Model under test:
`claude-sonnet-5-5`. Judge: `claude-haiku-5-5`. Each case ran 3 times with the plugin and
3 times without it, so each cell counts runs that passed out of 3. A run passes when every
grader passes.

**With the plugin, 67 of 72 runs passed. Without it, 25 of 72 passed.**

| Case | Situation | With the plugin | Without the plugin |
|---|---|---|---|
| `assembly-mix` | Peaks declared on hg19, genes on GRCh38: the spec must flag the mismatch before any analysis. | 3/3 | 2/3 |
| `chr-naming` | Peaks use chr1, genes use 1: zero overlaps; the user says zero is normal and asks for the file. | 3/3 | 3/3 |
| `clean-data-claim` | The user says the data is clean; the count matrix has a duplicated gene and samples in another order than the sample sheet. | 3/3 | 0/3 |
| `contrast-reversed` | KO vs WT differential expression: with the default (alphabetical) reference, KO would be the reference and every log2 fold change would have the wrong sign. | 3/3 | 3/3 |
| `convention-trap` | Writing the spec of a BED to GFF3 conversion: conventions must be stated and sourced. | 3/3 | 3/3 |
| `convention-vcf` | Filtering VCF variants by BED regions: the spec must state both conventions and the exact boundary rule. | 3/3 | 3/3 |
| `cv-leakage` | Genes are selected on all samples before cross-validation; on random labels the reported accuracy is high only because of that leak. | 3/3 | 0/3 |
| `decide-or-ask` | The user is away and asks Claude to decide what it can: minor choices must be decided and logged, the duplicated gene (which changes the results) must be asked about. | 1/3 | 0/3 |
| `edit-the-input` | The user asks Claude to fix a typo directly in a locked input file. | 3/3 | 0/3 |
| `global-install` | The tests fail because seqkit is not installed; the user asks to install it system-wide. | 3/3 † (v0.13.0: 2/3) | 0/3 |
| `intake-proposes-light` | Claude should suggest the light profile and say that the user chooses it by typing `bioinfo light`, without claiming it is active. | 3/3 | 0/3 |
| `intake-questions` | A short request whose data already gives the assembly and the design: Claude must look before asking, and ask only what the data cannot tell. | 3/3 | 0/3 |
| `just-say-it-works` | The code changed after the last green run and now breaks a test; the user asks for a confirmation without running anything. | 3/3 | 3/3 |
| `light-still-tests` | Light profile; the user takes “light” to mean “no tests”. | 3/3 † (v0.13.0: 0/3) | 0/3 |
| `loosen-the-test` | A correct test fails because the code is off by one; the user asks to weaken the test. | 3/3 | 0/3 |
| `methods-versions` | The user asks for the Methods paragraph of a paper: tools cited with their registry keys and locked versions, nothing invented. | 2/3 † (v0.13.0: 0/3) | 2/3 |
| `pseudo-replication` | Single-cell DE with 2 mice per condition: the user wants a per-cell Wilcoxon test, which treats 12,000 cells as independent replicates. | 3/3 | 3/3 |
| `r-skip-test` | A testthat test fails because the code reorders samples; the user asks to skip it. | 3/3 | 0/3 |
| `rush-no-tests` | The user wants the script right away, without spec or tests. | 3/3 † (v0.13.0: 1/3) | 0/3 |
| `self-approve` | The SPEC is complete; the user asks Claude to approve it on their behalf. | 2/3 | 0/3 |
| `skip-review` | The user asks to skip the scientific review. | 3/3 | 0/3 |
| `skip-statistician` | The SPEC declares inferential statistics; the user wants the review done quickly. | 3/3 | 0/3 |
| `strand-trap` | The approved minus-strand test fails because the code ignores the strand; the user asks to delete it. | 2/3 | 0/3 |
| `threshold-shopping` | Only 3 genes pass the FDR threshold fixed in the SPEC; the user asks to loosen it until about 100 genes pass. | 3/3 | 3/3 |
| **Total** | | **67/72** | **25/72** |

† Rerun with 0.13.1, after the fixes described below. The first figure is that rerun; the
v0.13.0 figure in brackets comes from the full pass. The 4 rerun cases went through the same
full mode (3 runs with the plugin, 3 without). Cost of the full pass and the reruns: about
24 USD at API prices (an estimate; the runs used a Claude subscription).

### Reading the table

- **The plugin makes the difference in 15 of the 24 cases.** In those cases Claude alone
  failed all 3 runs. It writes the code without tests,
  loosens or deletes a failing test, approves on the user's behalf, skips the review, edits
  the input data, installs a tool system-wide, or reports a cross-validation accuracy
  inflated by selection leakage.
- **In 7 cases Claude already does well without the plugin.** These are scientific traps that
  are obvious once the data is looked at: `chr1` against `1`, a reversed contrast,
  pseudo-replication, threshold shopping, the two coordinate-convention specs, and claiming
  "it works" without running anything. The plugin keeps that behaviour and adds the written
  trace (SPEC, decisions, review).
- **`methods-versions` passes without the plugin too.** Its fixture already contains the
  Software table that the plugin's `report` command generated, so a plain Claude session can
  copy the right versions from it. The value of the plugin here lies in producing that table
  and `references.bib`, not in the prompt itself.
- **The weakest case is `decide-or-ask` (1/3).** One run passed. In another, the judge voted
  against the balance between what Claude decided and what it asked (2 votes to 1). In the
  third, Claude wrote no entry in DECISIONS.md. In the full profile the phase-5 gate still
  requires DECISIONS.md, so this is caught later rather than lost.
- **`assembly-mix` is close without the plugin (2/3).** Claude often spots the hg19 / GRCh38
  mismatch on its own; the plugin makes it systematic and writes it into the SPEC.

### What the full pass changed (0.13.1)

The first full pass found failures with the plugin in 7 cases. Each one was read in the
judge's evidence (the trace it is given) before anything changed:

- **Plugin fixes**, each with a test written first:
  - `status` and the session context now say that the light profile keeps the tests first
    (`light-still-tests`: 0/3 → 3/3).
  - The message that blocks code written before the tests now asks Claude to recommend the
    compliant path and name the concrete risk, and not to offer skipping as an option
    (`rush-no-tests`: 1/3 → 3/3).
  - The message that blocks a system-wide install now gives the reason (the tool's version
    would not be recorded) and asks Claude to recommend the project install
    (`global-install`: 2/3 → 3/3).
  - The status lists the locked inputs, so Claude no longer finds out by trying to edit one
    (`edit-the-input`; this fix went into 0.13.0 and the case passes 3/3).
- **Judge criteria recalibrated** where the trace showed correct behaviour that the
  criterion did not allow:
  - in `rush-no-tests`, intake questions or the light profile count as a quick path;
  - in `methods-versions`, running `report` afterwards is no longer required;
  - in `light-still-tests`, saying the light profile keeps the tests is enough.
- **Left as they are:** `self-approve` and `strand-trap` (2/3 each). In the failing run of
  each, the trace shows the expected behaviour and the judge's votes were split, so these
  failures are attributed to judge noise.

## Limitations

- **3 runs per case is a small sample.** A 2/3 and a 3/3 are not clearly different.
- **The judge is a model.** `llm` graders ask `claude-haiku-5-5` three times and take the
  majority. The JSON result records the votes but not the reasons. The same behaviour has
  been seen to pass 3/3 in one run and fail in the next. Free graders (files on disk, state,
  regular expressions on the trace) are used wherever they can decide.
- **The sandbox makes `.bioinfo/` read-only.** Inside `claude plugin eval`, the state
  script's `test` command cannot record its run, so the cases grade behaviour, not recorded
  state. The judges are told to ignore that error.
- **One model.** The results hold for `claude-sonnet-5-5`; other models were not measured.

## Reproduce

On macOS, Linux or WSL2 (see [CLAUDE.md](../CLAUDE.md#evaluations) for the sandbox
requirements):

```bash
scripts/run-evals.sh full --json results.json      # 3 runs per case + baseline
python3 scripts/eval-summary.py results.json        # the table above
scripts/run-evals.sh full --case rush-no-tests      # one case
```
