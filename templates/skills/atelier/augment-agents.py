#!/usr/bin/env python3
"""Augmente les agents .claude/agents/*.md d'un projet : model=opus, tools=palier,
charte appendue (si absente). PRÉSERVE le prompt métier. Idempotent. Backups.
Usage: python3 augment-agents.py <projet-slug> <chemin-.claude/agents> [--apply]
Sans --apply : dry-run (n'écrit rien, liste ce qui changerait)."""
# NOTE paquet : adapter ROLE_TIER / SKILL_METIER à VOS rôles (les slugs ci-dessous sont des exemples).
import sys, re, shutil
from pathlib import Path

ATELIER = Path.home() / ".claude" / "skills" / "atelier"
CHARTER = (ATELIER / "agent-charter.md").read_text()

# Toolsets — SOURCE : capability-tiers.md (gardés en phase manuellement).
SOCLE = ["Read","Grep","Glob","mcp__anamnese__memory_recall","mcp__anamnese__reasoning_recall",
    "mcp__anamnese__memory_store_in","mcp__anamnese__rubric_tree","mcp__anamnese__rubric_create",
    "mcp__anamnese__skill_save","mcp__anamnese__skill_get"]
LECTURE_MCP = ["mcp__github__get_file_contents","mcp__github__search_code","mcp__github__list_commits",
    "mcp__github__get_commit","mcp__github__list_pull_requests","mcp__github__pull_request_read",
    "mcp__supabase__list_tables","mcp__supabase__list_migrations","mcp__supabase__get_advisors",
    "mcp__supabase__get_logs","mcp__supabase__list_extensions","mcp__supabase__get_project_url",
    "mcp__sentry__search_issues","mcp__sentry__search_events","mcp__sentry__get_sentry_resource",
    "mcp__sentry__find_projects","mcp__context7__resolve-library-id","mcp__context7__query-docs"]
DEV_EXTRA = ["Bash","Edit","Write","mcp__supabase__execute_sql","mcp__supabase__apply_migration",
    "mcp__supabase__create_branch","mcp__supabase__list_branches","mcp__supabase__generate_typescript_types"]
QA_EXTRA = ["Bash","Edit","Write","mcp__playwright__browser_navigate","mcp__playwright__browser_snapshot",
    "mcp__playwright__browser_take_screenshot","mcp__playwright__browser_click","mcp__playwright__browser_fill_form",
    "mcp__playwright__browser_type","mcp__playwright__browser_evaluate","mcp__playwright__browser_wait_for",
    "mcp__playwright__browser_console_messages","mcp__playwright__browser_network_requests"]
TIERS = {"LECTURE": SOCLE+LECTURE_MCP, "DEV": SOCLE+LECTURE_MCP+DEV_EXTRA, "QA_OPS": SOCLE+LECTURE_MCP+QA_EXTRA}
SKILL_METIER = {"product-designer-ux":"ui-ux-pro-max","dev-frontend-ui":"ui-ux-pro-max",
    "ingenieur-securite":"audit","chef-de-projet":"audit"}
ROLE_TIER = {
    "architecte-logiciel":"LECTURE","chef-de-projet":"LECTURE","dpo-conformite":"LECTURE",
    "expert-domaine-metier":"LECTURE","expert-conformite":"LECTURE","expert-paie":"LECTURE",
    "expert-normes":"LECTURE","ingenieur-securite":"LECTURE","product-designer-ux":"LECTURE",
    "dev-frontend-ui":"DEV","dev-fullstack":"DEV","ingenieur-specialise":"DEV",
    "ingenieur-backend":"DEV","ingenieur-calcul-metier":"DEV","ingenieur-ia-ml":"DEV",
    "qa-automation":"QA_OPS","devops-sre":"QA_OPS"}
# domaine mémoire = slug simplifié (2e segment de branche)
def domaine(slug): return slug

def tools_line(slug):
    tier = ROLE_TIER.get(slug)
    if not tier: return None
    tl = list(TIERS[tier])
    if slug in SKILL_METIER: tl.append("Skill")
    return "tools: " + ", ".join(tl)

def augment(path: Path, projet: str, apply: bool):
    slug = path.stem
    if slug not in ROLE_TIER: return (slug, "SKIP (hors table)")
    text = path.read_text()
    changes = []
    # Borne les remplacements model:/tools: au FRONTMATTER (jamais le corps métier :
    # un futur agent dont le prompt contient une ligne « tools: … » ne doit pas être corrompu).
    fm_match = re.match(r'(?s)\A(---\n.*?\n---[ \t]*\n)(.*)\Z', text)
    fm, body = (fm_match.group(1), fm_match.group(2)) if fm_match else ('', text)
    if fm:
        # 1. model -> opus (frontmatter uniquement)
        new = re.sub(r'(?m)^model:.*$', 'model: opus', fm)
        if new != fm: changes.append("model=opus")
        fm = new
        # 2. tools -> palier (frontmatter uniquement)
        tl = tools_line(slug)
        if re.search(r'(?m)^tools:.*$', fm):
            new = re.sub(r'(?m)^tools:.*$', tl, fm)
        else:  # pas de ligne tools: — insérer avant le '---' fermant du frontmatter
            new = re.sub(r'\n---[ \t]*\n\Z', '\n' + tl + '\n---\n', fm)
        if new != fm: changes.append("tools=palier "+ROLE_TIER[slug])
        fm = new
    text = fm + body
    # 3. charte appendue si absente
    if "cerveau partagé Anamnèse" not in text:
        ch = CHARTER.replace("<slug>", slug).replace("<projet>", projet).replace("<domaine>", domaine(slug))
        text = text.rstrip() + "\n\n" + ch + "\n"
        changes.append("charte appendue")
    if apply and changes:
        shutil.copy2(path, path.with_suffix(".md.bak-pre-tiers"))
        path.write_text(text)
    return (slug, (", ".join(changes) if changes else "déjà à jour"))

def main():
    if len(sys.argv) < 3:
        print("usage: augment-agents.py <projet-slug> <chemin-agents> [--apply]"); return
    projet, agents_dir = sys.argv[1], Path(sys.argv[2]).expanduser()
    apply = "--apply" in sys.argv
    print(f"{'APPLY' if apply else 'DRY-RUN'} projet={projet} dir={agents_dir}")
    for f in sorted(agents_dir.glob("*.md")):
        slug, res = augment(f, projet, apply)
        print(f"  {slug}: {res}")

if __name__ == "__main__": main()
