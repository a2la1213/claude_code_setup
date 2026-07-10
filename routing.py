"""Routage des épisodes vers les rubriques — règles corrigées + centroïde, SANS LLM.

Deux mécanismes, dans cet ordre :
1. RÈGLES déterministes sur (role, content). Correction du misroute historique :
   les `reference` façon Continuum (Kaldrion, Solvane, charge topologique…)
   vont dans `projets/continuum`, PAS dans `savoir-codex` ; seules les
   références EXPLICITES au corpus ancien vont dans codex — et la règle Codex
   est évaluée AVANT la règle Continuum (un paper du corpus citant
   incidemment « kaldrion » reste dans codex) ; les autres `reference`
   ne matchent AUCUNE règle et sont laissées au centroïde.
2. CENTROÏDE : cosinus de l'embedding vs les centroïdes non vides des rubriques
   (+ bonus additif doux si `rubrics.kind_hint == role`). PLANCHER (1B-harden) :
   meilleure conf <= 0 -> (None, 0.0) — jamais d'attache à conf négative, jamais
   de centroïde contaminé par un vecteur anti-corrélé. Le fallback GROSSIER au
   parent ne s'applique qu'à `0 < conf < config.ROUTE_MIN_CONF` ;
   racine sous seuil ou aucun centroïde -> (None, 0.0).

`route_all` = bootstrap en 2 PASSES : la passe règles attache d'abord (ça
construit les premiers centroïdes via rubrics.attach_episode), puis la passe
centroïde route les épisodes restants. Jamais de bucket « divers » :
`rubric_id NULL` est l'état neutre VALIDE (rejouable). Reprenable : un épisode
déjà routé n'est pas re-routé sauf `force=True`.

Toutes les fonctions prennent une connexion sqlite3 DÉJÀ OUVERTE sur une base
migrée + squelette seedé. L'attach/centroïde est délégué à rubrics.attach_episode
(jamais réimplémenté ici). Rien ne s'exécute à l'import.
"""

import re
import sqlite3

import config
import rubrics
from rubrics import _parse_embedding  # même parsing tolérant que l'attach
from salience import cosine

# Bonus additif doux quand rubrics.kind_hint == rôle de l'épisode (prior léger :
# il départage les quasi-ex-æquo sans jamais écraser une vraie différence).
KIND_HINT_BONUS = 0.05

# Mots-clés (minuscules, match par FRONTIÈRE DE MOT sur content.lower() —
# jamais en sous-chaîne brute : « interstellaire » ne matche pas « stellaire »).
# 1B-harden : les mots-clés Continuum sont des noms propres SPÉCIFIQUES
# uniquement — les génériques (genesis, continuum, cosmologie, stellaire)
# causaient du cross-talk (« Cosmologie du codex », « Genesis of black hole
# binaries » -> continuum à tort). Une règle déterministe à conf 0.9 ne doit
# se déclencher que sur un signal SANS ambiguïté ; les papers génériques sont
# routés par centroïde (passe 2), pas par règle.
CONTINUUM_KEYWORDS = (
    "kaldrion",
    "solvane",
    "solvane-stellaire",
    "charge topologique",
    "charge-topologique",
)
CODEX_KEYWORDS = (
    "manuscrit",
    "codex",
    "folio",
    "glose",
    "palimpseste",
    # termes codicologiques usuels
    "incunable",
    "colophon",
    "scriptorium",
    "enluminure",
)

# Projets connus nommables dans un `reasoning` : (mot-clé, rubrique).
PROJECT_KEYWORDS = (
    ("demoapp", "projets/demoapp"),
    ("anamnèse", "projets/anamnese"),
    ("anamnese", "projets/anamnese"),
    ("continuum", "projets/continuum"),
    ("codex", "savoir-codex"),
)


# Patterns compilés par mot-clé (cache module) : \b<kw>\b, métacaractères
# échappés. Les mots-clés multi-mots (« charge topologique ») restent matchés
# comme séquence, avec frontières aux deux bouts.
_KW_PATTERNS = {}


def _kw_pattern(kw):
    pat = _KW_PATTERNS.get(kw)
    if pat is None:
        pat = _KW_PATTERNS[kw] = re.compile(r"\b" + re.escape(kw) + r"\b")
    return pat


def _word_match(content, kw):
    """Mot-clé présent sur frontières de mot (insensible à la casse)."""
    return _kw_pattern(kw).search((content or "").lower()) is not None


def _contains_any(content, keywords):
    low = (content or "").lower()
    return any(_kw_pattern(kw).search(low) for kw in keywords)


# Règles ORDONNÉES (le premier match gagne) : (match_fn(role, content) -> bool,
# rubric_path, conf, keywords). `keywords` = les mots-clés susceptibles de
# déclencher la règle (None pour les règles purement par rôle) — utilisé par
# `route_report` pour attribuer chaque hit à son mot-clé déclencheur.
# L'ordre porte la correction : Codex est testée AVANT Continuum —
# un paper du corpus explicite (codex/folio/…) qui cite incidemment le
# « calendrier kaldrion » (#431/#432) doit gagner codex, alors que le
# vrai paper Continuum (Kaldrion Solvane-Stellaire, sans mot-clé du corpus)
# traverse la règle Codex sans matcher et tombe sur Continuum. Un
# `reasoning` qui nomme un projet est testé AVANT le `reasoning` générique.
RULES = (
    [
        (
            lambda role, content: role == "reference"
            and _contains_any(content, CODEX_KEYWORDS),
            "savoir-codex",
            0.9,
            CODEX_KEYWORDS,
        ),
        (
            lambda role, content: role == "reference"
            and _contains_any(content, CONTINUUM_KEYWORDS),
            "projets/continuum",
            0.9,
            CONTINUUM_KEYWORDS,
        ),
        (
            lambda role, content: role in ("reflection", "outreach", "dream", "thought"),
            "relation-identite",
            0.8,
            None,
        ),
    ]
    + [
        (
            lambda role, content, _kw=kw: role == "reasoning"
            and _word_match(content, _kw),
            path,
            0.75,
            (kw,),
        )
        for kw, path in PROJECT_KEYWORDS
    ]
    + [
        (lambda role, content: role == "reasoning", "meta-apprentissage", 0.7, None),
    ]
)


def route_by_rules(role, content):
    """Première règle qui matche -> (rubric_path, conf) ; sinon None."""
    for match_fn, rubric_path, conf, _keywords in RULES:
        if match_fn(role, content):
            return rubric_path, conf
    return None


def route_by_centroid(conn, embedding, kind_hint_role=None):
    """Rubrique au centroïde le plus proche -> (rubric_path, conf).

    - conf = cosinus (+ KIND_HINT_BONUS si `kind_hint == kind_hint_role`),
      bornée à 1.0 ;
    - PLANCHER (1B-harden) : meilleure conf <= 0 -> (None, 0.0) — jamais
      d'attache à conf négative, jamais de centroïde contaminé par un
      vecteur anti-corrélé ;
    - 0 < meilleure conf < config.ROUTE_MIN_CONF -> le PARENT de la meilleure
      (rattachement grossier), ou (None, 0.0) si elle est racine ;
    - embedding vide, aucun centroïde exploitable -> (None, 0.0).
    """
    if not embedding:
        return None, 0.0

    best_path, best_sim = None, None
    for path, kind_hint, raw in conn.execute(
        "SELECT path, kind_hint, centroid FROM rubrics WHERE centroid IS NOT NULL"
    ):
        centroid = _parse_embedding(raw)
        if not centroid or len(centroid) != len(embedding):
            continue
        sim = cosine(embedding, centroid)
        if kind_hint_role is not None and kind_hint == kind_hint_role:
            sim += KIND_HINT_BONUS
        if best_sim is None or sim > best_sim:
            best_path, best_sim = path, sim

    if best_path is None or best_sim <= 0:
        # Plancher : un cosinus <= 0 signifie « aucune affinité » — attacher
        # (même au parent) créerait une conf négative ET contaminerait le
        # centroïde avec un vecteur anti-corrélé. NULL est l'état neutre.
        return None, 0.0
    conf = min(best_sim, 1.0)
    if conf >= config.ROUTE_MIN_CONF:
        return best_path, conf
    if "/" in best_path:  # 0 < conf < seuil : rattachement grossier au parent
        return best_path.rsplit("/", 1)[0], conf
    return None, 0.0  # racine sous seuil : NULL, jamais de « divers »


def route_episode(conn, episode_row):
    """(rubric_path|None, conf) pour un épisode : règles d'abord, sinon centroïde.

    `episode_row` : mapping (sqlite3.Row ou dict) exposant au moins
    'role', 'content', 'embedding' (JSON brut).
    """
    ruled = route_by_rules(episode_row["role"], episode_row["content"])
    if ruled is not None:
        return ruled
    embedding = _parse_embedding(episode_row["embedding"])
    return route_by_centroid(conn, embedding, kind_hint_role=episode_row["role"])


def route_report(conn):
    """Rapport LECTURE SEULE de ce que la passe RÈGLES ferait — n'écrit RIEN.

    Pour chaque épisode de la base : ce que `route_by_rules` retournerait.
    La passe centroïde n'est PAS simulée (les centroïdes sont vides tant que
    rien n'a été routé — la simuler ici n'aurait pas de sens). Retourne :
      {"by_rule_counts": {rubric_path: n, ...},
       "by_keyword": {keyword: [episode_id, ...], ...},
       "unmatched": n}
    `by_keyword` groupe les hits par mot-clé déclencheur — tous les mots-clés
    de la règle GAGNANTE qui matchent l'épisode (pour relecture ciblée des
    cas limites avant le run réel). Ne modifie ni episodes ni rubrics :
    uniquement des SELECT.
    """
    report = {"by_rule_counts": {}, "by_keyword": {}, "unmatched": 0}
    for eid, role, content in conn.execute(
        "SELECT id, role, content FROM episodes ORDER BY id"
    ):
        for match_fn, rubric_path, _conf, keywords in RULES:
            if match_fn(role, content):
                report["by_rule_counts"][rubric_path] = (
                    report["by_rule_counts"].get(rubric_path, 0) + 1
                )
                for kw in keywords or ():
                    if _word_match(content, kw):
                        report["by_keyword"].setdefault(kw, []).append(eid)
                break
        else:
            report["unmatched"] += 1
    return report


def route_all(conn, now, episodes=None, force=False):
    """Bootstrap en 2 passes ; retourne {"by_rules", "by_centroid", "left_null"}.

    - `episodes` : ids à traiter (None = tous les épisodes de la table) ;
    - passe 1 (RÈGLES) : attache tous les matchés — c'est elle qui construit
      les premiers centroïdes ; passe 2 (CENTROÏDE) : route le reste ;
    - sans rubrique trouvée : `rubric_id` reste NULL (état neutre, rejouable) ;
    - reprenable : un épisode déjà routé (`rubric_id` non NULL) est sauté,
      sauf `force=True`.
    """
    stats = {"by_rules": 0, "by_centroid": 0, "left_null": 0}

    cur = conn.cursor()
    cur.row_factory = sqlite3.Row  # local au curseur : la connexion n'est pas mutée
    sql = "SELECT id, role, content, embedding, rubric_id FROM episodes"
    params = []
    if episodes is not None:
        ids = list(episodes)
        if not ids:
            return stats
        sql += " WHERE id IN (%s)" % ",".join("?" * len(ids))
        params = ids
    rows = cur.execute(sql + " ORDER BY id", params).fetchall()

    # Passe 1 — RÈGLES (construit les premiers centroïdes via attach_episode)
    remaining = []
    for row in rows:
        if row["rubric_id"] is not None and not force:
            continue
        ruled = route_by_rules(row["role"], row["content"])
        if ruled is not None:
            rubrics.attach_episode(conn, row["id"], ruled[0], ruled[1], now)
            stats["by_rules"] += 1
        else:
            remaining.append(row)

    # Passe 2 — CENTROÏDE sur le reste
    for row in remaining:
        embedding = _parse_embedding(row["embedding"])
        path, conf = route_by_centroid(conn, embedding, kind_hint_role=row["role"])
        if path is not None:
            rubrics.attach_episode(conn, row["id"], path, conf, now)
            stats["by_centroid"] += 1
        else:
            stats["left_null"] += 1  # NULL = état neutre valide, jamais « divers »

    return stats
