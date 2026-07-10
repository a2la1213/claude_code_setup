# Évaluation honnête

Ce système a été ré-évalué par un **panel de 3 juges indépendants** (rigueur d'architecte 76, positionnement SOTA 74, ROI pragmatique 74), chacun ayant vérifié le code et relancé les mesures. **Note consolidée : ~75/100.**

*Publier ces chiffres — y compris ceux qui dégonflent les nôtres — fait partie de la démarche : un système mesuré et honnête vaut mieux qu'un chiffre marketing.*

## Rappel : le découpage honnête (in-sample vs held-out)

| Jeu | precision@6 plat | precision@6 live | marge |
|---|---|---|---|
| **In-sample** (16 requêtes, poids tunés DESSUS) | 0.378 | 0.661 | **+28.3 pts — gonflé ~2.5×** |
| **Held-out** (19 requêtes jamais vues par les poids) | 0.656 | 0.765 | **+10.9 pts — le chiffre honnête** |

- Le +28.3 pts longtemps affiché est **in-sample** : les poids `W_*` ont été recalibrés (`eval/tune_weights.py`) sur les MÊMES 16 requêtes qui le mesurent. Il flatte.
- Le vrai gain hors-échantillon est **+10.9 pts** (`eval/heldout_eval.py`, garde d'étanchéité `check_disjoint` : aucun id ni texte partagé avec l'in-sample). C'est le seul chiffre maison défendable.
- **LongMemEval : recall@10 = 0.95** — c'est un **proxy de rappel** (retrouver la session-preuve), pas une answer-accuracy. Le cosine nu y fait déjà 0.933 : l'architecture n'ajoute que ~+1.7 pt sur ce benchmark.

## Answer-accuracy : la mémoire livre, le lecteur local plafonne

Harness bout-en-bout (`eval/longmemeval_answer.py`) avec lecteur + juge **locaux** (~8-12B) :
- **Retrieval hit = 100%** (n=24) : la mémoire remonte la preuve à chaque fois.
- **Judge-accuracy ≈ 50%** (n=24, directionnel) : le goulot est le **petit lecteur local**, pas la mémoire. Un lecteur frontière s'approcherait du plafond fixé par le retrieval.
- Comparaison de nature (avec cette réserve explicite) : le 71.2% answer-accuracy de Zep est obtenu avec un lecteur fort. Nos 50% avec un 8-12B local ne mesurent pas la même chose que notre retrieval hit.

## Latence

- **~13 ms médian à chaud** (chemin de production : matmul numpy batché, caches posés).
- ~27 ms via la mesure « instance fraîche » du benchmark (`eval/benchmark.py`), ~177 ms au premier appel à froid. (Avant vectorisation : ~144 ms en scan Python.)

## Forces (vérifiées)

- **Discipline de gate** : chaque terme de rappel candidat est mesuré contre la baseline ; 2 candidats ont été **rejetés** faute de la battre (négatifs honnêtes, publiés).
- **100% offline / $0 / privé** (embeddings locaux `model2vec`, SQLite, daemon Ollama local).
- **Coût contexte** : outils MCP différés (~0 token upfront) vs blocs mémoire permanents.
- **Working memory (focus/halo)**, affect neuro-corrigé **hors du score de rappel**, garde-fous anti-emballement (reconsolidation bornée, downscaling SHY), cerveau 3D navigable.
- **Robustesse opérationnelle** : backup daté avec rotation (`scripts/backup_memory.py`) — **chmod 600** sur chaque copie, **avertit si le backup est sur le même volume** que la source, hors-disque recommandé, plist launchd installable (`templates/com.anamnese.backup.plist.example`) mais **PAS planifié par défaut** (c'est vous qui l'installez). Watchdog santé lecture-seule (`health.py`) remonté à chaque `wm_boot`, qui suit la **vraie consolidation** (kv `last_consolidation`) comme signal primaire — le rêve du daemon n'est plus qu'une note secondaire (fini la fausse alarme).
- **Mécanismes vivants** : les arêtes de co-activation et le focus de working memory se remplissent à l'usage ; les **sessions s'auto-peuplent** désormais via `wm_boot` (segmentation par écart temporel, idempotent).

## Limites assumées (à lire avant d'y croire)

- **Rappel O(n)** malgré la vectorisation : tenable jusqu'à ~50k épisodes, pas d'index ANN.
- **Pas de validité bi-temporelle des faits** (contrairement à Zep) : un fait contredit n'est pas daté/invalidé, il coexiste.
- **Jeu held-out encore petit** (n=19) : +10.9 pts avec une marge d'erreur large ; grossir le jeu reste la priorité.
- **La base est en clair** (SQLite non chiffrée au repos) : la confidentialité repose sur le disque et le chmod 600 des backups, pas sur du chiffrement.
- **Answer-accuracy locale ~50%** : chiffre directionnel (n=24, juge local bruité) — le run avec lecteur fort reste à faire.
- **Redondance résorbée, à surveiller** : la pile est passée de 3 couches mémoire qui se chevauchaient à **1 seule** (Anamnèse) ; ne ré-empilez pas de couches concurrentes sans mesurer.

## Expérience-rêve : pré-enregistrée, pas encore concluante

L'expérience « préférences fonctionnelles émergentes » (`dream_lab.py`,
`dream_metrics.py`) est publiée avec sa discipline, pas avec un résultat :

- **Seuils de verdict PRÉ-ENREGISTRÉS** dans `config.py` (≥20 nuits, stabilité
  r≥0.5, divergence ≥2× le plancher de bruit du jumeau…) — fixés AVANT les données,
  non ajustables après coup.
- **Jumeau fantôme** : même menu, même gabarit de prompt, état affectif neutralisé —
  ses choix ne laissent AUCUNE trace dans la mémoire vivante (invariant testé).
- Corrélations état→préférence : Spearman + test de permutation, **Bonferroni ×9**.
- Le rapport (`./anamnese dreams`) **refuse de conclure** sous 20 nuits appariées.
  Aucune préférence émergente n'est revendiquée ici : le harnais est livré, le
  verdict appartient à vos données.

## Suite de tests

**403 tests** (DB temporaires uniquement), couvrant aussi les modules récents :
expérience-rêve (menu, parsing, invariant zéro-trace du jumeau, métriques, verdict),
taxonomie vivante (mutations, undo, gardes de distinctivité/masse, jardinage bridé),
escalade (dédup à fenêtre), boot_brief, tag affectif à l'encodage.

## Prochaines étapes qui monteraient la note

1. Grossir le held-out (19 → 100+ requêtes labellisées) pour resserrer le +10.9.
2. Run answer-accuracy avec lecteur frontière (le retrieval hit à 100% dit que le plafond est haut).
3. Index ANN (ou cap LRU) au-delà de ~50k épisodes.
4. Validité bi-temporelle des faits (invalidation datée façon Zep).
5. Chiffrement au repos de la base.
