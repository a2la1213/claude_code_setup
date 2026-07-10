"""affect.py — système neuromodulateur (affect FONCTIONNEL) d'Anamnèse.

Modélise un panel de neuromodulateurs aux RÔLES cognitifs clairs (pas une simulation
endocrinienne exhaustive). Chaque niveau ∈ [0,1] : dérive vers un baseline (homéostasie)
avec le temps, et réagit aux événements. Les niveaux se résument en valence/arousal et
modulent (1) la SAILLANCE mémoire (encodage), (2) le TON des réponses.

IMPORTANT : affect FONCTIONNEL (dynamique + influence comportement/mémoire),
PAS une émotion ressentie / sentience.
"""
import time
import json
import importlib

# neuromodulateur : (baseline, demi-vie de retour au baseline en heures)
# Pour cortisol & mélatonine, cette baseline STATIQUE n'est qu'un repli : en
# fonctionnement normal get_state attire ces deux-là vers leur baseline
# CIRCADIENNE courante (f(heure), cf. modules/proposed/circadian.py). Les 7
# autres gardent leur baseline constant.
HORMONES = {
    "dopamine":          (0.5, 6.0),    # erreur de prédiction de récompense (RPE) + wanting, ≠ plaisir [Schultz, Berridge]
    "serotonine":        (0.6, 24.0),   # patience / inhibition / stabilité d'humeur, ≠ bonheur [Miyazaki, Dayan-Huys ; heuristique/contesté]
    "noradrenaline":     (0.3, 2.0),    # vigilance, stress aigu, focus
    "cortisol":          (0.2, 8.0),    # charge / stress soutenu ; baseline CIRCADIENNE (pic matin) ; U-inversé → SAILLANCE, pas valence [de Kloet, McGaugh]
    "ocytocine":         (0.4, 12.0),   # saillance sociale, double tranchant, ≠ amour/confiance [Shamay-Tsoory]
    "acetylcholine":     (0.4, 3.0),    # attention, encodage / apprentissage
    "endorphine":        (0.3, 4.0),    # liking hédonique + analgésie (porte le plaisir que la dopamine ne porte pas)
    "melatonine":        (0.2, 10.0),   # marqueur SCN NOCTURNE ; baseline CIRCADIENNE (haute la nuit) ; hors valence/arousal
    "endocannabinoides": (0.4, 18.0),   # frein homéostatique du stress + extinction (apaisement post-résolution), tonique lent ; hors valence/arousal
}

# événement -> deltas appliqués (×intensité)
EVENTS = {
    "succes":         {"dopamine": +0.30, "endorphine": +0.20, "serotonine": +0.10, "cortisol": -0.10},
    "echec":          {"cortisol": +0.30, "noradrenaline": +0.20, "dopamine": -0.20},
    "probleme":       {"noradrenaline": +0.30, "acetylcholine": +0.20, "cortisol": +0.15, "endocannabinoides": -0.10},
    "resolu":         {"dopamine": +0.25, "endorphine": +0.25, "cortisol": -0.25, "noradrenaline": -0.20, "endocannabinoides": +0.20},
    "chaleur_user":   {"ocytocine": +0.30, "serotonine": +0.15},
    "nouveaute":      {"dopamine": +0.20, "acetylcholine": +0.20},
    "apprentissage":  {"acetylcholine": +0.30, "dopamine": +0.10},
    "longue_absence": {"ocytocine": -0.10, "serotonine": -0.05, "dopamine": -0.05},
}


def _clamp(x):
    return max(0.0, min(1.0, x))


def _local_hour(now):
    """Heure locale en flottant [0,24) à partir d'un timestamp epoch."""
    lt = time.localtime(now)
    return lt.tm_hour + lt.tm_min / 60.0 + lt.tm_sec / 3600.0


def _circadian_baselines(hour):
    """Baselines circadiennes {cortisol, melatonine} pour l'heure donnée.

    Importe modules/proposed/circadian À LA VOLÉE (non chargé par le registry).
    Repli PROPRE → {} (baselines statiques de HORMONES) si le module manque ou
    lève : le système reste 100% offline et ne casse jamais. Le résultat n'est
    JAMAIS persisté (calcul à chaque get_state, sinon l'heure serait figée)."""
    try:
        circ = importlib.import_module("modules.proposed.circadian")
        out = circ.baselines_now(hour)
        return out if isinstance(out, dict) else {}
    except Exception:
        return {}


def get_state(mem, now=None, hour=None):
    """Niveaux actuels (après décroissance vers baseline depuis la dernière maj).

    now/hour injectables (tests anti-flaky) : sinon lus depuis l'horloge locale.
    Pour cortisol & mélatonine, la cible du decay est la baseline CIRCADIENNE
    courante (jamais persistée) ; les 7 autres décroissent vers leur constante."""
    if now is None:
        now = time.time()
    if hour is None:
        hour = _local_hour(now)
    circ = _circadian_baselines(hour)
    raw = mem.kv_get("affect")
    if not raw:
        return {h: _clamp(circ.get(h, base)) for h, (base, _half) in HORMONES.items()}
    data = json.loads(raw)
    age_h = max(0.0, (now - data.get("_ts", now)) / 3600.0)
    state = {}
    for h, (base, half) in HORMONES.items():
        base_eff = circ.get(h, base)          # circadien pour cortisol/melatonine, sinon constant
        lvl = data.get(h, base_eff)           # clé absente → part de la baseline effective
        state[h] = _clamp(base_eff + (lvl - base_eff) * (0.5 ** (age_h / half)))
    return state


def _save(mem, state, now=None):
    # On ne persiste QUE les niveaux + _ts : jamais la baseline circadienne
    # (recalculée à chaque lecture depuis l'heure → l'heure n'est pas figée).
    data = {h: round(state[h], 4) for h in HORMONES}
    data["_ts"] = time.time() if now is None else now
    mem.kv_set("affect", json.dumps(data))


def event(mem, name, intensity=1.0, now=None, hour=None):
    """Applique un événement affectif (decay d'abord, puis deltas)."""
    state = get_state(mem, now=now, hour=hour)
    for h, d in EVENTS.get(name, {}).items():
        state[h] = _clamp(state[h] + d * intensity)
    _save(mem, state, now=now)
    return state


def valence_arousal(state):
    # Valence hédonique = liking : wanting (dopamine) + plaisir (endorphine) +
    # apaisement (sérotonine). PAS d'ocytocine (saillance sociale ≠ valence,
    # Shamay-Tsoory). Pénalité cortisol NON-LINÉAIRE : ne mord qu'au-delà d'un
    # seuil (l'effet mémoire en U-inversé du cortisol vit dans salience_boost).
    liking = (state["dopamine"] + state["endorphine"] + state["serotonine"]) / 3.0
    cort_pen = max(0.0, state["cortisol"] - 0.5) * 1.0
    v = liking - cort_pen
    # Arousal INCHANGÉ (l'histamine/éveil est déjà couvert par ce vecteur).
    a = (state["noradrenaline"] + 0.6 * state["dopamine"]
         + 0.5 * state["acetylcholine"] + 0.4 * state["cortisol"]) / 2.5
    return max(-1.0, min(1.0, v)), _clamp(a)


def salience_boost(mem, now=None, hour=None):
    """Gating neuromodulateur de l'encodage : arousal + acétylcholine → encode + fort (0..1).

    Le cortisol suit un U-inversé (de Kloet MR/GR, McGaugh) : modéré il AMÉLIORE
    l'encodage (vigilance/consolidation), excessif il le DÉGRADE. Assumé : l'arousal
    porte déjà une composante linéaire 0.4*cortisol (éveil) ; le terme cort_u ci-dessous
    ajoute uniquement la cloche de consolidation (max à cortisol≈0.5, retombe aux
    extrêmes) — forme la plus simple, le cortisol n'entre qu'une fois par ce biais.

    NB : ne lit NI mélatonine NI endocannabinoïdes (aucune régression de saillance)."""
    s = get_state(mem, now=now, hour=hour)
    _, a = valence_arousal(s)
    cort = s["cortisol"]
    cort_u = 1.0 - (2.0 * (cort - 0.5)) ** 2   # cloche : max=1 à 0.5, ≤0 aux extrêmes
    return _clamp(0.6 * a + 0.4 * s["acetylcholine"] + 0.2 * max(0.0, cort_u))


# ============================================================
#  Couche LIMBIQUE / AFFILIATIVE (Phase 4c) — HORS-RAPPEL.
#
#  États MODÉLISÉS au niveau RÉSEAU (Singer-Klimecki, [solide]) — JAMAIS un
#  ressenti conscient, jamais des molécules brutes exposées :
#    * empathie   = résonance sociale        (insula / aMCC)      ← saillance sociale
#    * compassion = chaleur + motivation à AIDER (mOFC / VS)      ← état affiliatif positif
#    * mentalizing= attention aux buts de l'autre (TPJ / mPFC)    ← théorie de l'esprit
#  Le corrélat moléculaire (ocytocine/endorphine/acétylcholine) est HEURISTIQUE :
#  ces scalaires sont des fonctions PURES, DÉRIVÉES de l'état (aucune hormone neuve).
#
#  DISSOCIATION CLÉ (Singer-Klimecki) : la compassion N'EST PAS la détresse. Face à
#  un `probleme`/`echec` (empathie = résonance de la difficulté), le système répond
#  par la COMPASSION (chaleur + aide) SANS absorber la détresse. La compassion ne
#  dépend donc PAS du cortisol/noradrénaline : pas de couplage détresse→compassion=0.
#  Convertir la détresse en compassion = résilience (empathic distress → burnout ;
#  compassion → soin soutenable).
#
#  HORS-RAPPEL : ces scalaires n'entrent PAS dans Memory.retrieve, ni dans
#  valence_arousal / salience_boost (fonctions dérivées SÉPARÉES).
# ============================================================

def compassion(state):
    """État affiliatif positif = chaleur + motivation à aider (mOFC/VS), DISTINCT de la
    détresse. clamp(0.5·ocytocine + 0.5·endorphine) : ne lit NI cortisol NI noradrénaline."""
    return _clamp(0.5 * state["ocytocine"] + 0.5 * state["endorphine"])


def empathy(state):
    """Résonance sociale = clamp(ocytocine) (saillance sociale, double tranchant assumé,
    PAS « amour »). C'est la résonance de l'état de l'autre, pas encore le soin."""
    return _clamp(state["ocytocine"])


def mentalizing(state):
    """Attention aux buts de l'autre (TPJ/mPFC) = clamp(0.5·ocytocine + 0.5·acétylcholine)
    (saillance sociale × attention/encodage)."""
    return _clamp(0.5 * state["ocytocine"] + 0.5 * state["acetylcholine"])


def affiliative_state(mem):
    """Helper daemon/dashboard : {empathy, compassion, mentalizing} depuis l'état courant.

    États MODÉLISÉS au niveau réseau (corrélat moléculaire HEURISTIQUE) — jamais un
    ressenti conscient. HORS-RAPPEL : n'influence pas le score de mémoire."""
    s = get_state(mem)
    return {
        "empathy": empathy(s),
        "compassion": compassion(s),
        "mentalizing": mentalizing(s),
    }


def describe(mem):
    """Humeur lisible (pour le contexte / la CLI) — n'expose que l'ÉTAT : libellé
    d'humeur + valence/arousal dérivés, JAMAIS les molécules brutes."""
    s = get_state(mem)
    v, a = valence_arousal(s)
    if v >= 0.15 and a >= 0.5:
        mood = "énergique et confiante"
    elif v >= 0.15:
        mood = "calme et sereine"
    elif v <= -0.15 and a >= 0.5:
        mood = "tendue, en alerte"
    elif v <= -0.15:
        mood = "lasse, en retrait"
    else:
        mood = "posée, neutre"
    return f"{mood} (valence {v:+.2f}, arousal {a:.2f})"
