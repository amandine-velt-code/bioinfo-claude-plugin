# Règles du projet (mode bioinfo)

Ce projet utilise le mode bioinfo (plugin `bioinfo`). Avant toute action : charger le skill `bioinfo` et respecter la phase indiquée par `.bioinfo/state.json` (affichée à chaque message).

- Ordre imposé : SPEC → PLAN → tests (RED) → code (GREEN) → vérification → revue scientifique → reproductibilité.
- Jamais de code avant des tests validés et vus en échec ; jamais de test modifié pour passer.
- Les données d'entrée sont en lecture seule ; sorties dans `results/`.
- Conventions du projet : voir `.bioinfo/SPEC.md` (section 5).
- Commandes : tests `ETAT test`, tout `ETAT check` (ETAT = script d'état du plugin, chemin affiché par les hooks).

<!-- Ajouter ici les spécificités du projet : chemins de référence, modules Lmod, partition Slurm, etc. -->
