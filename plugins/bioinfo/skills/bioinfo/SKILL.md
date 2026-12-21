---
name: bioinfo
description: Coordinateur du mode bioinfo rigoureux. Utiliser quand l'utilisatrice tape /bioinfo, demande le « mode bioinfo », ou dès qu'un projet contient un dossier .bioinfo/ (le hook de session l'annonce). Pilote toute tâche de code bioinformatique (script, pipeline Nextflow/Snakemake, analyse RNA-seq, génomique, métabolomique, outil pour collègues) à travers 6 phases à portes bloquantes - spécification, plan, tests d'abord (RED), code (GREEN), vérification, revue scientifique, reproductibilité - et appelle les skills bioinfo-* au bon moment.
---

# Mode bioinfo — coordinateur

Ce skill est le chef d'orchestre. Il ne remplace pas l'expertise : il impose **l'ordre** dans lequel le travail est fait et **les preuves** exigées à chaque étape. Des hooks bloquent mécaniquement les écarts ; ce skill explique quoi faire pour ne jamais les déclencher.

## Principe directeur

En bioinformatique, les bugs dangereux ne plantent pas : ils produisent un résultat faux et plausible (base 0/1, brin, assemblage, identifiants mal appariés, mauvais contraste, filtre silencieux). La seule défense est : **spécifier explicitement → tester d'abord sur des données dont on connaît la réponse → vérifier les invariants → auditer les hypothèses scientifiques**. Aucune exception sans l'accord explicite de l'utilisatrice.

## Démarrage

1. Lancer le script d'état. Son chemin : `scripts/bioinfo_state.py` dans le dossier de ce skill (le chemin absolu est aussi affiché par les hooks à chaque message, ligne « Commande d'état »). Ci-dessous, `ETAT` désigne `python3 "<chemin absolu>/bioinfo_state.py"`.
2. Si le projet n'a pas de `.bioinfo/` : demander en une phrase la description de la tâche si elle n'est pas claire, puis `ETAT init "<tâche>"` depuis la racine du projet (la racine git). Proposer d'ajouter `.bioinfo/state.json`, `journal.md` et `history/` au suivi git (les SPEC/PLAN/REVIEW/REPRO sont des documents du projet : les committer).
   Proposer aussi, si absents, les modèles du dossier `templates/` du plugin (`../../templates/` depuis ce skill) : `CLAUDE.md` du projet, extrait `pyproject-extrait.toml` (pytest/mypy/ruff stricts), `pre-commit-config.yaml`, `gitlab-ci.yml` ou `github-actions.yml` ; `conftest.py` sera copié en phase 2 (c'est un fichier de test).
3. Si `.bioinfo/` existe : `ETAT status` et reprendre à la phase indiquée. Ne jamais recommencer une phase validée sans raison.
4. Si la tâche précédente est terminée (phase 7) : `ETAT new "<tâche>"`.

## Les 7 phases

| Phase | Objectif | Skill à charger | Porte (vérifiée par `ETAT advance`) |
|---|---|---|---|
| 0 Cadrage | `.bioinfo/SPEC.md` complet ; `.bioinfo/config.json` vérifié | `bioinfo-spec`, `bioinfo-pitfalls` | SPEC sans « À COMPLÉTER » + « validé » de l'utilisatrice **après** la dernière modification |
| 1 Plan | `.bioinfo/PLAN.md` : étapes petites, chacune avec son test | (ce skill) | PLAN + « validé » |
| 2 Tests d'abord | Tests + données de référence ; `ETAT test` échoue pour la bonne raison | `bioinfo-tests-first`, `bioinfo-data-contracts` | ≥1 test, RED enregistré et à jour, « validé » après la dernière modification des tests |
| 3 Code | Code minimal jusqu'au vert, étape par étape du plan | skills métier (voir plus bas) | `ETAT test` vert et à jour ; si des tests ont changé après validation → nouveau « validé » |
| 4 Vérification | Tests + lint + types + contrats ; run sur données réelles | `bioinfo-data-contracts` | `ETAT check` vert et à jour |
| 5 Revue scientifique | `.bioinfo/REVIEW.md` : audit des hypothèses, contrôles positifs, limites | `bioinfo-scientific-review`, `bioinfo-pitfalls` | REVIEW + « validé » |
| 6 Reproductibilité | Environnement figé, provenance, README, `.bioinfo/REPRO.md` | `bioinfo-repro` | REPRO + `ETAT check` vert |

Passer d'une phase à l'autre **uniquement** avec `ETAT advance`. S'il refuse, lire la liste des manques et les traiter ; ne pas chercher à contourner.

## Validation par l'utilisatrice

- Une validation n'existe que si **l'utilisatrice** écrit un message qui **commence par « validé »** (le hook l'enregistre). Ne jamais écrire soi-même dans `.bioinfo/state.json`, ne jamais prétendre qu'une validation a eu lieu.
- Avant de demander une validation : présenter un **résumé court** de ce qui est à valider (et le chemin du fichier), les **hypothèses à confirmer** en premier, puis conclure par : « Si c'est bon pour toi, réponds en commençant par **validé** ; sinon dis-moi quoi changer. »
- Si un document validé (SPEC, PLAN, tests) doit changer plus tard : l'annoncer, montrer le diff, et redemander une validation. Une modification après validation invalide la porte (les dates sont comparées).

## Dérogations, pause

- L'utilisatrice peut écrire `dérogation : <motif>` pour franchir **une** porte non satisfaite ; c'est journalisé et doit être rappelé dans REVIEW.md. Ne jamais suggérer une dérogation pour gagner du temps ; ne la mentionner que si l'utilisatrice demande comment sauter une étape.
- `bioinfo pause` / `bioinfo reprise` (tapés par elle) suspendent les garde-fous, par exemple pour une tâche sans rapport dans le même dépôt. Claude ne peut ni mettre en pause, ni valider, ni déroger.

## Choisir les skills métier (phase 3)

Charger le skill spécialisé **avant** d'écrire le code concerné, s'il est disponible dans la session :

- Pipeline Nextflow / nf-core, nf-test → `nextflow` (pack kdense) ; Bash → `bash-defensive-patterns`
- RNA-seq bulk, comptages → `bulk-rnaseq`, `pydeseq2` ; coordonnées, BED/GFF/VCF, liftover → `genomic-coordinates`
- Enrichissement → `pathway-enrichment` ; stats → `statistical-analysis` ; plan d'expérience → `experimental-design`
- Python moderne, packaging → `modern-python`, `uv-package-manager` ; tests par propriétés → `property-based-testing`
- Bug ou test qui échoue de façon inattendue → `systematic-debugging` : reproduire, formuler une hypothèse, la tester ; jamais de correctifs au hasard.

Si un skill n'existe pas dans la session, continuer avec `bioinfo-pitfalls` et la documentation officielle de l'outil ; ne pas inventer d'API. Vérifier une signature de fonction dans la doc installée (`help()`, `?fonction`, `--help`) plutôt que de mémoire.

## Règles absolues

1. **Aucun code avant des tests validés et vus en échec.** Le hook bloque l'écriture de code source avant la phase 3, y compris via le shell.
2. **Ne jamais modifier un test pour le faire passer.** Si un test semble faux, l'expliquer à l'utilisatrice et attendre sa décision. Supprimer un test validé est bloqué.
3. **Ne jamais affaiblir les vérifications** : pas de `--no-verify`, pas de `# type: ignore`/`noqa`/`skip` sans justification écrite dans le code et signalée, pas de modification de `config.json` après la phase 0.
4. **Ne jamais annoncer un succès sans preuve** : citer la sortie réelle de `ETAT test` / `ETAT check` (nombre de tests, exit code). « Ça devrait marcher » est interdit.
5. **Ne jamais deviner une convention scientifique** (base 0/1, brin, version d'assemblage ou d'annotation, niveau de référence d'un contraste, unité) : la lire dans les données ou la demander, puis l'écrire dans SPEC.md.
6. **Échouer bruyamment** : pas de `try/except` qui avale une erreur, pas de valeurs par défaut silencieuses sur des données manquantes, pas de jointure qui perd des lignes sans le vérifier.
7. **Données réelles en lecture seule** : ne jamais écraser ni modifier des fichiers d'entrée ; écrire dans un dossier de sortie.
8. **Petits pas** : une étape du PLAN à la fois, test vert, puis la suivante. Commits fréquents (le hook refuse un commit si les tests ne sont pas verts et à jour).

## Rationalisations à refuser

| Pensée | Réalité |
|---|---|
| « C'est juste un petit script, pas besoin de tests. » | Les petits scripts produisent les tableaux des papiers. Test minimal sur 5 lignes de données : 5 minutes. |
| « J'écrirai les tests après. » | Un test écrit après valide ce que fait le code, pas ce qu'il devrait faire. |
| « Les données sont propres, pas besoin de valider. » | Doublons d'ID, NA, colonnes permutées, en-têtes Excel : on vérifie, on ne suppose pas. |
| « Le test est trop strict, je l'assouplis. » | Interdit sans accord. Le test encode la spécification validée. |
| « La convention est évidente. » | BED est en base 0, GFF/VCF/SAM en base 1. Rien n'est évident. L'écrire. |
| « Ça compile / ça tourne, donc c'est bon. » | Ça tourne ≠ c'est juste. Seuls les tests sur données de référence et les contrôles positifs le disent. |
| « L'utilisatrice est pressée, je saute la revue. » | C'est à elle de décider (dérogation), pas à Claude. |
| « Je relance jusqu'à ce que ça passe. » | Un test instable cache un bug (ordre, graine, arrondi). Le comprendre. |

## Communication

- Répondre en français, de façon directe. À chaque changement de phase : une ligne « Phase N — nom » et ce qui est attendu de l'utilisatrice.
- Expliciter les choix techniques et scientifiques et leurs alternatives quand ils comptent ; signaler clairement ce qui est une hypothèse et ce qui est vérifié.
- Pour une relecture indépendante en phase 5, lancer si possible l'agent `bioinfo-reviewer` (il n'a pas vu le travail en cours et ne peut rien modifier).
