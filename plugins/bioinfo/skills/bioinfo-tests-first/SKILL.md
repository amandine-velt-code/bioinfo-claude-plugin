---
name: bioinfo-tests-first
description: Phase 2 du mode bioinfo - écrire les tests avant le code (TDD adapté à la bioinformatique). Utiliser pour concevoir des données de référence minuscules dont la réponse est connue à la main, des tests unitaires pytest ou testthat, des invariants, des tests par propriétés (hypothesis), des tests de non-régression et des tests de pipeline nf-test, puis constater l'échec (RED) avant toute implémentation.
---

# Tests d'abord

Règle de fer : **le code de production n'existe que pour faire passer un test validé que l'on a vu échouer.** Un test qu'on n'a jamais vu échouer ne prouve rien.

## Cycle

1. Pour chaque étape du PLAN, écrire le ou les tests correspondants (seuls les fichiers de test et les données de test sont autorisés en phase 2 ; le hook bloque le reste).
2. Lancer `ETAT test`. Il doit échouer **pour la bonne raison** : fonction absente, résultat différent de l'attendu. Une erreur de syntaxe, un import cassé dans le test lui-même, un outil manquant ne sont pas un RED valable : corriger et relancer.
3. Présenter les tests à l'utilisatrice : ce que chacun vérifie en une ligne, les valeurs attendues et **comment elles ont été calculées** (à la main, par un outil de référence, par la littérature). Demander « validé ».
4. En phase 3 : écrire le code **minimal** pour passer au vert, une étape à la fois. Refactoriser seulement quand tout est vert.

## Données de référence (le cœur du dispositif)

- **Minuscules et calculables à la main** : 3 gènes × 4 échantillons, 10 lectures, un VCF de 5 variants, un GTF de 2 gènes dont un sur le brin −. Placer dans `tests/data/`.
- **Construites pour piéger** : un gène sur le brin −, un intervalle en début de chromosome (coordonnée 0/1), un identifiant dupliqué, une valeur manquante, un échantillon dans un ordre différent entre la samplesheet et la matrice, un chromosome `chr10` (tri lexicographique), un fichier compressé, des fins de ligne Windows.
- **Valeur attendue indépendante du code** : calculée à la main ou par un outil de référence (samtools, bedtools, DESeq2 R officiel), jamais en exécutant le code testé puis en copiant sa sortie.
- Petits extraits de vraies données acceptables (quelques Ko), avec leur provenance dans un `tests/data/README.md`.

## Types de tests à combiner

| Type | Pour quoi | Outil |
|---|---|---|
| Exemple | Entrée minuscule → sortie exacte connue | pytest, testthat |
| Invariant | Propriété toujours vraie : comptages ≥ 0, mêmes échantillons en entrée et sortie, somme conservée, pas de doublon d'ID | assertions dans les tests et dans le code (`bioinfo-data-contracts`) |
| Propriété | Sur des milliers d'entrées générées : aller-retour BED↔GFF, idempotence d'une normalisation, ordre des échantillons sans effet | `hypothesis` (Python) |
| Erreur | Entrée invalide → erreur explicite et message clair, pas un résultat silencieux | `pytest.raises`, `expect_error` |
| Non-régression | Sortie d'un petit run comparée à une référence figée (md5 ou tolérance numérique) | pytest + fichier attendu, `nf-test` snapshots |
| Pipeline | Le workflow complet tourne sur le jeu minuscule et produit les fichiers attendus | `nf-test` (profil test, conteneurs) |

## Exemples

```python
# tests/test_coords.py
import pytest
from hypothesis import given, strategies as st
from monpaquet.coords import bed_to_gff, gff_to_bed

def test_bed_debut_chromosome_devient_base1():
    # BED chr1 0 10 = 10 premières bases ; en GFF : start=1, end=10
    assert bed_to_gff(("chr1", 0, 10)) == ("chr1", 1, 10)

@given(start=st.integers(0, 10**9), length=st.integers(1, 10**6))
def test_aller_retour_bed_gff(start, length):
    iv = ("chr1", start, start + length)
    assert gff_to_bed(bed_to_gff(iv)) == iv

def test_intervalle_vide_refuse():
    with pytest.raises(ValueError, match="vide"):
        bed_to_gff(("chr1", 5, 5))
```

```r
# tests/testthat/test-normalisation.R
test_that("la normalisation conserve les échantillons et leur ordre", {
  counts <- matrix(c(10, 0, 5, 20, 3, 7), nrow = 3,
                   dimnames = list(paste0("g", 1:3), c("s1", "s2")))
  res <- normalise_counts(counts)
  expect_identical(colnames(res), colnames(counts))
  expect_true(all(res >= 0))
})
```

```groovy
// tests/main.nf.test
nextflow_pipeline {
    name "Pipeline complet sur le jeu minuscule"
    script "../main.nf"
    profile "test"
    test("produit une matrice avec les 4 échantillons") {
        when { params { outdir = "$outputDir" } }
        then {
            assert workflow.success
            def header = path("$outputDir/counts/matrix.tsv").readLines()[0].split("\t")
            assert header[1..-1] == ["S1", "S2", "S3", "S4"]
        }
    }
}
```

## Interdits

- Tester l'implémentation (appels internes, mocks de la science) plutôt que le comportement.
- Assertions molles : `assert result is not None`, `expect_true(nrow(x) > 0)` seules.
- Tolérances numériques choisies pour faire passer : les justifier (précision flottante, variabilité d'un algorithme stochastique avec graine fixée).
- Marquer un test `skip`/`xfail` pour avancer : seulement avec accord explicite et raison écrite.
- Modifier ou supprimer un test validé pour faire passer le code (bloqué ou détecté par la porte de phase 3).
