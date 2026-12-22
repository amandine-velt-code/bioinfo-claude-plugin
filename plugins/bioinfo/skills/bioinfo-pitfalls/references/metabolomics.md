# Metabolomics pitfalls (LC-MS, GC-MS, NMR)

Read when the task involves a feature table (samples × features or metabolites) from MS or
NMR, its preprocessing, statistics, annotation or pathway analysis. Each item gives the
symptom, how to detect it and how to test it.

## 1. Zeros and missing values

- Preprocessing tools write `0`, `NA` or an empty cell for "not detected": decide what each
  means before any transformation; `log(0)` gives `-Inf`, which some functions drop silently.
- Values below the detection limit are missing **not at random** (MNAR): imputing them with
  the feature mean or with kNN pulls them up and erases real differences. Left-censored
  imputation (half of the feature minimum, or a draw below the limit of detection) suits
  MNAR; kNN or random forest suits values missing at random. Record the choice and its
  justification in DECISIONS.md.
- Filter features on their missing fraction **within each group** (a metabolite absent from
  one condition and present in the other is a result, not noise), then impute.
- **Test**: a feature present in one group and absent in the other keeps its difference after
  filtering and imputation; the number of imputed values per feature is reported.

## 2. Blanks, QC samples and drift

- Features found in blank (extraction or solvent) samples at intensities comparable to the
  samples are contaminants: remove them with an explicit rule (e.g. sample/blank ratio).
- Pooled QC samples injected regularly measure the analytical drift; correct the drift along
  the injection order (QC-based LOESS, QC-RLSC) **before** the other normalisations, and
  filter features with a high coefficient of variation in the QCs (a threshold of 20–30 % is
  common; record the one used).
- If the injection order follows the experimental groups (all controls first), drift and
  biology are confounded and no correction can separate them: check the run order and say so
  in REVIEW.md.
- **Test**: on a tiny table with a linear drift of known slope in the QCs, the corrected QC
  values are flat.

## 3. Normalisation, transformation and scaling

- Sample-level normalisation answers different problems: total ion current, probabilistic
  quotient normalisation (PQN, robust to a few large changes), internal standards, or a
  biological measure (creatinine, osmolality or specific gravity for urine; tissue weight;
  cell count). Choose from the sample type and record it.
- Usual order: filtering (blanks, missing fraction) → imputation → drift correction → sample
  normalisation → transformation (log or generalised log) → scaling. Changing the order changes
  the result: record the one used.
- Scaling (autoscaling, Pareto, range) decides which features dominate a PCA or a PLS-DA:
  report it with every multivariate figure.
- **Test**: the order of the steps is asserted in the pipeline; PQN on a table where one
  sample is a dilution of another gives identical normalised profiles.

## 4. Features are not metabolites

- One metabolite produces several features (isotopes, adducts such as [M+H]+, [M+Na]+,
  in-source fragments, dimers), and one feature can match several metabolites (isomers).
  Group features (CAMERA, MS-DIAL, xMSannotator…) before counting "metabolites".
- Report the identification level of every annotated metabolite (Metabolomics Standards
  Initiative: level 1 confirmed with a standard, 2 putative by spectral match, 3 compound
  class, 4 unknown) and the m/z tolerance (ppm) and retention-time window used.
- **Test**: two features with the m/z of the [M+H]+ and [M+Na]+ adducts of the same compound and
  the same retention time are grouped as one compound.

## 5. Multivariate models

- PLS-DA separates any two groups on noise when there are more features than samples. Validate
  with cross-validation (Q², balanced error rate) **and** a permutation test of the class
  labels; report both.
- Any feature selection, scaling learned from the data or imputation must be fitted inside
  each cross-validation fold, never on the whole dataset first (leakage).
- VIP > 1 is a convention, not a significance test: confirm selected features with univariate
  tests corrected for multiple testing, or present them as exploratory.
- **Test**: with permuted labels, the cross-validated performance falls to chance level.

## 6. Pathway and enrichment analysis

- The universe is the set of metabolites that were detected **and** annotated, not the whole
  database: using the whole database inflates enrichment.
- Identifier mapping (names → HMDB, KEGG, ChEBI, PubChem) loses or merges compounds: report how
  many identifiers were mapped and how many were lost.
- Pathway databases differ in coverage and organism specificity: record the database and its
  version.

## 7. NMR specifics

- Spectra need a chemical-shift reference (TSP or DSS at 0 ppm), phase and baseline correction,
  alignment, and exclusion of the water (and urea, in urine) regions before binning; the bin
  width and the excluded regions are choices to record.
- Peak overlap: one bin can hold several metabolites; prefer fitted or targeted quantification
  when a claim concerns one metabolite.
