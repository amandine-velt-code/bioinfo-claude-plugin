# Plugin `bioinfo` pour Claude Code

Mode de travail rigoureux pour coder de la bioinformatique avec Claude : chaque tâche passe par des phases dans un ordre imposé, et des hooks **bloquent mécaniquement** les écarts (écrire du code avant les tests, modifier un test validé, committer avec des tests rouges, affaiblir les vérifications).

## Les phases

| Phase | Contenu | Pour passer à la suite |
|---|---|---|
| 0 Cadrage | `.bioinfo/SPEC.md` : question, références (assemblage, annotation), conventions (base 0/1, brin), design, critères de succès | SPEC complète + tu écris **validé** |
| 1 Plan | `.bioinfo/PLAN.md` : petites étapes, chacune avec son test | **validé** |
| 2 Tests d'abord | Tests + données de référence minuscules ; les tests doivent échouer (RED) | RED constaté + **validé** |
| 3 Code | Code minimal jusqu'au vert | Tests verts et à jour (re-**validé** si des tests ont changé) |
| 4 Vérification | Tests + lint + types | `check` vert |
| 5 Revue scientifique | `.bioinfo/REVIEW.md` : traçabilité, contrôles positifs, sensibilité, relecture par un agent indépendant | **validé** |
| 6 Reproductibilité | Environnement figé, provenance, README, `.bioinfo/REPRO.md` | `check` vert |

## Installation

```bash
# 1. Pousser ce dossier sur la forge (ou le garder en local)
git clone https://forge.inrae.fr/<groupe>/bioinfo-marketplace.git ~/bioinfo-marketplace

# 2. Dans Claude Code
/plugin marketplace add ~/bioinfo-marketplace      # ou l'URL git du dépôt
/plugin install bioinfo@bioinfo-inrae
```

Redémarrer Claude Code après l'installation. Prérequis : `python3` (bibliothèque standard uniquement pour les hooks) ; pour les projets Python, `pytest`, `ruff`, `mypy` (et `hypothesis`, `pandera` conseillés) dans l'environnement du projet.

## Utilisation

- `/bioinfo` (ou `/bioinfo:bioinfo` selon l'affichage de Claude Code) puis décrire la tâche. Claude crée `.bioinfo/` dans le projet : à partir de là, les garde-fous sont actifs **dans ce projet uniquement**.
- Ce que **toi seule** peux taper (Claude ne peut pas le faire à ta place) :
  - un message qui **commence par « validé »** → valide la phase en cours (SPEC, PLAN, tests, revue) ;
  - `dérogation : <motif>` → autorise à franchir une porte non satisfaite, une fois ; c'est journalisé ;
  - `bioinfo pause` / `bioinfo reprise` → suspend / réactive les garde-fous (pour une tâche sans rapport dans le même dépôt).
- Une tâche terminée : Claude lance `new "<tâche>"`, l'ancienne est archivée dans `.bioinfo/history/`.
- `.bioinfo/journal.md` trace tout : validations, dérogations, documents modifiés après validation, résultats des tests.

## Ce qui est bloqué automatiquement

- Écrire du code source avant la phase 3, des tests avant la phase 2 (outil Write/Edit **et** redirections shell, `tee`, `cp`, `mv`, `sed -i`).
- Modifier `.bioinfo/state.json` ou le journal ; appeler le script d'état autrement que par ses commandes publiques ; forger une validation.
- Modifier `.bioinfo/config.json` (commandes de test/lint/types) après la phase 0.
- `git commit --no-verify` ; un commit si les tests (phase 3) ou le `check` (phases 4+) ne sont pas verts et postérieurs à la dernière modification du code.
- Supprimer un test validé.
- Rendre la main après avoir modifié du code sans relancer les tests (rappel une fois par tour).

Toi, tu gardes la main : les hooks ne contraignent que Claude. Tu peux éditer `config.json` toi-même (par exemple si un outil de lint n'est pas disponible sur une machine).

## Limites

- Protection contre la **dérive** de l'agent, pas contre un contournement délibéré : un code déterminé à tricher trouverait des failles (détection heuristique des écritures shell, dates de modification de fichiers). Le garde-fou final indépendant reste `pre-commit` + la CI GitLab (modèles fournis dans `templates/`).
- La qualité scientifique dépend des tests et de la spécification que tu valides : relis-les vraiment.
- Les skills `bioinfo-*` appellent, quand ils sont installés, les skills existants (`nextflow`, `pydeseq2`, `genomic-coordinates`, `systematic-debugging`…) ; sans eux, le plugin fonctionne quand même.

## Contenu

- `skills/bioinfo/` : coordinateur + scripts (`bioinfo_state.py`, `hooks.py`)
- `skills/bioinfo-spec`, `bioinfo-tests-first`, `bioinfo-data-contracts`, `bioinfo-pitfalls` (+ catalogue détaillé), `bioinfo-scientific-review`, `bioinfo-repro`
- `agents/bioinfo-reviewer.md` : relecteur indépendant, sans droit d'écriture
- `hooks/hooks.json` : SessionStart, UserPromptSubmit, PreToolUse (Write/Edit, Bash), Stop
- `templates/` : SPEC/PLAN/REVIEW/REPRO, `CLAUDE.md`, `pre-commit-config.yaml`, `gitlab-ci.yml`, `pyproject-extrait.toml`, `conftest.py`

Sources d'inspiration : le skill `test-driven-development` d'obra/superpowers (MIT) pour la discipline RED/GREEN et les tableaux de rationalisations ; GPTomics/bioSkills (MIT) et les skills K-Dense pour l'approche par domaine.
