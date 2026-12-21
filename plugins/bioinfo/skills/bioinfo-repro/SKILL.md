---
name: bioinfo-repro
description: Phase 6 du mode bioinfo - rendre une analyse ou un pipeline bioinformatique reproductible et livrable, consigné dans .bioinfo/REPRO.md. Utiliser pour figer les environnements (uv.lock, conda/mamba, renv.lock), épingler les conteneurs, consigner versions, paramètres, graines et checksums, enregistrer la provenance (commit git dans les sorties), configurer pre-commit et la CI GitLab, et documenter la relance sur cluster Slurm.
---

# Reproductibilité et livraison

Critère : une collègue, dans un an, sur le cluster, peut relancer l'analyse à partir du dépôt git et obtenir les mêmes résultats (ou des résultats dont les écarts sont expliqués).

Les modèles cités sont dans le dossier `templates/` à la racine du plugin (`../../templates/` depuis le dossier de ce skill).

## Liste à traiter (et à cocher dans REPRO.md)

**Environnement**
- Python : `uv` avec `uv.lock` commité (ou `pixi.lock` / conda `environment.yml` avec versions épinglées). Pas de `pip install` non consigné.
- R : `renv` avec `renv.lock` commité ; version de R notée ; Bioconductor : version de release notée.
- Conteneurs : images épinglées par version **et** de préférence par digest (`@sha256:`), jamais `:latest`. Préférer les images BioContainers / Seqera Containers versionnées.
- Nextflow : version minimale dans `manifest.nextflowVersion`, profils (`slurm`, `apptainer`/`singularity`, `test`), `params` documentés dans `nextflow_schema.json`.

**Provenance**
- Chaque sortie importante porte ou accompagne : commit git du code (`git rev-parse HEAD`, et l'indication d'un dépôt modifié non commité), versions des outils (à la manière du `versions.yml` de nf-core), paramètres effectifs, date, graine.
- Checksums des entrées (md5/sha256) consignés ; références (FASTA, GTF) identifiées par version et checksum.
- Graines aléatoires fixées, consignées, et passées à chaque outil stochastique.

**Qualité automatisée**
- `pre-commit` installé (`pre-commit install`) avec la configuration fournie : ruff, format, mypy, tests rapides, blocage des gros fichiers et des secrets. Modèle : `templates/pre-commit-config.yaml` du plugin.
- CI (GitLab CI ou GitHub Actions selon l'hébergement du dépôt) : tests + lint + types à chaque push ; test de pipeline sur le jeu minuscule si les runners le permettent. Modèles : `templates/gitlab-ci.yml`, `templates/github-actions.yml`.
- `.gitignore` : données volumineuses, `work/`, `results/`, `.nextflow*`, environnements.

**Documentation**
- README : objectif, installation de l'environnement, commande exacte de relance (en local et via Slurm/sbatch), entrées attendues, sorties produites, durée et ressources indicatives, contact.
- `CHANGELOG` ou notes de version si l'outil est partagé ; licence.
- Pour un outil destiné aux collègues : installation en module (Lmod) ou conteneur, et un exemple minimal fonctionnel.

**Clôture**
- `ETAT check` vert, puis commit (le hook refuse sinon), puis `ETAT advance`.
- Proposer un tag git de version si c'est une livraison.
