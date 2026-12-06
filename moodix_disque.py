"""moodix_disque.py — les projets de Moodix lus sur le disque (Moodix n'a pas besoin de tourner).

Moodix range ses projets dans data/projects.json et chaque conversation (une « vidéo ») dans
history/<id>/conversation.json ; les créations sont dans output/. On relie chaque fichier à sa conversation
par les résultats d'outils de la conversation (champ "outputs"). Même logique que le plugin (extension/moteur.js).
"""
import base64, hashlib, json, os, subprocess

import reglages as RG

HERE = os.path.dirname(os.path.abspath(__file__))
VIGNETTES = os.path.join(HERE, "monteur", "_cache", "vignettes")
IMG, VID, SON = {".png", ".jpg", ".jpeg", ".webp"}, {".mp4", ".webm", ".mov"}, {".wav", ".mp3", ".flac", ".ogg", ".m4a"}
_memo = {}


def genre(f):
    e = os.path.splitext(f)[1].lower()
    return "image" if e in IMG else "clip" if e in VID else "son" if e in SON else None


def dossier():
    d = RG.lire().get("moodix") or ""
    return d if d and os.path.isdir(d) else ""


def _lire(f, defaut):
    try:
        return json.load(open(f, encoding="utf-8"))
    except Exception:
        return defaut


def _conversation(f, racine):
    m = os.path.getmtime(f)
    if f in _memo and _memo[f][0] == m:
        return _memo[f][1]
    c = _lire(f, None)
    if not c:
        return None
    vus, fichiers = set(), []
    for msg in c.get("messages") or []:
        t = msg.get("content")
        if msg.get("role") != "tool" or not isinstance(t, str) or '"outputs"' not in t:
            continue
        try:
            r = json.loads(t)
        except Exception:
            continue
        for o in r.get("outputs") or []:
            if not isinstance(o, dict) or not o.get("filename"):
                continue
            ch = os.path.join(racine, "output", o.get("subfolder") or "", o["filename"])
            g = genre(ch)
            if not g or ch in vus or not os.path.exists(ch):
                continue
            vus.add(ch)
            fichiers.append({"chemin": ch, "nom": o["filename"], "genre": g, "date": os.path.getmtime(ch)})
    v = {"id": c.get("id") or os.path.basename(os.path.dirname(f)), "projet": c.get("projectId") or "inbox",
         "titre": c.get("title") or "Sans titre", "date": m, "fichiers": fichiers}
    _memo[f] = (m, v)
    return v


def projets():
    """[{id, nom, conversations:[{id, titre, date, fichiers}]}], les plus récentes d'abord ; sans les projets vides."""
    racine = dossier()
    if not racine:
        return []
    par, hist = {}, os.path.join(racine, "history")
    for e in os.listdir(hist) if os.path.isdir(hist) else []:
        f = os.path.join(hist, e, "conversation.json")
        if e.startswith(".") or not os.path.exists(f):
            continue
        v = _conversation(f, racine)
        if v and v["fichiers"]:
            par.setdefault(v["projet"], []).append(v)
    out = []
    for p in _lire(os.path.join(racine, "data", "projects.json"), []):
        conv = sorted(par.get(p.get("id"), []), key=lambda c: -c["date"])
        if conv and "corbeille" not in (p.get("name") or "").lower():
            out.append({"id": p["id"], "nom": p.get("name") or "Projet", "conversations": conv})
    return out


def resume():
    """Les projets et leurs vidéos, sans la liste des fichiers (léger)."""
    return [{"id": p["id"], "nom": p["nom"], "conversations": [
        {"id": c["id"], "titre": c["titre"], "clips": sum(f["genre"] == "clip" for f in c["fichiers"]),
         "images": sum(f["genre"] == "image" for f in c["fichiers"])} for c in p["conversations"]]} for p in projets()]


def fichiers(projet, conversation=None, quoi=None):
    p = next((x for x in projets() if x["id"] == projet or x["nom"] == projet), None)
    if not p:
        return []
    out = [f for c in p["conversations"] if not conversation or c["id"] == conversation or c["titre"] == conversation
           for f in c["fichiers"] if not quoi or f["genre"] == quoi]
    return sorted(out, key=lambda f: -f["date"])[:120]


def vignette(chemin, largeur=220):
    """Petite image JPEG en data URL (ffmpeg, gardée en cache) ; None si impossible."""
    if not chemin or not os.path.exists(chemin) or genre(chemin) not in ("image", "clip"):
        return None
    cle = hashlib.md5(f"{chemin}{os.path.getmtime(chemin)}{largeur}".encode()).hexdigest()
    f = os.path.join(VIGNETTES, f"c{cle}.jpg")
    if not os.path.exists(f):
        os.makedirs(VIGNETTES, exist_ok=True)
        avant = ["-ss", "1"] if genre(chemin) == "clip" else []
        subprocess.run(["ffmpeg", "-v", "error", "-y", *avant, "-i", chemin, "-frames:v", "1", "-vf", f"scale={largeur}:-2",
                        "-q:v", "6", f], capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if not os.path.exists(f):
        return None
    return "data:image/jpeg;base64," + base64.b64encode(open(f, "rb").read()).decode()
