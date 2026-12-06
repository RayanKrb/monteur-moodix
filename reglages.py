"""reglages.py — les deux couches du MCP.

Le CŒUR (ce dépôt) ne contient rien de personnel. Tout ce qui est propre à une personne vit dans le dossier `perso/`,
à côté de ce fichier, qui n'est jamais envoyé sur Git :

    perso/reglages.json   ses dossiers (travail, vidéos, sons, bruitages, Moodix)
    perso/styles/*.json   ses styles de montage (lus avant ceux de styles/)
    perso/REGLES.md       ses règles de montage (facultatif)

Sans dossier perso, tout marche avec les valeurs par défaut ci-dessous. Le plugin (extension/) lit et écrit le même fichier.
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
PERSO = os.path.join(HERE, "perso")
FICHIER = os.path.join(PERSO, "reglages.json")
MAISON = os.path.expanduser("~")

DEFAUT = {
    "dossier_travail": MAISON,                                   # où l'IA du plugin travaille (ses règles AGENTS.md / CLAUDE.md y sont lues)
    "dossier_videos": os.path.join(MAISON, "Videos"),            # le dossier qui range les projets (IMAGES, CLIPS, SONS, EXPORT)
    "racines": [],                                               # dossiers en plus que le plugin a le droit de montrer
    "sons": "",                                                  # banque de musiques (facultatif)
    "sonotheques": [],                                           # dossiers de musiques proposés dans l'atelier
    "bruitages": os.path.join(MAISON, "Music", "bruitages"),     # où ranger les bruitages téléchargés
    "moodix": "",                                                # dossier de l'appli Moodix (facultatif : IA locale, dictée, créations)
    "regles": [],
    "projet_resolve": "",                                        # projet Resolve par défaut des nouveaux montages (vide = le projet ouvert)                                                # fichiers de règles à lire avant un montage
}


def lire():
    r = dict(DEFAUT)
    try:
        r.update({k: v for k, v in json.load(open(FICHIER, encoding="utf-8")).items() if k in DEFAUT and v not in (None, "")})
    except Exception:
        pass
    return r


def ecrire(nouveau):
    r = lire(); r.update({k: v for k, v in (nouveau or {}).items() if k in DEFAUT})
    os.makedirs(PERSO, exist_ok=True)
    json.dump(r, open(FICHIER, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return r


def dossiers_styles():
    """Les styles perso d'abord, puis ceux du cœur (un style perso du même nom gagne)."""
    return [d for d in (os.path.join(HERE, "styles"), os.path.join(PERSO, "styles")) if os.path.isdir(d)]


def regles():
    """Le fichier de règles à lire avant un montage : celles de la personne si elles existent, sinon le guide du cœur."""
    for f in (os.path.join(PERSO, "REGLES.md"), os.path.join(HERE, "CLAUDE.md"), os.path.join(HERE, "GUIDE.md")):
        if os.path.exists(f):
            return f
    return None
