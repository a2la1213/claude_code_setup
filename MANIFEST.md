# MANIFEST — contenu du paquet & attestation de sanitisation

Paquet public d'Anamnèse, reconstruit à neuf (aucun historique git, aucune donnée
personnelle). Suite de tests : **403 passed**. Vérification finale :
`grep -rIiE "<identifiants personnels>" .` → **aucun hit**.

## Fichiers inclus

### Cœur (racine)
`memory.py` (dont `boot_brief` : briefing de démarrage unique, consommé par MCP,
CLI et hook SessionStart) `salience.py` `affect.py` `rubrics.py` `routing.py`
`facets_extract.py` `taxonomy.py` (taxonomie vivante : mutations transactionnelles
rename/reparent/merge/reclassify + journal borné + undo 1 cran + gardes de
distinctivité/masse) `brain_projection.py` `migrations.py` `run_migration.py`
`embeddings.py` `engine.py` `config.py` `cli.py` `mcp_server.py` `daemon.py`
(sommeil recâblé : REM à choix libre + jumeau fantôme) `dream_lab.py`
`dream_metrics.py` (expérience-rêve : menu stratifié, snapshot/neutralisation
d'état, métriques du sur-choix, verdict aux seuils PRÉ-ENREGISTRÉS — refuse de
conclure sous 20 nuits) `escalate.py` (escalade proactive : notification + brief de
diagnostic quand le watchdog détecte un outil tombé ; dédup à fenêtre 24 h ;
best-effort absolu) `consolidate.py` (`--max-turns 40`, allowlist nocturne durcie :
jardinage léger permis, fusion/reparent interdits la nuit) `consolidate_prompt.txt`
(étape JARDINAGE) `conftest.py` `loop.py` `health.py` (watchdog santé lecture-seule,
banner au boot de session ; signal primaire = vraie consolidation kv
`last_consolidation` ; déclenche l'escalade, jamais sous pytest) `anamnese`
(lanceur CLI) `requirements.txt`

### Scripts
`scripts/backup_memory.py` (backup daté : checkpoint WAL + rotation + chmod 600 +
avertissement même-volume ; destination hors-disque recommandée)

### Modules
`modules/__init__.py` `modules/registry.py` `modules/clock.py` `modules/proposed/circadian.py`

### Éval (harness, sans données)
`eval/__init__.py` `eval/run_eval.py` `eval/longmemeval.py` `eval/longmemeval_answer.py`
(étage answer-accuracy : lecteur + juge LLM locaux) `eval/heldout_eval.py` (éval
hors-échantillon anti biais in-sample, garde d'étanchéité `check_disjoint`)
`eval/benchmark.py` `eval/backfill_facets.py` `eval/route_sample.py` `eval/tune_facet.py`
`eval/tune_rubric.py` `eval/tune_weights.py` `eval/queries.example.jsonl` et
`eval/queries_heldout.example.jsonl` (exemples génériques — copiez vers
`eval/queries.jsonl` / `eval/queries_heldout.jsonl` et curez vos propres
requêtes-vérité ; jamais committés, .gitignore)

### Tests (50 fichiers, tous)
`tests/test_*.py` — DB temporaires uniquement (garde anti-vraie-base dans
conftest.py). Couvrent aussi : expérience-rêve (menu, parsing, invariant zéro-trace
du jumeau, métriques, verdict, migration dream_log, CLI, instrumentation Sonnet),
taxonomie vivante (mutations+undo, gardes, surface MCP, jardinage), boot_brief,
escalade, tag affectif à l'encodage, `--max-turns`.

### Cockpit (observatoire local, 4 vues)
`cockpit/server.js` (serveur Node natif zéro dépendance, SSE ; DB via
`ANAMNESE_DB`, racine du projet via `ANAMNESE_ROOT` — adaptez à votre
installation ; SQLite ouvert en `-readonly`, paramètres validés avant toute
interpolation) — APIs : `/api/brain` (cerveau 3D + calque MDT), `/api/memory`
(détail d'un souvenir), `/api/dreams` + `/api/dreams/verdict` (labo des rêves,
même source de vérité que le CLI), `/api/episodes` (explorateur), `/api/analytics`,
`/api/rubrics` (taxonomie), `/api/inventory`, `/api/sessions` + `/api/agents`
(transcripts LOCAUX de `~/.claude/projects` — vos propres sessions), `/api/stream`
(SSE). `cockpit/public/` : `index.html` `app.js` (dashboard) `brain.html` `brain.js`
(cerveau 3D : tooltip daté + panneau de détail + calque mémoire de travail)
`dreams.html` `dreams.js` (labo des rêves : nuits réel vs jumeau, verdict)
`memory.html` `memory.js` (explorateur mémoire) `nav.js` `detail.js` `theme.css`
`cockpit/public/vendor/three/{three.module.js, three.core.js, OrbitControls.js}`

### Docs & gabarits
`README.md` `ARCHITECTURE.md` `EVALUATION.md` `LICENSE` (MIT, « the authors »)
`.gitignore` `setup.sh`
`templates/com.anamnese.daemon.plist.example` `templates/com.anamnese.consolidate.plist.example`
`templates/com.anamnese.backup.plist.example` (backup nocturne launchd)
`templates/CLAUDE.md.example` (protocole de démarrage générique : seed auto-injecté
par hook SessionStart, routage de `memory_store` révélé + croissance délibérée de la
taxonomie, garde objectif/subjectif, `skill_save` à l'unblock)
`templates/skills/{audit,level-up,atelier}/` (3 skills optionnels génériques :
rapport d'écart hebdo, un-levier-par-semaine, atelier d'agents spécialisés avec
`roles.md` + `workflow-template.js` — chemins `~/hub/...` = placeholders à adapter)
`MANIFEST.md`

## Sanitisation effectuée (catégories de remplacement)

1. **Identités personnelles** : toute référence nominative au propriétaire →
   « l'utilisateur » (config, daemon, prompts, tests) ; aucune adresse e-mail présente.
2. **Projets personnels → placeholders génériques cohérents** (code, docstrings,
   commentaires, tests, mots-clés de routage) :
   - projet SaaS personnel → **DemoApp** (`projets/demoapp`) — y compris dans les
     tests récents (boot_brief, dream_log, orphans_report) ;
   - projet théorique personnel → **Continuum** (`projets/continuum`), noms propres
     associés → **Kaldrion / Solvane / Solvane-Stellaire** (fictifs) ;
   - corpus d'étude personnel → **Codex** (`savoir-codex`), vocabulaire du domaine →
     termes neutres (manuscrit, folio, glose, palimpseste…) ;
   - rubrique personnelle nominative → `personnel` ; concepts de projet nominatifs →
     termes génériques neutres ; domaine métier personnel dans les fixtures de
     tests → pricing DemoApp.
3. **Chemins codés en dur** `/Users/<compte>/...` → chemins relatifs au projet,
   `Path.home()`, `__dirname`, variables d'environnement (`ANAMNESE_ROOT`,
   `ANAMNESE_DB`) ou placeholders `$HOME/path/to/anamnese` (templates .plist,
   cockpit/server.js — dont le venv appelé par `/api/dreams/verdict`).
4. **Persona / identité** (config.py PERSONA, prompts daemon/consolidation) :
   neutralisée en persona générique appartenant à « l'utilisateur », sans référence
   personnelle ; à personnaliser par chaque utilisateur.
5. **Modèle par défaut** : modèle local personnel → `llama3.1:8b` neutre,
   surchargeable par `ANAMNESE_CHAT_MODEL`.
6. **Cockpit** : le serveur complet (4 vues) est désormais publié, avec les chemins
   du poste d'origine remplacés (racine → `__dirname`, projet → `ANAMNESE_ROOT`,
   préfixe des transcripts dérivé du `HOME` réel) et la marque du hub personnel →
   « Cockpit ». Les hooks, l'extension VS Code, les scripts et les données du poste
   d'origine restent exclus.
7. **Squelette de rubriques** (rubrics.SKELETON) : arbres d'exemple génériques,
   annoncés comme « à adapter à vos projets ».
8. **Skills** (`templates/skills/`) : versions génériques des rituels personnels —
   références au hub personnel → placeholders `~/hub/...` annoncés comme tels.

## Exclusions délibérées

`data/` (memory.db — souvenirs personnels), `dataset/` (LoRA), `.git/`, `.venv/`,
`.superpowers/`, `__pycache__/`, tout `*.db`, `.plist` personnels (remplacés par des
templates), `lex.py`, `ingest_papers.py`, `export_dataset.py` (l'appel correspondant a
été retiré de `consolidate.py`), `dashboard.py`, `consolidate.sh` (redondant avec
`consolidate.py`), `docs/superpowers/` (specs/plans personnels — remplacés par
ARCHITECTURE.md), `eval/data/`, `eval/queries.jsonl` et `eval/queries_heldout.jsonl`
(requêtes personnelles — contenu de la vraie base),
`eval/scorecard.json` (métriques de la base personnelle), et côté cockpit :
`hooks/`, `vscode-extension/`, `data/` (events.jsonl, logs, pid), scripts
`start.sh`/`stop.sh`/`rotate-events.sh`, backups `server.js.backup-*`, rapports
`.md` et captures du poste d'origine.

## Vérification

- `pytest` : 403 passed (DB temporaires, aucun accès à une base réelle).
- `node --check cockpit/server.js` : syntaxe OK.
- `grep -rIiE "<motifs personnels : noms, e-mails, projets, /Users/…>" .` : 0 hit
  (balayage élargi incluant les fichiers vendored).
