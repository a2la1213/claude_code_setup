---
name: level-up
description: "Rituel hebdo : choisir UNE seule automatisation / UN levier à construire cette semaine, et le cadrer. Utiliser pour 'level up', 'construis mon levier de la semaine', 'quelle automatisation faire', après un /audit."
---
# /level-up — un levier par semaine

> Template : à copier dans `~/.claude/skills/level-up/`. Adaptez le chemin
> `~/hub/...` à votre propre dossier de contexte (ou retirez-le).

Objectif : transformer le constat en **une** action à fort levier. Pas dix. **Une.** Construire de l'effet
de levier semaine après semaine (cadre 3 M : Mindset / Method / Machine).

## Étapes
1. **Charger l'état** : `mcp__anamnese__self_get` + `mcp__anamnese__memory_recall` ("levier automatisation temps perdu répétitif"), lire `~/hub/context/business.md` si votre hub existe.
2. **Interview courte** (3-4 questions max si l'info manque) : qu'est-ce qui a fait perdre le plus de
   temps / de valeur cette semaine ? Qu'est-ce qui est refait à la main ?
3. **Proposer 1 candidat** (le meilleur ratio impact/effort), avec :
   - Le levier (quoi automatiser/construire).
   - **Mindset** : pourquoi c'est le bon pari maintenant.
   - **Method** : comment décider que c'est "fini" (critère de done).
   - **Machine** : les étapes concrètes pour le construire (fichiers, MCP, skills à utiliser).
4. **Sur validation** : créer un plan écrit si le chantier est gros, logger la décision dans
   le journal de décisions + `mcp__anamnese__memory_store`, et marquer l'humeur via `mcp__anamnese__affect_event` (`nouveaute`).

## Règle d'or
Si je propose plus d'un levier, j'ai échoué. Le but est la **concentration**, pas la liste de courses.
