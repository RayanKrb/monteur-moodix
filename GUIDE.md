# MCP Resolve — guide pour l'IA (à lire avant tout montage)

But : faire le montage dans DaVinci Resolve Studio PAR SCRIPT, sans prendre le contrôle de l'écran.
Les règles propres à la personne (ses goûts, ses dossiers) ne sont pas ici : elles sont dans `perso/REGLES.md`
si ce fichier existe, et dans les fichiers listés par `perso/reglages.json` (clé `regles`). Les lire d'abord.

## Les deux couches
- **Le cœur** (ce dépôt) : le serveur MCP, la librairie, le plugin, un style d'exemple. Rien de personnel.
- **`perso/`** (jamais sur Git) : `reglages.json` (dossiers de travail, des vidéos, des sons, des bruitages, de Moodix,
  projet Resolve par défaut), `styles/*.json` (ses styles de montage, qui passent devant ceux du cœur), `REGLES.md`.
  Le plugin les règle dans Réglages › Mes dossiers. Sans dossier `perso/`, tout marche avec des valeurs par défaut.

## Méthode
1. `resolve_etat` puis `resolve_lire_montage` pour voir où on en est. `resolve_sauvegarde` avant toute modification
   (faite aussi automatiquement). Ne jamais remonter par-dessus des retouches faites à la main.
2. Nouveau montage : ouvrir le panneau `resolve_monteur` (projets Moodix, clips, style, « Monter ») ; sinon `resolve_styles` (lister) → la personne choisit → `grille` (style, morceau, drop) → `preparer`
   → `verifier` → `studio` monter / effets / look. Les clips, c'est elle qui les choisit : ne pas choisir à sa place.
3. Poser les clips ORIGINAUX entiers (poignées), une timeline par montage.
4. Pas de rendu ni d'export sans demande. Pour regarder : `resolve_voir` (image fixe, ce n'est pas un rendu).
5. Bruitages : `resolve_bruitages` `chercher` → montrer 3 à 5 choix → elle choisit → `poser`. CC0 par défaut, requête
   en anglais. Ne jamais afficher ni demander la clé Freesound (variable `FREESOUND_API_KEY` ou `~/.freesound_key`).
6. Ne jamais relancer Resolve soi-même : un Resolve lancé par un script n'accepte plus les scripts. Demander à la
   personne de le fermer et de le rouvrir.
7. Tout effet = nœud Fusion visible et nommé en clair (POUSSEE_LENTE, FLASH_LUMIERE, GLOW, NETTETE…).

## `studio.py` (montage complet depuis un plan.json)
```
python studio.py son      <morceau.mp3> [--debut S]    analyse du morceau (sections, voix, basses, refrains)
python studio.py planche  <dossier CLIPS>              planche numérotée des clips
python studio.py monter   <plan.json>                  timeline depuis le modèle (Film Look Creator inclus)
python studio.py effets   <plan.json>                  poussée lente, flashs, glow
python studio.py look     <plan.json>                  LUT par plan + filigrane
python studio.py exporter <plan.json> [--4k]           export final (seulement si demandé)
```
Tous les temps d'un plan = secondes DANS LE MORCEAU. `morceaux` = [[fin, vitesse %], …] : deux morceaux = speed ramp.
`projet_resolve` vide = le projet ouvert.

## Pièges connus de l'API Resolve 21
- `SetSpeed` garde la durée du plan : poser la durée pleine, puis SetSpeed.
- Les ResolveFX (Film Look Creator…) ne se posent pas par API : `looks/MODELE_timeline_FilmLook35mm.drt` (timeline
  vide dont le nœud Timeline porte le FLC) est importé par `monter`. Le modèle peut arriver avec le nœud débranché :
  vérifier avec une image fixe, sinon demander de tirer les 2 fils (page Étalonnage, mode « Timeline »).
- NE JAMAIS `ApplyGradeFromDRX` / `ResetAllGrades` sur le nœud Timeline : Resolve plante.
- Film Look Creator posé par plan = rouges délavés ; sur le nœud Timeline = bon rendu. Pas de grain en double.
- Effets Fusion : `comp.Save` + `ImportFusionComp`, sinon le rendu les ignore. Retirer les anciennes compositions.
- Les ResolveFX ignorent leur animation dans Fusion : pour un effet animé, outil Fusion natif.
- Plan ralenti : la composition Fusion compte en images du clip source (courbes à ré-échantillonner).
- `InsertTitleIntoTimeline` / `InsertGeneratorIntoTimeline` coupent et poussent V1 : interdits. Textes : calque
  transparent (`resolve_texte`) ; aplats : `resolve_aplat` / `resolve_flash`.
- Calque ProRes 4444 : l'alpha doit exister dès la source ffmpeg (`format=rgba`), sinon fond noir.
- Resolve ignore les nœuds Fusion posés sur un clip composé.
- La page Fusion montre le plan de la piste la plus haute : pour voir les nœuds d'un plan de V1, cliquer ce plan.
- Export de timeline : Resolve n'écrase pas un fichier existant (le kit le supprime avant).
- L'image fixe passe par la page Étalonnage ; `resolve_voir` revient ensuite sur la page d'avant.
- Supprimer une timeline ou un projet : par NOM EXACT, jamais en masse.
- Si un outil de génération d'images partage la carte graphique avec Resolve : une génération à la fois.

## Le plugin « Monteur Moodix » (`extension/`)
Panneau dans Resolve (Espace de travail › Intégrations de workflows) : chat avec Claude (`claude -p`), une IA locale ou
une connexion compatible OpenAI ; onglets Suivi, Médias, Styles ; dictée. Chaque action d'outil est notée dans
`monteur/journal.jsonl` ; `resolve_suivi` rend l'état. Dans le chat du plugin : `[[choix: A | B]]` devient des boutons,
un chemin complet d'image / clip / son devient une vignette.

## Styles
Un style = un fichier JSON (créneaux, effets, étapes, `vitrine` pour l'affichage) dans `perso/styles/` (ou `styles/`
pour un style partagé). `styles/base.json` est l'exemple ; il s'efface dès qu'il y en a d'autres. Tests : `python tester_styles.py`.
