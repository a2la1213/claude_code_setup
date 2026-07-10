// GABARIT d'orchestration /atelier — à ADAPTER par projet (copie, remplis ROSTER + TASKS, relance).
// Modèle 5 phases : Comprendre → Concevoir → Construire → Vérifier → Livrer.
// Principes : pipeline par défaut (pas de barrière inutile), fan-out par rôle, VÉRIF ADVERSARIALE,
// worktree pour les éditions parallèles, completeness-critic en fin de phase.
// agentType = le slug d'un agent matérialisé dans .claude/agents/ (sinon omettre → agent générique).
// Garde-fous tournoi : escalade seulement sur dur/échec/auto-report (jamais systématique) ; log() de chaque
// escalade + cause ; N tentatives borné [3,5] via budget ; auto-report exige une raison concrète (anti crier-au-loup) ;
// 0 survivante → BLOQUER humain (pas d'escalade infinie). Apprentissage N3 : la stratégie gagnante est mémorisée.

export const meta = {
  name: 'atelier-run',
  description: 'Orchestration multi-agents par phases pour un projet (gabarit à adapter)',
  phases: [
    { title: 'Comprendre' },
    { title: 'Concevoir' },
    { title: 'Construire' },
    { title: 'Vérifier' },
    { title: 'Livrer' },
  ],
}

// ——— À REMPLIR PAR LE SKILL (depuis le cadrage + l'org) ———
const OBJECTIF = args?.objectif || 'Objectif à préciser'
const MODULES = args?.modules || []          // ex. [{key:'modeling', path:'src/lib/ai', brief:'…'}]
const EXPERTS = args?.experts || []          // ex. ['expert-paie','expert-normes']
const DESIGN_LENSES = args?.lenses || ['simplicité/robustesse', 'fidélité métier', 'perf/échelle']

const FINDINGS = { type: 'object', properties: { items: { type: 'array', items: { type: 'object', properties: {
  titre: { type: 'string' }, detail: { type: 'string' }, fichier: { type: 'string' }, gravite: { type: 'string' },
}, required: ['titre', 'detail'] } } }, required: ['items'] }
const VERDICT = { type: 'object', properties: { reel: { type: 'boolean' }, raison: { type: 'string' }, correctif: { type: 'string' } }, required: ['reel', 'raison'] }
const DESIGN = { type: 'object', properties: { approche: { type: 'string' }, etapes: { type: 'array', items: { type: 'string' } }, risques: { type: 'string' }, score: { type: 'number' } }, required: ['approche', 'etapes'] }
// Schéma du JURY (hoisté ici pour être réutilisable — la Task 2 « build tournament » s'en resert).
const JUGE = { type: 'object', properties: { notes: { type: 'array', items: { type: 'object',
  properties: { idx: { type: 'number' }, note: { type: 'number' }, raison: { type: 'string' } }, required: ['idx', 'note'] } },
  idees_a_greffer: { type: 'array', items: { type: 'string' } } }, required: ['notes'] }
// Schéma d'une tentative de BUILD (tournoi Construire) — hoisté ici pour être défini AVANT la phase Construire.
const BUILD = { type: 'object', properties: {
  resume: { type: 'string' }, testsPass: { type: 'boolean' },
  needsEscalation: { type: 'boolean' }, reason: { type: 'string' },
  items: { type: 'array', items: { type: 'object', properties: { titre: { type: 'string' }, detail: { type: 'string' } } } },
}, required: ['testsPass'] }

// ——— Helpers PURS du tournoi (aucune dépendance au runtime Workflow → testables via node) ———
function shouldEscalate({ hard, verifFailed, selfReport }) {
  // N1 échec de vérif · N2 auto-report avec raison concrète · (hard = flag/N3 pré-réglé)
  const selfAsk = !!(selfReport && selfReport.needsEscalation && selfReport.reason);
  return Boolean(hard || verifFailed || selfAsk);
}
function divergentStrategies(n) {
  const base = ['minimal/robuste', "perf d'abord", 'idiomatique au repo',
                "défensif/tests d'abord", 'simplicité extrême'];
  return base.slice(0, Math.max(1, n));
}
function aggregateJudgeScores(judgements) {
  // judgements: [{ notes: [{idx, note}] }] → Map idx -> somme des notes
  const acc = new Map();
  for (const j of (judgements || [])) {
    for (const n of ((j && j.notes) || [])) {
      if (n && typeof n.idx === 'number') acc.set(n.idx, (acc.get(n.idx) || 0) + (n.note || 0));
    }
  }
  return acc;
}
function selectWinner(attempts) {
  // attempts: [{id, testsPass:boolean, judgeScore:number}] — OBJECTIF avant subjectif
  const survivors = (attempts || []).filter((a) => a && a.testsPass);
  if (survivors.length === 0) return { winner: null, survivors: [], blocked: true };
  const winner = survivors.slice().sort((a, b) => (b.judgeScore || 0) - (a.judgeScore || 0))[0];
  return { winner, survivors, blocked: false };
}

// ——— 1. COMPRENDRE : architecte + experts lisent en parallèle ———
phase('Comprendre')
const compréhension = await parallel([
  () => agent(`Cartographie l'architecture pour : ${OBJECTIF}. Lis le repo, identifie les sous-systèmes touchés, les conventions, les pièges. Sois précis (fichier:ligne).`,
    { label: 'archi:cadrage', phase: 'Comprendre', agentType: 'architecte-logiciel', effort: 'high', schema: FINDINGS }),
  ...EXPERTS.map((e) => () => agent(`Du point de vue de ton expertise, quelles règles métier/normes/contraintes s'appliquent à : ${OBJECTIF} ? Que faut-il absolument respecter ? Cite les règles.`,
    { label: `expert:${e}`, phase: 'Comprendre', agentType: e, schema: FINDINGS })),
])

// N3 — pré-flag : si le cerveau a mémorisé « dur » pour une classe de module, escalade d'emblée.
const memoDur = await agent(`reasoning_recall sur « tournoi difficulté » pour ces modules : ${MODULES.map((m) => m.key).join(', ')} (objectif : ${OBJECTIF}). ` +
  `Renvoie la liste des clés de module que la mémoire signale comme DURS (déjà passés en tournoi avant).`,
  { label: 'preflag-difficulté', phase: 'Comprendre', agentType: 'chef-de-projet',
    schema: { type: 'object', properties: { durs: { type: 'array', items: { type: 'string' } } }, required: ['durs'] } })
for (const m of MODULES) { if (memoDur && (memoDur.durs || []).includes(m.key)) m.hard = true }

// ——— 2. CONCEVOIR : panel de designs concurrents → juge ———
phase('Concevoir')
const designs = (await parallel(DESIGN_LENSES.map((lens) => () =>
  agent(`Propose une approche pour : ${OBJECTIF}, optimisée pour « ${lens} ». Contexte : ${JSON.stringify(compréhension).slice(0, 2000)}. Donne étapes concrètes + risques.`,
    { label: `design:${lens}`, phase: 'Concevoir', agentType: 'architecte-logiciel', schema: DESIGN })))).filter(Boolean)
// Jury adversarial : des juges LECTURE indépendants (n'ont pas écrit les designs) notent CHAQUE design sur leur lentille.
const JUDGE_LENSES = ['correctness/robustesse', 'fidélité métier', 'perf/échelle']
const jugements = (await parallel(JUDGE_LENSES.map((lens) => () =>
  agent(`Tu es juge INDÉPENDANT (tu n'as pas écrit ces designs). Note CHAQUE design de 0 à 10 sur « ${lens} ».\nDesigns :\n${designs.map((d, i) => `[${i}] ${d.approche} — étapes: ${(d.etapes || []).join('; ')}`).join('\n')}\nRends notes:[{idx,note,raison}] + idees_a_greffer (les bonnes idées des designs non-gagnants).`,
    { label: `juge:${lens}`, phase: 'Concevoir', agentType: 'architecte-logiciel', effort: 'high', schema: JUGE })))).filter(Boolean)
const scores = aggregateJudgeScores(jugements)
const gagnantIdx = designs.length ? [...Array(designs.length).keys()].sort((a, b) => (scores.get(b) || 0) - (scores.get(a) || 0))[0] : -1
const gagnant = designs[gagnantIdx] || designs[0]
const ideesGreffe = jugements.flatMap((j) => j.idees_a_greffer || [])
log(`Design retenu (jury) : ${gagnant?.approche?.slice(0, 80)} — idées à greffer : ${ideesGreffe.length}`)

// ——— 3. CONSTRUIRE : TOURNOI de build en escalade adaptative ———
// 1re tentative par module (worktree). Si échec vérif / auto-report / module hard → escalade en
// N tentatives divergentes ; filtre OBJECTIF (tests) d'abord, puis jury LECTURE, puis gagnant | BLOQUER.
phase('Construire')
const N_TOURNOI = 3   // défaut ; scalable via budget plus bas
async function buildModule(m) {
  // 1re tentative (worktree). L'agent peut auto-reporter la difficulté.
  const t1 = await agent(
    `Implémente le lot « ${m.key} » (${m.path}) selon le design retenu :\n${JSON.stringify(gagnant).slice(0, 1500)}\n` +
    `Idées à greffer : ${JSON.stringify(ideesGreffe).slice(0, 500)}\nBrief : ${m.brief}\n` +
    `Teste avant de dire « fait ». Si tu vois que c'est un nid de guêpes (bien plus dur qu'attendu), ` +
    `renvoie needsEscalation:true + une RAISON concrète plutôt que bâcler.`,
    { label: `build:${m.key}`, phase: 'Construire', agentType: m.agentType || 'dev-fullstack', isolation: 'worktree', schema: BUILD })
  const verifFailed = !(t1 && t1.testsPass === true)   // escalade si pas CLAIREMENT passé (rouge OU inconnu OU agent mort)
  if (!shouldEscalate({ hard: m.hard, verifFailed, selfReport: t1 })) {
    return { module: m.key, winner: t1, escalated: false, blocked: false }
  }
  // ESCALADE : N tentatives divergentes, seedées par l'échec de t1.
  const nb = budget && budget.total ? Math.min(5, Math.max(3, Math.floor(budget.remaining() / 150000))) : N_TOURNOI
  const raison = (t1 && t1.reason) || (verifFailed ? 'échec vérif 1re tentative' : 'module marqué hard')
  log(`Tournoi « ${m.key} » : escalade en ${nb} tentatives (cause : ${raison})`)
  const seed = `La 1re tentative a échoué/buté : ${JSON.stringify((t1 && (t1.reason || t1.items)) || '').slice(0, 400)}. Diverge de cette approche.`
  const strategies = divergentStrategies(nb)
  const attempts = (await parallel(strategies.map((strat, i) => () =>
    agent(`Implémente « ${m.key} » (${m.path}), stratégie « ${strat} ». ${seed}\nDesign : ${JSON.stringify(gagnant).slice(0, 1200)}\nTeste ; renvoie testsPass:true/false honnêtement.`,
      { label: `tournoi:${m.key}:${strat}`, phase: 'Construire', agentType: m.agentType || 'dev-fullstack', isolation: 'worktree', schema: BUILD })
      .then((r) => ({ id: `${m.key}#${i}`, strat, ...(r || {}), testsPass: !!(r && r.testsPass) }))))).filter(Boolean)
  return { module: m.key, attempts, escalated: true }  // winner/blocked calculés en Step 2
}
const builds0 = await parallel(MODULES.map((m) => () => buildModule(m)))

// Pour les modules escaladés : filtre objectif (tests) → jury LECTURE classe les survivantes → gagnant | BLOQUER.
const builds = await parallel(builds0.map((b) => async () => {
  if (!b || !b.escalated) return b
  const survivors = b.attempts.filter((a) => a.testsPass)
  if (survivors.length === 0) {
    log(`Tournoi « ${b.module} » : 0 tentative ne passe les tests → BLOQUER (barrière humaine)`)
    return { module: b.module, winner: null, escalated: true, blocked: true, attempts: b.attempts }
  }
  const juges = (await parallel(['correctness/robustesse', 'perf/échelle', 'maintenabilité'].map((lens) => () =>
    agent(`Juge INDÉPENDANT. Note de 0 à 10 sur « ${lens} » CHAQUE tentative qui PASSE les tests pour « ${b.module} » :\n${survivors.map((s, i) => `[${i}] stratégie ${s.strat} — ${((s.resume) || '').slice(0, 200)}`).join('\n')}\nRends notes:[{idx,note,raison}].`,
      { label: `juge-build:${b.module}:${lens}`, phase: 'Construire', agentType: 'architecte-logiciel', effort: 'high', schema: JUGE })))).filter(Boolean)
  const sc = aggregateJudgeScores(juges)
  const scored = survivors.map((s, i) => ({ ...s, judgeScore: sc.get(i) || 0 }))
  const sel = selectWinner(scored)
  log(`Tournoi « ${b.module} » : gagnant = stratégie « ${sel.winner?.strat} » (${survivors.length}/${b.attempts.length} survivantes)`)
  return { module: b.module, winner: sel.winner, escalated: true, blocked: false, attempts: b.attempts }
}))

// N3 — apprentissage : mémoriser quelle stratégie gagne pour cette classe de problème.
const escalades = builds.filter((b) => b && b.escalated && !b.blocked && b.winner)
if (escalades.length) {
  await parallel(escalades.map((b) => () =>
    agent(`Logue la trace de raisonnement du tournoi « ${b.module} » dans la mémoire partagée : ` +
      `stratégie gagnante = « ${b.winner.strat} », pourquoi elle a gagné, pourquoi les autres ont perdu. ` +
      `Écris via memory_store_in(content="[atelier] TOURNOI ${b.module} — stratégie gagnante « ${b.winner.strat} » : <pourquoi>", ` +
      `rubric_path="projets/${args?.projet || 'projet'}/tournois", kind="reasoning"). Crée la rubrique si absente.`,
      { label: `apprentissage:${b.module}`, phase: 'Construire', agentType: 'chef-de-projet', effort: 'medium', schema: FINDINGS })))
}

// ——— 4. VÉRIFIER : QA + sécurité + experts réfutent CHAQUE livrable (pipeline, pas de barrière) ———
phase('Vérifier')
const verifs = await pipeline(
  MODULES,
  (m, _orig, i) => agent(`Teste le lot « ${m.key} » : prouve qu'il marche (ou casse-le). Capture la preuve.`,
    { label: `qa:${m.key}`, phase: 'Vérifier', agentType: 'qa-automation', schema: FINDINGS }),
  (qa, m) => parallel([
    () => agent(`Réfute la sûreté du lot « ${m.key} » (accès, isolation, secrets). PoC si vulnérable.`,
      { label: `sec:${m.key}`, phase: 'Vérifier', agentType: 'ingenieur-securite', schema: VERDICT }),
    ...EXPERTS.map((e) => () => agent(`Valide la conformité métier du lot « ${m.key} ». Règle par règle.`,
      { label: `conf:${m.key}:${e}`, phase: 'Vérifier', agentType: e, schema: VERDICT })),
  ]).then((vs) => ({ module: m.key, qa, verdicts: vs.filter(Boolean) })),
)

// ——— Completeness critic : qu'est-ce qui manque ? ———
const manques = await agent(`Voici tout le travail sur : ${OBJECTIF}.\n${JSON.stringify({ compréhension, gagnant, verifs }).slice(0, 4000)}\nQu'est-ce qui MANQUE (cas non couvert, claim non prouvé, conformité non validée) ? Liste actionnable.`,
  { label: 'completeness-critic', phase: 'Vérifier', agentType: 'chef-de-projet', effort: 'medium', schema: FINDINGS })

// ——— 5. LIVRER : AUDIT INDÉPENDANT de la synthèse (anti-auto-validation) ———
// Un agent FRAIS (ni design, ni build, ni synthèse) réfute la synthèse contre les preuves BRUTES.
// Effort par rôle : high = vérif adversariale (qa/sec/expert/archi/audit), medium = conseil/PM/design,
// rien = devs qui éditent (héritent du global). Jamais xhigh sur un rôle lecture seule.
phase('Livrer')
const verdictsCritiques = (verifs || []).flatMap((v) =>
  (v.verdicts || []).filter((x) => x && x.reel === false).map((x) => ({ module: v.module, ...x })))
const AUDIT = { type: 'object', properties: {
  accord: { type: 'boolean' }, ecarts: { type: 'array', items: { type: 'string' } },
  verdicts_a_rejuger: { type: 'array', items: { type: 'string' } }, recommandation: { type: 'string' },
}, required: ['accord', 'recommandation'] }
const auditIndependant = await agent(
  `Tu es auditeur INDÉPENDANT : tu n'as participé ni au design, ni au build, ni à la synthèse. ` +
  `Mission : RÉFUTER la synthèse de l'orchestrateur en la confrontant aux preuves brutes.\n` +
  `OBJECTIF : ${OBJECTIF}\n` +
  `SYNTHÈSE (design retenu + manques déclarés) :\n${JSON.stringify({ gagnant, manques }).slice(0, 3000)}\n` +
  `PREUVES BRUTES (qa + sécurité + conformité) :\n${JSON.stringify(verifs).slice(0, 4000)}\n` +
  `VERDICTS CRITIQUES (reel=false) à arbitrer en priorité :\n${JSON.stringify(verdictsCritiques).slice(0, 1500)}\n` +
  `Pour CHAQUE claim de la synthèse : est-il étayé par une preuve ? Sinon c'est un écart. ` +
  `Le design « gagnant » a été auto-noté — tient-il face aux preuves ? ` +
  `Distingue [PROUVÉ] de [PLAUSIBLE]. Conclus : LIVRER / CORRIGER / BLOQUER.`,
  { label: 'audit-independant', phase: 'Livrer', agentType: 'auditeur-independant', effort: 'high', schema: AUDIT })

return { objectif: OBJECTIF, design: gagnant, ideesGreffe, builds, verifs, manques, auditIndependant, verdictsCritiques }
