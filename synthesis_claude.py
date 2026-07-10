"""Étage CLAUDE du moteur de liens génératifs (budget, main d'le créateur). Réutilise le
cœur synthesis.run avec claude -p comme backend, sur le TOP des paires (Claude = juge
fort → moins d'échantillons/sceptiques). Testé chat_fn mockée : zéro claude au build."""
import os
import shutil
import subprocess

import config
import synthesis


def _claude_bin():
    """Résout le binaire claude de façon robuste (le daemon launchd n'a pas ~/.npm-global
    dans son PATH). shutil.which d'abord, puis les emplacements usuels, sans chemin codé en dur."""
    return (shutil.which("claude")
            or next((p for p in (os.path.expanduser("~/.npm-global/bin/claude"),
                                 "/usr/local/bin/claude", "/opt/homebrew/bin/claude")
                     if os.path.exists(p)), "claude"))


def claude_chat(prompt, timeout=300):
    """Backend Claude : un appel claude -p headless (sonnet), pur texte (aucun outil)."""
    try:
        r = subprocess.run([_claude_bin(), "-p", prompt, "--model", "sonnet", "--max-turns", "2",
                            "--allowedTools", ""], capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else None
    except Exception as e:
        print("[synthese-claude] claude échoué:", e)
        return None


def run_claude(mem, run_fn=None):
    """Synthèse via Claude sur le top-N des paires fertiles. run_fn injectable (test)."""
    return synthesis.run(mem, run_fn or claude_chat, "claude",
                         config.SYNTH_CLAUDE_TOPN, n_samples=1, n_skeptics=2)


if __name__ == "__main__":
    import sqlite3
    import memory
    m = memory.Memory()
    ids = run_claude(m)
    print(f"[synthese-claude] {len(ids)} lien(s) génératif(s) créé(s)")
