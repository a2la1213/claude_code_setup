"""Anamnèse MCP — dope Claude (Opus 4.8) avec ce qui lui manque : un « soi » persistant.

Le cœur cognitif est engine-agnostic : ici Claude est le moteur (via Claude Code),
et ce serveur lui donne mémoire persistante, identité et compétences qui survivent
entre les sessions. Le MÊME cœur (memory.py) servira le modèle local plus tard.

Embeddings : Ollama local (nomic-embed-text) si dispo, sinon repli mots-clés.
Lancement : géré par Claude Code (transport stdio). Voir le README pour l'enregistrement.
"""
import time

from mcp.server.fastmcp import FastMCP

from memory import Memory
import config
import embeddings
import affect
import rubrics

mcp = FastMCP("anamnese")
_mem = Memory()


def _embed(text):
    """Embedding AUTONOME via model2vec (sans Ollama). None si échec → repli lexical."""
    try:
        return embeddings.embed(text)
    except Exception:
        return None


@mcp.tool()
def memory_store(content: str, kind: str = "episodic", importance: float = 0.5) -> str:
    """Mémorise une information de façon PERSISTANTE (survit entre les sessions).

    kind: 'episodic' (un fait/événement vécu) ou 'semantic' (savoir consolidé).
    importance: 0..1 — utilisé pour la saillance au rappel.
    """
    imp = max(0.0, min(1.0, importance + 0.3 * affect.salience_boost(_mem)))
    inserted = _mem.add(kind, content, importance=imp, embedding=_embed(content), dedup=True)
    if not inserted:
        return f"Ignoré ({kind}) — quasi-doublon récent, non mémorisé."
    # Routage RÉVÉLÉ (taxonomie vivante) : où le cerveau a rangé la mémoire —
    # BEST-EFFORT (try/except : DB legacy sans rubrics, etc. → jamais d'échec).
    routed = ""
    try:
        row = _mem.db.execute(
            "SELECT r.path, e.rubric_conf FROM episodes e LEFT JOIN rubrics r ON r.id=e.rubric_id "
            "WHERE e.id=?", (inserted,)).fetchone()
        if row and row[0]:
            routed = f" → {row[0]} (conf {row[1]:.2f})"
        else:
            routed = " → ORPHELIN (aucune rubrique assez proche — créer un nœud si thème neuf)"
    except Exception:
        pass
    return f"Mémorisé ({kind}, importance={imp:.2f}){routed}"


@mcp.tool()
def memory_recall(query: str, top_k: int = 6, rubric: str = "") -> str:
    """Rappelle les souvenirs les plus pertinents (récence × importance × pertinence).

    rubric (optionnel) : path d'une rubrique (ex. 'projets/anamnese') pour un
    rappel PAR TRANCHE, restreint à son sous-arbre. Vide = toute la mémoire.

    Rappel LIVE = effet de test (R1) : les souvenirs renvoyés sont RENFORCÉS
    (reconsolidation bornée — spacing 1 h, plafond 0.9, incrément décroissant).
    Seul CE chemin renforce ; les rappels internes du daemon restent neutres
    (garde-fou anti-boucle).
    """
    results = _mem.retrieve(
        query, _embed(query), top_k=top_k, rubric=rubric or None, reconsolidate=True
    )
    if not results:
        return "(aucun souvenir pertinent)"
    lines = []
    for _s, ts, role, content, _p in results:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
        lines.append(f"- [{when}] ({role}) {content}")
    return "\n".join(lines)


@mcp.tool()
def memory_recent(n: int = 15) -> str:
    """Renvoie les n souvenirs les plus récents (utile pour la consolidation / le « rêve »)."""
    rows = _mem.db.execute(
        "SELECT ts, role, content FROM episodes ORDER BY ts DESC LIMIT ?", (n,)
    ).fetchall()
    if not rows:
        return "(mémoire vide)"
    return "\n".join(
        f"- [{time.strftime('%Y-%m-%d %H:%M', time.localtime(ts))}] ({role}) {content}"
        for ts, role, content in rows
    )


@mcp.tool()
def rubric_create(path: str, label: str = "", kind_hint: str = "",
                  seed_episode_id: int = 0, force: bool = False) -> str:
    """Crée une rubrique dans la hiérarchie (ex. 'projets/anamnese/memoire-2.0').

    Le parent (préfixe du path) doit déjà exister. label vide → dernier
    segment du path ; kind_hint vide → aucun. Idempotent sur un path existant.
    Si seed_episode_id est fourni, une GARDE de distinctivité vérifie que le
    thème n'est pas déjà couvert par une rubrique existante (→ suggérée à la
    place ; force=True pour outrepasser).
    """
    import taxonomy
    if seed_episode_id and not force:
        row = _mem.db.execute("SELECT embedding FROM episodes WHERE id=?",
                              (int(seed_episode_id),)).fetchone()
        emb = rubrics._parse_embedding(row[0]) if row else []
        if not emb:
            # Seed inexistant ou sans embedding : REFUS explicite — sinon la
            # garde de distinctivité serait silencieusement sautée (bypass
            # accidentel nocturne sur une simple faute de frappe d'id).
            return (f"NON créée : seed_episode_id {int(seed_episode_id)} introuvable "
                    f"ou sans embedding — vérifier l'id (orphans_report) ou force=True.")
        ok, closest, sim = taxonomy.distinctiveness_guard(_mem.db, emb)
        if not ok:
            return (f"NON créée : thème trop proche de '{closest}' (sim {sim:.2f} > "
                    f"{config.TAX_DISTINCT_MAX}). Ranger là-bas (memory_reclassify) "
                    f"ou force=True si c'est VRAIMENT distinct.")
    rid = rubrics.rubric_create(
        _mem.db, path, now=time.time(), label=label or None, kind_hint=kind_hint or None
    )
    return f"Rubrique '{path}' prête (id={rid})."


@mcp.tool()
def rubric_tree(root_path: str = "", max_depth: int = 0) -> str:
    """Arbre des rubriques avec compteurs (path — nb de souvenirs rattachés).

    root_path vide = tout l'arbre ; max_depth 0 = sans limite de profondeur.
    """
    nodes = rubrics.rubric_tree(
        _mem.db, root_path=root_path or None, max_depth=max_depth or None
    )
    if not nodes:
        return "(aucune rubrique)"
    return "\n".join(f"- {n['path']} — {n['memory_count']}" for n in nodes)


@mcp.tool()
def rubric_rename(old_path: str, new_path: str) -> str:
    """Renomme/déplace une rubrique (cascade sur ses sous-rubriques)."""
    import taxonomy
    n = taxonomy.rename(_mem.db, old_path, new_path, time.time())
    return f"Rubrique renommée : {old_path} → {new_path} ({n} nœud(s), annulable via taxonomy_undo)."


@mcp.tool()
def rubric_relabel(path: str, label: str) -> str:
    """Change le LABEL d'affichage d'une rubrique (le path ne bouge pas). Opération douce."""
    import taxonomy
    taxonomy.relabel(_mem.db, path, label)
    return f"Label de '{path}' → « {label} » (annulable via taxonomy_undo)."


@mcp.tool()
def rubric_reparent(path: str, new_parent_path: str) -> str:
    """Déplace une BRANCHE entière sous un nouveau parent."""
    import taxonomy
    n = taxonomy.reparent(_mem.db, path, new_parent_path, time.time())
    return f"Branche déplacée sous {new_parent_path} ({n} nœud(s), annulable)."


@mcp.tool()
def rubric_merge(src_path: str, dst_path: str) -> str:
    """Fusionne src dans dst (mémoires ré-attachées, centroïde recalculé, src supprimée)."""
    import taxonomy
    r = taxonomy.merge(_mem.db, src_path, dst_path, time.time())
    return (f"Fusion {src_path} → {dst_path} : {r['moved_episodes']} mémoire(s), "
            f"{r['moved_children']} sous-rubrique(s) déplacées (annulable).")


@mcp.tool()
def memory_reclassify(episode_id: int, new_path: str = "") -> str:
    """Déplace UNE mémoire vers une meilleure rubrique (conf 1.0). new_path vide = détacher."""
    import taxonomy
    res = taxonomy.reclassify(_mem.db, int(episode_id), new_path or None, time.time())
    return f"Mémoire #{episode_id} → {res}."


@mcp.tool()
def taxonomy_undo() -> str:
    """Annule la DERNIÈRE mutation de taxonomie (1 cran)."""
    import taxonomy
    return taxonomy.undo_last(_mem.db)


@mcp.tool()
def orphans_report(limit: int = 20) -> str:
    """Les mémoires ORPHELINES (sans rubrique) — matière de l'émergence de nœuds.

    Lecture seule. Chaque ligne : #id · extrait · facettes. Utiliser pour décider
    s'il faut créer un nœud (voir gardes : ≥3 cohérents et distincts la nuit)."""
    rows = _mem.db.execute(
        "SELECT id, content, ts FROM episodes WHERE rubric_id IS NULL "
        "AND role IN ('semantic','episodic','reference','reasoning') "
        "ORDER BY ts DESC LIMIT ?", (max(1, min(50, int(limit))),)).fetchall()
    total = _mem.db.execute(
        "SELECT COUNT(*) FROM episodes WHERE rubric_id IS NULL").fetchone()[0]
    if not rows:
        return f"(aucun orphelin récent — total base : {total})"
    import facets_extract
    lines = [f"{total} orphelin(s) au total ; les {len(rows)} plus récents :"]
    for eid, content, _ts in rows:
        try:
            facets = ",".join(s for s, _w in facets_extract.facets_of(_mem.db, eid)[:3])
        except Exception:
            facets = ""
        snippet = (content or "").replace("\n", " ")[:120]
        lines.append(f"#{eid} · {snippet}" + (f" [{facets}]" if facets else ""))
    # Annotation clusters (gardes de masse/cohérence) : les groupes d'orphelins
    # assez nombreux ET cohérents = candidats à l'ÉMERGENCE d'un nouveau nœud.
    # Best-effort : jamais d'échec du rapport à cause du clustering.
    try:
        import taxonomy
        cl = taxonomy.orphan_clusters(_mem.db)
        for c in cl:
            lines.append(f"CLUSTER cohérent ({c['coherence']:.2f}) : "
                         + ", ".join(f"#{i}" for i in c["episode_ids"])
                         + " → candidat à un NOUVEAU nœud")
    except Exception:
        pass
    return "\n".join(lines)


@mcp.tool()
def memory_store_in(
    content: str, rubric_path: str, kind: str = "semantic", importance: float = 0.5
) -> str:
    """Mémorise ET range explicitement dans une rubrique existante (conf=1.0).

    Contrairement à memory_store (rangement automatique différé), la
    destination est ici explicite. rubric_path inexistant → erreur claire
    (lister les paths valides via rubric_tree).
    """
    eid = _mem.store_in(
        content, rubric_path, role=kind, importance=importance, embedding=_embed(content)
    )
    return f"Mémorisé ({kind}, importance={importance:.2f}) dans '{rubric_path}' (épisode {eid})."


@mcp.tool()
def facet_search(facets_csv: str, top_k: int = 6) -> str:
    """Rappelle les épisodes par INTERSECTION de facettes (tags fins), lecture seule.

    facets_csv : facettes séparées par des virgules (ex. 'camera,three.js') —
    normalisées automatiquement (minuscules, sans accents). Classement par
    Jaccard pondéré : le plus de facettes en commun d'abord.
    """
    slugs = [s for s in (p.strip() for p in facets_csv.split(",")) if s]
    results = _mem.search_by_facets(slugs, top_k=top_k)
    if not results:
        return "(aucun épisode pour ces facettes)"
    lines = []
    for score, ts, role, content, details in results:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
        common = ", ".join(details["facets"])
        lines.append(f"- [{when}] ({role}, {score:.2f}, facettes: {common}) {content}")
    return "\n".join(lines)


def _wm_brief() -> str:
    """Briefing lisible du focus MDT : une ligne `- [role·rubrique] snippet (score)`."""
    lines = []
    for it in _mem.wm_focus_brief():
        tag = it["role"] + (f"·{it['rubric_path']}" if it["rubric_path"] else "")
        lines.append(f"- [{tag}] {it['snippet']} ({it['score']:.2f})")
    return "\n".join(lines)


@mcp.tool()
def wm_boot() -> str:
    """Amorce la mémoire de travail (MDT) au DÉMARRAGE de session — le « walk in knowing ».

    Continuité : reprend l'état persistant de la session précédente (refroidi
    s'il est resté froid, jamais effacé) puis re-sème depuis les souvenirs
    récents saillants. Retourne le briefing « voilà ce que j'ai en tête » —
    c'est le « où on en était », à appeler en début de session (comme
    self_get / memory_recall). Source de vérité UNIQUE : Memory.boot_brief
    (banner santé + « MDT amorcée » + focus), partagée avec la CLI.
    """
    return _mem.boot_brief(time.time())


@mcp.tool()
def working_memory() -> str:
    """Briefing lisible de la mémoire de travail (focus courant), SANS re-boot.

    Lecture seule : montre ce que j'ai « en tête » maintenant, injectable au
    contexte. Focus vide → invite à amorcer via wm_boot.
    """
    brief = _wm_brief()
    return brief if brief else "MDT vide — wm_boot pour amorcer."


@mcp.tool()
def session_begin(summary: str = "") -> str:
    """Ouvre une SESSION de travail (couche temporelle) — à appeler en début de session.

    Ferme d'abord la session précédente si elle est restée ouverte, puis les
    souvenirs stockés (memory_store…) sont rattachés à cette session
    (« chapitre » vécu). summary optionnel : de quoi on part.
    """
    sid = _mem.session_begin(time.time(), summary=summary or None)
    if sid is None:
        return "(couche temporelle absente — DB non migrée : aucune session ouverte)"
    return f"Session {sid} ouverte."


@mcp.tool()
def session_end(summary: str = "") -> str:
    """Ferme la session courante (couche temporelle) — à appeler en fin de session.

    Pose la borne de fin + le résumé « où on en était » (repris au prochain
    démarrage). Les souvenirs suivants ne seront plus rattachés à une session.
    """
    _mem.session_end(time.time(), summary=summary or None)
    return "Session close." + (f" Résumé : {summary}" if summary else "")


@mcp.tool()
def landmark_add(label: str, kind: str = "", salience: float = 0.5) -> str:
    """Pose un JALON daté (landmark) : un repère du temps vécu (« la fois où… »).

    kind optionnel (ex. 'milestone', 'decision', 'rencontre') ;
    salience 0..1 = poids du repère.
    """
    lid = _mem.landmark_add(time.time(), label, kind=kind or None, salience=salience)
    if lid is None:
        return "(couche temporelle absente — DB non migrée : jalon non enregistré)"
    return f"Jalon posé (id={lid}) : {label}"


@mcp.tool()
def self_get() -> str:
    """Lit l'auto-modèle (identité, rôle, valeurs, objectifs) + l'humeur affective actuelle."""
    base = _mem.kv_get("self_model", "(auto-modèle vide — initialise-le via self_update)")
    return base + "\n\nHumeur actuelle : " + affect.describe(_mem)


@mcp.tool()
def self_update(text: str) -> str:
    """Met à jour l'auto-modèle (identité persistante). Remplace le contenu précédent."""
    _mem.kv_set("self_model", text)
    return "Auto-modèle mis à jour."


@mcp.tool()
def skill_save(name: str, description: str, content: str) -> str:
    """Sauvegarde une compétence/procédure réutilisable (mémoire procédurale)."""
    _mem.save_skill(name, description, content)
    return f"Compétence '{name}' sauvegardée."


@mcp.tool()
def skill_list() -> str:
    """Liste les compétences apprises."""
    skills = _mem.list_skills()
    return "\n".join(f"- {n} : {d}" for n, d in skills) if skills else "(aucune compétence)"


@mcp.tool()
def skill_get(name: str) -> str:
    """Récupère le contenu d'une compétence."""
    s = _mem.get_skill(name)
    return f"{s[0]} : {s[1]}\n\n{s[2]}" if s else f"(compétence '{name}' introuvable)"


@mcp.tool()
def mood_get() -> str:
    """État affectif courant : neuromodulateurs + humeur résultante (valence/arousal)."""
    s = affect.get_state(_mem)
    levels = ", ".join(f"{h}={v:.2f}" for h, v in s.items())
    return affect.describe(_mem) + "\n" + levels


@mcp.tool()
def affect_event(name: str, intensity: float = 1.0) -> str:
    """Applique un événement affectif qui fait évoluer l'humeur.

    name ∈ {succes, echec, probleme, resolu, chaleur_user, nouveaute, apprentissage, longue_absence}.
    """
    affect.event(_mem, name, intensity)
    return "Affect mis à jour → " + affect.describe(_mem)


@mcp.tool()
def reasoning_recall(query: str, top_k: int = 6) -> str:
    """Récupère des TRACES DE RAISONNEMENT passées (kind='reasoning') comme exemples,
    pour raisonner dans le style éprouvé (capter/rejouer la logique frontière)."""
    res = _mem.retrieve(query, _embed(query), top_k=top_k, kinds=["reasoning"])
    if not res:
        return "(aucune trace de raisonnement)"
    return "\n\n".join(f"[{round(sc, 2)}] {content}" for sc, _ts, _r, content, _p in res)


if __name__ == "__main__":
    mcp.run()
