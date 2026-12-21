# Catalogue détaillé des pièges

Pour chaque piège : symptôme, comment le détecter, comment le tester.

## 1. Coordonnées

| Format / outil | Système | Exemple : 10 premières bases de chr1 |
|---|---|---|
| BED, bedGraph, narrowPeak, UCSC (interne), pysam, BAM binaire, Python slicing | base 0, demi-ouvert `[start, end)` | `chr1 0 10` |
| GFF3/GTF, VCF, SAM texte, Ensembl, IGV, région samtools `chr1:1-10` | base 1, inclusif `[start, end]` | `chr1 1 10` |

- Conversion BED → GFF : `start + 1`, `end` inchangé. GFF → BED : `start - 1`, `end` inchangé.
- Longueur : BED `end - start` ; GFF `end - start + 1`.
- Test indispensable : un intervalle commençant à la première base du chromosome, un intervalle de longueur 1, un aller-retour par propriétés.
- Variants : représentation des indels (base d'ancrage du VCF), normalisation (`bcftools norm -f ref.fa -m -any`) avant toute comparaison.

## 2. Brin

- Sur le brin −, le début biologique (TSS, codon start) est la coordonnée génomique la plus **grande**. Promoteur = amont de `end`, pas de `start`.
- Séquence : reverse complement ; ordre des exons inversé pour reconstituer le transcrit.
- Librairies RNA-seq stranded : `fr-firststrand` (dUTP, la plupart des kits actuels) vs `fr-secondstrand` ; un mauvais paramètre de comptage (`-s 1` vs `-s 2` dans featureCounts, `--stranded` dans HTSeq) divise les comptages ou compte l'antisens. Vérifier avec l'inférence de Salmon (`lib_format_counts.json`) ou RSeQC `infer_experiment.py`.
- Test : un gène sur le brin − dans les données de référence, avec la valeur attendue calculée à la main.

## 3. Références et versions

- Vigne : plusieurs assemblages (PN40024 12X.v0, 12X.v2, T2T…) et plusieurs annotations (VCost.v3, versions ultérieures…), avec des systèmes d'identifiants différents. Les tables de correspondance ne sont pas bijectives. Toujours écrire la version exacte et la source dans SPEC.md ; ne jamais mélanger.
- Nommage : `chr1`/`1`/`chr01`/`Chr1` ; les outils ne préviennent pas toujours (intersection vide = résultat « valide » de zéro ligne). Test : vérifier l'intersection non vide des noms de séquences entre FASTA, GTF, BAM, VCF.
- Séquences non placées (`chrUn`, `random`), organellaires (`chrM`, `chrC` chloroplaste chez les plantes) : décision explicite d'inclusion.
- Index construits sur une autre version du FASTA : vérifier les checksums.

## 4. Échantillons, identifiants, fichiers

- Ordre des colonnes d'une matrice ≠ ordre de la samplesheet : DESeq2 en R n'aligne PAS par nom ; `DESeqDataSetFromMatrix` suppose que `colnames(counts)` correspond aux lignes de `colData`. Toujours `stopifnot(identical(colnames(counts), rownames(coldata)))`.
- Excel convertit certains identifiants en dates ou en nombres (zéros initiaux perdus, notation scientifique) et peut changer le séparateur décimal (virgule en locale française). Ne jamais faire transiter des tables par Excel ; lire les CSV en spécifiant `sep`, `decimal`, `dtype`.
- Noms d'échantillons avec espaces finaux, tirets vs underscores, casse.
- R1/R2 : appariement par nom, pas par ordre de `ls`. Vérifier le même nombre de lectures et les mêmes identifiants de lecture.
- Qualité Phred+33 (actuel) vs Phred+64 (anciennes données Illumina).
- Duplicats d'ID de gènes après suppression de la version (`.1`, `.2`).

## 5. RNA-seq différentiel

- DESeq2/edgeR/limma-voom attendent des **comptages bruts**. Avec Salmon/kallisto : passer par tximport (R) ou l'équivalent, pas par les TPM arrondis.
- Filtrage d'expression faible : avant le modèle, critère indépendant de la condition (p. ex. au moins N comptages dans au moins k échantillons, k = taille du plus petit groupe).
- `design = ~ batch + condition` : la variable d'intérêt en dernier ; `relevel` explicite du niveau de référence. Le log2FC est condition / référence : le vérifier sur un gène dont le sens est connu (contrôle positif, p. ex. gènes PR induits par l'infection au mildiou).
- `lfcShrink` pour classer ou visualiser ; le choix de l'estimateur (apeglm, ashr, normal) et du coefficient doit correspondre au contraste.
- padj NA dans DESeq2 : filtrage indépendant ou outliers de Cook, pas des « non significatifs » à remplacer par 1 sans réflexion.
- Batch confondu avec la condition : non corrigeable statistiquement ; le signaler.
- Pseudo-réplication : plusieurs puits ou feuilles d'une même plante ≠ réplicats biologiques indépendants.

## 6. Enrichissement

- Univers = gènes réellement testés (après filtrage), pas le génome entier : sinon enrichissement gonflé.
- Biais de longueur des transcrits en RNA-seq (goseq le corrige).
- Annotations GO/KEGG de la vigne : souvent par homologie, couverture partielle ; indiquer la source et la version.
- ORA vs GSEA : ORA dépend du seuil choisi ; GSEA utilise le classement complet (statistique signée de préférence).

## 7. Métabolomique et intégration multi-omique

- Valeurs manquantes : souvent sous la limite de détection (MNAR) → imputation par une petite valeur (demi-minimum, QRILC) plutôt que par la moyenne ou le kNN, qui suppose MCAR. Justifier.
- Ordre des étapes : filtrage → imputation → normalisation (somme, PQN, standard interne) → transformation log → centrage-réduction. Documenter.
- Dérive analytique et ordre d'injection : vérifier les QC poolés.
- Intégration (mixOmics `block.splsda` / DIABLO, MOFA…) : mêmes échantillons dans le même ordre dans chaque bloc ; nombre de composantes et `keepX` réglés par validation croisée répétée ; prétraitements (sélection de variables, imputation, mise à l'échelle) appris **dans** chaque pli, sinon fuite d'information et performances surestimées.
- Petits effectifs : les performances de classification sont instables ; rapporter la variabilité entre répétitions.

## 8. Calcul et cluster

- Jamais d'écriture dans les données brutes ; mettre les dossiers d'entrée en lecture seule si possible (`chmod -R a-w`).
- Écriture atomique (temporaire + `mv`) pour éviter les fichiers partiels après un job tué (OOM, limite de temps Slurm) qui seraient repris comme complets par un `-resume` ou un `if exists`.
- `set -euo pipefail` dans tout script Bash ; sinon une erreur au milieu d'un pipe passe inaperçue (`zcat f.gz | head` fait sortir zcat en erreur : traiter ce cas).
- Tri : `LC_ALL=C sort` pour un comportement reproductible ; `sort -k1,1 -k2,2n` pour les BED.
- Virgule flottante : comparer avec tolérance, et documenter la tolérance.
- Parallélisme : résultats indépendants de l'ordre d'exécution et du nombre de threads (graines par tâche).
- Nextflow : `-resume` réutilise le cache selon les entrées et le script ; un changement dans un fichier lu sans être déclaré en entrée n'invalide pas le cache.
