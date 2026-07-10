#!/bin/bash
# Anamnèse — installation locale : venv + dépendances + migration de la base.
# Usage : bash setup.sh
set -euo pipefail
cd "$(dirname "$0")"

echo "◆ Création du venv (.venv)…"
python3 -m venv .venv

echo "◆ Installation des dépendances…"
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo "◆ Initialisation / migration de la base (data/memory.db)…"
mkdir -p data
.venv/bin/python run_migration.py

echo
echo "◆ Terminé. Prochaines étapes :"
echo "  - CLI            : ./anamnese recall \"ma requête\""
echo "  - Serveur MCP    : claude mcp add anamnese -- $(pwd)/.venv/bin/python $(pwd)/mcp_server.py"
echo "  - Protocole      : copier templates/CLAUDE.md.example dans ~/.claude/CLAUDE.md"
echo "  - Daemon (opt.)  : caffeinate -dimsu .venv/bin/python daemon.py   (requiert Ollama)"
echo "  - Cerveau 3D     : .venv/bin/python brain_projection.py && node cockpit/server.js"
echo "  - Tests          : .venv/bin/python -m pytest"
