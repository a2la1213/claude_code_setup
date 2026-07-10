#!/usr/bin/env node
/* Claude Code — Cockpit : backend live (Node natif, zéro dépendance).
   Sources réelles : inventaire (npm/brew/claude mcp), Anamnèse (memory.db),
   transcripts de session (.jsonl), flux de hooks (events.jsonl). Pousse en SSE. */
const http = require('http');
const fs = require('fs');
const path = require('path');
const { exec, execFile } = require('child_process');
const os = require('os');

const HOME = os.homedir();
const ROOT = path.join(HOME, 'AIOS', 'cockpit');
const PUBLIC = path.join(ROOT, 'public');
const DB = path.join(HOME, 'Desktop', 'anamnese', 'data', 'memory.db');
const EVENTS = path.join(ROOT, 'data', 'events.jsonl');
const PROJECTS_DIR = path.join(HOME, '.claude', 'projects');
const PORT = process.env.COCKPIT_PORT || 4317;
const j = (o) => JSON.stringify(o);

function sh(cmd, timeout = 20000) {
  return new Promise(res => exec(cmd, { timeout, maxBuffer: 1 << 24 }, (e, so) => res(e ? '' : (so || ''))));
}
function sqlite(query) {
  return new Promise(res => execFile('sqlite3', ['-readonly', '-json', DB, query], { timeout: 8000, maxBuffer: 1 << 24 },
    (e, so) => { if (e || !so) return res([]); try { res(JSON.parse(so)); } catch (_) { res([]); } }));
}

/* ---------- Inventaire (mis en cache, rafraîchi périodiquement) ---------- */
let inventory = { clis: [], mcp: [], skills: [], agents: [], plugins: [], ts: 0 };
let verdictCache = { text: '', ts: 0 };   // /api/dreams/verdict — état module (report() coûte 10-25s)
let ablationCache = { text: '', ts: 0 };  // /api/dreams/ablation — rapport Portes A/B/C (dream_ablation.report)
const BUILTIN_AGENTS = ['claude', 'Explore', 'Plan', 'general-purpose', 'claude-code-guide', 'statusline-setup'];

async function refreshInventory() {
  let clis = [];
  try {
    const d = JSON.parse((await sh('npm ls -g --depth=0 --json 2>/dev/null')) || '{}');
    clis = Object.entries(d.dependencies || {}).map(([name, v]) => ({ name, version: v.version || '', kind: 'npm' }));
  } catch (_) {}
  const brew = await sh('brew list --formula 2>/dev/null');
  const brewSet = new Set(brew.split(/\s+/));
  ['gh', 'ollama', 'supabase', 'stripe', 'cloudflared', 'go', 'rust'].forEach(b => { if (brewSet.has(b)) clis.push({ name: b, version: '', kind: 'brew' }); });

  let mcp = [];
  (await sh('claude mcp list 2>/dev/null')).split('\n').forEach(line => {
    line = line.trim(); if (!line || /^Checking/.test(line)) return;
    const mm = line.match(/^([^:]+):\s+(.*)$/); if (!mm) return;
    const rest = mm[2]; let status = 'unknown';
    if (/✔|Connected/i.test(rest)) status = 'connected';
    else if (/needs authentication/i.test(rest)) status = 'auth';
    else if (/✗|failed|error/i.test(rest)) status = 'down';
    mcp.push({ name: mm[1].trim().replace(/^plugin:/, ''), status });
  });

  // Anamnèse : son serveur model2vec met ~3.6s à démarrer à froid, donc la sonde interne de
  // `claude mcp list` (relancée ici toutes les 45s) timeoute par intermittence et l'affiche à
  // tort 'down', alors que la connexion persistante de Claude Code reste saine. On corrige avec
  // la vraie vie du terrain : si le process mcp_server.py tourne, anamnèse EST connectée.
  try {
    const alive = (await sh("pgrep -f 'anamnese/mcp_server.py' 2>/dev/null", 4000)).trim().length > 0;
    if (alive) {
      const a = mcp.find(m => m.name === 'anamnese');
      if (a) a.status = 'connected'; else mcp.push({ name: 'anamnese', status: 'connected' });
    }
  } catch (_) {}

  let skills = [];
  try {
    const sd = path.join(HOME, '.claude', 'skills');
    fs.readdirSync(sd).forEach(name => {
      let desc = '';
      try { const md = fs.readFileSync(path.join(sd, name, 'SKILL.md'), 'utf8').match(/description:\s*["']?(.+?)["']?\s*$/m); if (md) desc = md[1].slice(0, 120); } catch (_) {}
      skills.push({ name, desc });
    });
  } catch (_) {}

  let plugins = [];
  try { plugins = Object.keys(JSON.parse(fs.readFileSync(path.join(HOME, '.claude', 'plugins', 'installed_plugins.json'), 'utf8')).plugins || {}).map(name => ({ name })); } catch (_) {}

  let agents = BUILTIN_AGENTS.map(name => ({ name, source: 'builtin' }));
  try { fs.readdirSync(path.join(HOME, '.claude', 'agents')).forEach(f => { if (f.endsWith('.md')) agents.push({ name: f.replace(/\.md$/, ''), source: 'user' }); }); } catch (_) {}

  inventory = { clis, mcp, skills, agents, plugins, ts: Date.now() };
}

/* ---------- Anamnèse (humeur + pensées + mémoires) ---------- */
function moodFrom(a) {
  const val = Math.max(-1, Math.min(1, (a.dopamine * 0.3 + a.serotonine * 0.3 + a.ocytocine * 0.2 + a.endorphine * 0.2) - a.cortisol * 0.6 - 0.35));
  const aro = Math.max(0, Math.min(1, a.noradrenaline * 0.4 + a.dopamine * 0.3 + a.acetylcholine * 0.3));
  let label = 'posé';
  if (val > 0.4 && aro >= 0.5) label = 'enthousiaste';
  else if (val > 0.4) label = 'calme & serein';
  else if (val <= 0 && aro > 0.5) label = 'tendu';
  else if (val <= 0) label = 'morose';
  return { valence: +val.toFixed(2), arousal: +aro.toFixed(2), label };
}
async function getAnamnese() {
  const map = {}; (await sqlite('SELECT key,value FROM kv;')).forEach(r => map[r.key] = r.value);
  let affect = {}; try { affect = JSON.parse(map.affect || '{}'); } catch (_) {}
  delete affect._ts;
  return {
    affect, mood: Object.keys(affect).length ? moodFrom(affect) : null,
    self: (map.self_model || '').slice(0, 600),
    daemon_started: map.daemon_started ? +map.daemon_started : null,
    thoughts: await sqlite("SELECT id,ts,role,content FROM episodes WHERE role IN ('thought','reflection','reasoning') ORDER BY ts DESC LIMIT 25;"),
    memories: await sqlite("SELECT id,ts,role,content,importance FROM episodes WHERE role IN ('semantic','episodic') ORDER BY ts DESC LIMIT 20;"),
    dreams: await sqlite("SELECT id,ts,role,content FROM episodes WHERE role='dream' ORDER BY ts DESC LIMIT 18;"),
    skills: await sqlite('SELECT name,description FROM skills ORDER BY ts DESC;')
  };
}

/* ---------- Sessions (transcripts) ---------- */
function tail(fp, bytes = 49152) {
  try {
    const st = fs.statSync(fp); const start = Math.max(0, st.size - bytes);
    const fd = fs.openSync(fp, 'r'); const buf = Buffer.alloc(st.size - start);
    fs.readSync(fd, buf, 0, buf.length, start); fs.closeSync(fd); return buf.toString('utf8');
  } catch (_) { return ''; }
}
function parseTail(fp) {
  const ev = [];
  tail(fp).split('\n').filter(Boolean).forEach(ln => {
    let o; try { o = JSON.parse(ln); } catch (_) { return; }
    const t = o.timestamp || null;
    if (o.type === 'assistant' && o.message && Array.isArray(o.message.content)) {
      o.message.content.forEach(c => {
        if (c.type === 'tool_use') ev.push({ t, kind: 'tool', name: c.name });
        else if (c.type === 'text' && c.text && c.text.trim()) ev.push({ t, kind: 'say', text: c.text.trim().slice(0, 90) });
      });
    } else if (o.type === 'user' && o.message) {
      let tx = ''; const c = o.message.content;
      if (typeof c === 'string') tx = c; else if (Array.isArray(c)) { const f = c.find(x => x.type === 'text'); if (f) tx = f.text; }
      if (tx && !tx.startsWith('<')) ev.push({ t, kind: 'user', text: tx.slice(0, 90) });
    }
  });
  return ev.slice(-10);
}
function decodeProj(name) {
  const s = name.replace(/^-Users-admin/, '~').replace(/-/g, '/');
  return s === '~' ? '~' : s;
}
function getSessions() {
  let all = [];
  try {
    for (const proj of fs.readdirSync(PROJECTS_DIR)) {
      if (/claude-mem-observer/.test(proj)) continue;        // automation claude-mem : on ignore
      const pdir = path.join(PROJECTS_DIR, proj);
      let files; try { files = fs.readdirSync(pdir); } catch (_) { continue; }
      files.filter(f => f.endsWith('.jsonl')).forEach(f => {
        const fp = path.join(pdir, f);
        try { const st = fs.statSync(fp); all.push({ id: f.replace(/\.jsonl$/, ''), mtime: st.mtimeMs, fp, proj }); } catch (_) {}
      });
    }
  } catch (_) {}
  all.sort((a, b) => b.mtime - a.mtime);
  const now = Date.now();
  const list = all.slice(0, 8).map(f => ({ id: f.id, short: f.id.slice(0, 8), project: decodeProj(f.proj), mtime: f.mtime, active: (now - f.mtime) < 120000, recent: parseTail(f.fp) }));
  return { total: all.length, active: all.filter(f => (now - f.mtime) < 120000).length, list };
}

/* ---------- Conversations d'agents (sous-agents : outil Agent + workflows) ---------- */
// Les sous-agents écrivent leur transcript COMPLET dans
//   <projet>/<session>/subagents/agent-*.jsonl            (agents directs)
//   <projet>/<session>/subagents/workflows/wf_*/agent-*.jsonl  (agents de workflow)
// + un agent-*.meta.json = { agentType, description, toolUseId }.
function collectAgents(dir, proj, wf, out) {
  let files; try { files = fs.readdirSync(dir); } catch (_) { return; }
  for (const f of files) {
    if (!f.endsWith('.jsonl')) continue;
    const fp = path.join(dir, f);
    let st; try { st = fs.statSync(fp); } catch (_) { continue; }
    let meta = {}; try { meta = JSON.parse(fs.readFileSync(fp.replace(/\.jsonl$/, '.meta.json'), 'utf8')); } catch (_) {}
    out.push({
      rel: path.relative(PROJECTS_DIR, fp),
      id: f.replace(/^agent-/, '').replace(/\.jsonl$/, '').slice(0, 10),
      type: meta.agentType || 'agent',
      desc: (meta.description || '').slice(0, 140),
      wf: wf ? wf.replace(/^wf_/, '').slice(0, 8) : null,
      project: decodeProj(proj), mtime: st.mtimeMs, size: st.size,
    });
  }
}
function listAgentFiles() {
  const out = [];
  let projs; try { projs = fs.readdirSync(PROJECTS_DIR); } catch (_) { return out; }
  for (const proj of projs) {
    if (/claude-mem-observer/.test(proj)) continue;
    let sessions; try { sessions = fs.readdirSync(path.join(PROJECTS_DIR, proj)); } catch (_) { continue; }
    for (const s of sessions) {
      const sub = path.join(PROJECTS_DIR, proj, s, 'subagents');
      collectAgents(sub, proj, null, out);
      let wfs; try { wfs = fs.readdirSync(path.join(sub, 'workflows')); } catch (_) { wfs = []; }
      for (const wf of wfs) collectAgents(path.join(sub, 'workflows', wf), proj, wf, out);
    }
  }
  return out;
}
let agentsCache = { total: 0, active: 0, list: [], ts: 0 };
function getAgents() {
  if (Date.now() - agentsCache.ts < 4000) return agentsCache;
  const all = listAgentFiles().sort((a, b) => b.mtime - a.mtime);
  const now = Date.now();
  agentsCache = {
    total: all.length, active: all.filter(a => now - a.mtime < 120000).length,
    list: all.slice(0, 40).map(a => ({ ...a, active: now - a.mtime < 120000 })), ts: now,
  };
  return agentsCache;
}
// Conversation COMPLÈTE d'un agent (tous les tours : prompt, pensées, texte, appels d'outils, résultats).
function summarize(v) { try { const s = typeof v === 'string' ? v : JSON.stringify(v); return s.replace(/\s+/g, ' ').slice(0, 240); } catch (_) { return ''; } }
function resultText(c) { if (typeof c === 'string') return c; if (Array.isArray(c)) return c.map(x => x.text || (x.type === 'image' ? '[image]' : '')).join(' '); return ''; }
function getAgentConvo(rel) {
  if (!rel) return { error: 'fichier manquant' };
  const fp = path.normalize(path.join(PROJECTS_DIR, rel));
  if (!fp.startsWith(PROJECTS_DIR) || !fp.endsWith('.jsonl')) return { error: 'interdit' };
  let raw; try { raw = fs.readFileSync(fp, 'utf8'); } catch (_) { return { error: 'introuvable' }; }
  let meta = {}; try { meta = JSON.parse(fs.readFileSync(fp.replace(/\.jsonl$/, '.meta.json'), 'utf8')); } catch (_) {}
  const turns = [];
  for (const ln of raw.split('\n')) {
    if (!ln) continue;
    let o; try { o = JSON.parse(ln); } catch (_) { continue; }
    const t = o.timestamp || null;
    if (o.type === 'assistant' && o.message && Array.isArray(o.message.content)) {
      for (const c of o.message.content) {
        if (c.type === 'text' && c.text && c.text.trim()) turns.push({ role: 'assistant', kind: 'say', text: c.text.trim().slice(0, 6000), t });
        else if (c.type === 'thinking' && c.thinking && c.thinking.trim()) turns.push({ role: 'assistant', kind: 'think', text: c.thinking.trim().slice(0, 3000), t });
        else if (c.type === 'tool_use') turns.push({ role: 'assistant', kind: 'tool', name: c.name, text: summarize(c.input), t });
      }
    } else if (o.type === 'user' && o.message) {
      const c = o.message.content;
      if (typeof c === 'string') { if (c.trim() && !c.startsWith('<')) turns.push({ role: 'user', kind: 'prompt', text: c.slice(0, 6000), t }); }
      else if (Array.isArray(c)) for (const x of c) {
        if (x.type === 'text' && x.text && x.text.trim()) turns.push({ role: 'user', kind: 'prompt', text: x.text.slice(0, 6000), t });
        else if (x.type === 'tool_result') turns.push({ role: 'tool', kind: 'result', text: resultText(x.content).replace(/\s+/g, ' ').slice(0, 1800), t });
      }
    }
  }
  return { meta: { type: meta.agentType || 'agent', desc: meta.description || '' }, turns: turns.slice(0, 400) };
}

/* ---------- Flux de hooks (events.jsonl) ---------- */
let evOffset = 0;
try { if (!fs.existsSync(EVENTS)) fs.writeFileSync(EVENTS, ''); evOffset = fs.statSync(EVENTS).size; } catch (_) {}
function readNewEvents() {
  const out = [];
  try {
    const st = fs.statSync(EVENTS);
    if (st.size > evOffset) {
      const fd = fs.openSync(EVENTS, 'r'); const buf = Buffer.alloc(st.size - evOffset);
      fs.readSync(fd, buf, 0, buf.length, evOffset); fs.closeSync(fd); evOffset = st.size;
      buf.toString('utf8').split('\n').filter(Boolean).forEach(l => { try { out.push(JSON.parse(l)); } catch (_) {} });
    } else if (st.size < evOffset) evOffset = st.size;
  } catch (_) {}
  return out;
}

/* ---------- SSE ---------- */
const clients = new Set();
function broadcast(event, data) { const p = `event: ${event}\ndata: ${j(data)}\n\n`; for (const c of clients) { try { c.write(p); } catch (_) {} } }
async function tick() {
  if (!clients.size) return;
  broadcast('anamnese', await getAnamnese());
  broadcast('sessions', getSessions());
  broadcast('agents', getAgents());
  const ev = readNewEvents(); if (ev.length) broadcast('hooks', ev);
}

/* ---------- HTTP ---------- */
const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.json': 'application/json' };
http.createServer(async (req, res) => {
  const p = new URL(req.url, 'http://x').pathname;
  if (p === '/api/inventory') { res.writeHead(200, { 'Content-Type': 'application/json' }); return res.end(j(inventory)); }
  if (p === '/api/anamnese') { res.writeHead(200, { 'Content-Type': 'application/json' }); return res.end(j(await getAnamnese())); }
  if (p === '/api/sessions') { res.writeHead(200, { 'Content-Type': 'application/json' }); return res.end(j(getSessions())); }
  if (p === '/api/agents') { res.writeHead(200, { 'Content-Type': 'application/json' }); return res.end(j(getAgents())); }
  if (p === '/api/agent') { const rel = new URL(req.url, 'http://x').searchParams.get('file'); res.writeHead(200, { 'Content-Type': 'application/json' }); return res.end(j(getAgentConvo(rel))); }
  if (p === '/api/memory') {
    // Détail COMPLET d'un souvenir (clic sur un nœud du cerveau 3D) — LECTURE SEULE.
    // sqlite() ouvre la DB en -readonly ; l'id est validé entier strict AVANT toute
    // interpolation (pas d'injection possible). Id inconnu / DB en erreur → 404 propre.
    const rawId = new URL(req.url, 'http://x').searchParams.get('id');
    const id = Number(rawId);
    if (!rawId || !Number.isInteger(id) || id < 0) {
      res.writeHead(400, { 'Content-Type': 'application/json' });
      return res.end(j({ error: 'paramètre id invalide (entier attendu)' }));
    }
    const rows = await sqlite(
      'SELECT e.id, e.ts, e.role, e.content, e.importance, e.recall_count, ' +
      'r.path AS rubric, e.enc_valence, e.enc_arousal, e.session_id ' +
      'FROM episodes e LEFT JOIN rubrics r ON r.id=e.rubric_id ' +
      `WHERE e.id=${id};`);
    if (!rows.length) {
      res.writeHead(404, { 'Content-Type': 'application/json' });
      return res.end(j({ error: `souvenir #${id} introuvable` }));
    }
    const ep = rows[0];
    // facettes du souvenir (poids décroissant) — table absente/erreur → []
    ep.facets = (await sqlite(
      'SELECT f.slug FROM episode_facets ef JOIN facets f ON f.id=ef.facet_id ' +
      `WHERE ef.episode_id=${id} ORDER BY ef.weight DESC, f.slug;`)).map(r => r.slug);
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(j(ep));
  }
  if (p === '/api/brain') {
    // Cerveau 3D : nœuds (episodes projetés dans brain_layout) + arêtes de co-activation.
    // sqlite() renvoie [] en cas d'erreur/table manquante → {nodes:[],edges:[]} sans planter.
    const nodes = await sqlite(
      'SELECT e.id, e.ts, bl.x, bl.y, bl.z, r.path AS rubric, e.importance, e.recall_count, ' +
      'e.enc_valence AS valence, e.enc_arousal AS arousal, substr(e.content,1,90) AS snippet ' +
      'FROM episodes e JOIN brain_layout bl ON bl.episode_id=e.id ' +
      'LEFT JOIN rubrics r ON r.id=e.rubric_id;');
    const edges = await sqlite('SELECT a_id AS a, b_id AS b, weight AS w FROM coactivation WHERE weight>0;');
    // Mémoire de travail (MDT WM3) : kv['working_memory'] (JSON {focus:[{id,score}],halo:[...]})
    // → chaque nœud gagne wm: 'focus' | 'halo' | null (additif). kv absent/JSON
    // corrompu → tous null, jamais de plantage. Le focus prime si un id est dans les deux.
    const focusIds = new Set(), haloIds = new Set();
    try {
      const kvRows = await sqlite("SELECT value FROM kv WHERE key='working_memory';");
      const st = JSON.parse((kvRows && kvRows[0] && kvRows[0].value) || 'null');
      if (st && typeof st === 'object') {
        for (const it of Array.isArray(st.focus) ? st.focus : []) { const id = Number(it && it.id); if (Number.isFinite(id)) focusIds.add(id); }
        for (const it of Array.isArray(st.halo) ? st.halo : []) { const id = Number(it && it.id); if (Number.isFinite(id) && !focusIds.has(id)) haloIds.add(id); }
      }
    } catch (_) {}
    const tagged = (nodes || []).map(n => ({ ...n, wm: focusIds.has(n.id) ? 'focus' : (haloIds.has(n.id) ? 'halo' : null) }));
    // compteurs de légende : les nœuds taggés PRÉSENTS dans le graphe (on compte ce qu'on voit)
    const wm = {
      focus_n: tagged.reduce((s, n) => s + (n.wm === 'focus'), 0),
      halo_n: tagged.reduce((s, n) => s + (n.wm === 'halo'), 0),
    };
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(j({ nodes: tagged, edges: edges || [], wm }));
  }
  if (p === '/api/dreams') {
    // Expérience-rêve (spec anamnese 2026-07-03) — LECTURE SEULE (sqlite -readonly).
    // ?night=<id> → détail complet d'une nuit ; sinon liste groupée par nuit.
    const night = new URL(req.url, 'http://x').searchParams.get('night');
    const parse = (r) => ({
      id: r.id, ts: r.ts, night_id: r.night_id, dreamer: r.dreamer, written: r.written,
      seed_state: r.seed_state ? JSON.parse(r.seed_state) : null,
      menu: r.menu ? JSON.parse(r.menu) : null,
      chosen: r.chosen ? JSON.parse(r.chosen) : null,
      content: r.content || '', facets: r.facets ? JSON.parse(r.facets) : [],
      meta: r.meta ? JSON.parse(r.meta) : {},
    });
    if (night) {
      if (!/^[0-9]{4}-[0-9]{2}-[0-9]{2}(-[0-9]{4})?$/.test(night)) {
        res.writeHead(400, { 'Content-Type': 'application/json' });
        return res.end(j({ error: 'paramètre night invalide (YYYY-MM-DD[-HHMM])' }));
      }
      const rows = await sqlite(
        `SELECT * FROM dream_log WHERE night_id LIKE '${night}%' ORDER BY ts;`);
      res.writeHead(200, { 'Content-Type': 'application/json' });
      return res.end(j({ night, rows: (rows || []).map((r) => { try { return parse(r); } catch (_) { return null; } }).filter(Boolean) }));
    }
    const rows = await sqlite(
      'SELECT id, ts, night_id, dreamer, chosen, facets, written, meta ' +
      'FROM dream_log ORDER BY ts DESC LIMIT 200;');
    const nights = {};
    for (const r of rows || []) {
      const key = (r.night_id || '').slice(0, 10);           // jointure par date (sonnet)
      nights[key] = nights[key] || { night_id: r.night_id, date: key, local: null, twin: null, sonnet: [], hasOff: false };
      let chosen = null, meta = {};
      try { chosen = r.chosen ? JSON.parse(r.chosen) : null; meta = r.meta ? JSON.parse(r.meta) : {}; } catch (_) {}
      const cond = meta.condition || 'brain_on';
      const item = { id: r.id, ts: r.ts, night_id: r.night_id, k: Array.isArray(chosen) ? chosen.length : null, written: r.written, parse: meta.parse || 'ok', condition: cond };
      // La LISTE = expérience originale (ON) : heatmap/courbes lisent .local/.twin brain_on.
      // Les conditions OFF (neutre/libre) s'affichent dans la grille 6 cellules du détail.
      if (cond !== 'brain_on') { nights[key].hasOff = true; continue; }
      if (r.dreamer === 'sonnet') nights[key].sonnet.push(item);
      else nights[key][r.dreamer] = item;
    }
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(j({ nights: Object.values(nights).sort((a, b) => (a.date < b.date ? 1 : -1)) }));
  }
  if (p === '/api/episodes') {
    // Explorateur mémoire — LECTURE SEULE. Tous les params validés/échappés AVANT interpolation.
    const q = new URL(req.url, 'http://x').searchParams;
    const clean = (s, re) => { const v = (q.get(s) || '').trim(); return re.test(v) ? v : ''; };
    const num = (s, d, max) => Math.min(max, Math.max(0, Number(q.get(s)) || d));
    const text = (q.get('q') || '').slice(0, 120).replace(/[^\p{L}\p{N} \-_'']/gu, '').replace(/'/g, "''");
    const rubric = clean('rubric', /^[a-z0-9\-\/]{0,80}$/);
    const facet = clean('facet', /^[a-z0-9\-]{0,60}$/);
    const role = clean('role', /^[a-z]{0,20}$/);
    const from = num('from', 0, 4102444800), to = num('to', 4102444800, 4102444800);
    const minImp = Math.min(1, Math.max(0, Number(q.get('min_imp')) || 0));
    // limit/offset : entiers OBLIGATOIRES (SQLite refuse LIMIT 5.5 → 0 rows silencieux).
    // from/to restent des flottants valides (epoch), donc on floore ICI, pas dans num().
    const limit = Math.floor(num('limit', 50, 200)), offset = Math.floor(num('offset', 0, 100000));
    const where = ["e.ts >= " + from, "e.ts <= " + to, "COALESCE(e.importance,0) >= " + minImp];
    if (text) where.push(`e.content LIKE '%${text}%'`);
    if (rubric) where.push(`r.path LIKE '${rubric}%'`);
    if (role) where.push(`e.role = '${role}'`);
    if (facet) where.push(`e.id IN (SELECT ef.episode_id FROM episode_facets ef JOIN facets f ON f.id=ef.facet_id WHERE f.slug='${facet}')`);
    const W = where.join(' AND ');
    const total = await sqlite(`SELECT COUNT(*) AS n FROM episodes e LEFT JOIN rubrics r ON r.id=e.rubric_id WHERE ${W};`);
    const rows = await sqlite(
      `SELECT e.id, e.ts, e.role, substr(replace(e.content, char(10), ' '), 1, 200) AS snippet, ` +
      `r.path AS rubric, e.importance FROM episodes e LEFT JOIN rubrics r ON r.id=e.rubric_id ` +
      `WHERE ${W} ORDER BY e.ts DESC LIMIT ${limit} OFFSET ${offset};`);
    for (const r of rows || []) {
      r.facets = (await sqlite(`SELECT f.slug FROM episode_facets ef JOIN facets f ON f.id=ef.facet_id WHERE ef.episode_id=${r.id} ORDER BY ef.weight DESC LIMIT 6;`)).map(x => x.slug);
    }
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(j({ total: (total[0] || {}).n || 0, rows: rows || [] }));
  }
  if (p === '/api/analytics') {
    // Séries pré-agrégées — proxy d'humeur = enc_valence/enc_arousal AU MOMENT DE L'ÉCRITURE (affiché comme tel côté UI).
    const daily = await sqlite(
      "SELECT date(ts,'unixepoch','localtime') AS d, COUNT(*) AS n, " +
      "ROUND(AVG(enc_valence),3) AS val, ROUND(AVG(enc_arousal),3) AS aro " +
      "FROM episodes WHERE ts > strftime('%s','now') - 90*86400 GROUP BY d ORDER BY d;");
    const by_role = await sqlite('SELECT role, COUNT(*) AS n FROM episodes GROUP BY role ORDER BY n DESC;');
    const by_rubric = await sqlite(
      "SELECT COALESCE(substr(r.path,1,CASE WHEN instr(r.path,'/')>0 THEN instr(r.path,'/')-1 ELSE length(r.path) END),'(sans)') AS top, COUNT(*) AS n " +
      'FROM episodes e LEFT JOIN rubrics r ON r.id=e.rubric_id GROUP BY top ORDER BY n DESC LIMIT 12;');
    const top_facets = await sqlite(
      'SELECT f.slug, COUNT(*) AS n FROM episode_facets ef JOIN facets f ON f.id=ef.facet_id GROUP BY f.slug ORDER BY n DESC LIMIT 15;');
    const dream_nights = await sqlite(
      "SELECT night_id, dreamer, chosen FROM dream_log ORDER BY ts DESC LIMIT 120;");
    (dream_nights || []).forEach(r => { try { const c = JSON.parse(r.chosen); r.k = Array.isArray(c) ? c.length : null; } catch (_) { r.k = null; } delete r.chosen; });
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(j({ daily: daily || [], by_role: by_role || [], by_rubric: by_rubric || [], top_facets: top_facets || [], dream_nights: dream_nights || [] }));
  }
  if (p === '/api/rubrics') {
    // Taxonomie vivante : l'arbre + compteurs + dates (voir le cerveau grandir). Lecture seule.
    const rows = await sqlite(
      'SELECT path, label, depth, memory_count, created_ts FROM rubrics ORDER BY path;');
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(j({ rows: rows || [] }));
  }
  if (p === '/api/dreams/verdict') {
    // Le rapport de dream_metrics.report() — MÊME source de vérité que le CLI. Cache 60 s (permutations coûteuses).
    if (Date.now() - verdictCache.ts < 60000 && verdictCache.text) {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      return res.end(j({ text: verdictCache.text, cached: true }));
    }
    const py = '/Users/admin/Desktop/anamnese/.venv/bin/python';
    const code = 'import sqlite3,dream_metrics;c=sqlite3.connect("file:' + DB + '?mode=ro",uri=True);print(dream_metrics.report(c))';
    const out = await new Promise((resolve) => execFile(py, ['-c', code], { cwd: '/Users/admin/Desktop/anamnese', timeout: 30000, maxBuffer: 1 << 20 }, (e, so) => resolve(e ? '' : so)));
    if (out) verdictCache = { text: out.trim(), ts: Date.now() };
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(j({ text: out.trim() || '(verdict indisponible)', cached: false }));
  }
  if (p === '/api/dreams/ablation') {
    // Rapport d'ablation du corpus (Portes A/B/C, verdict combiné) — dream_ablation.report(). Cache 60 s.
    if (Date.now() - ablationCache.ts < 60000 && ablationCache.text) {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      return res.end(j({ text: ablationCache.text, cached: true }));
    }
    const py = '/Users/admin/Desktop/anamnese/.venv/bin/python';
    const code = 'import sqlite3,dream_ablation;c=sqlite3.connect("file:' + DB + '?mode=ro",uri=True);print(dream_ablation.report(c))';
    const out = await new Promise((resolve) => execFile(py, ['-c', code], { cwd: '/Users/admin/Desktop/anamnese', timeout: 40000, maxBuffer: 1 << 20 }, (e, so) => resolve(e ? '' : so)));
    if (out) ablationCache = { text: out.trim(), ts: Date.now() };
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(j({ text: out.trim() || '(rapport indisponible)', cached: false }));
  }
  if (p === '/api/insights') {
    // Liens génératifs (synthèse abductive) — LECTURE SEULE. Insight + ses sources.
    const ins = await sqlite(
      "SELECT id, ts, content FROM episodes WHERE role='insight' ORDER BY ts DESC LIMIT 60;");
    const out = [];
    for (const r of ins || []) {
      const m = /^\(insight·([a-z]+)\)\s*/.exec(r.content || '');
      const srcs = await sqlite(
        `SELECT e.id, substr(replace(e.content, char(10), ' '), 1, 120) AS snippet ` +
        `FROM insight_edges ie JOIN episodes e ON e.id = ie.source_id WHERE ie.insight_id = ${Number(r.id)};`);
      out.push({ id: r.id, ts: r.ts, backend: m ? m[1] : '?',
                 content: (r.content || '').replace(/^\(insight·[a-z]+\)\s*/, ''),
                 sources: srcs || [] });
    }
    res.writeHead(200, { 'Content-Type': 'application/json' });
    return res.end(j({ insights: out }));
  }
  if (p === '/api/stream') {
    res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache', Connection: 'keep-alive', 'Access-Control-Allow-Origin': '*' });
    res.write('retry: 2000\n\n'); clients.add(res);
    res.write(`event: inventory\ndata: ${j(inventory)}\n\n`);
    res.write(`event: sessions\ndata: ${j(getSessions())}\n\n`);
    res.write(`event: agents\ndata: ${j(getAgents())}\n\n`);
    getAnamnese().then(a => { try { res.write(`event: anamnese\ndata: ${j(a)}\n\n`); } catch (_) {} });
    req.on('close', () => clients.delete(res));
    return;
  }
  let fp = path.join(PUBLIC, p === '/' ? 'index.html' : (p === '/brain' ? 'brain.html' : (p === '/dreams' ? 'dreams.html' : (p === '/memory' ? 'memory.html' : p))));
  if (!fp.startsWith(PUBLIC)) { res.writeHead(403); return res.end('forbidden'); }
  fs.readFile(fp, (e, data) => {
    if (e) { res.writeHead(404); return res.end('404'); }
    res.writeHead(200, { 'Content-Type': MIME[path.extname(fp)] || 'text/plain' }); res.end(data);
  });
}).listen(PORT, () => console.log(`\n  ◆ Cockpit en ligne → http://localhost:${PORT}\n`));

refreshInventory(); setInterval(refreshInventory, 45000); setInterval(tick, 1500);
