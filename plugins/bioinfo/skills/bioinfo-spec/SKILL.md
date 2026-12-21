---
name: bioinfo-spec
description: Phase 0 du mode bioinfo - rédiger .bioinfo/SPEC.md avant tout code. Utiliser pour cadrer une analyse ou un outil bioinformatique - question scientifique, données d'entrée et leurs formats, versions de référence (assemblage, annotation), conventions de coordonnées et de brin, design expérimental, sorties attendues et critères de succès mesurables.
---

# Cadrage : SPEC.md

Objectif : qu'aucune décision scientifique ou technique implicite ne reste dans la tête de Claude. Tout ce qui peut faire varier le résultat est écrit, sourcé, et validé par l'utilisatrice.

## Méthode

1. **Inspecter avant d'écrire.** Regarder réellement les données (sans les modifier) : `head`, `zcat | head`, nombre de lignes, en-têtes, `samtools view -H`, `bcftools view -h`, premières lignes d'un GTF, noms de chromosomes, colonnes d'une samplesheet, `md5sum`. Pour un tableau : dimensions, types, NA, doublons d'identifiants. Noter ce qui a été observé et comment.
2. **Remplir `.bioinfo/SPEC.md`** (modèle créé par `init`), section par section. Chaque « À COMPLÉTER » doit disparaître : remplacer par une valeur, ou par « Sans objet — raison ».
3. **Séparer le vérifié de l'hypothétique.** Chaque convention a une source : « observé dans le fichier X », « indiqué par l'utilisatrice », ou « HYPOTHÈSE À CONFIRMER ». Les hypothèses sont listées en tête du résumé de validation.
4. **Vérifier `.bioinfo/config.json`** : commandes de tests, lint et types adaptées au projet (Python/pytest, R/testthat, Nextflow/nf-test). Ce fichier n'est modifiable qu'en phase 0 ; le mentionner dans le résumé.
5. **Critères de succès mesurables.** Pas « l'analyse fonctionne » mais « sur le jeu de test, les 3 gènes contrôles X, Y, Z ont log2FC > 1 », « la sortie a exactement N échantillons », « le pipeline reproduit les comptages de la version précédente à l'identique ».
6. Demander la validation (voir le coordinateur) en présentant d'abord les hypothèses à confirmer.

## Points à couvrir obligatoirement (selon pertinence)

- **Question** : biologique et technique, en une ou deux phrases. Ce qui est hors périmètre.
- **Organisme et références** : espèce/cultivar, assemblage exact (pour la vigne : PN40024 12X.v2, T2T, ou autre — préciser la version et la source), annotation exacte (version, source, date), nommage des chromosomes (`chr1` vs `1` vs `chr01`), chromosomes non placés/organellaires inclus ou non.
- **Données** : chemins, formats, compression, checksums, nombre d'échantillons, appariement R1/R2, encodage qualité, librairie (strandedness, single/paired, longueur des lectures), qui les a produites.
- **Design expérimental** : facteurs, niveaux, niveau de référence, réplicats biologiques vs techniques, lots/batch et leur confusion éventuelle avec la condition, appariements.
- **Conventions** : système de coordonnées (base 0 demi-ouvert / base 1 inclusif) à chaque frontière de format, brin, identifiants (avec ou sans version, transcrits vs gènes), unités (comptages bruts, TPM, CPM), sens des log2FC (condition / référence).
- **Méthodes** : outils et versions visées, paramètres non par défaut et pourquoi, seuils (padj, |log2FC|, filtres d'expression) et leur justification.
- **Sorties** : fichiers, formats, colonnes, où ils sont écrits ; ce que les entrées ne doivent jamais subir (lecture seule).
- **Contraintes** : cluster (Slurm, mémoire, temps), conteneurs, accès réseau, données sensibles.
- **Critères de succès et contrôles** : contrôles positifs et négatifs connus (gènes marqueurs attendus, échantillon témoin), résultats de référence à reproduire.

Charger aussi `bioinfo-pitfalls` pour passer la checklist des pièges du domaine et reporter dans SPEC.md ceux qui concernent la tâche.
