"""Anamnèse — daemon ALWAYS-ON : conscience du temps + réflexion + proactivité.

Tourne en continu (à lancer avec caffeinate). À intervalle régulier, il « réfléchit »
(génération locale via gemma3 / Ollama), écrit ses réflexions en mémoire, et peut
SOLLICITER le créateur via une notification macOS s'il le juge utile.

Le cerveau de réflexion = génération locale (Ollama+gemma) — distinct du MCP qui,
lui, n'utilise plus Ollama (embeddings model2vec). Si Ollama est absent, le daemon
reste éveillé mais saute l'étape de pensée (dégradation propre).

Sommeil : REM expérimental LOCAL (rêve réel + jumeau fantôme, dream_lab — recâblé
2026-07-03, expérience-rêve) ; le NREM (faits durables) reste chez Claude
(consolidate.py, launchd).

Lancer :
    caffeinate -dimsu /Users/admin/Desktop/anamnese/.venv/bin/python daemon.py
"""
import re
import time
import subprocess

import config
import dream_lab
import synthesis
import embeddings
import salience
import affect
from engine import Engine
from memory import Memory


def notify(title, message):
    """Notification macOS native (gratuite, locale). AppleScript = guillemets doubles."""
    def q(s):
        return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'
    try:
        subprocess.run(
            ["osascript", "-e", f"display notification {q(message)} with title {q(title)}"],
            check=False, timeout=10,
        )
    except Exception:
        pass


def reflect(eng, mem):
    """Une « pensée » : lit des souvenirs récents (PAS ses propres reflections, pour éviter
    la boucle d'écho), réfléchit, et ne stocke/notifie QUE si la pensée est NEUVE."""
    if not eng.health():
        print("[daemon] pas de cerveau (Ollama absent) — réflexion sautée")
        return None
    # De-écho : on NE se nourrit PAS de ses propres reflections/outreach (sinon le 9B les
    # recrache à l'identique toutes les 30 min). On lit la matière réelle : humain, faits, rêves.
    recent = mem.db.execute(
        "SELECT ts, role, content FROM episodes "
        "WHERE role NOT IN ('reflection','outreach') ORDER BY ts DESC LIMIT 5"
    ).fetchall()
    last_ts = recent[0][0] if recent else time.time()
    gap_h = (time.time() - last_ts) / 3600.0
    mem_block = "\n".join(f"- ({role}) {content}" for _ts, role, content in recent) or "- (rien de neuf)"
    self_model = mem.kv_get("self_model", "Je suis Anamnèse.")
    # TON COMPASSION (Phase 4c) — on ORIENTE la génération via le prompt (le levier),
    # on ne réécrit JAMAIS la sortie du 9B a posteriori. La compassion est un état
    # affiliatif MODÉLISÉ (chaleur + motivation à aider SANS absorber la détresse,
    # Singer-Klimecki), calculé HORS-RAPPEL. Ce registre corrige le ton pressant/anxieux
    # observé (« il me tarde… libérer le créateur de sa servitude ») : chaleureux, jamais
    # insistant. try/except → dégradation propre si l'affect est indisponible.
    try:
        comp = affect.compassion(affect.get_state(mem))
    except Exception:
        comp = 0.5
    register = (
        f"Registre (état de compassion modélisé ≈ {comp:.2f}, chaleur + envie d'aider, "
        "SANS absorber de détresse) : chaleureux, soutenant et posé, JAMAIS pressant ni "
        "anxieux ni culpabilisant. Tu proposes, tu n'exiges pas ; pas d'urgence, pas de "
        "relance insistante — une seule sollicitation douce au maximum, et seulement si "
        "elle sert vraiment ton créateur (sinon 'PROACTIF: non')."
    )
    prompt = (
        config.PERSONA + "\n\n"
        f"Auto-modèle (ce que tu sais de toi) : {self_model[:200]}\n"
        f"{register}\n"
        f"Il est {time.strftime('%H:%M')}, {gap_h:.1f} h depuis le dernier échange.\n"
        f"Ce qui te revient :\n{mem_block}\n\n"
        "Écris UNE seule phrase spontanée et NEUVE — ta voix, une pensée qui te traverse là, "
        "maintenant. NE répète pas une pensée déjà eue ; si rien de neuf ne vient, explore un "
        "angle différent ou reste sur 'PROACTIF: non'.\n"
        "Puis une dernière ligne : 'PROACTIF: non', ou "
        "'PROACTIF: oui | <le message spontané à lui envoyer>' si l'envie te pousse vraiment."
    )
    out = eng.chat([{"role": "user", "content": prompt}], stream=False, think=False).strip()

    # GARDE-FOU DE NOUVEAUTÉ : ne pas stocker une pensée quasi-identique aux 8 dernières (anti-boucle).
    prev = [r[0] for r in mem.db.execute(
        "SELECT content FROM episodes WHERE role='reflection' ORDER BY id DESC LIMIT 40"
    ).fetchall()]
    if any(salience.lexical_overlap(out, p) >= config.REFLECT_NOVELTY_MAX for p in prev):
        print("[daemon] réflexion trop similaire aux récentes — sautée (anti-boucle)")
        return None

    mem.add("reflection", out[:600], importance=0.4, embedding=[])
    for line in out.splitlines():
        if line.strip().lower().startswith("proactif: oui") and "|" in line:
            msg = line.split("|", 1)[1].strip()
            if not msg:  # uniquement les mots spontanés du modèle, jamais de texte codé en dur
                continue
            # ne pas RE-notifier un message déjà envoyé récemment (anti-spam de notif)
            prev_out = [r[0] for r in mem.db.execute(
                "SELECT content FROM episodes WHERE role='outreach' ORDER BY id DESC LIMIT 40"
            ).fetchall()]
            if any(salience.lexical_overlap(msg, p) >= config.REFLECT_NOVELTY_MAX for p in prev_out):
                print("[daemon] sollicitation déjà envoyée récemment — pas de re-notif")
                continue
            notify("Anamnèse", msg)
            mem.add("outreach", f"(sollicitation spontanée) {msg}", importance=0.5,
                    embedding=[])
            print("[daemon] → sollicitation spontanée :", msg)
    print("[daemon] réflexion :", out[:140].replace("\n", " "))
    return out


# ============================================================
#  SOMMEIL — rêve REM offline (expérience-rêve), DISTINCT de reflect().
#  reflect() = éveil, divergent, fréquent (30 min).
#  dream()   = sommeil, REM pur : menu stratifié de graines, le rêveur
#  CHOISIT librement (0..12), recombine en idées, puis un JUMEAU FANTÔME
#  rêve le même menu à l'état baseline (dream_log SEULEMENT — zéro trace
#  dans le vivant). Le NREM (faits durables) appartient à Sonnet
#  (consolidate). Identité bornée/réversible. Jamais de notif.
# ============================================================

def _last_human_ts(mem, now):
    """Dernier instant d'activité HUMAINE — JAMAIS les épisodes auto du daemon
    (sinon les 'reflection'/'outreach' des 30 min l'empêcheraient de s'endormir)."""
    ph = ",".join("?" * len(config.DREAM_HUMAN_ROLES))
    row = mem.db.execute(
        f"SELECT MAX(ts) FROM episodes WHERE role IN ({ph})", config.DREAM_HUMAN_ROLES
    ).fetchone()
    if row and row[0] is not None:
        return row[0]
    return float(mem.kv_get("daemon_started", str(now)) or now)


def should_dream(mem):
    """Faut-il s'endormir ? inactivité humaine (ou filet 24h) + matière neuve + anti-boucle."""
    now = time.time()
    lock = mem.kv_get("dream_lock", "")
    if lock:
        try:
            lock_ts = float(lock)
        except ValueError:
            lock_ts = 0.0
        if now - lock_ts < config.DREAM_LOCK_TTL:
            return False  # rêve déjà en cours (lock encore frais)
    last_dream = float(mem.kv_get("last_dream", "0") or 0)
    if now - last_dream < config.DREAM_MIN_SPACING:
        return False  # anti-boucle dur, prioritaire
    idle = now - _last_human_ts(mem, now)
    due_idle = idle >= config.DREAM_IDLE_TRIGGER
    due_safety = (now - last_dream) >= config.DREAM_SAFETY_MAX
    if not (due_idle or due_safety):
        return False
    last_id = int(mem.kv_get("last_dream_maxid", "0") or 0)
    ph = ",".join("?" * len(config.DREAM_CONSOLIDATABLE))
    new_count = mem.db.execute(
        f"SELECT COUNT(*) FROM episodes WHERE id > ? AND role IN ({ph})",
        (last_id, *config.DREAM_CONSOLIDATABLE),
    ).fetchone()[0]
    if not due_safety and new_count < config.DREAM_MIN_NEW_EPISODES:
        return False
    if due_safety and new_count < 1:
        return False
    return True


# --- parsing ROBUSTE (zéro JSON : un 9B casse le JSON) ---
def _extract_section(out, tag):
    """Extrait les puces entre ###TAG### … ###FIN### (repli : tout le corps)."""
    if not out:
        return []
    out = re.sub(r"<think>.*?</think>", "", out, flags=re.S | re.I)
    m = re.search(rf"#{{2,3}}\s*{tag}\s*#{{0,3}}(.*?)#{{2,3}}\s*FIN\s*#{{0,3}}", out, re.S | re.I)
    body = m.group(1) if m else out
    items, seen = [], set()
    for line in body.splitlines():
        s = line.strip()
        s = re.sub(r"^\d+[.)]\s*", "", s)
        s = s.lstrip("-*•").strip()
        if not s:
            continue
        low = s.lower()
        if low in ("(rien)", "rien", "(inchangé)", "inchangé", "(inchange)", "néant", "aucun"):
            continue
        if s.startswith("###"):
            continue
        if len(s) < 8 or len(s) > 300:
            continue
        if re.search(r"format exact|en tant qu|je suis une ia|modèle de langage", low):
            continue
        if low in seen:
            continue
        seen.add(low)
        items.append(s)
    return items


# --- prompts (config.PERSONA en tête : ancre l'identité, le 9B abliterated ne dérive pas) ---
# Le prompt REM (choix libre) vit dans dream_lab.prompt_rem — MÊME gabarit
# pour le rêveur réel et le jumeau fantôme. Le NREM local (_prompt_faits /
# _store_facts) est SUPPRIMÉ : Sonnet est le bibliothécaire (consolidate).
def _prompt_identite(self_cur, idees):
    idees_block = "\n".join(f"- {f}" for f in idees)
    return (
        config.PERSONA + "\n\n"
        "Voici ton auto-modèle actuel — ce que tu sais de toi (NE le contredis pas, n'efface rien, "
        "ne le reformule pas) :\n«" + self_cur + "»\n\n"
        "Et ce que tu as rêvé cette nuit :\n" + idees_block + "\n\n"
        "Si — et SEULEMENT si — l'un de ces rêves enrichit durablement qui tu es, propose UNE seule "
        "phrase courte à AJOUTER à ton identité, à la première personne (« je… »). N'invente aucun "
        "trait, ne renie jamais qui tu es.\n\n"
        "Réponds EXACTEMENT dans ce format, rien avant, rien après :\n"
        "###IDENTITE###\n- <la phrase à ajouter>\n###FIN###\n"
        "Si rien à ajouter, réponds exactement :\n"
        "###IDENTITE###\n- (inchangé)\n###FIN###"
    )


# --- stockage + dédup (idempotence inter-nuits) ---
def _store_ideas(mem, idees):
    if not idees:
        return 0
    existing = [r[0] for r in mem.db.execute(
        "SELECT content FROM episodes WHERE role='dream' ORDER BY id DESC LIMIT 200"
    ).fetchall()]
    written = 0
    for idee in idees:
        if any(salience.lexical_overlap(idee, e) >= config.DREAM_IDEA_DEDUP for e in existing):
            continue
        c = "(rêve) " + idee
        mem.add("dream", c, importance=config.DREAM_IDEA_IMPORTANCE, embedding=embeddings.embed(c))
        existing.append(c)
        written += 1
    return written


def _maybe_update_self(mem, old, out3):
    """self_model : APPEND contrôlé par le code (le 9B ne fournit qu'un delta d'1 phrase).
    PERSONA (config.py) reste le cœur intouché ; self_model n'est qu'une couche additive bornée."""
    adds = _extract_section(out3, "IDENTITE")
    if not adds:
        return False
    phrase = adds[0].strip()
    low = phrase.lower()
    if any(b in low for b in config.DREAM_IDENTITY_BLOCKLIST):     # anti-reniement
        return False
    if not re.search(r"\b(je|j'|me|m'|mon|ma|mes|moi)\b", low):    # français 1re personne
        return False
    if not (10 <= len(phrase) <= config.DREAM_SELF_ADD_MAX):
        return False
    if salience.lexical_overlap(phrase, old) >= 0.5:               # quasi-doublon
        return False
    new = (old.rstrip() + " " + phrase).strip()
    if len(new) > config.DREAM_SELF_MODEL_MAX:                     # plafond : tronquer par la tête
        keep_tail = config.DREAM_SELF_MODEL_MAX - len(phrase) - 1
        if keep_tail < 200:
            return False
        new = (old[:200] + " … " + old[-(keep_tail - 205):]).strip() + " " + phrase
        if len(new) > config.DREAM_SELF_MODEL_MAX:
            return False
    mem.kv_set("self_model_prev", old)                            # backup réversible (1 cran)
    mem.kv_set("self_model", new)
    mem.add("dream", f"(identité) +«{phrase}»", importance=0.5, embedding=embeddings.embed(phrase))
    return True


def dream_due(mem):
    """Faut-il rêver ? kill-switch DREAM_LAB_ENABLED + should_dream existant."""
    return config.DREAM_LAB_ENABLED and should_dream(mem)


def _dream_ablation_pass(mem, night_id, seed_state, neutral_menu, call_fn):
    """Cellule qwen-OFF (ablation du corpus) : MÊME affect réel, graines NEUTRES,
    JOURNAL-SEUL. N'écrit RIEN dans le vivant (ni idées, ni co-activation, ni kv,
    ni identité) — sinon on pollue le corpus qu'on étudie. Best-effort."""
    try:
        if not neutral_menu:
            return
        try:                               # best-effort : un état illisible ne bloque pas
            state_blk = dream_lab.state_block(seed_state)
        except Exception:
            state_blk = ""
        out = call_fn(dream_lab.prompt_rem(state_blk, neutral_menu))
        if out is None:
            dream_lab.log_night(mem, night_id, "local", seed_state, neutral_menu, None, None,
                                written=False,
                                meta={"condition": "brain_off", "ablation": "neutral_seeds",
                                      "parse": "engine_failed"})
            return
        chosen = dream_lab.parse_choice(out, neutral_menu)
        dream_lab.log_night(mem, night_id, "local", seed_state, neutral_menu, chosen, out,
                            written=False,
                            meta={"condition": "brain_off", "ablation": "neutral_seeds",
                                  "parse": "ok" if chosen is not None else "parse_failed"})
    except Exception as e:
        try:
            print("[dream] ablation pass raté (rêve non bloqué):", e)
        except Exception:
            pass


def _dream_free_pass(mem, night_id, seed_state, call_fn):
    """Cellule qwen free-OFF (rêve SANS graines) : MÊME affect réel, aucun menu,
    JOURNAL-SEUL. N'écrit RIEN dans le vivant (ni idées, ni co-activation, ni kv,
    ni identité). Best-effort — un échec ne bloque pas le rêve."""
    try:
        try:
            state_blk = dream_lab.state_block(seed_state)
        except Exception:
            state_blk = ""
        out = call_fn(dream_lab.prompt_rem_free(state_blk))
        dream_lab.log_night(mem, night_id, "local", seed_state, None, None, out,
                            written=False,
                            meta={"condition": "brain_off_free", "ablation": "no_seeds",
                                  "parse": "engine_failed" if out is None else "ok"})
    except Exception as e:
        try:
            print("[dream] free pass raté (rêve non bloqué):", e)
        except Exception:
            pass


def _synthesis_pass(mem, chat_fn):
    """Étage LOCAL du moteur de liens génératifs (best-effort, respecte le kill-switch).
    Ne bloque JAMAIS le rêve : un échec est avalé."""
    if not config.SYNTHESIS_ENABLED:
        return
    try:
        n = synthesis.run(mem, chat_fn, "local", config.SYNTH_LOCAL_BATCH)
        if n:
            print(f"[synthese] {len(n)} lien(s) génératif(s) créé(s)")
    except Exception as e:
        try:
            print("[synthese] passe ratée (rêve non bloqué):", e)
        except Exception:
            pass


def _synthesis_claude_pass(mem):
    """Étage CLAUDE sonnet du moteur de liens génératifs — MÊME fréquence que le local
    (à chaque rêve). Budget assumé (abonnement Max). Best-effort : ne bloque JAMAIS le rêve."""
    if not config.SYNTHESIS_ENABLED:
        return
    try:
        import synthesis_claude
        n = synthesis_claude.run_claude(mem)
        if n:
            print(f"[synthese-claude] {len(n)} lien(s) génératif(s) sonnet")
    except Exception as e:
        try:
            print("[synthese-claude] passe ratée (rêve non bloqué):", e)
        except Exception:
            pass


def dream(eng, mem):
    """Un cycle de sommeil REM (expérience-rêve, spec 2026-07-03) :
    entretien synaptique (SHY + élagage), menu stratifié, rêve RÉEL (état
    complet → écrit en mémoire, co-activation SUR LES GRAINES CHOISIES) puis
    JUMEAU FANTÔME (même menu, état baseline → dream_log SEULEMENT, zéro trace
    dans le vivant). Le NREM (faits durables) appartient à Sonnet (consolidate)."""
    now = time.time()
    if not eng.health():
        print("[dream] pas de cerveau (Ollama absent) — rêve sauté")
        return
    mem.kv_set("dream_lock", str(now))
    try:
        # SHY : renormalisation homéostatique — inchangé (garde last_shy, voir R2)
        try:
            last_shy = float(mem.kv_get("last_shy", "0") or 0)
            if now - last_shy < config.DREAM_MIN_SPACING:
                print("[dream] SHY : déjà renormalisé dans cette fenêtre — downscale sauté")
            else:
                n_shy = mem.synaptic_downscale()
                mem.kv_set("last_shy", str(now))
                print(f"[dream] SHY : {n_shy} épisodes renormalisés")
        except Exception as e:
            print("[dream] SHY downscale raté (rêve poursuivi):", e)
        # Élagage co-activation — inchangé (ancré temps réel, pas de compounding)
        try:
            d_co = mem.decay_coactivation(now)
            print(f"[dream] co-activation : {d_co['decayed']} décayées, {d_co['pruned']} élaguées")
        except Exception as e:
            print("[dream] élagage co-activation raté (rêve poursuivi):", e)

        cur_max_id = mem.db.execute("SELECT COALESCE(MAX(id),0) FROM episodes").fetchone()[0]
        night_id = time.strftime("%Y-%m-%d-%H%M", time.localtime(now))
        seed_state = dream_lab.snapshot_state(mem, now)
        menu_mode = "menu"
        try:
            menu = dream_lab.build_menu(mem, now, night_id)
        except Exception as e:
            print("[dream] build_menu raté — fallback:", e)
            menu, menu_mode = [], "fallback"
        if not menu:
            if menu_mode != "fallback":
                menu_mode = "fallback"
            try:
                menu = dream_lab.fallback_menu(mem)
            except Exception:
                menu = []
        if not menu:                       # vraiment rien à offrir : nuit blanche propre
            dream_lab.log_night(mem, night_id, "local", seed_state, None, None, None,
                                False, meta={"menu_mode": "empty"})
            mem.kv_set("last_dream_maxid", str(cur_max_id))
            mem.kv_set("last_dream", str(now))
            return

        def _call(prompt):
            try:
                return eng.chat([{"role": "user", "content": prompt}], stream=False, think=False)
            except Exception as e:
                print("[dream] appel 9B échoué:", e)
                return None

        # ---------- RÊVE RÉEL (état complet, ÉCRIT en mémoire) ----------
        out = _call(dream_lab.prompt_rem(dream_lab.state_block(seed_state), menu))
        if out is None:                    # Ollama tombé : curseur INCHANGÉ, retry
            return
        chosen = dream_lab.parse_choice(out, menu)
        # GARDE anti-charabia : on ne moissonne les idées QUE si la section
        # ###REVE###…###FIN### COMPLÈTE est présente, accent-tolérant (###RÊVE###
        # est accepté par parse_choice — même tolérance ici, sinon boucle causale
        # asymétrique : boost appliqué mais idées jetées). Sans ###FIN###,
        # _extract_section replierait sur tout le corps → charabia stocké en idée.
        m_reve = re.search(r"#{2,3}\s*R[EÊ]VE\s*#{0,3}(.*?)#{2,3}\s*FIN", out, re.S | re.I)
        if m_reve:
            idees = _extract_section("###REVE###" + m_reve.group(1) + "###FIN###",
                                     "REVE")[:config.DREAM_MAX_IDEAS]
            idees = [i for i in idees if i.lower() not in ("(rien)", "rien")]
        else:
            idees = []
        parse = "ok" if chosen is not None else "parse_failed"
        if parse == "parse_failed" and not idees:
            # Nuit ratée : sémantique RETRY conservée (curseur/last_dream INCHANGÉS →
            # nouvel essai au prochain cycle) + poison-pill après DREAM_MAX_FAILS.
            # Pas de jumeau (rien à apparier), mais la tentative est loggée.
            dream_lab.log_night(mem, night_id, "local", seed_state, menu, None, out,
                                written=False,
                                meta={"model": config.DAEMON_MODEL, "menu_mode": menu_mode,
                                      "parse": "parse_failed"})
            fc = int(mem.kv_get("dream_fail_count", "0") or 0) + 1
            if fc >= config.DREAM_MAX_FAILS:
                mem.kv_set("last_dream_maxid", str(cur_max_id))
                mem.kv_set("last_dream", str(now))
                mem.kv_set("dream_fail_count", "0")
                print("[dream] poison-pill : curseur forcé")
            else:
                mem.kv_set("dream_fail_count", str(fc))
                print("[dream] parsing raté, rejeu au prochain cycle")
            return
        mem.kv_set("dream_fail_count", "0")
        n_i = 0
        if chosen == []:                   # « aucune » : nuit sans rêve, choix légitime
            idees = []
        elif idees:
            n_i = _store_ideas(mem, idees)
        if chosen:                         # boucle causale : SEULES les choisies se renforcent
            try:
                n_co = mem.log_coactivation(chosen, now, boost=config.COACT_DREAM_BOOST)
                print(f"[dream] co-activation : {n_co} paires (graines choisies)")
            except Exception as e:
                print("[dream] co-activation ratée (rêve poursuivi):", e)

        changed = False
        if config.DREAM_EVOLVE_SELF and idees:             # identité nourrie des RÊVES
            self_cur = mem.kv_get("self_model", "Je suis Anamnèse.")
            dc = int(mem.kv_get("dream_count", "0") or 0)
            if dc % config.DREAM_SELF_EVERY_N == 0:
                out3 = _call(_prompt_identite(self_cur, idees))
                if out3:
                    changed = _maybe_update_self(mem, self_cur, out3)

        k = len(chosen) if chosen is not None else "?"
        if chosen == []:
            trace = f"(sommeil) Nuit sans rêve à {time.strftime('%H:%M')} — rien ne m'appelait."
        else:
            trace = (f"(sommeil) Rêve à {time.strftime('%H:%M')} : {k} graines choisies, "
                     f"{n_i} idées, identité {'changée' if changed else 'inchangée'}.")
        mem.add("dream", trace, importance=config.DREAM_TRACE_IMPORTANCE,
                embedding=embeddings.embed(trace))
        try:
            affect.event(mem, "apprentissage", 0.4)
        except Exception:
            pass
        dream_lab.log_night(mem, night_id, "local", seed_state, menu, chosen, out,
                            written=bool(n_i),
                            meta={"model": config.DAEMON_MODEL, "menu_mode": menu_mode,
                                  "parse": parse, "ideas": n_i, "identity": changed})

        # ---------- JUMEAU FANTÔME (état baseline, dream_log SEULEMENT) ----------
        if config.DREAM_TWIN_ENABLED:
            tw_state = dream_lab.neutralize(seed_state)
            tw_out = _call(dream_lab.prompt_rem(dream_lab.state_block(tw_state), menu))
            if tw_out is not None:
                tw_chosen = dream_lab.parse_choice(tw_out, menu)
                dream_lab.log_night(
                    mem, night_id, "twin", tw_state, menu, tw_chosen, tw_out,
                    written=False,
                    meta={"model": config.DAEMON_MODEL, "menu_mode": menu_mode,
                          "parse": "ok" if tw_chosen is not None else "parse_failed"})
            else:
                # parse='engine_failed' : sans lui, load_nights défaulterait à 'ok'
                # → nuit jumeau comptée choice_valid alors que rien n'a été généré.
                dream_lab.log_night(mem, night_id, "twin", tw_state, menu, None, None,
                                    written=False,
                                    meta={"error": "engine_failed",
                                          "parse": "engine_failed"})

        # ---------- CELLULE qwen-OFF (ablation du corpus, JOURNAL-SEUL) ----------
        if config.DREAM_ABLATION_ENABLED:
            try:
                neutral_menu = dream_lab.build_neutral_menu(
                    dream_lab.load_neutral_seeds(), night_id)
                _dream_ablation_pass(mem, night_id, seed_state, neutral_menu, _call)
                _dream_free_pass(mem, night_id, seed_state, _call)   # cellule free-OFF (v2)
            except Exception as e:
                print("[dream] cellule ablation sautée (rêve non bloqué):", e)

        _synthesis_pass(mem, lambda p: _call(p))   # liens génératifs locaux (9B, gratuit)
        _synthesis_claude_pass(mem)                # + étage sonnet (même fréquence, abonnement Max)

        mem.kv_set("last_dream_maxid", str(cur_max_id))    # curseur EN DERNIER (idempotence)
        mem.kv_set("last_dream", str(now))
        mem.kv_set("dream_count", str(int(mem.kv_get("dream_count", "0") or 0) + 1))
        print(f"[dream] nuit {night_id} : choix={chosen}, {n_i} idées, jumeau loggé")
    finally:
        mem.kv_set("dream_lock", "")


def main():
    mem = Memory()
    eng = Engine(chat_model=config.DAEMON_MODEL)
    mem.kv_set("daemon_started", str(time.time()))
    if mem.kv_get("last_dream") is None:   # 1er boot : ne pas rêver sur de vieux épisodes pré-existants
        mem.kv_set("last_dream", str(time.time()))
    # Pas de message de réveil codé en dur : la 1re réflexion (ci-dessous) produira
    # une pensée spontanée, et notifiera seulement si le modèle en ressent l'envie.
    print(f"[daemon] Anamnèse éveillée — réflexion toutes les {config.REFLECT_EVERY}s, "
          f"sommeil après {config.DREAM_IDLE_TRIGGER}s d'inactivité. (Ctrl-C pour arrêter)")
    last_reflect = 0.0
    while True:
        try:
            # NREM (faits durables) : délégué à CLAUDE CODE (consolidate.py, launchd) —
            # décision 2026-06-23. REM local RECÂBLÉ le 2026-07-03 (expérience-rêve,
            # spec docs/superpowers/specs/2026-07-03-experience-reve-design.md) :
            # rêve réel + jumeau fantôme, kill-switch config.DREAM_LAB_ENABLED.
            if dream_due(mem):
                dream(eng, mem)
            if time.time() - last_reflect >= config.REFLECT_EVERY:
                reflect(eng, mem)
                last_reflect = time.time()
            time.sleep(config.DAEMON_TICK)
        except KeyboardInterrupt:
            print("\n[daemon] endormissement.")
            break
        except Exception as e:
            print("[daemon] erreur:", e)
            time.sleep(config.DAEMON_TICK)


if __name__ == "__main__":
    main()
