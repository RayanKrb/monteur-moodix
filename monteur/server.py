"""Monteur — l'appli locale pour choisir un style de montage, la musique, le drop et SES clips (http://127.0.0.1:8791).

Elle ne touche jamais à Resolve : elle lit les dossiers de projet, fait écouter et voir, puis écrit le plan.json
(avec styles.py) et `demande.json`, que Claude lit pour monter avec le MCP Resolve.
    pythonw server.py --ouvrir
"""
import glob, hashlib, json, mimetypes, os, subprocess, sys, threading, time, urllib.parse, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
MCP = os.path.dirname(ICI)
sys.path.insert(0, MCP)
import styles as ST

PORT = 8791
URL = "http://127.0.0.1:%d/" % PORT
import reglages as RG
_R = RG.lire()
VIDEO = _R["dossier_videos"]
RACINES = [VIDEO] + list(_R["racines"])
SONOTHEQUES = list(_R["sonotheques"]) or ([_R["sons"]] if _R["sons"] else [])
CACHE = os.path.join(ICI, "_cache"); os.makedirs(CACHE, exist_ok=True)
POLICES = os.path.join(MCP, "extension", "fonts")
DEMANDE = os.path.join(ICI, "demande.json")
AUDIO, CLIP = (".mp3", ".wav", ".m4a", ".flac"), (".mp4", ".webm")      # pas les .mov (ProRes) : le navigateur ne les lit pas
# la vidéo finie de chaque style, pour la vignette qui joue (copie légère faite une fois dans _cache)
def _vitrines():                                             # chaque style porte sa vitrine (titre, genre, accroche, vidéo finie)
    return {i: (s.get("vitrine") or {}) for i, s in ST._tous().items()}
REFERENCES = {i: v.get("video_finie") for i, v in _vitrines().items() if v.get("video_finie")}
# ce que l'interface affiche : des mots simples, pas le jargon des recettes
VITRINE = {i: {k: v[k] for k in ("titre", "genre", "accroche", "musique", "energie") if k in v} for i, v in _vitrines().items() if v.get("titre")}
ROLES = {"accroche": "Accroche", "montee": "Montée", "trou": "Silence", "drop": "Drop", "frappe": "Coup", "triplet": "Rafale",
         "signature": "Symbole", "respiration": "Pause", "fin": "Fin", "histoire": "Histoire", "emotion": "Émotion",
         "grosse_basse": "Grosse basse", "tableau": "Tableau"}
_verrou = threading.Lock()


def permis(f, ext=None):
    f = os.path.abspath(f)
    return os.path.isfile(f) and any(f.lower().startswith(r.lower() + os.sep) for r in RACINES + [CACHE]) and (not ext or f.lower().endswith(ext))


def _ffmpeg(args):
    subprocess.run(["ffmpeg", "-v", "error", "-y"] + args, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def miniature(f):
    out = os.path.join(CACHE, hashlib.md5((f + str(os.path.getmtime(f))).encode()).hexdigest() + ".jpg")
    if not os.path.exists(out):
        _ffmpeg(["-ss", "1.2", "-i", f, "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "4", out])
    return out


def apercu(idstyle):
    """Copie légère (540 px, avec le son) de la vidéo finie du style ; faite une fois."""
    src = REFERENCES.get(idstyle); out = os.path.join(CACHE, "apercu_%s.mp4" % idstyle)
    if not src or not os.path.exists(src):
        return None
    if not os.path.exists(out):
        with _verrou:
            if not os.path.exists(out):
                tmp = out + ".tmp.mp4"
                _ffmpeg(["-i", src, "-vf", "scale=540:-2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
                         "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", tmp])
                os.replace(tmp, out)
    return out


def liste_styles():
    out = []
    for s in ST.lister():
        c = ST.style(s["id"])
        out.append({**s, **VITRINE.get(s["id"], {"titre": s["nom"], "genre": "", "accroche": s["en_une_phrase"], "musique": "", "energie": 3}),
                    "apercu": bool(REFERENCES.get(s["id"]) and os.path.exists(REFERENCES[s["id"]])),
                    "boucle": float(c["plan"].get("boucle") or 0), "habillage": c["habillage"], "interdits": c["interdits"], "clips_a_prevoir": c["clips_a_prevoir"],
                    "creneaux": [{"role": ROLES.get(x["role"], x["role"]), "s": x["s"], "ralenti": bool(x.get("ramp")),
                                  "flash": bool(x.get("flash")), "note": x["note"]} for x in c["creneaux"]]})
    ordre = ["guts", "zelda", "ectoplasma"]
    return sorted(out, key=lambda s: ordre.index(s["id"]) if s["id"] in ordre else 99)


def _fichiers(d, ext, profond=False):
    motif = os.path.join(d, "**", "*") if profond else os.path.join(d, "*")
    return sorted(f for f in glob.glob(motif, recursive=profond) if f.lower().endswith(ext) and "bruitage" not in f.lower() and os.path.isfile(f))


def liste_projets():
    out = []
    for d in sorted(glob.glob(os.path.join(VIDEO, "*", "PROJETS", "*"))):
        clips = _fichiers(os.path.join(d, "CLIPS"), CLIP)
        if os.path.isdir(d) and clips:
            out.append({"dossier": d, "nom": os.path.basename(d), "univers": os.path.basename(os.path.dirname(os.path.dirname(d))),
                        "clips": len(clips), "sons": len(_fichiers(os.path.join(d, "SONS"), AUDIO)), "affiche": clips[0],
                        "modifie": max(os.path.getmtime(c) for c in clips)})
    return sorted(out, key=lambda p: -p["modifie"])


def projet(d):
    if not any(os.path.abspath(d).lower().startswith(r.lower() + os.sep) for r in RACINES):
        raise ValueError("dossier hors du studio")
    nom = lambda f: os.path.splitext(os.path.basename(f))[0]
    biblio = []
    for s in SONOTHEQUES:
        biblio += [{"fichier": f, "nom": nom(f), "ou": os.path.basename(os.path.dirname(f))} for f in _fichiers(s, AUDIO, True)]
    return {"dossier": d, "nom": os.path.basename(d),
            "clips": [{"fichier": f, "nom": nom(f).replace("PRISE_", "").replace("_", " ")} for f in _fichiers(os.path.join(d, "CLIPS"), CLIP)],
            "sons": [{"fichier": f, "nom": nom(f), "ou": "ce projet"} for f in _fichiers(os.path.join(d, "SONS"), AUDIO)],
            "bibliotheque": biblio}


def analyse(son):
    with _verrou:                                         # librosa : un morceau à la fois
        a = ST._analyse(son)
    b = a["basses"]; pas = max(1, len(a["energie_voix_par_seconde"]))
    e = [x[1] for x in a["energie_voix_par_seconde"]]
    # idées de drop : là où l'énergie monte d'un coup (moyenne des 4 s après moins les 4 s avant), recalé sur une basse
    sauts = sorted(((sum(e[i:i + 4]) - sum(e[i - 4:i])) / 4, i) for i in range(8, pas - 8))[::-1]
    idees = []
    for saut, i in sauts:
        t = min((x[0] for x in b), key=lambda x: abs(x - i), default=i)
        if saut > 0.15 and all(abs(t - j) > 12 for j in idees):
            idees.append(t)
        if len(idees) == 4:
            break
    return {"duree": a["duree"], "tempo": a["tempo_estime"], "basses": b, "energie": e, "idees_drop": sorted(idees),
            "passages_chantes": a.get("passages_chantes_forts", [])}


def envoyer(d):
    s = ST.style(d["style"]); nom = d["timeline"].strip()
    if not nom:
        raise ValueError("donne un nom au montage")
    base = os.path.join(ST.PLANS, "".join(c if c.isalnum() or c in "-_" else "_" for c in nom).strip("_"))
    cible, n = base + ".json", 1
    while os.path.exists(cible):
        n += 1; cible = "%s_%d.json" % (base, n)
    r = ST.preparer(s["id"], d["son"], float(d["drop"]), nom, d["dossier"], chutier=nom, fichier=cible, clips=d["plans"])
    v = ST.verifier(cible)
    demande = {"quand": time.strftime("%d/%m/%Y %H:%M"), "style": s["id"], "timeline": nom, "plan": cible, "dossier": d["dossier"],
               "son": d["son"], "drop": float(d["drop"]), "creneaux": r["creneaux"],
               "creneaux_vides": sum(1 for p in d["plans"] if not (p and p.get("clip"))), "verification": v,
               "pour_claude": "L'utilisateur a choisi style, musique, drop et clips dans l'appli Monteur. Lire le plan, resolve_sauvegarde, "
                              "puis studio monter → effets → look → boucle. Aucun rendu. Habillage du style : une question par décision."}
    json.dump(demande, open(DEMANDE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return demande


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(b)

    def _fichier(self, f, cache=True):
        taille = os.path.getsize(f); debut, fin = 0, taille - 1
        r = self.headers.get("Range")
        if r and r.startswith("bytes="):
            a, _, b = r[6:].partition("-")
            debut = int(a) if a else 0; fin = min(int(b), taille - 1) if b else taille - 1
            self.send_response(206); self.send_header("Content-Range", "bytes %d-%d/%d" % (debut, fin, taille))
        else:
            self.send_response(200)
        typ = mimetypes.guess_type(f)[0] or "application/octet-stream"
        self.send_header("Content-Type", typ + ("; charset=utf-8" if typ.startswith("text/") else ""))
        self.send_header("Accept-Ranges", "bytes"); self.send_header("Content-Length", str(fin - debut + 1))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store"); self.end_headers()
        with open(f, "rb") as h:
            h.seek(debut); reste = fin - debut + 1
            while reste > 0:
                bloc = h.read(min(1 << 20, reste))
                if not bloc:
                    break
                self.wfile.write(bloc); reste -= len(bloc)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            if u.path == "/":
                return self._fichier(os.path.join(ICI, "index.html"), cache=False)
            if u.path.startswith("/fonts/"):
                f = os.path.join(POLICES, os.path.basename(u.path))
                return self._fichier(f) if os.path.isfile(f) else self._json({"erreur": "introuvable"}, 404)
            if u.path == "/api/styles":
                return self._json(liste_styles())
            if u.path == "/api/projets":
                return self._json(liste_projets())
            if u.path == "/api/projet":
                return self._json(projet(q["d"]))
            if u.path == "/api/analyse" and permis(q["son"], AUDIO):
                return self._json(analyse(q["son"]))
            if u.path == "/api/grille" and permis(q["son"], AUDIO):
                return self._json(ST.grille(q["style"], q["son"], float(q["drop"])))
            if u.path == "/media" and permis(q["f"], AUDIO + CLIP):
                return self._fichier(os.path.abspath(q["f"]))
            if u.path == "/vignette" and permis(q["f"], CLIP):
                return self._fichier(miniature(os.path.abspath(q["f"])))
            if u.path == "/apercu":
                f = apercu(q["style"])
                return self._fichier(f) if f else self._json({"erreur": "pas de vidéo de référence"}, 404)
            self._json({"erreur": "introuvable"}, 404)
        except (ConnectionError, BrokenPipeError):
            pass
        except Exception as ex:
            try:
                self._json({"erreur": str(ex)}, 400)
            except Exception:
                pass

    def do_POST(self):
        try:
            d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
            if self.path == "/api/envoyer":
                return self._json(envoyer(d))
            self._json({"erreur": "introuvable"}, 404)
        except Exception as ex:
            self._json({"erreur": str(ex)}, 400)


def main():
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    except OSError:                                       # déjà lancée : on ouvre juste la page
        if "--ouvrir" in sys.argv:
            webbrowser.open(URL)
        return
    if "--ouvrir" in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(URL)).start()
    threading.Thread(target=lambda: [apercu(i) for i in REFERENCES], daemon=True).start()
    srv.serve_forever()


if __name__ == "__main__":
    main()
