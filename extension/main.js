// main.js — extension « Monteur » de DaVinci Resolve (Espace de travail › Intégrations de workflows › Monteur).
// Resolve lance ce fichier dans son Electron : on démarre le moteur local (moteur.js) et on affiche son panneau.
const { app, BrowserWindow, shell, session } = require('electron');
const moteur = require('./moteur.js');
const ICONE = require('path').join(__dirname, 'icone.png');   // la lune de Moodix, dans la barre de titre et la barre des tâches

const PLUGIN_ID = 'com.vaeloryne.monteur';
let WI = null, fenetre = null;
try { WI = require('./WorkflowIntegration.node'); WI.Initialize(PLUGIN_ID); WI.RegisterCallback('ResolveQuit', () => app.quit()); } catch (e) { WI = null; }

const LOCAL = new RegExp(`^http://127\\.0\\.0\\.1:(${moteur.PORT}|${moteur.PORT_ATELIER})/`);
function liens(w) {                                         // l'atelier (choix des clips) s'ouvre dans une fenêtre de l'extension, le reste dans le navigateur
  w.webContents.setWindowOpenHandler(({ url }) => {
    if (LOCAL.test(url)) return { action: 'allow', overrideBrowserWindowOptions: { width: 1340, height: 900, minWidth: 900, minHeight: 600, backgroundColor: '#0c0b0e', title: 'Monteur Moodix · atelier',
      icon: ICONE, autoHideMenuBar: true, webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false } } };
    if (/^https?:\/\//.test(url)) shell.openExternal(url);
    return { action: 'deny' };
  });
  w.webContents.on('did-create-window', enfant => { enfant.setMenu(null); liens(enfant); });
  w.webContents.on('will-navigate', (e, url) => { if (!LOCAL.test(url)) e.preventDefault(); });
}
async function ouvrir() {
  await moteur.demarrer();
  const local = url => LOCAL.test(String(url || ''));                                   // le micro (dictée) : seulement pour notre panneau
  session.defaultSession.setPermissionRequestHandler((wc, permission, ok) => ok(permission === 'media' && local(wc.getURL())));
  session.defaultSession.setPermissionCheckHandler((wc, permission, origine) => permission === 'media' && local(origine + '/'));
  fenetre = new BrowserWindow({ width: 480, height: 900, minWidth: 380, minHeight: 560, useContentSize: true, backgroundColor: '#0c0b0e', title: 'Monteur Moodix',
    icon: ICONE, autoHideMenuBar: true, webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false } });
  fenetre.setMenu(null); liens(fenetre);
  moteur.actions.epingler = v => fenetre && fenetre.setAlwaysOnTop(!!v, 'floating');     // reste au-dessus de Resolve
  moteur.actions.epingler(moteur.reglages().epingle);
  fenetre.loadURL(`http://127.0.0.1:${moteur.PORT}/`);
  fenetre.on('close', () => app.quit());
}
app.whenReady().then(ouvrir);
app.on('window-all-closed', () => app.quit());
app.on('quit', () => { try { moteur.quitter(); } catch (e) {} try { WI && WI.CleanUp(); } catch (e) {} });
