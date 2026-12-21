---
name: bioinfo-pitfalls
description: Catalogue des erreurs silencieuses propres à la bioinformatique (coordonnées base 0/1, brin, versions d'assemblage et d'annotation, noms de chromosomes, identifiants, appariement des échantillons, comptages vs TPM, contrastes et sens des log2FC, tests multiples, effets batch, univers d'enrichissement, valeurs manquantes en métabolomique, intégration multi-omique, fuites en validation croisée, cluster Slurm). Utiliser au cadrage, pendant l'écriture de code d'analyse génomique ou transcriptomique, et lors de la revue scientifique.
---

# Pièges bioinformatiques

Ces erreurs ne font pas planter le code : elles changent le résultat. Pour chaque tâche, passer la liste, retenir les points pertinents dans SPEC.md (phase 0), en faire des tests (phase 2), et confirmer qu'ils sont traités dans REVIEW.md (phase 5). Le détail et les remèdes sont dans `references/catalogue.md` : le lire en entier lors du cadrage et de la revue.

## Liste de contrôle rapide

**Coordonnées et références**
- [ ] Base 0 demi-ouvert (BED, BAM interne, pysam, UCSC) vs base 1 inclusif (GFF/GTF, VCF, SAM texte, IGV, Ensembl) : conversion explicite à chaque frontière.
- [ ] Brin : coordonnées et séquences du brin − (reverse complement, ordre des exons, « start » = extrémité 3′ génomique).
- [ ] Même assemblage et même annotation partout (version exacte) ; nommage des chromosomes identique entre FASTA, GTF, BAM, VCF.
- [ ] Tri des chromosomes (`chr10` avant `chr2` en tri lexicographique) ; index et fichiers triés de façon cohérente.

**Échantillons et identifiants**
- [ ] Échantillons appariés et dans le même ordre entre samplesheet, matrice, métadonnées et blocs omiques.
- [ ] Identifiants uniques, versions de gènes cohérentes, gènes vs transcrits.
- [ ] Pas de passage par Excel (conversion de noms en dates, pertes de zéros, séparateurs décimaux).
- [ ] Appariement R1/R2, encodage qualité, librairie stranded ou non (vérifier, p. ex. type de librairie inféré par Salmon).

**Statistiques**
- [ ] Comptages bruts pour DESeq2/edgeR (pas TPM/FPKM/normalisés) ; pas de log avant un modèle de comptage.
- [ ] Formule de design et niveau de référence explicites ; sens du log2FC vérifié sur un gène connu.
- [ ] Réplicats biologiques réels (pas de pseudo-réplication) ; batch non confondu avec la condition.
- [ ] Correction pour tests multiples (padj, FDR) ; seuils fixés avant de regarder les résultats.
- [ ] Enrichissement : bon univers (gènes testés, pas le génome entier), biais de longueur, ontologie adaptée à la vigne.
- [ ] Graines aléatoires fixées et consignées.

**Métabolomique et intégration**
- [ ] Valeurs manquantes : MNAR (sous le seuil de détection) ≠ MCAR ; imputation justifiée.
- [ ] Transformation (log), centrage-réduction, normalisation par échantillon : ordre et justification.
- [ ] Intégration (mixOmics, DIABLO…) : mêmes échantillons dans le même ordre dans chaque bloc ; nombre de composantes et sélection de variables choisis par validation croisée sans fuite (prétraitement appris sur le pli d'entraînement uniquement).

**Calcul**
- [ ] Données d'entrée en lecture seule ; sorties dans un dossier dédié.
- [ ] Chemins absolus ou relatifs à la racine du projet ; `$TMPDIR` / scratch du cluster pour les fichiers temporaires.
- [ ] Ressources Slurm explicites ; un job tué par manque de mémoire peut laisser des fichiers partiels : écriture atomique (fichier temporaire puis renommage).
- [ ] Fichiers compressés lus comme tels ; fins de ligne Windows ; encodage.
