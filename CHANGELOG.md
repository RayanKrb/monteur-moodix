# Historique des versions — MCP Resolve

## 1.6.0 — 07/12/2026
- **Panneau « Monteur » dans la conversation** (`resolve_monteur`, MCP Apps `ui://resolve/monteur.html`) : 1 projet Moodix › 2 vidéo › 3 clips à cocher dans l'ordre (vignettes) › 4 style, puis « Monter » envoie le choix dans le chat. Les projets Moodix sont lus sur le disque (`moodix_disque.py`), Moodix peut être fermé. 28 outils.

## 1.5.0 — 06/12/2026
- **Deux couches** : le cœur (ce dépôt) ne contient plus rien de personnel. Les dossiers, les styles et les règles de chacun vivent dans `perso/` (hors Git) : `perso/reglages.json`, `perso/styles/*.json`, `perso/REGLES.md`. `reglages.py` les lit pour le serveur, l'atelier et le plugin. `styles/base.json` = style d'exemple. `GUIDE.md` = guide générique pour l'IA.
- Plugin : page **Mes dossiers** dans les réglages (dossiers + clé Freesound, jamais réaffichée), Moodix devenu facultatif, **choix de la timeline en haut à droite**, onglet Suivi allégé (détails repliés, propositions en boutons), **dictée** (micro → texte, moteur de Moodix) et lecture des réponses à voix haute.
- `Installer.cmd` copie le module `WorkflowIntegration.node` depuis le dossier de Resolve (il n'est plus dans le dépôt). Projet Resolve par défaut : réglage `projet_resolve`, sinon le projet ouvert.
- Plugin : **choix du projet Moodix** dans Médias (projet, puis vidéo = conversation ; lus sur le disque, Moodix peut être fermé), bouton « Monter cette vidéo », le choix est gardé et donné à l'IA. Onglet Styles en petites lignes.
- Chat : **glisser un son, une image ou un clip** dans le chat (un son va dans la banque de sons, dossier `ajoutes`), **niveau de réflexion** Faible / Moyen / Élevé à droite du choix de l'IA (Claude : `--effort`).
- Chat : **une pilule « Modèle · Réflexion » comme dans Moodix** (Claude : Low → Max ; IA locale : On / Off ; connexions : Low / Medium / High). Dossier renommé `MCP RESOLVE`. README : installation en 5 minutes.
- Sortis de Git (gardés sur le PC) : `CLAUDE.md`, `plans/`, `TESTS.md`. Tests 28/28.

## 1.4.0 — 06/12/2026
- **Extension renommée « Monteur Moodix » (v2)**, aux couleurs et au logo de Moodix (menu Espace de travail › Intégrations de workflows › Monteur Moodix, après redémarrage de Resolve).
  - Chat : texte qui s'écrit en direct, questions à boutons (`[[choix: A | B]]`), vignettes cliquables pour tout chemin d'image / clip / son, carte de bruitages à écouter avec « Choisir », carte « Ta demande est prête ».
  - Onglet Suivi : la timeline en petit (pistes, marqueurs, tête de lecture cliquable), « Voir l'image », « Tous les plans » (une image par plan), propositions, sauvegardes, journal, état de Moodix.
  - Onglet Médias : dernières créations de Moodix et dossiers des projets, import dans Master en un clic.
  - Discussions gardées (`%APPDATA%\Monteur Resolve\discussions`, corbeille sans suppression), panneau épinglé au-dessus de Resolve, choix du modèle Claude dans « Qui répond ? ».
  - IA locale / connexions : outils Moodix en plus des outils Resolve (IA locale : lecture seule de Moodix). L'atelier des clips s'ouvre dans une fenêtre de l'extension.
- `resolve_voir` : une image fixe du montage (tête de lecture, a_seconde, ou secondes=[…] 24 max) → l'IA voit le montage. Pas un rendu. `resolve_tete` : lire / placer la tête de lecture. `resolve_suivi` rend aussi la bande du montage.
- 27 outils, tests 28/28. Testé sur la timeline « ZELDA — After Dark — Histoire » (suivi, images, avis de l'IA) ; chargement par Resolve lui-même à confirmer.

## 1.3.0 — 06/12/2026
- **Extension « Monteur » dans DaVinci Resolve** (`extension/`, Espace de travail › Intégrations de workflows › Monteur) : un chat dans Resolve, au choix Claude, l'IA locale de Moodix (DeepSeek, llama-server) ou une connexion de Moodix (OpenRouter, ChatGPT). Réglages comme Moodix (modèle, contexte, longueur, température, couches GPU). Installée par `extension/Installer.cmd` (lien dans ProgramData). Les 3 IA testées hors Resolve ; chargement réel dans Resolve à confirmer.
- `resolve_suivi` : panneau de suivi (Resolve, demande en cours, styles, dernières actions) + ressource `ui://resolve/suivi.html` (MCP Apps) pour l'afficher dans la conversation. Affichage dans l'appli Claude : pas sûr, à tester.
- Journal `monteur/journal.jsonl` : une ligne par action d'outil (Claude ou Extension).
- 25 outils, tests 28/28.

## 1.2.0 — 06/12/2026
- `resolve_styles` : les 3 styles de montage validés en recettes rejouables (`styles/guts.json`, `zelda.json`, `ectoplasma.json`) : lister, voir, grille sur un nouveau morceau (coupes recalées sur les basses mesurées), brouillon de plan.json (créneaux vides, il choisit ses clips), vérification d'un plan. Ne touche jamais à Resolve.
- Tests : `python tester_styles.py` (28/28, sans Resolve). 24 outils.

## 1.1.0 — 03/12/2026
- `resolve_bruitages` : bruitages libres (CC0) sur Freesound + Openverse, rien de généré ; WAV 48 kHz et crédits notés.
- `resolve_lire_montage` : relit une timeline retouchée à la main et réécrit le plan.json (ramps comprises).
- `resolve_flash` : flash de transition complet (5 aplats) en un appel.
- `resolve_sauvegarde` : copies .drt automatiques avant chaque modification, restauration sans rien supprimer.
- `resolve_kicks` : marqueurs sur les basses du morceau.
- `resolve_remplacer` : remplacer un plan par un autre clip en gardant place, durée, vitesse, effets et étalonnage.
- 23 outils.

## 1.0.0 — 02/12/2026
- Premier serveur : DaVinci Resolve Studio 21 complet sans l'écran (17 outils), `resolve_kit.py` (50/50 tests), `studio.py` (montage sur le beat depuis un plan.json), timeline modèle Film Look Creator 35 mm.
