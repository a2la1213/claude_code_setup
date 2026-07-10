# Architecture d'Anamnèse

Un système de mémoire persistante inspiré du cerveau, entièrement local
(SQLite, embeddings model2vec, LLM optionnel via Ollama), exposé à Claude Code
par MCP. Ce document décrit les mécanismes et — surtout — leurs **garde-fous** :
chaque boucle de renforcement a un contrepoids, chaque écriture automatique a
une borne.

## Vue d'ensemble

```
                 ┌─────────────── MCP (Claude Code) ───────────────┐
                 │ memory_store / memory_recall / wm_boot / self_* │
                 └───────────────┬─────────────────────────────────┘
   daemon.py (éveil, Ollama)     │      consolidate.py (sommeil, Claude headless)
   réflexions périodiques ───────┤────── distille faits durables + identité bornée
                                 ▼
                            memory.py  ──  data/memory.db (SQLite, WAL)
        episodes · rubrics · facets · coactivation · sessions · landmarks · kv
                                 │
        salience.py (score)  routing.py (rangement)  affect.py (humeur)
        brain_projection.py → brain_layout → cockpit/ (three.js)
```

Principe directeur : **rappel sparse** (top-k, jamais « tout ») et **état
régénérable** (la mémoire de travail, le layout 3D, les centroïdes sont des
projections recalculables, pas des sources de vérité).

## 1. Rappel : saillance calibrée

`score = W_RELEVANCE·cos(q, e) + W_RECENCY·exp(-Δt) + W_IMPORTANCE·imp + W_LEXICAL·overlap`

Les poids (config.py) ne sont pas esthétiques : ils sortent d'un **harness
d'évaluation** (eval/) mesurant precision@k sur des requêtes-vérité. Leçon
retenue dans le code : des poids récence/importance trop forts ÉCRASENT la
pertinence (p@6 : 0.12 → 0.68 après recalibrage). Discipline « gate dur » :
un nouveau terme de score n'entre que s'il bat le live d'une marge fixée à
l'avance — le terme facette, par exemple, a été **refusé** (gain < marge) et
le code garde la trace du pourquoi.

## 2. Taxonomie : rubriques + facettes + routage sans LLM

- **Rubriques** : arbre grossier encodé dans un path (`projets/demoapp/qa`),
  profondeur bornée. Chaque rubrique maintient un **centroïde** en moyenne
  courante O(1) (jamais de recalcul de masse), avec compte séparé des
  embeddings réellement intégrés (les embeddings vides ne biaisent pas).
- **Routage** en 2 passes : règles déterministes (mots-clés à frontière de
  mot, ordonnées — la règle « corpus explicite » prime sur la règle « projet
  nommé » pour désambiguïser les papers mixtes), puis centroïde pour le reste.
  Plancher de similarité : cosinus ≤ 0 → pas d'attache (jamais de conf
  négative, jamais de centroïde contaminé). **Pas de bucket « divers »** :
  `rubric_id NULL` est un état neutre valide et rejouable.
- **Facettes** : tags fins bornés (cap par épisode, cap global du vocabulaire),
  pour l'organisation et la recherche par intersection — PAS un terme de score
  (gate négatif, cf. §1).
- **Taxonomie vivante** (`taxonomy.py`) : l'arbre grandit et se réorganise, mais
  de façon **délibérée, bornée et réversible**. Mutations transactionnelles
  (rename / reparent / merge / reclassify) avec recalcul des centroïdes, journal
  borné et **undo 1 cran**. Gardes : distinctivité (pas de nœud à cosinus > 0.80
  d'un centroïde existant — router/fusionner à la place) et masse (pas de nœud
  nocturne sous 3 orphelins cohérents). En session, `memory_store` **révèle son
  routage** (rubrique + confiance, ou ORPHELIN) et `orphans_report` expose les
  clusters non couverts ; la nuit, le jardinage de `consolidate.py` est **bridé
  par le harnais** (allowlist d'outils : création/reclassement/re-label doux
  permis, fusion/reparent/undo impossibles).

## 3. Mémoire de travail (focus + halo)

Couche d'attention **au-dessus** de la LTM : un FOCUS net (injecté au contexte)
et un HALO périphérique (promouvable). C'est un état de **pointeurs + scores**
dans `kv` — régénérable, jamais un second store. Les items non re-touchés
décroissent (WM_DECAY) et sont évincés sous un plancher. Au démarrage,
`wm_boot` **rafraîchit sans effacer** : l'état resté froid refroidit
(× WM_BOOT_COOL), puis un re-semis borné depuis les épisodes récents saillants
le ranime — le « walk in knowing ». Seuls les chemins déjà écrivains touchent
la MDT ; le rappel lecture-seule ne modifie rien.

## 4. Reconsolidation (R1) + downscaling synaptique (R2, SHY)

- **R1 — effet de test** : un souvenir rappelé en live se renforce, mais de
  façon **bornée** : spacing (pas de re-bump < 1 h), plafond (0.9), incrément
  décroissant (STEP/(1+recall_count)). Sans ces bornes : rich-get-richer.
- **R2 — contrepoids global** (hypothèse d'homéostasie synaptique de
  Tononi & Cirelli) : à chaque cycle de sommeil, la part d'importance au-dessus
  d'un plancher décroît doucement (× 0.97), SAUF pour les souvenirs souvent
  rappelés (« use it or lose it » : recall_count ≥ seuil = immunisé).
  Garde anti-compounding : au plus un downscale par fenêtre de sommeil — un
  crash-retry ne doit jamais re-décroître (0.97^120 ≈ tout au plancher).

## 5. Co-activation (voies entre souvenirs)

Deux épisodes co-remontés dans le même rappel (ou co-consolidés dans le même
rêve) renforcent une arête non orientée (LTP borné par un cap). Les voies
inutilisées **décroissent** (demi-vie ancrée au temps réel — un retry ne
re-décaye que le temps réellement écoulé) puis sont **élaguées** sous un seuil.
Le boost de co-consolidation en rêve est volontairement plus faible (÷3) : la
clique des sources d'un rêve encode « même fenêtre temporelle », pas « contenu
associé », et ne doit pas dominer les vraies arêtes de co-rappel. Ces poids
deviennent l'épaisseur des arêtes du cerveau 3D.

## 6. Affect

État de **neuromodulateurs simulés** (dopamine, sérotonine, cortisol,
noradrénaline, ocytocine, acétylcholine, endorphine) mis à jour par des
événements nommés (succès, échec, chaleur, nouveauté…), avec retour homéostatique
vers une base et modulation **circadienne**. L'humeur résultante
(valence/arousal) : (a) module la saillance à l'ENCODAGE (un souvenir encodé
en pic émotionnel pèse plus), (b) oriente le TON des pensées du daemon (registre
compassion : chaleureux, jamais pressant), (c) se lit dans la viz. L'affect ne
touche jamais le score de rappel directement — hors-rappel par construction.

## 7. Temps vécu

- **Sessions** : segmentation d'événements (à la Zacks) — un écart > N heures
  ouvre un nouveau « chapitre » ; le résumé de fin de session nourrit `wm_boot`.
- **Jalons** (landmarks) : repères datés (« la fois où… ») avec saillance.

## 8. Éveil / sommeil : deux cerveaux, deux régimes

- **daemon.py (éveil, local)** : réflexions périodiques divergentes sur Ollama,
  avec garde de nouveauté lexicale (anti-boucle d'écho : le daemon ne se
  nourrit jamais de ses propres réflexions) et sollicitation proactive
  optionnelle (notification), au plus une, jamais de texte codé en dur.
- **consolidate.py (sommeil, qualité)** : la distillation des faits durables et
  l'évolution d'identité sont déléguées à un modèle frontière (Claude Code
  headless, outils MCP seulement). L'identité évolue de façon **bornée et
  réversible** : delta d'une phrase, blocklist anti-reniement, plafond de
  taille, backup 1 cran, un rêve sur deux seulement.
- **Rêve local = expérience contrôlée** (`dream_lab.py`, `dream_metrics.py`) :
  le REM du daemon offre un **menu stratifié** de graines (récence × rubriques ×
  saillance, seedé par nuit) et le rêveur **choisit librement** (0..12, « aucune »
  est légitime). Un **jumeau fantôme** rêve ensuite le même menu avec l'état
  affectif neutralisé : ses choix vont dans `dream_log` SEULEMENT (invariant
  zéro-trace testé). Les métriques du sur-choix (préférence, appétit, divergence
  réel/jumeau, corrélations état→choix en Spearman + permutation, Bonferroni ×9)
  aboutissent à un **verdict aux seuils pré-enregistrés** (config.py) — le
  rapport refuse de conclure sous 20 nuits. La boucle causale ne renforce que
  les graines CHOISIES (co-activation). Kill-switchs : `ANAMNESE_DREAM_LAB`,
  `ANAMNESE_DREAM_TWIN`. Les rêves du consolidateur Sonnet sont instrumentés en
  lecture seule (`dreamer='sonnet'`, anti-contamination avec le rêve local).
- Robustesse : lock avec TTL, curseur d'épisodes avancé en dernier
  (idempotence), poison-pill après N échecs de parsing (zéro JSON demandé au
  petit modèle — un 9B casse le JSON).
- **Escalade proactive** (`escalate.py`) : quand le watchdog (`health.py`)
  produit un warning réel, notification + brief de diagnostic écrit dans
  `data/escalations/` — on **émet**, on ne répare pas (humain dans la boucle).
  Dédup à fenêtre 24 h (un problème qui persiste ré-escalade), jamais sous
  pytest, best-effort absolu (ne casse jamais le banner santé).

## 9. Cockpit : observatoire 4 vues (cockpit/)

`cockpit/server.js` (Node natif, zéro dépendance, SSE) sert quatre vues en
lecture seule (SQLite `-readonly`, paramètres validés) : **dashboard** live
(humeur, pensées, sessions/agents locaux, inventaire), **cerveau 3D**,
**labo des rêves** (nuits réel vs jumeau, verdict via le venv Python —
`ANAMNESE_ROOT`), **explorateur mémoire** (filtres rubrique/facette/rôle/date).
Pour le cerveau : `brain_projection.py` projette les épisodes en 3D (layout
persisté dans `brain_layout`) ; `/api/brain` expose nœuds (position, rubrique,
importance, valence/arousal, recall_count) + arêtes de co-activation + tag
mémoire de travail ; `brain.js` (three.js vendored, offline) rend le nuage :
couleur = région ou affect, taille = importance/rappels, calque MDT (focus vif,
halo ténu, reste en veille), légende filtrable, tooltips épinglables.

## 10. Sécurité des données & tests

- Les tests **refusent physiquement** la vraie base (garde autouse sur
  `sqlite3.connect`) ; tout passe par des DB temporaires.
- Les scripts d'analyse (eval/) ouvrent la base en **URI mode=ro** : SQLite
  refuse tout write, quoi que fasse le code appelé.
- `run_migration.py` : backup avec checkpoint WAL (un `cp` seul raterait le
  -wal), lock atomique (un seul migrateur), dry-run.
- `data/` (souvenirs) et `eval/data/` sont **gitignorés** : la mémoire est
  personnelle, le code ne l'est pas.
