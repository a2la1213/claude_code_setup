#!/usr/bin/env python3
"""Consolidation « rêve » d'Anamnèse via CLAUDE CODE (abonnement Max), lancée par launchd.

Pourquoi un runner PYTHON et pas le bash consolidate.sh : macOS (TCC) refuse à launchd
d'exécuter un script bash depuis le Desktop ('Operation not permitted', exit 126). Le
daemon, lui, tourne car launchd lance un BINAIRE (caffeinate → python). On copie ce pattern :
ce fichier est exécuté par le python du venv (déjà autorisé), et il sous-traite la
consolidation de qualité à Claude Code en headless (le 9B local ne consolide jamais —
il ne fait que les pensées internes du daemon).

Lancé par launchd (nuit) ou à la main : .venv/bin/python consolidate.py
"""
import json
import os
import sqlite3
import subprocess
import datetime
import time
from pathlib import Path

HOME = "/Users/admin"
ROOT = Path(HOME) / "Desktop" / "anamnese"
LOG = ROOT / "data" / "consolidate.log"
try:  # config.DB_PATH si dispo (source de vérité), repli codé en dur (runner autonome launchd)
    import config as _config
    DB_PATH = Path(_config.DB_PATH)
except Exception:
    DB_PATH = ROOT / "data" / "memory.db"
# Allowlist NOCTURNE durcie par le HARNAIS : jardinage léger autorisé
# (orphans_report/rubric_tree/rubric_create/memory_reclassify/rubric_relabel —
# le relabel est DOUX : seul le label d'affichage change, jamais le path),
# opérations lourdes IMPOSSIBLES la nuit — JAMAIS rubric_merge/rubric_reparent/taxonomy_undo.
TOOLS = ("mcp__anamnese__memory_recent,mcp__anamnese__memory_recall,mcp__anamnese__memory_store,"
         "mcp__anamnese__self_get,mcp__anamnese__self_update,mcp__anamnese__affect_event,"
         "mcp__anamnese__reasoning_recall,mcp__anamnese__orphans_report,"
         "mcp__anamnese__rubric_tree,mcp__anamnese__rubric_create,mcp__anamnese__memory_reclassify,"
         "mcp__anamnese__rubric_relabel")
ENV = {**os.environ, "HOME": HOME,
       "PATH": "/Users/admin/.npm-global/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin:"
               + os.environ.get("PATH", "")}


def log(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(str(msg) + "\n")


def mark_consolidated(db_path=DB_PATH, when=None):
    """Écrit kv['last_consolidation'] = epoch après un run RÉUSSI.

    C'est CE timestamp que le watchdog (health.py) suit comme signal PRIMAIRE :
    sans lui, la vraie consolidation (Claude Sonnet) est invisible et health ne
    voyait que kv['last_dream'] (rêve daemon Ollama, secondaire) => fausse
    alarme « no consolidation 9d » alors que tout allait bien.

    Best-effort : ne crée PAS la DB si absente, ne fait jamais échouer le run.
    Retourne True si écrit, False sinon.
    """
    try:
        db_path = Path(db_path)
        if not db_path.exists():
            log(f"[kv] DB absente ({db_path}) — last_consolidation non écrit")
            return False
        ts = float(when if when is not None else time.time())
        conn = sqlite3.connect(str(db_path), timeout=10)
        try:
            conn.execute(
                "INSERT OR REPLACE INTO kv (key, value, ts) VALUES (?,?,?)",
                ("last_consolidation", str(ts), ts),
            )
            conn.commit()
        finally:
            conn.close()
        log(f"[kv] last_consolidation = {ts:.0f}")
        return True
    except Exception as e:  # table kv absente (DB legacy), DB verrouillée, etc.
        log(f"[ERREUR kv last_consolidation] {e}")
        return False


def log_sonnet_dreams(db_path=DB_PATH, since=None):
    """Instrumentation LECTURE-SEULE de l'expérience-rêve (spec 2026-07-03) :
    les idées « (rêve) » écrites par Sonnet cette nuit entrent dans dream_log
    (dreamer='sonnet', pas de menu — pure observation, contrôle croisé « deux
    cerveaux, même état »). BEST-EFFORT : ne casse JAMAIS la consolidation."""
    try:
        db_path = Path(db_path)
        if not db_path.exists():
            return 0
        since = float(since if since is not None else time.time() - 3600)
        conn = sqlite3.connect(str(db_path), timeout=10)
        try:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                                "AND name='dream_log'").fetchone():
                return 0
            rows = conn.execute(
                "SELECT ts, content FROM episodes WHERE role='dream' "
                "AND content LIKE '(rêve)%' AND ts >= ?", (since,)).fetchall()
            if not rows:
                return 0
            state = conn.execute("SELECT value FROM kv WHERE key='affect'").fetchone()
            night_id = datetime.datetime.now().strftime("%Y-%m-%d")
            n = 0
            for ts, content in rows:
                if conn.execute("SELECT 1 FROM dream_log WHERE dreamer='sonnet' "
                                "AND content=?", (content,)).fetchone():
                    continue                                   # dédup inter-runs
                # anti-contamination : une idée du rêve LOCAL (daemon._store_ideas
                # écrit "(rêve) …" role='dream') tombée pendant le run Sonnet ne
                # doit PAS être créditée dreamer='sonnet'. Skip si le texte (sans
                # préfixe) apparaît dans le content d'une nuit locale récente.
                idea = content[len("(rêve) "):] if content.startswith("(rêve) ") else content
                if idea and conn.execute(
                        "SELECT 1 FROM dream_log WHERE dreamer='local' "
                        "AND content IS NOT NULL AND instr(content, ?) > 0 "
                        "AND ts >= ?", (idea, since - 86400)).fetchone():
                    continue                                   # rêve local, pas Sonnet
                try:
                    import facets_extract
                    facets = json.dumps(
                        [s for (s, _w) in facets_extract.extract_facets(content)],
                        ensure_ascii=False)
                except Exception:
                    facets = "[]"
                conn.execute(
                    "INSERT INTO dream_log (ts, night_id, dreamer, seed_state, menu, "
                    "chosen, content, facets, written, meta) VALUES (?,?,?,?,?,?,?,?,1,?)",
                    (ts, night_id, "sonnet", state[0] if state else None, None, None,
                     content, facets,
                     json.dumps({"source": "consolidate", "model": "sonnet"})))
                n += 1
            conn.commit()
            log(f"[dream_log] {n} rêve(s) Sonnet instrumenté(s)")
            return n
        finally:
            conn.close()
    except Exception as e:
        log(f"[dream_log sonnet] {e} (consolidation non affectée)")
        return 0


def main():
    log(f"=== consolidation {datetime.datetime.now():%Y-%m-%d %H:%M:%S} (python runner) ===")
    prompt = (ROOT / "consolidate_prompt.txt").read_text(encoding="utf-8")
    try:
        run_start = time.time()  # borne basse : seuls les rêves de CE run sont instrumentés
        r = subprocess.run(
            ["claude", "-p", prompt, "--allowedTools", TOOLS, "--model", "sonnet", "--max-turns", "40"],
            cwd=str(ROOT), env=ENV, capture_output=True, text=True, timeout=900,
        )
        log(r.stdout or "")
        if r.returncode == 0:
            mark_consolidated()  # rend la vraie consolidation observable par health.py
            log_sonnet_dreams(since=run_start)   # expérience-rêve : contrôle croisé
        elif r.stderr:
            log("[claude stderr] " + r.stderr[-2000:])
    except Exception as e:
        log(f"[ERREUR claude] {e}")
    log("--- refresh dataset + compteur LoRA ---")
    try:
        r2 = subprocess.run(
            [str(ROOT / ".venv" / "bin" / "python"), str(ROOT / "export_dataset.py")],
            cwd=str(ROOT), env={**ENV, "PYTHONPATH": str(ROOT)},
            capture_output=True, text=True, timeout=300,
        )
        log(r2.stdout or "")
        if r2.stderr:
            log("[export stderr] " + r2.stderr[-1000:])
    except Exception as e:
        log(f"[ERREUR export] {e}")
    log(f"--- fin {datetime.datetime.now():%H:%M:%S} ---")


if __name__ == "__main__":
    main()
