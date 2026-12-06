"""bruitages.py — trouver et télécharger des bruitages GRATUITS et libres (CC0), sans rien générer.

Sources :
  - Freesound (freesound.org, plus de 600 000 sons) : il faut une clé API gratuite (freesound.org/apiv2/apply).
    La clé est lue dans la variable d'environnement FREESOUND_API_KEY, sinon dans le fichier %USERPROFILE%\\.freesound_key
    (une seule ligne). Elle n'est jamais écrite ailleurs ni affichée.
  - Openverse (openverse.org, sons de Wikimedia, Freesound, Jamendo…) : sans clé.
Par défaut on ne garde que les sons CC0 (domaine public : vidéos monétisées OK, pas de crédit obligatoire).
On télécharge l'aperçu HQ (mp3 ~128-192 kb/s, suffisant pour un bruitage sous la musique), converti en WAV 48 kHz.

Utilisation en ligne de commande (tests) :
  python bruitages.py chercher "thunder strike" [--duree-max 6] [--sources freesound,openverse]
  python bruitages.py telecharger freesound 12345 [--nom tonnerre] [--dossier ...]
"""
import json, os, re, shutil, subprocess, sys, urllib.error, urllib.parse, urllib.request

UA = "MonteurIA-bruitages/1.0 (outil local de montage)"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reglages as RG
DOSSIER_DEFAUT = RG.lire()["bruitages"]
FS = "https://freesound.org/apiv2"
OV = "https://api.openverse.org/v1"


def _cle():
    k = os.environ.get("FREESOUND_API_KEY", "").strip()
    if not k:
        f = os.path.join(os.path.expanduser("~"), ".freesound_key")
        if os.path.exists(f):
            k = open(f, encoding="utf-8").read().strip()
    return k or None


def _get(url, params=None, timeout=25, cle=None):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    h = {"User-Agent": UA, "Accept": "application/json"}
    if cle:
        h["Authorization"] = "Token " + cle          # la clé passe en en-tête, jamais dans l'adresse
    try:
        req = urllib.request.Request(url, headers=h)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.URLError as e:
        # magasin de certificats de Python périmé pour freesound.org : curl.exe de Windows (vérif TLS gardée)
        if "CERTIFICATE" not in str(e).upper():
            raise
        cmd = ["curl.exe", "-sSfL", "--max-time", str(timeout), "-H", "Accept: application/json", "-A", UA]
        if cle:
            cmd += ["-H", "@-"]                           # en-tête lu sur stdin : la clé n'apparaît pas dans la ligne de commande
        out = subprocess.run(cmd + [url], input=("Authorization: Token " + cle) if cle else None,
                             capture_output=True, text=True, encoding="utf-8", check=True).stdout
        return json.loads(out)


def _telecharger_url(url, chemin, timeout=60):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as r, open(chemin, "wb") as f:
            shutil.copyfileobj(r, f)
    except urllib.error.URLError as e:
        # le magasin de certificats de Python est parfois périmé (cdn.freesound.org) :
        # curl.exe de Windows vérifie avec le magasin de Windows, toujours à jour (vérification gardée)
        if "CERTIFICATE" not in str(e).upper():
            raise
        subprocess.run(["curl.exe", "-sSfL", "-A", UA, "--max-time", str(timeout), "-o", chemin, url], check=True)
    return chemin


# ───────────── recherche ─────────────
def _licence(url):
    """« http://creativecommons.org/publicdomain/zero/1.0/ » → « cc0 1.0 », « …/licenses/by/4.0/ » → « by 4.0 »."""
    if not url:
        return ""
    parts = [x for x in url.split("/") if x]
    return ("cc0 " + parts[-1]) if "zero" in parts else " ".join(parts[-2:])


def _freesound(requete, duree_max, nombre, cc0):
    cle = _cle()
    if not cle:
        return [], "Freesound : pas de clé (FREESOUND_API_KEY ou %USERPROFILE%\\.freesound_key)"
    filtres = []
    if cc0:
        filtres.append('license:"Creative Commons 0"')
    if duree_max:
        filtres.append(f"duration:[0 TO {float(duree_max)}]")
    p = {"query": requete, "page_size": int(nombre), "sort": "score",
         "fields": "id,name,duration,license,username,tags,previews,avg_rating,num_downloads"}
    if filtres:
        p["filter"] = " ".join(filtres)
    try:
        d = _get(f"{FS}/search/text/", p, cle=cle)
    except Exception as e:
        return [], f"Freesound : {type(e).__name__} {e}"
    out = []
    for s in d.get("results", []):
        out.append({"source": "freesound", "id": str(s["id"]), "nom": s.get("name"), "duree_s": round(s.get("duration") or 0, 2),
                    "licence": _licence(s.get("license")),
                    "auteur": s.get("username"), "telechargements": s.get("num_downloads"),
                    "note": round(s.get("avg_rating") or 0, 1), "tags": (s.get("tags") or [])[:6],
                    "ecouter": (s.get("previews") or {}).get("preview-hq-mp3"),
                    "page": f"https://freesound.org/s/{s['id']}/"})
    return out, None


def _openverse(requete, duree_max, nombre, cc0):
    # Openverse ne filtre la durée que par grandes tranches : on prend plus de résultats et on trie nous-mêmes
    p = {"q": requete, "page_size": 20 if duree_max else min(int(nombre), 20)}   # sans clé : 20 max par page
    if cc0:
        p["license"] = "cc0"
    else:
        p["license_type"] = "commercial"
    try:
        d = _get(f"{OV}/audio/", p)
    except Exception as e:
        return [], f"Openverse : {type(e).__name__} {e}"
    sons = d.get("results", [])
    if duree_max:
        courts = [s for s in sons if 0 < (s.get("duration") or 0) / 1000.0 <= float(duree_max)]
        # rien d'assez court : les plus courts quand même (on coupe dans Resolve)
        sons = courts or sorted(sons, key=lambda s: s.get("duration") or 1e9)
    out = []
    for s in sons[:int(nombre)]:
        dur = (s.get("duration") or 0) / 1000.0
        out.append({"source": "openverse", "id": s["id"], "nom": s.get("title"), "duree_s": round(dur, 2),
                    "licence": f"{s.get('license', '')} {s.get('license_version', '') or ''}".strip(),
                    "auteur": s.get("creator"), "origine": s.get("source"), "ecouter": s.get("url"),
                    "page": s.get("foreign_landing_url")})
    return out, None


def chercher(requete, sources=("freesound", "openverse"), duree_max=None, nombre=8, cc0=True):
    """Cherche un bruitage (requête en ANGLAIS : « thunder strike », « sword unsheathe »…).
    Rend {resultats: [...], remarques: [...]}, Freesound d'abord (meilleure qualité de tri)."""
    if isinstance(sources, str):
        sources = [x.strip() for x in sources.split(",") if x.strip()]
    res, notes = [], []
    if "freesound" in sources:
        r, n = _freesound(requete, duree_max, nombre, cc0); res += r
        if n: notes.append(n)
    if "openverse" in sources:
        r, n = _openverse(requete, duree_max, nombre, cc0); res += r
        if n: notes.append(n)
    return {"resultats": res, "remarques": notes}


# ───────────── téléchargement ─────────────
def _nom_fichier(nom):
    nom = re.sub(r"[^\w\-]+", "_", nom, flags=re.UNICODE).strip("_")
    return (nom or "bruitage")[:60]


def _credit(dossier, ligne):
    with open(os.path.join(dossier, "00_CREDITS.txt"), "a", encoding="utf-8") as f:
        f.write(ligne + "\n")


def telecharger(source, id_son, nom=None, dossier=None):
    """Télécharge le son choisi en WAV 48 kHz dans `dossier` (défaut : le dossier des bruitages des réglages).
    Note la source, l'auteur et la licence dans 00_CREDITS.txt. Rend le chemin, la durée et le crédit."""
    dossier = dossier or DOSSIER_DEFAUT
    os.makedirs(dossier, exist_ok=True)
    if source == "freesound":
        cle = _cle()
        if not cle:
            raise RuntimeError("Freesound : pas de clé (FREESOUND_API_KEY ou %USERPROFILE%\\.freesound_key)")
        s = _get(f"{FS}/sounds/{id_son}/", {"fields": "id,name,license,username,previews,duration"}, cle=cle)
        url = s["previews"].get("preview-hq-mp3") or s["previews"].get("preview-hq-ogg")
        titre, auteur, lic, page = s.get("name"), s.get("username"), s.get("license"), f"https://freesound.org/s/{id_son}/"
    elif source == "openverse":
        s = _get(f"{OV}/audio/{id_son}/")
        url = s.get("url")
        titre, auteur = s.get("title"), s.get("creator")
        lic, page = f"{s.get('license')} {s.get('license_version') or ''}".strip(), s.get("foreign_landing_url")
    else:
        raise ValueError("source = freesound ou openverse")
    if not url:
        raise RuntimeError("pas de fichier audio pour ce son")
    base = _nom_fichier(nom or f"{source}_{id_son}_{titre}")
    brut = os.path.join(dossier, base + "_brut" + os.path.splitext(urllib.parse.urlparse(url).path)[1][:5])
    _telecharger_url(url, brut)
    wav = os.path.join(dossier, base + ".wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", brut, "-ar", "48000", "-ac", "2", wav], check=True)
    os.remove(brut)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", wav],
                               capture_output=True, text=True).stdout.strip() or 0)
    credit = f"{os.path.basename(wav)} — « {titre} » par {auteur} — {lic} — {page}"
    _credit(dossier, credit)
    return {"chemin": wav, "duree_s": round(dur, 2), "credit": credit}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("chercher"); c.add_argument("requete"); c.add_argument("--duree-max", type=float)
    c.add_argument("--sources", default="freesound,openverse"); c.add_argument("--nombre", type=int, default=8)
    c.add_argument("--tout", action="store_true", help="pas seulement CC0")
    t = sp.add_parser("telecharger"); t.add_argument("source"); t.add_argument("id")
    t.add_argument("--nom"); t.add_argument("--dossier")
    a = ap.parse_args()
    if a.cmd == "chercher":
        r = chercher(a.requete, a.sources, a.duree_max, a.nombre, not a.tout)
    else:
        r = telecharger(a.source, a.id, a.nom, a.dossier)
    print(json.dumps(r, ensure_ascii=False, indent=1))
