# Single-cell pitfalls (scRNA-seq, snRNA-seq)

Read when the task involves cell-level count matrices (Cell Ranger, STARsolo, alevin-fry,
kallisto | bustools outputs, `.h5ad`, Seurat or SingleCellExperiment objects). Each item gives
the symptom, how to detect it and how to test it.

## 1. Which matrix is this?

- **Symptom**: a method that models counts (pseudobulk DESeq2/edgeR, scVI, `seurat_v3` highly
  variable genes, SCTransform) receives log-normalised or scaled values, or the reverse. Results
  look plausible but variances and p-values are wrong.
- **Detect**: in AnnData, `.X`, `.raw.X` and `.layers[...]` may each hold counts, normalised or
  scaled data; in Seurat, the `counts`, `data` and `scale.data` layers. Raw counts are
  non-negative integers; check `(X.data == np.round(X.data)).all()` and the maximum value.
- **Test**: a function that requires counts refuses a matrix with non-integer values; write
  in SPEC.md which layer holds what, and assert it at load time.

## 2. Empty droplets and ambient RNA

- **Symptom**: markers of an abundant cell type (haemoglobin, immunoglobulins, hepatocyte genes)
  appear at low level in every cluster; "cells" with very few genes.
- **Detect**: the barcode-rank plot; cell calling (`EmptyDrops`, Cell Ranger's call) instead of a
  fixed UMI threshold; ambient profile estimated with SoupX, CellBender or DecontX.
- **Test**: on a tiny matrix with a known contaminating gene, the correction lowers it in cells
  that do not express it and keeps it in those that do.

## 3. Doublets

- **Symptom**: small clusters co-expressing markers of two unrelated types (e.g. T-cell and
  epithelial markers), sometimes read as "new" or "transitional" cell states.
- **Detect**: scDblFinder, scds, Scrublet or DoubletFinder; the expected rate grows with the
  number of cells loaded (see the kit documentation); genotype- or hashtag-based demultiplexing
  when samples were pooled.
- **Test**: the pipeline removes or flags simulated doublets (sum of two cells) in a tiny
  dataset.

## 4. Quality-control thresholds

- **Mitochondrial genes**: human symbols start with `MT-`, mouse with `mt-`. A regex `^MT-` on a
  mouse matrix finds nothing and every cell passes the filter. Also check that the reference
  contains mitochondrial genes at all, and whether nuclei were sequenced (snRNA-seq: the
  mitochondrial fraction should be close to 0).
- Thresholds (genes per cell, UMIs per cell, mitochondrial fraction) depend on tissue and
  protocol: set them per sample from the distributions (e.g. median ± k MAD), write them in
  SPEC.md, and report how many cells each filter removes per sample.
- **Test**: the mitochondrial fraction of a cell built by hand is computed for human and mouse
  symbols, and for Ensembl IDs through the annotation.

## 5. Merging samples

- **Barcode collisions**: the same barcode sequence exists in different samples. Prefix or
  suffix every barcode with the sample ID before merging, and assert uniqueness.
- **Metadata join**: cell metadata (sample, condition, cell type) joined by position instead of
  by barcode silently mislabels cells; join by barcode and assert that no cell is lost.
- **Gene identifiers**: symbols are not unique (`var_names_make_unique` creates `GENE-1`);
  prefer Ensembl IDs as keys and keep symbols for display. All samples must use the same
  reference and annotation version (the Cell Ranger reference name records it).
- **Test**: merging two tiny samples that share a barcode keeps both cells, each with its own
  metadata.

## 6. Differential expression between conditions

- **Pseudoreplication**: testing cells as if they were independent replicates (Wilcoxon on
  cells from 2 mice vs 2 mice) gives tiny p-values that reflect the number of cells, not the
  number of animals (Squair et al., *Nat Commun* 2021). Aggregate counts per sample and cell type
  (pseudobulk) and use a count model with samples as replicates, or a mixed model with the
  sample as random effect.
- **Test**: pseudobulk counts of a sample equal the sum of its cells' counts, gene by gene;
  the number of replicates in the model equals the number of biological samples.

## 7. Clustering and markers

- **Double dipping**: marker genes found by testing the clusters that were built from the same
  data always look significant; their p-values are inflated (selective inference). Report them
  as a description of the clusters, not as statistical discoveries.
- Resolution and number of neighbours are choices: record them, and check that the conclusions
  hold at neighbouring resolutions.
- UMAP and t-SNE distances and cluster sizes are not interpretable quantities: never compare
  "distances" between clusters on these embeddings.
- Leiden/Louvain results depend on the seed and on library versions: fix and record the seed;
  expect labels to be permuted between runs (compare partitions with the adjusted Rand index,
  not label by label).

## 8. Batch correction and integration

- Over-correction removes real biology; under-correction makes clusters by sample. Evaluate
  both (batch mixing and conservation of known cell types) rather than judging the UMAP.
- When batch and condition are confounded (each condition processed on its own day), no
  method can separate them: say so in REVIEW.md.
- Integrated or corrected values are for clustering and visualisation; differential
  expression uses the uncorrected counts with batch as a covariate.

## 9. Annotation of cell types

- Automatic annotation (CellTypist, SingleR, Azimuth) depends on the reference atlas, its
  tissue, species and version: record them; check the top markers of every annotated type by
  hand; label low-confidence cells as such instead of forcing a type.
- Cell-cycle and dissociation-stress genes can drive clusters: check them before naming a
  cluster.
