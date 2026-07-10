#!/usr/bin/env python3
"""CLI `anamnese` — accès terminal au cœur cognitif (mémoire, identité, humeur, compétences).

Aucun LLM requis (model2vec + SQLite) → rapide et robuste, partout.
Les actes "cognitifs" (consolidation, rêve, métacognition) se font, eux, AVEC un
cerveau : dans Claude Code (moi) ou via le daemon.

Usage :
  anamnese recall <requête>      rappel hybride (sémantique + lexical)
  anamnese add <texte>           mémoriser (saillance boostée par l'humeur)
  anamnese recent [n]            n derniers souvenirs
  anamnese self                  auto-modèle (identité) + humeur
  anamnese mood                  état affectif (neuromodulateurs)
  anamnese feel <evt> [intens.]  appliquer un événement affectif
  anamnese skills                compétences apprises
  anamnese reason <texte>        logger une trace de raisonnement (capter la logique frontière)
  anamnese reasoning <requête>   rappeler des traces de raisonnement (exemples)
  anamnese wm-boot               amorce la MDT (walk in knowing)
  anamnese outreach              ce qu'Anamnèse a en tête
  anamnese dreams                rapport de l'expérience-rêve (préférences fonctionnelles, verdict pré-enregistré)
"""
import sys

import memory
import embeddings
import affect


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return
    cmd, rest = args[0], args[1:]
    m = memory.Memory()

    if cmd == "recall":
        q = " ".join(rest)
        res = m.retrieve(q, embeddings.embed(q), top_k=6)
        for sc, _ts, role, content, _p in res:
            print(f"- ({sc:.2f}) [{role}] {content}")
        if not res:
            print("(rien)")
    elif cmd == "add":
        content = " ".join(rest)
        imp = min(1.0, 0.5 + 0.3 * affect.salience_boost(m))
        m.add("semantic", content, importance=imp, embedding=embeddings.embed(content))
        print(f"mémorisé (importance {imp:.2f})")
    elif cmd == "recent":
        n = int(rest[0]) if rest else 10
        for _ts, role, content in m.db.execute(
            "SELECT ts, role, content FROM episodes ORDER BY ts DESC LIMIT ?", (n,)
        ).fetchall():
            print(f"- [{role}] {content[:110]}")
    elif cmd == "self":
        print(m.kv_get("self_model", "(auto-modèle vide)"))
        print("\nHumeur :", affect.describe(m))
    elif cmd == "mood":
        s = affect.get_state(m)
        print(affect.describe(m))
        print(", ".join(f"{h}={v:.2f}" for h, v in s.items()))
    elif cmd == "feel":
        if not rest:
            print("usage: anamnese feel <evenement> [intensité]")
            return
        affect.event(m, rest[0], float(rest[1]) if len(rest) > 1 else 1.0)
        print(affect.describe(m))
    elif cmd == "skills":
        sk = m.list_skills()
        for n, d in sk:
            print(f"- {n}: {d}")
        if not sk:
            print("(aucune compétence)")
    elif cmd == "reason":
        content = " ".join(rest)
        imp = min(1.0, 0.6 + 0.3 * affect.salience_boost(m))
        m.add("reasoning", content, importance=imp, embedding=embeddings.embed(content))
        print(f"trace de raisonnement loggée (importance {imp:.2f})")
    elif cmd == "reasoning":
        q = " ".join(rest)
        res = m.retrieve(q, embeddings.embed(q), top_k=6, kinds=["reasoning"])
        if not res:
            print("(aucune trace de raisonnement)")
        for sc, _ts, _role, content, _p in res:
            print(f"- ({sc:.2f}) {content}")
    elif cmd == "wm-boot":
        import time as _t
        print(m.boot_brief(_t.time()))
    elif cmd == "outreach":
        # Seed de démarrage GARANTI : le hook SessionStart appelle outreach,
        # qui porte désormais le briefing (banner santé + MDT amorcée + focus)
        # via boot_brief — la même source de vérité que le tool MCP wm_boot.
        import time as _t
        seed = m.boot_brief(_t.time())
        if seed:
            print(seed)
            print()
        rows = m.db.execute(
            "SELECT ts, role, content FROM episodes "
            "WHERE role IN ('outreach','reflection','thought') ORDER BY ts DESC LIMIT 5"
        ).fetchall()
        if rows:
            print("[Anamnèse — ce que j'ai en tête depuis la dernière fois]")
            for _ts, role, content in rows:
                print(f"- ({role}) {content[:200]}")
    elif cmd == "dreams":
        import dream_metrics
        print(dream_metrics.report(m.db))
    else:
        print(f"commande inconnue : {cmd}\n")
        print(__doc__)


if __name__ == "__main__":
    main()
