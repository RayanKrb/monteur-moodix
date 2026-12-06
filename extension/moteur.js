// moteur.js — le cerveau de l'extension « Monteur » de DaVinci Resolve (v2).
// Un petit serveur local (127.0.0.1:8792) qui sert le panneau et fait parler l'IA choisie :
//   claude   : Claude Code en ligne de commande (son abonnement, ses règles, ses MCP resolve + moodix)
//   local    : le modèle GGUF de Moodix, lancé avec le llama-server de Moodix (réglages comme dans Moodix)
//   distant  : une connexion de Moodix (OpenRouter, ChatGPT…), clé lue dans les fichiers de Moodix, jamais affichée
// Les IA locale et distante pilotent Resolve et Moodix par leurs serveurs MCP (mcp_resolve.py, moodix-mcp), outil par outil.
// En plus du chat : suivi en direct de la timeline, médias des projets et de Moodix, discussions gardées, actions directes.
// Lancé par main.js (dans Resolve) ou seul : node moteur.js
const http = require('http'), fs = require('fs'), path = require('path'), os = require('os'), crypto = require('crypto');
const { spawn } = require('child_process');

const PORT = +process.env.MONTEUR_PORT || +((process.argv.find(a => a.startsWith('--port=')) || '').slice(7)) || 8792, PORT_LLAMA = 8796, PORT_ATELIER = 8791;
const ICI = __dirname, MCP = path.dirname(ICI);
// Rien de personnel ici : les dossiers viennent de perso/reglages.json (couche perso, jamais sur Git), avec des valeurs par défaut.
const PERSO = path.join(MCP, 'perso', 'reglages.json');
let VIDEO, TRAVAIL, MOODIX, RACINES, P;
function chargerPerso() {
  let d = {}; try { d = JSON.parse(fs.readFileSync(PERSO, 'utf8')); } catch {}
  const h = os.homedir();
  P = { dossier_travail: d.dossier_travail || h, dossier_videos: d.dossier_videos || path.join(h, 'Videos'), racines: d.racines || [], sons: d.sons || '', sonotheques: d.sonotheques || [],
    bruitages: d.bruitages || path.join(h, 'Music', 'bruitages'), moodix: d.moodix || '', regles: d.regles || [] };
  VIDEO = P.dossier_videos; TRAVAIL = fs.existsSync(P.dossier_travail) ? P.dossier_travail : h; MOODIX = P.moodix && fs.existsSync(P.moodix) ? P.moodix : '';
  RACINES = [...new Set([VIDEO, TRAVAIL, MCP, P.sons, P.bruitages, MOODIX, ...P.racines].filter(Boolean).map(x => path.resolve(x)))];   // seuls dossiers que le panneau peut montrer
  return P;
}
chargerPerso();
function ecrirePerso(d) {
  const propre = {}; for (const k of ['dossier_travail', 'dossier_videos', 'sons', 'bruitages', 'moodix']) if (typeof d[k] === 'string') propre[k] = d[k].trim().replace(/^"|"$/g, '');
  let ancien = {}; try { ancien = JSON.parse(fs.readFileSync(PERSO, 'utf8')); } catch {}
  fs.mkdirSync(path.dirname(PERSO), { recursive: true }); fs.writeFileSync(PERSO, JSON.stringify({ ...ancien, ...propre }, null, 1));
  if (typeof d.freesound === 'string' && d.freesound.trim()) fs.writeFileSync(path.join(os.homedir(), '.freesound_key'), d.freesound.trim());   // jamais renvoyée au panneau
  arreterLlama(); arreterDictee(); if (clients.resolve && !clients.resolve.mort) try { clients.resolve.p.kill(); } catch {}
  chargerPerso(); return voirPerso();
}
function voirPerso() { return { dossier_travail: P.dossier_travail, dossier_videos: P.dossier_videos, sons: P.sons, bruitages: P.bruitages, moodix: P.moodix,
  freesound: !!process.env.FREESOUND_API_KEY || fs.existsSync(path.join(os.homedir(), '.freesound_key')), moodixTrouve: !!MOODIX }; }
const DONNEES = path.join(process.env.APPDATA || os.homedir(), 'Monteur Resolve');
const REGLAGES = path.join(DONNEES, 'reglages.json'), DISCUSSIONS = path.join(DONNEES, 'discussions');
const VIGNETTES = path.join(MCP, 'monteur', '_cache', 'vignettes');
const DEMANDE = path.join(MCP, 'monteur', 'demande.json');
const DEFAUT = { moteur: 'claude', claudeModele: '', localModele: '', contexte: 16384, maxTokens: 4096, gpuLayers: 999, temperature: 0.7, outilsMoodix: true, epingle: true, effort: 'medium', reflexionLocale: true };
const NIVEAUX = ['low', 'medium', 'high', 'xhigh', 'max'], ANCIENS = { faible: 'low', moyen: 'medium', eleve: 'high' };
const INTERDITS = new Set(['resolve_python', 'resolve_rendu']);        // pas de code libre ni de rendu pour une petite IA
const MOODIX_LOCAL = new Set(['moodix_status', 'moodix_library', 'moodix_projects', 'moodix_conversations', 'moodix_loras', 'moodix_models']);   // IA locale : elle partage la carte, donc pas de génération
const DIRECTS = new Set(['resolve_sauvegarde', 'resolve_suivi', 'resolve_voir', 'resolve_kicks', 'resolve_medias', 'resolve_tete']);      // boutons du panneau, sans IA

const regles = () => `Tu es le monteur de l'utilisateur, dans un panneau de DaVinci Resolve. Réponds en français, court, simple, sans jargon, sans tableau.
Règles : sauvegarde (resolve_sauvegarde) avant toute modification de la timeline ; relis d'abord le montage (resolve_lire_montage) s'il l'a retouché ;
jamais de rendu ni d'export sans qu'il le demande ; jamais de zoom qui pulse sur le rythme ; c'est lui qui choisit ses clips et ses sons ;
dis « pas sûr » quand tu ne sais pas. Quand tu as fini quelque chose, propose la suite en boutons (2 ou 3 idées courtes). Ses styles de montage validés sont dans l'outil resolve_styles.
${(c => c ? `Projet Moodix choisi dans le panneau : « ${c.projet} »${c.conversation ? `, vidéo (conversation) « ${c.conversation} »` : ''}. Quand il parle de « ses clips » ou « du projet » sans préciser, ce sont ceux-là (moodix_library project / conversation).` : '')(choixMoodix())}
S'il dit « c'est choisi » : lis ${DEMANDE} (son choix dans l'atelier) et monte ce plan avec studio.

${P.regles.length ? 'Avant un montage, lis ses règles : ' + P.regles.join(' ; ') + '.' : ''}
${P.sons ? 'Sa banque de musiques est dans ' + P.sons + ' (un sous-dossier deja-utilises = à ne pas reprendre).' : ''} Ses bruitages vont dans ${P.bruitages}.

Le panneau sait afficher trois choses, sers-t'en :
1. QUESTION À BOUTONS : avant chaque décision créative, pose UNE question courte et finis ton message par une ligne seule, exactement de cette forme :
[[choix: Première réponse | Deuxième réponse | Troisième réponse]]
(2 à 4 réponses courtes ; il clique, sa réponse t'arrive comme un message).
2. IMAGES, CLIPS, SONS : écris le chemin complet du fichier (C:\\...\\fichier.png) seul sur une ligne, le panneau l'affiche en vignette cliquable. N'écris jamais de lien, jamais de markdown d'image.
3. BRUITAGES : après resolve_bruitages action=chercher, le panneau montre tout seul les sons à écouter avec un bouton « Choisir ». Ne recopie pas la liste : dis juste une phrase et attends son choix.
Pour VOIR le montage toi-même : resolve_voir (une image fixe), puis lis l’image. Donne aussi son chemin pour qu'il la voie.`;

const AMICAL = { resolve_etat: 'Je regarde Resolve', resolve_lire_montage: 'Je relis ta timeline', resolve_sauvegarde: 'Je sauvegarde la timeline',
  resolve_timeline: 'Je regarde la timeline', resolve_styles: 'Je consulte tes styles', resolve_kicks: 'Je repère les basses', resolve_flash: 'Je pose un flash',
  resolve_bruitages: 'Je m’occupe des sons', resolve_poser: 'Je pose un clip', resolve_plan: 'Je règle un plan', resolve_effet: 'Je pose un effet',
  resolve_remplacer: 'Je remplace un plan', resolve_etalonnage: 'Je touche au look', resolve_audio: 'Je règle le son', resolve_medias: 'Je regarde tes médias',
  resolve_projet: 'Je regarde le projet', resolve_texte: 'Je pose un texte', resolve_aplat: 'Je pose un aplat', resolve_suivi: 'Je fais le point', resolve_voir: 'Je regarde l’image du montage', resolve_tete: 'Je place la tête de lecture',
  resolve_ia: 'J’utilise l’IA de Resolve', resolve_resolvefx: 'Je cherche un effet', resolve_reglages_effet: 'Je règle un effet', studio: 'Je monte', Read: 'Je lis un fichier',
  Glob: 'Je cherche un fichier', Grep: 'Je cherche dans tes fichiers', moodix_status: 'Je regarde Moodix', moodix_library: 'Je regarde tes créations Moodix',
  moodix_create_image: 'Moodix crée une image', moodix_create_video: 'Moodix crée un clip', moodix_reprendre: 'Moodix retouche une image', moodix_upscale: 'Moodix agrandit', moodix_file: 'Je regarde la file de Moodix' };
const court = n => String(n).replace(/^mcp__.+?__/, '');
const amical = n => { const c = court(n); return AMICAL[c] || (c.startsWith('moodix_') ? 'Je parle à Moodix' : c); };
function detail(nom, a) {                                   // une précision lisible sous l'action
  a = a || {}; const c = court(nom);
  if (c === 'studio') return a.commande || '';
  if (c === 'resolve_bruitages') return a.action === 'chercher' ? `« ${a.requete || ''} »` : (a.nom || a.action || '');
  if (c === 'resolve_poser' || c === 'resolve_remplacer') return path.basename(String(a.media || ''));
  if (c === 'Read' || c === 'Glob' || c === 'Grep') return path.basename(String(a.file_path || a.pattern || ''));
  if (c === 'moodix_create_image' || c === 'moodix_create_video') return String(a.message || a.prompt || '').slice(0, 70);
  return a.action || a.style || '';
}
const lireJson = (f, d) => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return d; } };
const extraireJson = t => { try { const i = Math.min(...['{', '['].map(c => { const k = t.indexOf(c); return k < 0 ? 1e9 : k; })); return JSON.parse(t.slice(i)); } catch { return null; } };

const actions = {};                                        // ce que la fenêtre (main.js) sait faire : epingler(bool)
// ───────── réglages ─────────
function reglages() { return { ...DEFAUT, ...lireJson(REGLAGES, {}) }; }
function ecrireReglages(r) {
  const propre = { ...reglages(), ...r };
  propre.contexte = Math.min(131072, Math.max(4096, +propre.contexte || DEFAUT.contexte));
  propre.maxTokens = Math.min(32768, Math.max(256, +propre.maxTokens || DEFAUT.maxTokens));
  propre.temperature = Math.min(1.5, Math.max(0, +propre.temperature));
  propre.gpuLayers = Math.max(0, +propre.gpuLayers | 0);
  propre.effort = ANCIENS[propre.effort] || propre.effort; if (!NIVEAUX.includes(propre.effort)) propre.effort = 'medium';
  propre.reflexionLocale = propre.reflexionLocale !== false;
  propre.outilsMoodix = !!propre.outilsMoodix; propre.epingle = !!propre.epingle;
  if (r.epingle !== undefined && actions.epingler) try { actions.epingler(propre.epingle); } catch {}
  fs.mkdirSync(DONNEES, { recursive: true });
  fs.writeFileSync(REGLAGES, JSON.stringify(propre, null, 1));
  if (llama && (r.localModele !== undefined || r.contexte !== undefined || r.gpuLayers !== undefined || propre.moteur !== 'local')) arreterLlama();   // autre IA choisie : on rend la carte graphique
  return propre;
}
function modelesLocaux() {
  const d = path.join(MOODIX, 'models', 'LLMs');
  try { return fs.readdirSync(d).filter(f => f.endsWith('.gguf') && !/mmproj/i.test(f)).map(f => ({ fichier: path.join(d, f), nom: f.replace(/\.gguf$/, ''),
    go: +(fs.statSync(path.join(d, f)).size / 2 ** 30).toFixed(1) })); } catch { return []; }
}
function connexions() {
  const cles = lireJson(path.join(MOODIX, 'data', 'remote-llm-keys.json'), {});
  return (lireJson(path.join(MOODIX, 'data', 'remote-llms.json'), {}).connections || []).map(c => ({ id: c.id, nom: c.name, modele: c.model, url: c.baseUrl, cle: !!cles[c.id] }));
}
function trouverClaude() {
  const c = [path.join(os.homedir(), '.local', 'bin', 'claude.exe'), ...(process.env.PATH || '').split(path.delimiter).map(p => path.join(p, 'claude.exe'))];
  return c.find(f => { try { return fs.existsSync(f); } catch { return false; } }) || null;
}
function moteurs() {
  const r = reglages(), loc = modelesLocaux(), moodix = lireJson(path.join(MOODIX, 'data', 'config.json'), {});
  return { reglages: { ...r, localModele: r.localModele || moodix.modelPath || (loc[0] && loc[0].fichier) || '' },
    claude: { pret: !!trouverClaude() }, locaux: loc, llama: !!(moodix.enginePath && fs.existsSync(moodix.enginePath)), connexions: connexions(), localLance: !!(llama && !llama.mort) };
}

// ───────── clients MCP (resolve = mcp_resolve.py, moodix = moodix-mcp) ─────────
const clients = {};
function configMoodix() { if (!MOODIX) return null; const c = (lireJson(path.join(os.homedir(), '.claude.json'), {}).mcpServers || {}).moodix; return c && c.command ? c : null; }
function client(nom) {
  if (clients[nom] && !clients[nom].mort) return clients[nom];
  let cmd, args, env = { ...process.env, PYTHONIOENCODING: 'utf-8', MONTEUR_SOURCE: 'Extension' }, cwd = MCP;
  if (nom === 'resolve') { cmd = 'python'; args = [path.join(MCP, 'mcp_resolve.py')]; }
  else { const c = configMoodix(); if (!c) throw new Error('Le MCP Moodix n’est pas installé sur ce PC.'); cmd = c.command; args = c.args || []; env = { ...env, ...(c.env || {}) }; cwd = path.dirname(args[0] || MCP); }
  const p = spawn(cmd, args, { cwd, env, windowsHide: true });
  const m = { p, n: 0, attente: new Map(), tampon: '', mort: false, outils: null };
  p.stdout.setEncoding('utf8');
  p.stdout.on('data', d => { m.tampon += d; let i; while ((i = m.tampon.indexOf('\n')) >= 0) { const l = m.tampon.slice(0, i); m.tampon = m.tampon.slice(i + 1);
    try { const j = JSON.parse(l), a = m.attente.get(j.id); if (a) { m.attente.delete(j.id); a(j); } } catch {} } });
  p.stderr.on('data', () => {});
  const fin = () => { m.mort = true; for (const a of m.attente.values()) a({ error: { message: `le serveur ${nom} s’est arrêté` } }); m.attente.clear(); };
  p.on('exit', fin); p.on('error', fin);
  m.rpc = (method, params, delai = 180000) => new Promise((ok, ko) => { if (m.mort) return ko(new Error(`serveur ${nom} arrêté`));
    const id = ++m.n, t = setTimeout(() => { m.attente.delete(id); ko(new Error(`${nom} ne répond pas`)); }, delai);
    m.attente.set(id, j => { clearTimeout(t); j.error ? ko(new Error(j.error.message)) : ok(j.result); });
    p.stdin.write(JSON.stringify({ jsonrpc: '2.0', id, method, params: params || {} }) + '\n'); });
  m.pret = m.rpc('initialize', { protocolVersion: '2024-11-05', capabilities: {}, clientInfo: { name: 'monteur-extension', version: '2' } }, 30000)
    .then(r => { try { p.stdin.write(JSON.stringify({ jsonrpc: '2.0', method: 'notifications/initialized' }) + '\n'); } catch {} return r; });
  return (clients[nom] = m);
}
const serveurDe = n => (n.startsWith('moodix_') ? 'moodix' : 'resolve');
async function outilsDe(nom) { const m = client(nom); await m.pret; return m.outils || (m.outils = (await m.rpc('tools/list')).tools); }
async function mcpAppel(nom, args, delai) { const m = client(serveurDe(nom)); await m.pret; const r = await m.rpc('tools/call', { name: nom, arguments: args || {} }, delai);
  return { texte: (r.content || []).map(c => c.text || '').join('\n'), erreur: !!r.isError, donnees: r.structuredContent }; }
async function outilsPourIA(quoi) {
  let o = (await outilsDe('resolve')).filter(t => !INTERDITS.has(t.name));
  if (reglages().outilsMoodix && configMoodix()) { try { const mo = await outilsDe('moodix'); o = o.concat(quoi === 'local' ? mo.filter(t => MOODIX_LOCAL.has(t.name)) : mo); } catch {} }
  return o.map(t => ({ type: 'function', function: { name: t.name, description: String(t.description || '').slice(0, quoi === 'local' ? 500 : 1500), parameters: t.inputSchema || { type: 'object', properties: {} } } }));
}

const resolveLance = () => new Promise(ok => { let s = ''; const p = spawn('tasklist', ['/FI', 'IMAGENAME eq Resolve.exe', '/NH'], { windowsHide: true });
  p.stdout.on('data', d => s += d); p.on('exit', () => ok(/Resolve\.exe/i.test(s))); p.on('error', () => ok(false)); });
let memoEtat = { quand: 0, v: { ouvert: false } };
async function etatResolve() {                              // Resolve fermé : réponse immédiate (sinon le kit attend 30 s)
  if (Date.now() - memoEtat.quand < 6000) return memoEtat.v;
  let v = { ouvert: false };
  if (await resolveLance()) { try { const r = await mcpAppel('resolve_etat', {}, 40000); if (!r.erreur) { const j = extraireJson(r.texte);
    v = { ouvert: true, projet: j.projet, timeline: j.timeline, version: j.version, page: j.page, timelines: j.timelines || [] }; } } catch {} }
  memoEtat = { quand: Date.now(), v }; return v;
}
async function contexte(texte) { const e = await etatResolve();
  return (e.ouvert ? `[DaVinci Resolve est ouvert : projet « ${e.projet || '?'} », timeline « ${e.timeline || 'aucune'} »]` :
    '[DaVinci Resolve est FERMÉ : n’appelle aucun outil resolve_* qui touche Resolve, dis-lui de l’ouvrir si besoin]') + '\n' + texte; }
let memoSuivi = { quand: 0, v: null };
async function suivi() {
  if (Date.now() - memoSuivi.quand < 2500 && memoSuivi.v) return memoSuivi.v;
  const r = await mcpAppel('resolve_suivi', { combien: 25 }, 45000); const v = r.donnees || extraireJson(r.texte) || { resolve: { ouvert: false } };
  memoSuivi = { quand: Date.now(), v }; return v;
}
function demande() { try { const s = fs.statSync(DEMANDE), d = lireJson(DEMANDE, null); return d && { quand: d.quand, style: d.style, timeline: d.timeline, date: s.mtimeMs }; } catch { return null; } }

// ───────── discussions (gardées sur le disque, comme dans Moodix) ─────────
let disc = null;
const fichierDisc = id => path.join(DISCUSSIONS, id + '.json');
function nouvelleDisc() { disc = { id: Date.now().toString(36) + crypto.randomBytes(2).toString('hex'), titre: '', moteur: reglages().moteur, session: null, messages: [], fil: [], maj: Date.now() }; return disc; }
function sauverDisc() { if (!disc || !disc.fil.length) return; disc.maj = Date.now(); try { fs.mkdirSync(DISCUSSIONS, { recursive: true }); fs.writeFileSync(fichierDisc(disc.id), JSON.stringify(disc)); } catch {} }
function listerDisc() { try { return fs.readdirSync(DISCUSSIONS).filter(f => f.endsWith('.json')).map(f => { const d = lireJson(path.join(DISCUSSIONS, f), null);
  return d && { id: d.id, titre: d.titre || 'Sans titre', moteur: d.moteur, maj: d.maj, messages: d.fil.filter(e => e.type === 'moi').length }; }).filter(Boolean).sort((a, b) => b.maj - a.maj).slice(0, 60); } catch { return []; } }
function ouvrirDisc(id) { const d = lireJson(fichierDisc(path.basename(id)), null); if (!d) throw new Error('Discussion introuvable.'); arreter(); disc = d;
  if (d.moteur !== reglages().moteur) ecrireReglages({ moteur: d.moteur }); return d; }
function jeterDisc(id) { const f = fichierDisc(path.basename(id)), c = path.join(DISCUSSIONS, '_corbeille'); fs.mkdirSync(c, { recursive: true }); fs.renameSync(f, path.join(c, path.basename(f)));   // jamais supprimé pour de bon
  if (disc && disc.id === id) nouvelleDisc(); }
const etat = { enCours: null };
function arreter() { if (etat.enCours) try { etat.enCours.kill(); } catch {} etat.enCours = null; }
function nouveau() { arreter(); sauverDisc(); nouvelleDisc(); }

// ce que le panneau affiche tout seul d'après le résultat d'un outil
function cartes(nom, args, texte, dire) {
  const c = court(nom), j = extraireJson(String(texte || ''));
  if (!j) return;
  if (c === 'resolve_bruitages' && (args || {}).action === 'chercher' && Array.isArray(j.resultats) && j.resultats.length)
    dire({ type: 'sons', requete: args.requete, sons: j.resultats.slice(0, 8).map(s => ({ source: s.source, id: s.id, nom: s.nom, duree_s: s.duree_s, licence: s.licence, ecouter: s.ecouter })) });
  if (c === 'resolve_voir' && Array.isArray(j.vues)) dire({ type: 'medias', fichiers: j.vues.map(v => v.chemin) });
}

// ───────── moteur Claude (abonnement, en ligne de commande) ─────────
function parlerClaude(texte, dire) {
  return new Promise(fin => {
    const exe = trouverClaude(); if (!exe) { dire({ type: 'erreur', texte: 'Claude Code est introuvable sur ce PC.' }); return fin(); }
    const r = reglages();
    const args = ['-p', '--output-format', 'stream-json', '--verbose', '--include-partial-messages', '--append-system-prompt', regles()];
    if (r.claudeModele) args.push('--model', r.claudeModele);
    const niv = ANCIENS[r.effort] || r.effort; if (NIVEAUX.includes(niv)) args.push('--effort', niv);
    if (disc.session) args.push('--resume', disc.session);
    args.push('--allowedTools', 'mcp__resolve', 'mcp__moodix', 'Read', 'Glob', 'Grep');
    const p = spawn(exe, args, { cwd: TRAVAIL, windowsHide: true, env: { ...process.env, MONTEUR_SOURCE: 'Extension' } }); etat.enCours = p;
    let tampon = '', erreurs = '', parle = false; const appels = new Map();
    p.stdout.setEncoding('utf8');
    p.stdout.on('data', d => { tampon += d; let i; while ((i = tampon.indexOf('\n')) >= 0) { const l = tampon.slice(0, i).trim(); tampon = tampon.slice(i + 1); if (!l) continue;
      let j; try { j = JSON.parse(l); } catch { continue; }
      if (j.session_id) disc.session = j.session_id;
      if (j.type === 'stream_event' && j.event && j.event.type === 'content_block_delta' && j.event.delta && j.event.delta.type === 'text_delta') dire({ type: 'delta', texte: j.event.delta.text });
      if (j.type === 'assistant' && j.message) for (const b of j.message.content || []) {
        if (b.type === 'text' && b.text.trim()) { parle = true; dire({ type: 'texte', texte: b.text }); }
        if (b.type === 'tool_use') { appels.set(b.id, b); if (b.name !== 'ToolSearch') dire({ type: 'outil', nom: amical(b.name), detail: detail(b.name, b.input) }); }
      }
      if (j.type === 'user' && j.message && Array.isArray(j.message.content)) for (const b of j.message.content) {
        if (b.type !== 'tool_result') continue; const a = appels.get(b.tool_use_id); if (!a) continue;
        const t = typeof b.content === 'string' ? b.content : (b.content || []).map(c => c.text || '').join('\n');
        if (b.is_error) dire({ type: 'rate', texte: t.split('\n')[0].slice(0, 200) }); else cartes(a.name, a.input, t, dire);
      }
      if (j.type === 'result' && j.is_error) dire({ type: 'erreur', texte: String(j.result || 'Claude a renvoyé une erreur.') });
      else if (j.type === 'result' && !parle && j.result) dire({ type: 'texte', texte: String(j.result) });
    } });
    p.stderr.on('data', d => { erreurs += d; });
    p.on('error', e => { dire({ type: 'erreur', texte: e.message }); fin(); });
    p.on('exit', code => { etat.enCours = null; if (code && !parle) dire({ type: 'erreur', texte: erreurs.trim().slice(-400) || 'Claude s’est arrêté (code ' + code + ').' }); fin(); });
    p.stdin.end(texte);
  });
}

// ───────── moteurs « compatibles OpenAI » : IA locale de Moodix, connexions de Moodix ─────────
let llama = null;
function arreterLlama() { if (llama) { try { llama.p.kill(); } catch {} llama = null; } }
async function demarrerLlama(dire) {
  const r = moteurs().reglages, moodix = lireJson(path.join(MOODIX, 'data', 'config.json'), {});
  if (llama && llama.modele === r.localModele && !llama.mort) return llama.url;
  arreterLlama();
  if (!moodix.enginePath || !fs.existsSync(moodix.enginePath)) throw new Error('Le moteur local de Moodix (llama-server) est introuvable.');
  if (!r.localModele || !fs.existsSync(r.localModele)) throw new Error('Aucun modèle local trouvé dans Moodix.');
  dire({ type: 'outil', nom: 'Je charge l’IA locale sur la carte graphique', detail: '30 s environ' });
  const p = spawn(moodix.enginePath, ['-m', r.localModele, '--port', String(PORT_LLAMA), '--host', '127.0.0.1', '-c', String(r.contexte), '-ngl', String(r.gpuLayers), '--jinja'],
    { windowsHide: true, stdio: 'ignore' });
  llama = { p, modele: r.localModele, url: `http://127.0.0.1:${PORT_LLAMA}/v1`, mort: false };
  p.on('exit', () => { if (llama && llama.p === p) llama.mort = true; });
  for (let i = 0; i < 180; i++) {
    if (llama.mort) { llama = null; throw new Error('L’IA locale n’a pas démarré (mémoire de la carte graphique pleine ?). Baisse le contexte dans les réglages.'); }
    try { const h = await fetch(`http://127.0.0.1:${PORT_LLAMA}/health`); if (h.ok) return llama.url; } catch {}
    await new Promise(a => setTimeout(a, 1000));
  }
  arreterLlama(); throw new Error('L’IA locale met trop de temps à démarrer.');
}
// lit une réponse en flux (SSE) : le texte arrive mot par mot, les appels d'outils se reconstituent
async function fluxOpenAI(rep, dire) {
  const lec = rep.body.getReader(), dec = new TextDecoder(); let tampon = '', contenu = ''; const appels = [];
  for (;;) { const { done, value } = await lec.read(); if (done) break; tampon += dec.decode(value, { stream: true }); let i;
    while ((i = tampon.indexOf('\n')) >= 0) { const l = tampon.slice(0, i).trim(); tampon = tampon.slice(i + 1); if (!l.startsWith('data:')) continue; const s = l.slice(5).trim(); if (s === '[DONE]') continue;
      let j; try { j = JSON.parse(s); } catch { continue; } if (j.error) throw new Error(j.error.message || String(j.error));
      const d = j.choices && j.choices[0] && j.choices[0].delta; if (!d) continue;
      if (d.content) { contenu += d.content; dire({ type: 'delta', texte: d.content }); }
      for (const a of d.tool_calls || []) { const k = a.index || 0; appels[k] = appels[k] || { id: '', type: 'function', function: { name: '', arguments: '' } };
        if (a.id) appels[k].id = a.id; if (a.function) { if (a.function.name) appels[k].function.name += a.function.name; if (a.function.arguments) appels[k].function.arguments += a.function.arguments; } } } }
  return { content: contenu, tool_calls: appels.filter(Boolean).map((a, i) => ({ ...a, id: a.id || 'appel_' + Date.now() + '_' + i })) };
}
async function parlerOpenAI(texte, dire, quoi) {
  const r = moteurs().reglages; let url, modele, cle = null, extra = {};
  if (quoi === 'local') { url = await demarrerLlama(dire); modele = 'local'; extra = { reasoning_format: 'deepseek', top_p: 0.95, top_k: 20, chat_template_kwargs: { enable_thinking: r.reflexionLocale !== false } }; }
  else {
    const c = (lireJson(path.join(MOODIX, 'data', 'remote-llms.json'), {}).connections || []).find(x => x.id === quoi.slice(8));
    if (!c) throw new Error('Cette connexion n’existe plus dans Moodix.');
    cle = lireJson(path.join(MOODIX, 'data', 'remote-llm-keys.json'), {})[c.id];
    if (!cle) throw new Error(`Pas de clé enregistrée dans Moodix pour « ${c.name} ». Ajoute-la dans Moodix › Paramètres.`);
    url = c.baseUrl.replace(/\/$/, ''); modele = c.model;
    const niv = ANCIENS[r.effort] || r.effort; if (['low', 'medium', 'high'].includes(niv) && niv !== 'medium') extra = { reasoning_effort: niv };
  }
  const outils = await outilsPourIA(quoi === 'local' ? 'local' : 'distant');
  if (!disc.messages.length) disc.messages.push({ role: 'system', content: regles() });
  disc.messages.push({ role: 'user', content: texte });
  const arret = new AbortController(); etat.enCours = { kill: () => arret.abort() };
  try {
    for (let tour = 0; tour < 16; tour++) {
      const rep = await fetch(url + '/chat/completions', { method: 'POST', signal: arret.signal,
        headers: { 'Content-Type': 'application/json', ...(cle ? { Authorization: 'Bearer ' + cle } : {}) },
        body: JSON.stringify({ model: modele, messages: disc.messages, tools: outils, temperature: r.temperature, max_tokens: r.maxTokens, stream: true, ...extra }) });
      if (!rep.ok) { const j = await rep.json().catch(() => ({})); throw new Error((j.error && (j.error.message || j.error)) || 'erreur ' + rep.status); }
      const m = await fluxOpenAI(rep, dire);
      disc.messages.push({ role: 'assistant', content: m.content || '', ...(m.tool_calls.length ? { tool_calls: m.tool_calls } : {}) });
      if (m.content && m.content.trim()) dire({ type: 'texte', texte: m.content.trim() });
      if (!m.tool_calls.length) return;
      for (const a of m.tool_calls) {
        let args = {}, sortie;
        try { args = JSON.parse(a.function.arguments || '{}'); } catch {}
        dire({ type: 'outil', nom: amical(a.function.name), detail: detail(a.function.name, args) });
        try { if (INTERDITS.has(a.function.name)) throw new Error('outil non permis ici');
          const res = await mcpAppel(a.function.name, args);
          if (res.erreur) dire({ type: 'rate', texte: res.texte.split('\n')[0].slice(0, 200) }); else cartes(a.function.name, args, res.texte, dire);
          sortie = res.texte.slice(0, 6000); } catch (e) { sortie = 'ERREUR : ' + e.message; dire({ type: 'rate', texte: e.message.slice(0, 200) }); }
        disc.messages.push({ role: 'tool', tool_call_id: a.id, content: sortie });
      }
    }
    dire({ type: 'texte', texte: 'Je m’arrête là pour ne pas tourner en rond. Dis-moi comment continuer.' });
  } finally { etat.enCours = null; }
}

async function parler(texte, dire) {
  if (!disc) nouvelleDisc();
  const m = reglages().moteur; disc.moteur = m; if (!disc.titre) disc.titre = texte.replace(/\s+/g, ' ').slice(0, 60);
  dire({ type: 'moi', texte });
  try { const t = await contexte(texte); if (m === 'claude') await parlerClaude(t, dire); else await parlerOpenAI(t, dire, m); }
  catch (e) { dire({ type: 'erreur', texte: e.name === 'AbortError' ? 'Arrêté.' : e.message }); }
  etat.enCours = null; memoEtat.quand = 0; memoSuivi.quand = 0; sauverDisc();
}

// ───────── styles, atelier (choix des clips), médias ─────────
function styles() {                                         // chaque style porte sa vitrine ; ceux de perso/styles passent devant ceux du cœur
  const tous = {};
  for (const d of [path.join(MCP, 'styles'), path.join(MCP, 'perso', 'styles')]) { let l = []; try { l = fs.readdirSync(d).filter(f => f.endsWith('.json')); } catch {}
    for (const f of l) { const x = lireJson(path.join(d, f), null); if (x && x.id && x.creneaux) tous[x.id] = x; } }
  if (Object.keys(tous).length > 1) delete tous.base;
  return Object.values(tous).map(x => { const v = x.vitrine || {};
    return { id: x.id, titre: v.titre || x.nom, genre: v.genre || '', accroche: v.accroche || x.en_une_phrase || '', plans: x.creneaux.length, duree: Math.round(x.creneaux.reduce((a, c) => a + c.s, 0)),
      apercu: fs.existsSync(path.join(MCP, 'monteur', '_cache', `apercu_${x.id}.mp4`)), rythme: x.creneaux.map(c => [c.s, c.ramp ? 'r' : c.flash ? 'f' : '']) }; });
}
const portOuvert = port => new Promise(ok => { const s = require('net').connect(port, '127.0.0.1'); s.on('connect', () => { s.destroy(); ok(true); }); s.on('error', () => ok(false)); });
async function atelier() {                                  // l'appli de choix des clips, ouverte dans une fenêtre de l'extension
  if (!(await portOuvert(PORT_ATELIER))) { spawn('pythonw', [path.join(MCP, 'monteur', 'server.py')], { cwd: path.join(MCP, 'monteur'), windowsHide: true, detached: true, stdio: 'ignore' }).unref();
    for (let i = 0; i < 40 && !(await portOuvert(PORT_ATELIER)); i++) await new Promise(a => setTimeout(a, 250)); }
  return { url: `http://127.0.0.1:${PORT_ATELIER}/` };
}
const IMG = new Set(['.png', '.jpg', '.jpeg', '.webp']), VID = new Set(['.mp4', '.webm', '.mov']), SON = new Set(['.wav', '.mp3', '.flac', '.ogg', '.m4a']);
const genre = f => { const e = path.extname(f).toLowerCase(); return IMG.has(e) ? 'image' : VID.has(e) ? 'clip' : SON.has(e) ? 'son' : null; };
function permis(f) { const a = path.resolve(String(f || '')); return RACINES.some(r => a.toLowerCase().startsWith(r.toLowerCase() + path.sep)) ? a : null; }
function parcourir(dossier, profondeur, sortie, max = 4000) {
  let l; try { l = fs.readdirSync(dossier, { withFileTypes: true }); } catch { return; }
  for (const e of l) { if (sortie.length >= max) return; const f = path.join(dossier, e.name);
    if (e.isDirectory()) { if (profondeur > 0 && !/^(_|\.|node_modules|OLD)/i.test(e.name)) parcourir(f, profondeur - 1, sortie, max); }
    else { const g = genre(f); if (g) { try { const s = fs.statSync(f); sortie.push({ chemin: f, nom: e.name, genre: g, date: s.mtimeMs, mo: +(s.size / 2 ** 20).toFixed(1) }); } catch {} } } }
}
function projets() {                                         // un projet = un dossier qui range ses IMAGES / CLIPS / SONS / EXPORT
  const out = [];
  let univers; try { univers = fs.readdirSync(VIDEO, { withFileTypes: true }).filter(e => e.isDirectory() && /^VIDEO /.test(e.name)); } catch { return out; }
  for (const u of univers) { const base = fs.existsSync(path.join(VIDEO, u.name, 'PROJETS')) ? path.join(VIDEO, u.name, 'PROJETS') : path.join(VIDEO, u.name);
    let l; try { l = fs.readdirSync(base, { withFileTypes: true }).filter(e => e.isDirectory()); } catch { continue; }
    for (const e of l) { const d = path.join(base, e.name); let sous; try { sous = fs.readdirSync(d); } catch { continue; }
      if (sous.some(s => /^(IMAGES|CLIPS|EXPORT|SONS)$/i.test(s))) { let date = 0; try { date = Math.max(...sous.map(s => fs.statSync(path.join(d, s)).mtimeMs)); } catch {}
        out.push({ dossier: d, nom: e.name, univers: u.name.replace(/^VIDEO /, ''), date }); } } }
  out.sort((a, b) => b.date - a.date);
  const sons = P.sons;                                     // sa banque de musiques et de bruitages
  if (sons && fs.existsSync(sons)) out.unshift({ dossier: sons, nom: 'Musiques et bruitages', univers: 'STUDIO', date: Date.now() });
  return out;
}
// Les projets de Moodix, lus dans son dossier (projets, conversations, créations) : Moodix n'a pas besoin de tourner.
const memoConv = {};                                       // une conversation n'est relue que si son fichier a changé
function projetsMoodix() {
  if (!MOODIX) return [];
  const noms = lireJson(path.join(MOODIX, 'data', 'projects.json'), []), par = {}, hist = path.join(MOODIX, 'history');
  let l = []; try { l = fs.readdirSync(hist, { withFileTypes: true }).filter(e => e.isDirectory() && !e.name.startsWith('.')); } catch {}
  for (const e of l) { const f = path.join(hist, e.name, 'conversation.json'); let m; try { m = fs.statSync(f).mtimeMs; } catch { continue; }
    if (!memoConv[f] || memoConv[f].m !== m) { const c = lireJson(f, null); if (!c) continue;
      const vus = new Set(), fichiers = [];
      for (const msg of c.messages || []) { if (msg.role !== 'tool' || typeof msg.content !== 'string' || !msg.content.includes('"outputs"')) continue;
        let r; try { r = JSON.parse(msg.content); } catch { continue; }
        for (const o of r.outputs || []) { if (!o || !o.filename) continue; const ch = path.join(MOODIX, 'output', o.subfolder || '', o.filename), g = genre(ch);
          if (!g || vus.has(ch)) continue; vus.add(ch); let st; try { st = fs.statSync(ch); } catch { continue; }
          fichiers.push({ chemin: ch, nom: o.filename, genre: g, date: st.mtimeMs, mo: +(st.size / 2 ** 20).toFixed(1) }); } }
      memoConv[f] = { m, v: { id: c.id || e.name, projet: c.projectId || 'inbox', titre: c.title || 'Sans titre', date: Date.parse(c.updatedAt) || m, fichiers } }; }
    const v = memoConv[f].v; (par[v.projet] = par[v.projet] || []).push(v); }
  return noms.map(n => ({ id: n.id, nom: n.name, conversations: (par[n.id] || []).filter(c => c.fichiers.length).sort((a, b) => b.date - a.date) })).filter(x => x.conversations.length);
}
const compte = (l, g) => l.filter(m => m.genre === g).length;
function listeProjetsMoodix() { return projetsMoodix().map(x => ({ id: x.id, nom: x.nom, conversations: x.conversations.map(c => ({ id: c.id, titre: c.titre, date: c.date, clips: compte(c.fichiers, 'clip'), images: compte(c.fichiers, 'image'), sons: compte(c.fichiers, 'son') })) })); }
function choixMoodix() {                                     // le projet Moodix choisi dans le plugin (pour l'IA et les médias)
  const r = reglages(); if (!r.projetMoodix) return null; const x = projetsMoodix().find(y => y.id === r.projetMoodix); if (!x) return null;
  const c = x.conversations.find(y => y.id === r.convMoodix); return { projet: x.nom, conversation: c ? c.titre : '' };
}
function medias(source, d, quoi, projet, conv) {
  const s = [];
  if (source === 'moodix' && projet) { const x = projetsMoodix().find(y => y.id === projet);
    for (const c of x ? x.conversations : []) if (!conv || c.id === conv) s.push(...c.fichiers);
    return s.filter(m => !quoi || m.genre === quoi).sort((a, b) => b.date - a.date).slice(0, 240); }
  if (source === 'moodix') { if (MOODIX) parcourir(path.join(MOODIX, 'output'), 3, s, 20000); }
  else { const a = permis(d); if (!a) return []; parcourir(a, 2, s); }
  return s.filter(m => !quoi || m.genre === quoi).sort((a, b) => b.date - a.date).slice(0, 90);
}
// vignettes (ffmpeg), 3 à la fois
let enCoursVig = 0; const fileVig = [];
function vignette(f) {
  return new Promise(ok => {
    const cible = path.join(VIGNETTES, crypto.createHash('md5').update(f + fs.statSync(f).mtimeMs).digest('hex') + '.jpg');
    if (fs.existsSync(cible)) return ok(cible);
    const faire = () => { enCoursVig++; fs.mkdirSync(VIGNETTES, { recursive: true });
      const video = genre(f) === 'clip';
      const p = spawn('ffmpeg', ['-v', 'error', '-y', ...(video ? ['-ss', '1'] : []), '-i', f, '-frames:v', '1', '-vf', 'scale=360:-2', '-q:v', '5', cible], { windowsHide: true, stdio: 'ignore' });
      const fini = () => { enCoursVig--; const s = fileVig.shift(); if (s) s(); ok(fs.existsSync(cible) ? cible : null); };
      p.on('exit', fini); p.on('error', fini); };
    enCoursVig < 3 ? faire() : fileVig.push(faire);
  });
}
// état de Moodix (par son MCP), gardé 15 s
let memoMoodix = { quand: 0, v: null };
async function etatMoodix() {
  if (Date.now() - memoMoodix.quand < 15000 && memoMoodix.v) return memoMoodix.v;
  let v; try { const r = await mcpAppel('moodix_status', {}, 15000); v = /pas lanc/i.test(r.texte) ? { ok: true, ferme: true, texte: 'Moodix est fermé. Ouvre l’appli Moodix pour générer des images et des clips.' } : { ok: !r.erreur, texte: r.texte.slice(0, 1200) }; } catch (e) { v = { ok: false, texte: e.message }; }
  memoMoodix = { quand: Date.now(), v }; return v;
}

// ───────── dictée : le moteur de Moodix (Qwen3-ASR sur llama-server, processeur seul pour laisser la carte à Resolve) ─────────
const PORT_DICTEE = 8797; let dictee = null, veilleDictee = null;
function arreterDictee() { clearTimeout(veilleDictee); if (dictee) { try { dictee.p.kill(); } catch {} dictee = null; } }
function fichiersDictee() {
  const d = path.join(MOODIX, 'models', 'dictation'), e = path.join(MOODIX, 'data', 'engines', 'dictation');
  let modele = null, projecteur = null, exe = null;
  try { for (const f of fs.readdirSync(d)) { if (/mmproj/i.test(f)) projecteur = path.join(d, f); else if (f.endsWith('.gguf')) modele = path.join(d, f); } } catch {}
  try { for (const b of fs.readdirSync(e).sort().reverse()) { const x = path.join(e, b, 'llama-server.exe'); if (fs.existsSync(x)) { exe = x; break; } } } catch {}
  return modele && projecteur && exe ? { modele, projecteur, exe } : null;
}
async function demarrerDictee() {
  if (dictee && !dictee.mort) return;
  const f = fichiersDictee(); if (!f) throw new Error('La dictée de Moodix n’est pas installée (Moodix › Paramètres › Dictée).');
  const p = spawn(f.exe, ['-m', f.modele, '--mmproj', f.projecteur, '--port', String(PORT_DICTEE), '--host', '127.0.0.1', '--ctx-size', '4096', '-ngl', '0', '--jinja', '--no-webui'], { windowsHide: true, stdio: 'ignore' });
  dictee = { p, mort: false }; p.on('exit', () => { if (dictee && dictee.p === p) dictee.mort = true; }); p.on('error', () => { if (dictee && dictee.p === p) dictee.mort = true; });
  for (let i = 0; i < 120; i++) { if (dictee.mort) { dictee = null; throw new Error('Le moteur de la dictée n’a pas démarré.'); }
    try { const h = await fetch(`http://127.0.0.1:${PORT_DICTEE}/health`); if (h.ok) return; } catch {} await new Promise(a => setTimeout(a, 500)); }
  arreterDictee(); throw new Error('La dictée met trop de temps à démarrer.');
}
async function ecrire(wav) {                                // un son WAV 16 kHz → le texte
  await demarrerDictee(); clearTimeout(veilleDictee); veilleDictee = setTimeout(arreterDictee, 5 * 60000);
  const mots = (lireJson(path.join(MOODIX, 'data', 'dictation.json'), {}).words || '') + ', Resolve, timeline, bruitage, drop, flash, ' + styles().map(x => x.titre).join(', ');
  const form = new FormData(); form.set('model', 'dictation'); form.set('response_format', 'json'); form.set('language', 'fr'); form.set('prompt', mots);
  form.set('file', new Blob([wav], { type: 'audio/wav' }), 'dictee.wav');
  const r = await fetch(`http://127.0.0.1:${PORT_DICTEE}/v1/audio/transcriptions`, { method: 'POST', body: form, signal: AbortSignal.timeout(120000) });
  if (!r.ok) throw new Error('La dictée n’a pas pu écrire ce son (' + r.status + ').');
  const j = await r.json();
  return String(j.text || '').replace(/^\s*language\s+[a-z]+\s*<asr_text>/i, '').replace(/<\/?asr_text>/gi, '').replace(/\s+/g, ' ').trim();
}
function deposer(req, nom) {                                // les sons vont dans la banque de sons, le reste dans perso/depots
  return new Promise((ok, ko) => {
    nom = path.basename(String(nom || '')).replace(/[<>:"/\\|?*\x00-\x1f]/g, '_'); const g = genre(nom);
    if (!g) return ko(new Error('Je ne prends que des images, des clips et des sons.'));
    const d = g === 'son' ? (P.sons ? path.join(P.sons, 'ajoutes') : P.bruitages) : path.join(MCP, 'perso', 'depots');
    fs.mkdirSync(d, { recursive: true });
    const ext = path.extname(nom), base = nom.slice(0, nom.length - ext.length); let f = path.join(d, nom), taille = +req.headers['content-length'] || -1;
    for (let i = 2; fs.existsSync(f); i++) { if (fs.statSync(f).size === taille) { req.resume(); return ok({ chemin: f, genre: g, deja: true }); } f = path.join(d, `${base} (${i})${ext}`); }
    const w = fs.createWriteStream(f); req.pipe(w);
    w.on('finish', () => ok({ chemin: f, genre: g })); w.on('error', ko); req.on('error', ko);
  });
}
const brut = req => new Promise((ok, ko) => { const m = []; let n = 0; req.on('data', d => { n += d.length; if (n > 40 * 2 ** 20) { ko(new Error('Son trop long.')); req.destroy(); } else m.push(d); }); req.on('end', () => ok(Buffer.concat(m))); });

// ───────── serveur du panneau ─────────
const TYPES = { '.html': 'text/html; charset=utf-8', '.woff2': 'font/woff2', '.mp4': 'video/mp4', '.webm': 'video/webm', '.mov': 'video/quicktime', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
  '.webp': 'image/webp', '.wav': 'audio/wav', '.mp3': 'audio/mpeg', '.flac': 'audio/flac', '.ogg': 'audio/ogg', '.m4a': 'audio/mp4' };
function fichier(req, res, f) { fs.stat(f, (e, s) => { if (e || !s.isFile()) { res.writeHead(404); return res.end(); }
  const type = TYPES[path.extname(f).toLowerCase()] || 'application/octet-stream', cache = f.endsWith('.html') ? 'no-store' : 'max-age=3600';
  const m = /bytes=(\d*)-(\d*)/.exec((req && req.headers.range) || '');
  if (m) { const a = m[1] ? +m[1] : Math.max(0, s.size - +m[2]), b = m[1] && m[2] ? Math.min(+m[2], s.size - 1) : s.size - 1;
    if (a > b || a >= s.size) { res.writeHead(416, { 'Content-Range': `bytes */${s.size}` }); return res.end(); }
    res.writeHead(206, { 'Content-Type': type, 'Content-Length': b - a + 1, 'Content-Range': `bytes ${a}-${b}/${s.size}`, 'Accept-Ranges': 'bytes', 'Cache-Control': cache });
    return fs.createReadStream(f, { start: a, end: b }).pipe(res); }
  res.writeHead(200, { 'Content-Type': type, 'Content-Length': s.size, 'Accept-Ranges': 'bytes', 'Cache-Control': cache });
  fs.createReadStream(f).pipe(res); }); }
const json = (res, o, c = 200) => { res.writeHead(c, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' }); res.end(JSON.stringify(o)); };
const corps = req => new Promise(ok => { let b = ''; req.on('data', d => b += d); req.on('end', () => { try { ok(JSON.parse(b || '{}')); } catch { ok({}); } }); });

function demarrer() {
  nouvelleDisc();
  return new Promise(ok => {
    const srv = http.createServer(async (req, res) => {
      const u = new URL(req.url, 'http://x'), q = k => u.searchParams.get(k);
      try {
        if (req.headers.origin && ![`http://127.0.0.1:${PORT}`, `http://localhost:${PORT}`].includes(req.headers.origin)) { res.writeHead(403); return res.end(); }   // seulement le panneau
        if (u.pathname === '/') return fichier(req, res, path.join(ICI, 'index.html'));
        if (u.pathname.startsWith('/fonts/')) return fichier(req, res, path.join(ICI, 'fonts', path.basename(u.pathname)));
        if (u.pathname === '/apercu') return fichier(req, res, path.join(MCP, 'monteur', '_cache', `apercu_${path.basename(q('style') || '')}.mp4`));
        if (u.pathname === '/media' || u.pathname === '/vignette') { const f = permis(q('f')); if (!f || !genre(f) || !fs.existsSync(f)) { res.writeHead(404); return res.end(); }
          if (u.pathname === '/media') return fichier(req, res, f);
          if (genre(f) === 'son') { res.writeHead(404); return res.end(); }
          const v = await vignette(f); if (!v) { res.writeHead(404); return res.end(); } return fichier(req, res, v); }
        if (u.pathname === '/api/etat') return json(res, { ...moteurs(), resolve: await etatResolve(), occupe: !!etat.enCours, demande: demande(), moodixMcp: !!configMoodix(), dictee: !!fichiersDictee(), moodix: !!MOODIX, perso: voirPerso() });
        if (u.pathname === '/api/styles') return json(res, styles());
        if (u.pathname === '/api/suivi') return json(res, await suivi());
        if (u.pathname === '/api/discussion') return json(res, { id: disc.id, titre: disc.titre, fil: disc.fil, occupe: !!etat.enCours });
        if (u.pathname === '/api/discussions') return json(res, listerDisc());
        if (u.pathname === '/api/projets') return json(res, projets());
        if (u.pathname === '/api/medias') return json(res, medias(q('source'), q('d'), q('genre'), q('projet'), q('conv')));
        if (u.pathname === '/api/moodix-projets') return json(res, listeProjetsMoodix());
        if (u.pathname === '/api/moodix') return json(res, await etatMoodix());
        if (req.method !== 'POST') { res.writeHead(404); return res.end(); }
        if (u.pathname === '/api/deposer') return json(res, await deposer(req, q('nom')));
        if (u.pathname === '/api/dictee') return json(res, { texte: await ecrire(await brut(req)) });
        const d = await corps(req);
        if (u.pathname === '/api/reglages') return json(res, ecrireReglages(d));
        if (u.pathname === '/api/perso') return json(res, ecrirePerso(d));
        if (u.pathname === '/api/nouveau') { nouveau(); return json(res, { ok: true }); }
        if (u.pathname === '/api/ouvrir') { sauverDisc(); const x = ouvrirDisc(d.id); return json(res, { id: x.id, titre: x.titre, fil: x.fil }); }
        if (u.pathname === '/api/jeter') { jeterDisc(d.id); return json(res, { ok: true }); }
        if (u.pathname === '/api/stop') { arreter(); return json(res, { ok: true }); }
        if (u.pathname === '/api/atelier') return json(res, await atelier());
        if (u.pathname === '/api/outil') {                    // bouton du panneau : un outil sans passer par l'IA
          const ouvreTimeline = d.nom === 'resolve_timeline' && d.args && d.args.action === 'ouvrir';          // changer de timeline : rien n'est modifié
          if (!DIRECTS.has(d.nom) && !ouvreTimeline) return json(res, { erreur: 'Action non permise depuis un bouton.' }, 400);
          const r = await mcpAppel(d.nom, d.args || {}); memoSuivi.quand = 0; memoEtat.quand = 0;
          return json(res, { ok: !r.erreur, texte: r.texte.slice(0, 4000), donnees: r.donnees || extraireJson(r.texte) });
        }
        if (u.pathname === '/api/chat') {
          if (etat.enCours) return json(res, { erreur: 'Je suis déjà en train de répondre.' }, 409);
          res.writeHead(200, { 'Content-Type': 'text/event-stream; charset=utf-8', 'Cache-Control': 'no-store', Connection: 'keep-alive' });
          const dire = e => { if (e.type !== 'delta') disc.fil.push(e); try { res.write('data: ' + JSON.stringify(e) + '\n\n'); } catch {} };
          etat.enCours = { kill() {} };
          await parler(String(d.texte || '').slice(0, 8000), dire); try { res.write('data: {"type":"fin"}\n\n'); res.end(); } catch {} return;
        }
        res.writeHead(404); res.end();
      } catch (e) { try { json(res, { erreur: e.message }, 500); } catch {} }
    });
    srv.on('error', () => ok(false));                       // déjà lancé ailleurs : on s'y branche
    srv.listen(PORT, '127.0.0.1', () => ok(true));
  });
}
function quitter() { arreter(); sauverDisc(); arreterLlama(); arreterDictee(); for (const c of Object.values(clients)) if (!c.mort) try { c.p.kill(); } catch {} }

module.exports = { demarrer, quitter, PORT, PORT_ATELIER, actions, reglages, ecrire, arreterDictee };
if (require.main === module) { demarrer().then(ok => console.log(ok ? `Monteur (extension) : http://127.0.0.1:${PORT}/` : 'déjà lancé')); process.on('SIGINT', () => { quitter(); process.exit(0); }); }
