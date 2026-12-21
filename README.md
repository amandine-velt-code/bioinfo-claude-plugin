# bioinfo — un mode rigoureux pour coder de la bioinformatique avec Claude Code

Un plugin [Claude Code](https://docs.claude.com/en/docs/claude-code/overview) qui oblige l'agent à travailler comme un bioinformaticien prudent : **spécifier, tester d'abord, vérifier, faire relire, rendre reproductible**, dans cet ordre, sans sauter d'étape.

> En bioinformatique, les bugs graves ne plantent pas : ils donnent un résultat faux mais plausible (coordonnées décalées d'une base, mauvais brin, échantillons inversés, mauvais contraste…). Ce plugin est conçu pour les attraper.

---

## Sommaire

- [Installation](#installation)
- [Démarrage rapide](#démarrage-rapide)
- [Les 7 phases](#les-7-phases)
- [Ce que vous tapez, ce que Claude ne peut pas faire](#ce-que-vous-tapez-ce-que-claude-ne-peut-pas-faire)
- [Garde-fous automatiques](#garde-fous-automatiques)
- [Contenu du plugin](#contenu-du-plugin)
- [Limites](#limites)
- [Crédits et licence](#crédits-et-licence)

---

## Installation

Dans Claude Code :

```
/plugin marketplace add amandine-velt-code/bioinfo-claude-plugin
/plugin install bioinfo@bioinfo-claude-plugin
```

Puis redémarrez Claude Code.

**Prérequis**
- `python3` (les hooks n'utilisent que la bibliothèque standard)
- Dans l'environnement de vos projets Python : `pytest`, `ruff`, `mypy` (recommandés : `hypothesis`, `pandera`, `pydantic`)
- Pour R : `testthat` ; pour Nextflow : `nf-test`

**Mise à jour** : `/plugin marketplace update bioinfo-claude-plugin`

---

## Démarrage rapide

1. Ouvrez Claude Code à la racine de votre projet (idéalement un dépôt git).
2. Tapez `/bioinfo` (ou `/bioinfo:bioinfo`) puis décrivez la tâche, par exemple :
   *« script qui convertit mes pics BED en GFF pour l'annotation PN40024 »*.
3. Claude crée un dossier `.bioinfo/` dans le projet et commence par la spécification. À chaque étape clé, il vous présente ce qu'il faut valider : répondez en commençant par **validé**.

Les garde-fous ne s'activent **que** dans les projets qui contiennent `.bioinfo/`. Ailleurs, Claude Code fonctionne normalement.

---

## Les 7 phases

| # | Phase | Ce que Claude produit | Condition pour passer à la suite |
|:-:|---|---|---|
| 0 | **Cadrage** | `.bioinfo/SPEC.md` : question, références (assemblage, annotation), conventions (base 0/1, brin), design, critères de succès | Spécification complète **+ votre « validé »** |
| 1 | **Plan** | `.bioinfo/PLAN.md` : petites étapes, chacune avec son test | **Votre « validé »** |
| 2 | **Tests d'abord** | Tests + données de référence minuscules ; les tests doivent échouer | Échec constaté (RED) **+ votre « validé »** |
| 3 | **Code** | Code minimal pour faire passer les tests | Tests verts et à jour |
| 4 | **Vérification** | Tests + lint + typage | Tout est vert |
| 5 | **Revue scientifique** | `.bioinfo/REVIEW.md` : traçabilité, contrôles positifs, sensibilité, relecture indépendante | **Votre « validé »** |
| 6 | **Reproductibilité** | Environnement figé, provenance, README, `.bioinfo/REPRO.md` | Tout est vert |

Une fois la tâche terminée, Claude archive le dossier dans `.bioinfo/history/` et peut en démarrer une nouvelle.

---

## Ce que vous tapez, ce que Claude ne peut pas faire

Ces commandes ne fonctionnent que tapées **par vous**. Claude ne peut ni les écrire à votre place, ni modifier le fichier d'état qui les enregistre.

| Vous écrivez… | Effet |
|---|---|
| `validé …` (en début de message) | Valide la phase en cours (spec, plan, tests, revue) |
| `dérogation : <motif>` | Autorise à franchir **une** étape non satisfaite ; c'est inscrit au journal |
| `bioinfo pause` | Suspend les garde-fous (pour une tâche sans rapport dans le même dépôt) |
| `bioinfo reprise` | Les réactive |

Tout est tracé dans `.bioinfo/journal.md` : validations, dérogations, résultats des tests, documents modifiés après validation.

---

## Garde-fous automatiques

Des hooks Claude Code **bloquent** ces actions (et expliquent à Claude quoi faire à la place) :

- écrire du code avant que les tests aient été vus en échec et validés, y compris via le shell (`cat >`, `tee`, `cp`, `mv`, `sed -i`) ;
- écrire des tests avant que la spécification et le plan soient validés ;
- modifier le fichier d'état ou forger une validation ;
- changer les commandes de test, lint ou typage après la phase de cadrage ;
- supprimer un test validé ;
- `git commit --no-verify`, ou committer alors que les tests ne sont pas verts et à jour ;
- rendre la main après avoir modifié du code sans relancer les tests.

Si Claude modifie un test déjà validé, il ne peut pas avancer sans votre nouvelle validation.

Ces règles ne s'appliquent qu'à Claude : vous gardez toujours la main sur vos fichiers.

---

## Contenu du plugin

| Élément | Rôle |
|---|---|
| `bioinfo` | Coordinateur : gère les phases et appelle les autres skills au bon moment |
| `bioinfo-spec` | Rédaction de la spécification (phase 0) |
| `bioinfo-tests-first` | Tests d'abord adaptés à la bioinfo : données de référence pièges, pytest, testthat, hypothesis, nf-test |
| `bioinfo-data-contracts` | Validation des données aux frontières (pandera, pydantic, `stopifnot`, nf-schema) |
| `bioinfo-pitfalls` | Catalogue des erreurs silencieuses : coordonnées, brin, versions de référence, DESeq2, enrichissement, métabolomique, mixOmics, cluster |
| `bioinfo-scientific-review` | Revue scientifique avant livraison (phase 5) |
| `bioinfo-repro` | Reproductibilité : environnements, conteneurs, provenance, CI (phase 6) |
| agent `bioinfo-reviewer` | Relecteur indépendant, sans droit d'écriture |
| `templates/` | Modèles SPEC, PLAN, REVIEW, REPRO, `CLAUDE.md`, `pre-commit`, CI GitLab et GitHub Actions, `pyproject` strict, `conftest.py` |

Si vous avez d'autres skills installés (`nextflow`, `pydeseq2`, `genomic-coordinates`, `systematic-debugging`…), le coordinateur s'en sert. Sans eux, le plugin fonctionne quand même.

---

## Limites

- Les hooks protègent contre la **dérive** de l'agent, pas contre un contournement délibéré : la détection des écritures par le shell est heuristique. Le contrôle final indépendant reste `pre-commit` et la CI (modèles fournis).
- La qualité scientifique dépend de la spécification et des tests que vous validez : relisez-les vraiment.
- Testé avec Claude Code ; les hooks ne s'appliquent pas dans l'application web Claude.

---

## Crédits et licence

Inspiré du skill `test-driven-development` d'[obra/superpowers](https://github.com/obra/superpowers) (discipline RED/GREEN, tableaux de rationalisations), et des approches par domaine de [GPTomics/bioSkills](https://github.com/GPTomics/bioSkills) et des [skills scientifiques K-Dense](https://github.com/K-Dense-AI/claude-scientific-skills).

Distribué sous licence [MIT](LICENSE). Contributions et retours bienvenus via les issues.
