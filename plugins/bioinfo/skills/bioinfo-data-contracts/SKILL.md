---
name: bioinfo-data-contracts
description: Valider les données aux frontières d'un script ou pipeline bioinformatique et faire échouer bruyamment le code sur toute anomalie. Utiliser pour écrire des schémas de samplesheets, matrices de comptage, tables de métadonnées, GTF/BED/VCF, avec pandera ou pydantic en Python et des vérifications stopifnot ou checkmate en R, et pour poser des invariants (échantillons appariés, comptages entiers positifs, jointures sans perte).
---

# Contrats de données

Un script bioinfo doit **refuser** des données incohérentes plutôt que produire un résultat. Valider à chaque frontière : lecture des entrées, entre deux étapes, avant l'écriture des sorties.

## Ce qu'il faut toujours vérifier

- **Échantillons** : mêmes identifiants, même ordre, entre samplesheet, matrice, métadonnées et blocs omiques (RNA-seq ↔ métabolomique). Vérifier l'égalité des ensembles **et** de l'ordre ; réordonner explicitement, jamais implicitement.
- **Identifiants** : uniques, sans espaces finaux, format attendu (regex), versions cohérentes (avec/sans suffixe `.1`).
- **Valeurs** : comptages bruts entiers ≥ 0 (pas de TPM donné à DESeq2), pas de NA inattendus, plages plausibles, unités.
- **Jointures et filtres** : nombre de lignes avant/après, logué ; une jointure qui perd des lignes doit être voulue et justifiée.
- **Fichiers** : existence, non-vides, compression attendue, en-têtes, nommage des chromosomes compatible avec la référence.

## Python

```python
import pandera.pandas as pa  # pandera >= 0.24 ; sinon `import pandera as pa`
from pydantic import BaseModel, field_validator
from pathlib import Path

class Sample(BaseModel):
    sample: str
    condition: str
    replicate: int
    fastq_1: Path
    fastq_2: Path | None = None

    @field_validator("fastq_1", "fastq_2")
    @classmethod
    def existe(cls, p: Path | None) -> Path | None:
        if p is not None and not p.is_file():
            raise ValueError(f"fichier introuvable : {p}")
        return p

counts_schema = pa.DataFrameSchema(
    columns={r".+": pa.Column(int, pa.Check.ge(0), regex=True)},
    index=pa.Index(str, unique=True, name="gene_id"),
    strict=False,
    coerce=False,
)

def check_alignment(counts, samples: list[Sample]) -> None:
    attendus = [s.sample for s in samples]
    if list(counts.columns) != attendus:
        manquants = set(attendus) - set(counts.columns)
        en_trop = set(counts.columns) - set(attendus)
        raise ValueError(f"échantillons non alignés ; manquants={manquants}, en trop={en_trop}, "
                         "ou ordre différent")

def merge_strict(left, right, on, how="inner"):
    out = left.merge(right, on=on, how=how, validate="one_to_one", indicator=True)
    perdus = len(left) - (out["_merge"] != "right_only").sum()
    if perdus:
        raise ValueError(f"jointure : {perdus} lignes de gauche perdues sur {on}")
    return out.drop(columns="_merge")
```

Vérifier la version de pandera installée avant d'écrire l'import (l'API a évolué) : `python -c "import pandera; print(pandera.__version__)"`.

## R

```r
check_counts <- function(counts, coldata) {
  stopifnot(
    "matrice non numérique" = is.numeric(counts),
    "comptages négatifs" = all(counts >= 0, na.rm = TRUE),
    "NA dans les comptages" = !anyNA(counts),
    "comptages non entiers (TPM ?)" = all(counts == round(counts)),
    "gènes dupliqués" = !anyDuplicated(rownames(counts)),
    "échantillons non alignés" = identical(colnames(counts), rownames(coldata))
  )
  invisible(counts)
}
```

`checkmate` (`assert_data_frame`, `assert_names`, `assert_integerish`) donne des messages plus riches si le paquet est disponible.

## Nextflow

Valider la samplesheet avec `nf-schema` (`samplesheetToList` + `assets/schema_input.json`) : colonnes obligatoires, motifs des chemins, unicité des échantillons. Valider les `params` avec `nextflow_schema.json`.

## Style

- Erreurs explicites avec le contexte utile (quel échantillon, quelle ligne, quel fichier).
- Pas de `except Exception: pass`, pas de `na.rm = TRUE` qui masque un problème non compris, pas de `fillna(0)` sans justification écrite.
- Journaliser les tailles à chaque étape (nombre de gènes après filtre, d'échantillons, de variants).
