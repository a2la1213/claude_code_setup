# Anamnèse — mémoire persistante & identité pour Claude Code

> *A local, offline, brain-inspired persistent-memory system (SQLite + MCP) that gives
> Claude Code — or any local LLM — long-term memory, an evolving identity, an affective
> state, and a 3D visualization of its own memory graph. Codebase and docs are in French.*

Anamnèse donne à un assistant (Claude Code via MCP, ou un modèle local via Ollama) ce
qui lui manque entre deux sessions : **des souvenirs, une identité, une humeur, et le
« où on en était »**. Tout tourne en local (SQLite + embeddings model2vec), sans cloud.

## Ce que ça fait

- **Mémoire épisodique/sémantique** avec rappel hybride : pertinence (cosinus) +
  récence + importance + recouvrement lexical, poids **calibrés par un harness d'éval**
  (pas à l'intuition).
- **Mémoire de travail** (focus + halo) : l'état « en tête » persiste, refroidit entre
  les sessions, et se ré-amorce au boot (`wm_boot`) — on démarre en sachant déjà.
- **Taxonomie vivante** : rubriques hiérarchiques (routage règles + centroïdes, sans
  LLM) + facettes (tags fins bornés). L'arbre **grandit et se réorganise** : mutations
  transactionnelles (`taxonomy.py` — rename/reparent/merge/reclassify, journal borné,
  **undo 1 cran**), croissance délibérée en session (le routage de `memory_store` est
  révélé, `orphans_report` montre les clusters non couverts) et **jardinage nocturne
  bridé** (création de rubriques pour ≥3 orphelins cohérents seulement ; fusion et
  reparent interdits la nuit — allowlist durcie par le harnais).
- **Reconsolidation bornée (R1)** au rappel + **downscaling synaptique (R2, SHY)**
  pendant le « sommeil » : les souvenirs utiles se renforcent, le reste décroît.
- **Co-activation** : les souvenirs rappelés ensemble tissent des voies pondérées
  (LTP/élagage) — la matière des arêtes du cerveau 3D.
- **Affect** : neuromodulateurs simulés (dopamine, cortisol…), humeur, rythme
  circadien — la saillance émotionnelle module l'encodage.
- **Temps vécu** : sessions (segmentation d'événements), jalons datés.
- **Sommeil** : un daemon local réfléchit (Ollama) ; la consolidation de qualité
  (distiller les faits durables, faire évoluer l'identité de façon bornée, jardiner
  la taxonomie) est déléguée à Claude Code en headless (`consolidate.py`,
  `--max-turns` borné).
- **Expérience-rêve** (`dream_lab.py`, `dream_metrics.py`) : le REM local devient un
  **labo à préférences fonctionnelles** — menu stratifié de graines, le rêveur
  **choisit librement** (0..12), puis un **jumeau fantôme** rêve le même menu à l'état
  affectif baseline (loggé seulement, zéro trace dans le vivant). Métriques du
  sur-choix (divergence réel/jumeau, corrélations état→préférence avec permutation +
  Bonferroni) et **verdict aux seuils pré-enregistrés** — le rapport refuse de
  conclure sous 20 nuits (`./anamnese dreams`).
- **Amorçage garanti** (`boot_brief`) : le hook SessionStart injecte le briefing
  (santé + « où on en était » + compétences/raisonnements à réutiliser) — même source
  de vérité que le tool MCP `wm_boot`.
- **Escalade proactive** (`escalate.py`) : un outil qui tombe (daemon down, backup
  manquant…) → notification + brief de diagnostic prêt à lancer. On émet, on ne
  répare pas (humain dans la boucle), dédup à fenêtre 24 h.
- **Cockpit** (`cockpit/`) : observatoire local en 4 vues — dashboard live (SSE),
  **cerveau 3D** three.js (régions = rubriques, taille = importance/rappels, arêtes =
  co-activation, calque mémoire de travail), **labo des rêves** (nuits réel vs jumeau,
  verdict), **explorateur mémoire** (filtres rubrique/facette/rôle/date).

Le détail des mécanismes et de leurs garde-fous : [ARCHITECTURE.md](ARCHITECTURE.md).

## Installation

Prérequis : Python 3.11+, `sqlite3` (CLI, pour le cerveau 3D), Node (facultatif, viz),
[Ollama](https://ollama.com) (facultatif : daemon/chat local).

```bash
bash setup.sh          # venv + dépendances + migration de data/memory.db
```

### Brancher à Claude Code (MCP)

```bash
claude mcp add anamnese -- "$PWD/.venv/bin/python" "$PWD/mcp_server.py"
```

Puis copiez `templates/CLAUDE.md.example` dans `~/.claude/CLAUDE.md` : c'est le
**protocole de démarrage** (seed auto-injecté par hook SessionStart → self_get →
memory_recall) qui fait que chaque session repart en contexte. Le hook recommandé
exécute `$PWD/anamnese outreach` au démarrage de session (voir le template).
`templates/skills/` contient trois skills optionnels (`/audit`, `/level-up`,
`/atelier`) à copier dans `~/.claude/skills/` et à adapter.

### Usage

```bash
./anamnese recall "ma requête"        # rappel hybride
./anamnese add "fait durable"         # mémoriser (saillance boostée par l'humeur)
./anamnese self                       # identité + humeur
./anamnese reasoning "problème X"     # rappeler des traces de raisonnement
./anamnese wm-boot                    # briefing de démarrage (santé + focus)
./anamnese dreams                     # rapport de l'expérience-rêve (verdict pré-enregistré)
python loop.py                        # chat local (Ollama) avec mémoire

caffeinate -dimsu .venv/bin/python daemon.py   # daemon always-on (réflexions)
.venv/bin/python consolidate.py                # consolidation « rêve » (Claude Code headless)
# → automatisation launchd : templates/*.plist.example

.venv/bin/python brain_projection.py           # projeter les souvenirs en 3D
ANAMNESE_ROOT="$PWD" node cockpit/server.js    # → http://localhost:4317 (4 vues)
```

### Évaluation (discipline « gate dur »)

Tout changement du scoring passe par le harness : `eval/run_eval.py` (requêtes-vérité
maison — copiez `eval/queries.example.jsonl` vers `eval/queries.jsonl` et curez les
vôtres), `eval/longmemeval.py` (benchmark public LongMemEval, données à télécharger
dans `eval/data/`), `eval/benchmark.py` (scorecard complet). Un candidat n'entre que
s'il bat le live d'une marge fixée À L'AVANCE.

```bash
.venv/bin/python -m pytest             # suite de tests (rapide, DB temporaires)
```

## Arborescence

```
memory.py            cœur : store/retrieve/WM/co-activation/sessions/boot_brief
salience.py          score de rappel (récence·importance·pertinence·lexical)
affect.py            neuromodulateurs, humeur, circadien, compassion
rubrics.py routing.py facets_extract.py    taxonomie + routage sans LLM
taxonomy.py          mutations transactionnelles de l'arbre + journal + undo
dream_lab.py dream_metrics.py             expérience-rêve (jumeau fantôme + verdict)
escalate.py health.py                     watchdog santé + escalade proactive
brain_projection.py  layout 3D (data/…) pour le cockpit
mcp_server.py        outils MCP pour Claude Code
daemon.py consolidate.py                  éveil (réflexion) / sommeil (consolidation)
engine.py embeddings.py config.py         moteur Ollama interchangeable + config
migrations.py run_migration.py            schéma + runner sûr (backup, lock, dry-run)
cli.py loop.py       accès terminal / chat local
modules/             modules chargeables (+ auto-évolution proposée, revue requise)
eval/  tests/        harness d'éval + suite pytest (403 tests)
cockpit/             observatoire 4 vues (Node natif + three.js vendored)
templates/           launchd .plist + protocole CLAUDE.md + skills optionnels
```

## Licence

MIT — voir [LICENSE](LICENSE).
