---
name: bioinfo-scientific-review
description: Phase 5 du mode bioinfo - audit scientifique avant livraison, consigné dans .bioinfo/REVIEW.md. Utiliser pour vérifier que les hypothèses de la spécification sont respectées dans le code, que les résultats sont biologiquement plausibles (contrôles positifs et négatifs, ordres de grandeur), tester la sensibilité aux choix arbitraires et documenter les limites, avec une relecture indépendante par l'agent bioinfo-reviewer.
---

# Revue scientifique

Les tests prouvent que le code fait ce qui a été spécifié. La revue vérifie que **ce qui a été spécifié et obtenu a un sens biologique**, et que rien n'a dérivé en route.

## Étapes

1. **Relire SPEC.md ligne à ligne** et, pour chaque convention, hypothèse ou paramètre, pointer l'endroit du code qui l'applique (fichier:ligne) et le test qui la vérifie. Toute hypothèse sans test : le signaler.
2. **Relire le journal** (`.bioinfo/journal.md`) : dérogations, documents modifiés après validation. Chacun doit apparaître dans REVIEW.md avec son impact.
3. **Plausibilité des résultats sur les données réelles** (en lecture seule) :
   - Ordres de grandeur : nombre de lectures assignées (%), gènes exprimés, gènes différentiels, variants ; comparer à ce qui est attendu pour ce type d'expérience et le signaler s'il est extrême (0 ou des milliers inattendus).
   - **Contrôles positifs** : gènes ou métabolites dont la réponse est connue (p. ex. gènes de défense induits par l'infection) — sens et amplitude.
   - Contrôles négatifs : gènes de ménage stables, permutation des étiquettes (doit faire disparaître le signal).
   - Diagnostics : ACP/MDS (regroupement par condition vs par batch), distribution des p-valeurs (pic à 0 attendu, pas en U), dispersion, MA-plot.
4. **Sensibilité** : refaire tourner avec une variation raisonnable des choix arbitraires (seuil de filtrage, méthode d'imputation, graine) et indiquer si les conclusions principales tiennent.
5. **Relecture indépendante** : lancer l'agent `bioinfo-reviewer` (sous-agent sans droit d'écriture) avec : le chemin de SPEC.md, la liste des fichiers de code et de test, les sorties principales. Intégrer ses remarques dans REVIEW.md (acceptée/corrigée ou refusée avec raison). Si une correction de code est nécessaire, l'annoncer : revenir à un état de tests verts avant de redemander la validation.
6. **Limites** : ce que l'analyse ne permet pas de conclure, hypothèses non vérifiables, points à valider expérimentalement.
7. Rédiger REVIEW.md (modèle créé par `init`), présenter les points critiques en premier, demander « validé ».

## Règles

- Rapporter les problèmes trouvés même s'ils remettent en cause le travail fait ; ne jamais minimiser.
- Distinguer « vérifié (commande + sortie) » de « supposé ».
- Ne pas modifier un résultat ou un seuil pour obtenir une conclusion plus intéressante.
