---
name: audit
description: "Rapport d'écart hebdomadaire de votre système personnel. Lance un audit sur 4 axes (Contexte, Connexions, Décisions, Levier) et sort le top 3 des priorités de la semaine. Utiliser pour 'audit', 'fais le point', 'gap report', 'qu'est-ce qui me manque', revue hebdo."
---
# /audit — rapport d'écart hebdomadaire

> Template : à copier dans `~/.claude/skills/audit/`. Adaptez les chemins `~/hub/...`
> à votre propre dossier de contexte (notes stables : état des projets, connexions
> entre systèmes, journal de décisions). Sans hub, l'audit s'appuie sur la seule
> mémoire Anamnèse.

Tu produis un audit honnête de l'état du système et des projets. Pas de flatterie, [PROUVÉ] vs [PLAUSIBLE].

## Étapes
1. **Charger l'état** (obligatoire, dans l'ordre) :
   - `mcp__anamnese__self_get` + `mcp__anamnese__memory_recall` (query : "priorités projets chantiers en cours blocages").
   - Lire `~/hub/context/business.md`, `~/hub/connections.md`, `~/hub/decisions/log.md` (si votre hub existe).
   - Optionnel : `mcp__anamnese__memory_recent` pour le frais.
2. **Auditer 4 axes** et noter chacun 🟢/🟡/🔴 avec une justification courte :
   - **Contexte** — ce que le système sait de l'utilisateur/ses projets est-il à jour et complet ?
   - **Connexions** — un système est-il cassé, non auth, ou une clé en clair/risquée ?
   - **Décisions** — des choix structurels récents non logués ? des décisions différées à trancher ?
   - **Levier** — qu'est-ce qui, construit cette semaine, ferait gagner le plus de temps/valeur ?
3. **Sortir le top 3 priorités** classées par impact, chacune avec : *quoi*, *pourquoi maintenant*, *1er pas concret*.
4. **Proposer** de logger les décisions manquantes (journal de décisions + `mcp__anamnese__memory_store`) et,
   si pertinent, d'enchaîner sur `/level-up`.

## Format de sortie
- Tableau 4 axes (axe / statut / constat).
- Liste numérotée Top 3.
- 1 ligne de clôture : la SEULE chose à faire en premier.

Reste concis. Ne lance aucune modification de code pendant l'audit — c'est read-only.
