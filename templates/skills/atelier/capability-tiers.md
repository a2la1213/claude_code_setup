# Paliers de capacité des agents atelier — source unique

Chaque agent matérialisé reçoit le `tools` de SON palier (ci-dessous) + éventuellement un `Skill` métier. Le destructif/argent/perso n'est dans AUCUN palier (réservé humain). Modifier la frontière de sécurité = modifier CE fichier, un seul endroit.

## Socle commun (tous les paliers)
`Read, Grep, Glob` + les 7 outils anamnèse bornés de la charte :
`mcp__anamnese__memory_recall, mcp__anamnese__reasoning_recall, mcp__anamnese__memory_store_in, mcp__anamnese__rubric_tree, mcp__anamnese__rubric_create, mcp__anamnese__skill_save, mcp__anamnese__skill_get`

## Palier LECTURE (experts, sécurité, DPO, architecte, chef, designer)
Socle + MCP **lecture seule** :
`mcp__github__get_file_contents, mcp__github__search_code, mcp__github__list_commits, mcp__github__get_commit, mcp__github__list_pull_requests, mcp__github__pull_request_read, mcp__supabase__list_tables, mcp__supabase__list_migrations, mcp__supabase__get_advisors, mcp__supabase__get_logs, mcp__supabase__list_extensions, mcp__supabase__get_project_url, mcp__sentry__search_issues, mcp__sentry__search_events, mcp__sentry__get_sentry_resource, mcp__sentry__find_projects, mcp__context7__resolve-library-id, mcp__context7__query-docs`
Pas de `Bash`, `Edit`, `Write`.

## Palier DEV (backend, frontend, fullstack, ia-ml, 3d-cao, calcul-paie)
LECTURE + `Bash, Edit, Write` + supabase **dev** :
`mcp__supabase__execute_sql, mcp__supabase__apply_migration, mcp__supabase__create_branch, mcp__supabase__list_branches, mcp__supabase__generate_typescript_types`
> ⚠️ `execute_sql`/`apply_migration` frappent le projet auquel le **MCP supabase est bindé** — la frontière dev/prod n'est PAS un nom d'outil. Sûreté = binder le serveur MCP supabase sur le projet DEV, hors de ce fichier.
> ⚠️ `Bash` (DEV/QA_OPS) n'est pas sous-scopable : il peut atteindre les capacités « réservées » (git push, curl stripe, deploy). Leur interdiction repose sur la charte comportementale (+ deny-rules `settings.json` si enforcement mécanique voulu). Le palier LECTURE, lui, est verrouillé par l'allowlist (pas de Bash).

## Palier QA_OPS (qa-automation, devops-sre)
LECTURE + `Bash, Edit, Write` + playwright :
`mcp__playwright__browser_navigate, mcp__playwright__browser_snapshot, mcp__playwright__browser_take_screenshot, mcp__playwright__browser_click, mcp__playwright__browser_fill_form, mcp__playwright__browser_type, mcp__playwright__browser_evaluate, mcp__playwright__browser_wait_for, mcp__playwright__browser_console_messages, mcp__playwright__browser_network_requests`

## RÉSERVÉ HUMAIN — dans AUCUN `tools` d'agent
Noms **pleinement qualifiés** (pour qu'un validateur matche sur FQN, jamais sur token nu — un `mcp__github__create_branch` ne doit pas se confondre avec le `mcp__supabase__create_branch` légitime en DEV) :
`mcp__stripe__*` (tout) · `mcp__claude_ai_Gmail__*` / `mcp__claude_ai_Google_Calendar__*` / `mcp__claude_ai_Google_Drive__*` (tout) · `mcp__arbor__*` (tout) · `mcp__supabase__merge_branch`, `mcp__supabase__delete_branch`, `mcp__supabase__reset_branch`, `mcp__supabase__rebase_branch`, `mcp__supabase__deploy_edge_function` · `mcp__github__create_or_update_file`, `mcp__github__push_files`, `mcp__github__merge_pull_request`, `mcp__github__delete_file`, `mcp__github__create_branch`, `mcp__github__create_pull_request`, `mcp__github__update_pull_request`, `mcp__github__create_repository`.
Hors MCP (pas retirables par allowlist — interdits par la **charte comportementale**, et à durcir par des deny-rules `settings.json` si enforcement mécanique voulu) : `git push` vers main/prod, `vercel deploy` prod, `psql`/`supabase db` contre la prod, `gh pr merge`, tout appel `curl`/CLI à l'API stripe.

> **Liste indicative, pas exhaustive — modèle default-deny.** N'ajoute un outil à un palier QUE s'il est lecture ou dev-légitime ; jamais par simple absence de cette liste.

## Skills métier par rôle (en plus du palier)
- `ui-ux-pro-max` : product-designer-ux, dev-frontend-ui
- `audit` : ingenieur-securite, chef-de-projet
Les skills d'ORCHESTRATION (subagent-driven-development, brainstorming, writing-plans) ne sont JAMAIS dans une feuille — réservées au pilote.

> **Skills « actifs » vs `Bash` (prouvé par dry-run T4).** Les skills sont bien invocables en sous-agent. Mais un skill qui lance un SCRIPT (`ui-ux-pro-max` → `search.py`) a besoin de `Bash` pour la partie scriptée. Un agent **LECTURE** (sans Bash) reçoit alors la **guidance** du skill (règles, palettes, checklist — utile) mais pas l'exécution du générateur. C'est VOULU : `product-designer-ux` (LECTURE) dirige avec les règles ; `dev-frontend-ui` (DEV, a le Skill **ET** Bash) lance le générateur et implémente. `audit` est en lecture pure (Read + anamnèse) → pleinement fonctionnel en LECTURE.

## Table rôle → palier (canonique)
| Palier | Rôles |
|---|---|
| LECTURE | architecte-logiciel, chef-de-projet, dpo-conformite, expert-domaine-metier, expert-conformite, expert-paie, expert-normes, ingenieur-securite, product-designer-ux |
| DEV | dev-frontend-ui, dev-fullstack, ingenieur-specialise, ingenieur-backend, ingenieur-calcul-metier, ingenieur-ia-ml |
| QA_OPS | qa-automation, devops-sre |
