# MCP Resolve + Monteur Moodix

> **DaVinci Resolve Studio piloté par l'IA, sans toucher à l'écran.** Un serveur MCP (27 outils) et un plugin dans Resolve : tu parles à Claude (ou à une IA locale) dans un chat, il monte, sauvegarde, regarde le montage, cherche des bruitages, et va chercher tes clips dans Moodix.

**Version 1.5.0** (06/12/2026) · historique : [CHANGELOG.md](CHANGELOG.md)

Un serveur **MCP** qui donne à Claude tout **DaVinci Resolve Studio 21**, **sans prendre le contrôle de l'écran** : poser des clips, couper sur le beat, speed ramps, effets Fusion et ResolveFX, étalonnage, textes, flashs, audio, bruitages libres de droits, IA Studio, rendu. Tu regardes dans Resolve, Claude travaille en arrière-plan par l'API de script.

- **Aucune dépendance pip pour le serveur** : Python 3.10+ et Resolve **Studio** (l'API de script externe n'existe pas dans la version gratuite).
- **Tout reste sur ton PC.** Seuls les bruitages vont chercher des sons sur Freesound / Openverse.
- Pensé pour les edits verticaux 9:16 de clips IA (Moodix → Resolve), mais utilisable pour n'importe quel montage.

---

## En 5 minutes

1. **Télécharge** : `git clone https://github.com/RayanKrb/monteur-moodix.git "$HOME\monteur-moodix"` (ou bouton vert *Code › Download ZIP*, puis dézippe).
2. **Branche le MCP dans Claude** : `claude mcp add resolve --scope user -- python "$HOME\monteur-moodix\mcp_resolve.py"`
3. **Installe le plugin** : double-clique `extension\Installer.cmd`, puis ferme et rouvre Resolve.
4. Dans Resolve : *Espace de travail › Intégrations de workflows › **Monteur Moodix***.
5. Dans le plugin : roue en haut à droite › **Mes dossiers** (où sont tes vidéos, tes sons). C'est tout.

### Ce que fait le plugin
| Onglet | Ce que tu y fais |
| --- | --- |
| **Chat** | Tu parles à l'IA. En bas : le modèle et sa réflexion (*Claude Opus · High*), la dictée 🎙, la voix 🔈. Glisse un son, une image ou un clip dans le chat pour l'ajouter. |
| **Suivi** | Ta timeline en petit, *Sauvegarder*, *Voir l'image*, *Tous les plans*, *Demander un avis*. |
| **Médias** | Tes projets Moodix (projet › vidéo) ou tes dossiers ; *Monter cette vidéo* ; import dans Resolve. |
| **Styles** | Tes styles de montage ; *Mes clips* ouvre l'atelier (musique, drop, clips, aperçu). |

En haut à droite : la timeline ouverte (clique pour en changer).

## 1. Installation (détails)

```powershell
git clone https://github.com/RayanKrb/monteur-moodix.git "$HOME\monteur-moodix"
```

Prérequis :
- **DaVinci Resolve Studio 21** ouvert, avec *Préférences › Système › Général › Script externe : Local*.
- **Python 3.10+** et **ffmpeg / ffprobe** dans le PATH (aplats, conversions, bruitages).
- Facultatif : `librosa` pour l'analyse des morceaux (`studio son`, `resolve_kicks`).

## 2. Le brancher dans Claude

```powershell
claude mcp add resolve --scope user -- python "$HOME\monteur-moodix\mcp_resolve.py"
```

Puis ouvre une **nouvelle** session et vérifie avec `claude mcp list` : `resolve … ✓ Connected`.

### Clé Freesound (facultative, pour les bruitages)

Openverse marche sans clé. Pour la recherche Freesound complète, demande une clé gratuite sur <https://freesound.org/apiv2/apply>, puis **dans ton propre PowerShell** (jamais dans un chat) :

```powershell
[Environment]::SetEnvironmentVariable("FREESOUND_API_KEY","TA_CLE","User")
```

Ou mets la clé seule dans le fichier `%USERPROFILE%\.freesound_key`. Elle n'est jamais écrite dans ce dépôt.

### Le plugin dans Resolve (« Monteur Moodix »)

Double-clique `extension\Installer.cmd`, puis ferme et rouvre Resolve : *Espace de travail › Intégrations de workflows › Monteur Moodix*. Un chat dans Resolve (Claude si `claude` est installé, ou une IA locale / une connexion), le suivi de la timeline, tes médias, tes styles, la dictée.

### Tes réglages à toi (dossier `perso/`, jamais sur Git)

Dans le plugin : roue en haut à droite › **Mes dossiers** (dossier de travail, de tes vidéos, de tes sons, des bruitages, de Moodix si tu l'as, clé Freesound). Tout est écrit dans `perso/reglages.json` sur ton PC. Tes styles de montage vont dans `perso/styles/*.json` (copie `styles/base.json`), tes règles de montage dans `perso/REGLES.md`. Sans rien régler, tout marche avec des valeurs par défaut. Moodix est facultatif.

## 3. Les outils (27)

| Outil | Ce qu'il fait |
| --- | --- |
| `resolve_etat` | Version, projet, timeline, page, look du nœud Timeline |
| `resolve_projet` | Lister, ouvrir, créer, sauver, format vertical 1080×1920, réglages, export .drp, changer de page |
| `resolve_medias` | Importer dans Master, lister, infos d'un média |
| `resolve_timeline` | Contenu, lister, ouvrir, créer (modèle Film Look Creator 35 mm), dupliquer, supprimer, exporter/importer (DRT, EDL, FCPXML, OTIO, AAF), marqueurs, pistes |
| `resolve_poser` | Pose un clip **original entier** (poignées gardées) : position, durée, entrée, piste, vitesse |
| `resolve_plan` | Zoom, pan, rotation, recadrage, opacité, vitesse, fondus, couleur, mode de fusion, volume, supprimer |
| `resolve_effet` | Fusion + ~100 ResolveFX par plan (Glow, FilmGrain, Halation, LensFlare, ZoomBlur, CameraShake…), keyframes |
| `resolve_reglages_effet` / `resolve_resolvefx` | Réglages d'un outil / liste des ResolveFX |
| `resolve_texte` | Texte dans le plan ou en calque transparent (sans décaler les plans) |
| `resolve_aplat` | Aplat de couleur (flash blanc, noir) sur sa piste |
| `resolve_flash` | **Flash de transition complet en un appel** : 5 aplats 35/70/100/60/25 % centrés sur la coupe |
| `resolve_etalonnage` | LUT, CDL, .drx, copier un étalonnage, versions, groupes, export LUT |
| `resolve_audio` | Normaliser (LUFS), isolation de voix, volume |
| `resolve_bruitages` | **Bruitages libres (CC0)** sur Freesound + Openverse, rien de généré : chercher → choisir → poser en A2 (WAV 48 kHz, crédits notés) |
| `resolve_kicks` | Marqueurs sur chaque basse du morceau en A1 (« KICK FORT » pour les plus fortes) |
| `resolve_lire_montage` | Relit la timeline **retouchée à la main** (ordre, entrées, durées, vitesses, ramps) et la réécrit dans le plan.json : tes retouches ne sont jamais écrasées |
| `resolve_remplacer` | Remplace un plan par un autre clip (ex. une nouvelle prise Moodix) : même place, même durée, même vitesse, effets et étalonnage gardés |
| `resolve_sauvegarde` | Copies `.drt` de la timeline, **automatiques avant chaque modification** ; `restaurer` remet la version d'avant sans rien supprimer |
| `resolve_ia` | IA Studio : stabilisation, Smart Reframe, masque magique, détection des coupes, sous-titres auto |
| `resolve_rendu` | Image fixe, rendu de contrôle, export final 1080×1920 / 4K (+ -14 LUFS), formats, presets |
| `studio` | Montage complet sur le beat depuis un `plan.json` (son, planche, monter, effets, look, contrôle, exporter) |
| `resolve_python` | Accès total : Python avec l'API Resolve + Fusion déjà connectée, pour tout le reste |

## 4. Comment lui parler

```text
« Pose PRISE_1063 à 4,2 s pendant 0,8 s, avec un ralenti à 40 % sur le kick. »
« Mets un flash blanc sur les coupes à 7,5 s et 11,8 s. »
« Trouve-moi 3 bruits d'épée courts. »  → tu écoutes, tu choisis → « pose le 2e à 9,3 s ».
« J'ai remis les plans dans mon ordre, recale tout sur les basses. »  → resolve_lire_montage d'abord.
« Remplace le plan 3 par la PRISE 1090. »
« C'était mieux avant. »  → resolve_sauvegarde restaurer.
```

## 5. Le montage sur le beat (`studio.py` + `plans/*.json`)

Un montage = un fichier `plans/<nom>.json` : le morceau (`son`, `son_debut`, `drop`, `grosse_basse`), et la liste des plans (`clip`, `entree`, `morceaux` = `[[fin, vitesse %], …]` ; deux morceaux = speed ramp). Tous les temps sont en **secondes dans le morceau**. Les plans sont à toi : le dossier `plans/` reste sur ton PC.

```powershell
python studio.py son "SONS\morceau.mp3"     # analyse : sections, refrains, basses
python studio.py monter plans\mon_edit.json  # timeline depuis le modèle Film Look Creator
python studio.py effets plans\mon_edit.json  # poussée lente, flashs, glow
python studio.py look   plans\mon_edit.json  # LUT par plan + filigrane
```

La méthode et les pièges de l'API Resolve 21 sont dans [GUIDE.md](GUIDE.md) : c'est ce que l'IA lit avant chaque montage (plus tes règles de `perso/`).

## 6. Tests

```powershell
python tester_styles.py   # les styles et le serveur MCP, sans Resolve (28 tests)
python tester.py          # la librairie, dans un projet à part _TEST_MCP_RESOLVE (demande Resolve et un dossier de clips : variable MCP_TEST_SRC)
python tester_mcp.py      # le serveur MCP avec Resolve
```

## 7. Fichiers

| Fichier | Rôle |
| --- | --- |
| `mcp_resolve.py` | Le serveur MCP (JSON-RPC sur stdio, sans dépendance) |
| `resolve_kit.py` | La librairie : tout Resolve en fonctions Python |
| `ameliorations.py` | lire_montage, flash, sauvegardes, kicks, remplacer |
| `bruitages.py` | Recherche et téléchargement de bruitages CC0 (utilisable seul en ligne de commande) |
| `studio.py` | Le montage complet depuis un plan.json |
| `looks/` | Timeline modèle Film Look Creator 35 mm, LUT |
| `styles.py`, `styles/` | Les styles de montage en recettes (`resolve_styles`) |
| `reglages.py`, `perso/` | Les deux couches : le code ici, tes dossiers / styles / règles dans `perso/` (hors Git) |
| `extension/` | Le plugin « Monteur Moodix » de Resolve |
| `monteur/` | L'atelier pour préparer un montage (style, musique, drop, clips) |
| `panneau/` | Le panneau de suivi affiché dans la conversation |
| `plans/` | Un plan.json par montage (hors Git) |
| `_mcp_work/`, `_sauvegardes/` | Fichiers produits (hors Git, supprimables) |

## 8. Dépannage

- **« aucun projet ouvert »** : ouvre un projet dans Resolve (ou `resolve_projet action=ouvrir`).
- **Le serveur ne se connecte pas** : Resolve doit être **Studio** et ouvert, script externe sur *Local*.
- **Un nouvel outil n'apparaît pas** : redémarre Claude (le serveur est chargé au démarrage de la session).
- **Bruitages : « certificate has expired »** : réglé, le téléchargement repasse par `curl.exe` de Windows (vérification TLS gardée).
