"""mcp_resolve.py — MCP Resolve (serveur MCP « resolve ») : DaVinci Resolve Studio 21 complet pour Claude, sans prendre l'écran.

Protocole MCP stdio (JSON-RPC 2.0), écrit sans dépendance. Branché dans Claude Code par :
    claude mcp add resolve --scope user -- python "<dossier du MCP>/mcp_resolve.py"
Tous les outils s'appuient sur resolve_kit.py et studio.py (testés : TESTS.md). Mode d'emploi : CLAUDE.md.
"""
import contextlib, io, json, os, sys, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.chdir(HERE)
# canal JSON-RPC en UTF-8 (sous Windows le défaut est cp1252 → accents cassés) ; tout print des outils va ailleurs
_out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="\n")
_in = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8")
sys.stdout = sys.stderr
import resolve_kit as K
import studio as S
import bruitages as B
import ameliorations as A
import styles as ST
import reglages as RG
import moodix_disque as MD

VERSION = "1.6.0"
WORK = os.path.join(HERE, "_mcp_work"); os.makedirs(WORK, exist_ok=True)


# ───────────────────────── aides ─────────────────────────
def _ctx():
    r = K.resolve(); p = r.GetProjectManager().GetCurrentProject()
    if not p:
        raise RuntimeError("aucun projet ouvert dans Resolve (outil resolve_projet action=ouvrir)")
    return r, p

def _tl(p, nom=None):
    if nom:
        t = K.timeline(p, nom)
        if not t:
            raise RuntimeError(f"timeline « {nom} » introuvable ; existantes : {list(K.timelines(p))}")
        return t
    t = p.GetCurrentTimeline()
    if not t:
        raise RuntimeError("aucune timeline ouverte")
    return t

def _items(p, a):
    """Sélection de plans : timeline, piste (1), type (video/audio), index (0, -1…) ou liste d'index, ou tous=true."""
    t = _tl(p, a.get("timeline")); kind = a.get("type", "video")
    its = K.plans(t, int(a.get("piste", 1)), kind)
    if a.get("tous"):
        return t, its
    idx = a.get("index", 0)
    idx = idx if isinstance(idx, list) else [idx]
    return t, [its[int(i)] for i in idx]

def _desc_item(t, it, fps=24):
    s0 = t.GetStartFrame()
    d = {"nom": it.GetName(), "debut_s": round((it.GetStart() - s0) / fps, 3), "duree_s": round(it.GetDuration() / fps, 3),
         "source_debut_s": round(it.GetSourceStartFrame() / fps, 3)}
    try:
        sp = it.GetSpeed(); d["vitesse"] = sp.get("Percentage") if sp else None
        d["fusion"] = it.GetFusionCompNameList(); d["couleur"] = it.GetClipColor()
    except Exception:
        pass
    return d

def _fps(p):
    try:
        return float(p.GetSetting("timelineFrameRate") or 24)
    except Exception:
        return 24.0


# ───────────────────────── outils ─────────────────────────
def resolve_etat(a):
    r = K.resolve(); p = r.GetProjectManager().GetCurrentProject(); t = p.GetCurrentTimeline() if p else None
    return {"version": r.GetVersionString(), "studio": r.IsStudio(), "page": r.GetCurrentPage(),
            "projet": p.GetName() if p else None, "timeline": t.GetName() if t else None,
            "timelines": list(K.timelines(p)) if p else [],
            "look_timeline": K.look_timeline(t) if t else None,
            "reglages": {k: p.GetSetting(k) for k in ("timelineResolutionWidth", "timelineResolutionHeight", "timelineFrameRate")} if p else None}

def resolve_projet(a):
    act = a.get("action", "lister"); nom = a.get("nom")
    if act == "lister":
        return K.lister_projets()
    if act in ("ouvrir", "creer"):
        r, p = K.connecter(nom, creer=(act == "creer")); return {"ouvert": p.GetName()}
    if act == "sauver":
        K.sauver(); return "sauvé"
    if act == "format_vertical":
        r, p = _ctx(); return K.format_vertical(p, int(a.get("fps", 24)), int(a.get("w", 1080)), int(a.get("h", 1920)))
    if act == "reglages":
        r, p = _ctx(); return K.reglages_projet(p, **a.get("valeurs", {}))
    if act == "exporter_drp":
        r, p = _ctx(); return K.exporter_projet(nom or p.GetName(), a["chemin"])
    if act == "page":
        return K.page(a["page"])
    raise ValueError(f"action inconnue : {act}")

def resolve_medias(a):
    r, p = _ctx(); act = a.get("action", "lister")
    if act == "importer":
        have = K.importer(p, a["chemins"]); return {"master": len(have)}
    if act == "lister":
        _, root = K.master(p)
        return [{"nom": c.GetName(), "chemin": c.GetClipProperty("File Path"), "resolution": c.GetClipProperty("Resolution"),
                 "duree": c.GetClipProperty("Duration")} for c in root.GetClipList()]
    if act == "infos":
        m = K.media(p, a["media"]); return K.infos_media(m) if m else None
    raise ValueError(act)

def resolve_timeline(a):
    r, p = _ctx(); act = a.get("action", "contenu"); nom = a.get("nom")
    if act == "lister":
        return list(K.timelines(p))
    if act == "ouvrir":
        return bool(K.timeline(p, nom))
    if act == "creer":
        t = K.timeline_depuis_modele(p, nom) if a.get("film_look", True) else K.timeline_vide(p, nom)
        return {"creee": t.GetName(), "look_timeline": K.look_timeline(t)}
    if act == "dupliquer":
        return bool(K.dupliquer_timeline(_tl(p, a.get("timeline")), nom))
    if act == "supprimer":
        return K.supprimer_timeline(p, nom)                 # un nom exact, jamais en masse
    if act == "exporter":
        return K.exporter_timeline(_tl(p, a.get("timeline")), a["chemin"], a.get("format", "drt"))
    if act == "importer":
        return bool(K.importer_timeline(p, a["chemin"], nom))
    if act == "marqueur":
        t = _tl(p, a.get("timeline")); return K.marqueur(t, float(a["seconde"]), a.get("couleur", "Red"), a.get("texte", ""), a.get("note", ""), _fps(p))
    if act == "pistes":
        t = _tl(p, a.get("timeline")); K.assurer_pistes(t, int(a.get("nombre", 3)), a.get("type", "video")); return K.pistes(t, a.get("type", "video"))
    if act == "contenu":
        t = _tl(p, a.get("timeline")); fps = _fps(p); out = {"timeline": t.GetName(), "look_timeline": K.look_timeline(t),
                                                            "marqueurs": {round(k / fps, 2): v.get("name") for k, v in (t.GetMarkers() or {}).items()}}
        for kind in ("video", "audio", "subtitle"):
            for k in range(1, t.GetTrackCount(kind) + 1):
                out[f"{kind}{k}"] = [_desc_item(t, it, fps) for it in K.plans(t, k, kind)]
        return out
    raise ValueError(act)

def resolve_poser(a):
    """Pose un clip ORIGINAL entier : media (chemin ou nom Master), a_seconde, duree, entree, piste, vitesse, audio."""
    r, p = _ctx(); t = _tl(p, a.get("timeline")); fps = _fps(p)
    m = K.media(p, a["media"])
    if not m and os.path.exists(a["media"]):
        m = K.importer(p, [a["media"]])[K._norm(a["media"])]
    if not m:
        raise RuntimeError(f"média introuvable : {a['media']}")
    if a.get("piste"):
        K.assurer_pistes(t, int(a["piste"]), "audio" if a.get("audio") else "video")
    it = K.poser(p, t, m, float(a.get("a_seconde", 0)), float(a["duree"]), float(a.get("entree", 0)),
                 int(a.get("piste", 1)), float(a.get("vitesse", 100)), int(fps), bool(a.get("audio")))
    return _desc_item(t, it, fps) if it else "échec (durée au-delà du clip ?)"

def resolve_plan(a):
    """Règle un ou plusieurs plans : proprietes{…}, vitesse, fondu_entree/sortie (images), couleur, actif, mode_fusion,
    opacite, volume_db, supprimer."""
    r, p = _ctx(); t, its = _items(p, a); res = []
    for it in its:
        d = {}
        if a.get("proprietes"): d["proprietes"] = K.proprietes(it, **a["proprietes"])
        if a.get("vitesse"): d["vitesse"] = K.vitesse_plan(it, float(a["vitesse"]))
        if "fondu_entree" in a or "fondu_sortie" in a: d["fondus"] = K.fondus(it, a.get("fondu_entree", 0), a.get("fondu_sortie", 0))
        if a.get("couleur"): d["couleur"] = K.couleur_plan(it, a["couleur"])
        if "actif" in a: d["actif"] = K.activer(it, bool(a["actif"]))
        if a.get("mode_fusion"): K.mode_fusion(it, a["mode_fusion"], a.get("opacite")); d["mode_fusion"] = a["mode_fusion"]
        elif a.get("opacite") is not None: d["opacite"] = it.SetProperty("Opacity", float(a["opacite"]))
        if a.get("volume_db") is not None: d["volume"] = K.volume(it, float(a["volume_db"]))
        if a.get("supprimer"): d["supprime"] = t.DeleteClips([it])
        d["plan"] = it.GetName() if not a.get("supprimer") else "supprimé"; res.append(d)
    return res

def resolve_effet(a):
    """Effets Fusion/ResolveFX par plan. outils = [[nom, {réglages}], …] ; nom = outil Fusion (Transform, Blur…)
    ou ResolveFX court (FilmGrain, Glow, HalationPlugin, LensFlareV2, Lightray, UltraSharpen, Vignette, ZoomBlur…).
    Valeur [[image, valeur], …] = keyframes. retirer=true enlève les effets."""
    r, p = _ctx(); t, its = _items(p, a); res = []
    for n, it in enumerate(its):
        if a.get("retirer"):
            for c in it.GetFusionCompNameList() or []:
                it.DeleteFusionCompByName(c)
            res.append({it.GetName(): "effets retirés"}); continue
        path = os.path.join(WORK, f"fx_{t.GetName()}_{it.GetStart()}.comp".replace(" ", "_").replace("—", "-"))
        made = K.effet_plan(it, [tuple(x) for x in a["outils"]], path)
        res.append({it.GetName(): [m.ID for m in made]})
    return res

def resolve_reglages_effet(a):
    """Liste les réglages possibles d'un outil Fusion/ResolveFX (pour savoir quoi régler)."""
    r, p = _ctx(); t = _tl(p, a.get("timeline")); it = K.plans(t, 1)[0]
    comp = it.AddFusionComp(); fx = K.resolvefx_disponibles()
    tool = comp.AddTool(fx.get(a["outil"], a["outil"]), 0, 0)
    out = K.reglages_outil(tool) if tool else None
    it.DeleteFusionCompByName(it.GetFusionCompNameList()[-1])
    return {k: v for k, v in (out or {}).items() if v}

def resolve_resolvefx(a):
    fx = K.resolvefx_disponibles()
    return sorted({v.split(".")[-1]: k for k, v in fx.items() if not k.startswith("ofx.")}.items())

def resolve_texte(a):
    """mode=plan (Text+ dans la composition du plan) ou mode=calque (calque transparent sur sa piste, rien n'est décalé)."""
    r, p = _ctx(); fps = _fps(p)
    if a.get("mode", "calque") == "plan":
        t, its = _items(p, a)
        return [bool(K.texte_sur_plan(it, a["texte"], os.path.join(WORK, f"txt_{it.GetStart()}.comp"), a.get("police", "Arial Black"),
                                      float(a.get("taille", 0.08)), float(a.get("x", 0.5)), float(a.get("y", 0.85)))) for it in its]
    t = _tl(p, a.get("timeline"))
    it = K.calque_texte(p, t, a["texte"], float(a.get("a_seconde", 0)), float(a.get("duree", 2)), int(a.get("piste", 4)), WORK,
                        taille=int(a.get("taille_px", 72)), y=a.get("y_expr", "h*0.82"), fps=int(fps))
    return _desc_item(t, it, fps)

def resolve_aplat(a):
    r, p = _ctx(); t = _tl(p, a.get("timeline"))
    it = K.calque_couleur(p, t, float(a["a_seconde"]), float(a["duree"]), int(a.get("piste", 5)), WORK, a.get("couleur", "black"),
                          float(a.get("opacite", 100)), fps=int(_fps(p)))
    return _desc_item(t, it, _fps(p))

def resolve_etalonnage(a):
    """lut (relatif au dossier LUT), cdl{slope,offset,power,saturation}, drx (chemin), copier_depuis (index),
    version (nom), groupe (nom), exporter_lut (chemin), sauver_drx{seconde,dossier,prefixe}, look_timeline."""
    r, p = _ctx(); t, its = _items(p, a); out = {}
    if a.get("look_timeline"):
        return {"look_timeline": K.look_timeline(t)}
    if a.get("lut"): out["lut"] = [K.lut(it, a["lut"]) for it in its]
    if a.get("cdl"):
        c = a["cdl"]; out["cdl"] = [K.cdl(it, c.get("slope", (1, 1, 1)), c.get("offset", (0, 0, 0)), c.get("power", (1, 1, 1)),
                                          c.get("saturation", 1.0)) for it in its]
    if a.get("drx"): out["drx"] = [K.grade_drx(it, a["drx"]) for it in its]
    if a.get("copier_depuis") is not None:
        src = K.plans(t, int(a.get("piste", 1)))[int(a["copier_depuis"])]; out["copie"] = K.copier_etalonnage(src, its)
    if a.get("version"): out["version"] = [K.version_couleur(it, a["version"]) for it in its]
    if a.get("groupe"): out["groupe"] = K.groupe_couleur(p, a["groupe"], its)[0]
    if a.get("exporter_lut"): out["exporter_lut"] = K.exporter_lut(its[0], a["exporter_lut"], t=t)
    if a.get("sauver_drx"):
        s = a["sauver_drx"]; out["sauver_drx"] = K.sauver_still_drx(p, t, float(s["seconde"]), s["dossier"], s.get("prefixe", "grade"))
    out["noeuds"] = [K.outils_noeuds(it.GetNodeGraph()) for it in its]
    return out

def resolve_audio(a):
    r, p = _ctx(); t = _tl(p, a.get("timeline")); act = a["action"]
    if act == "normaliser":
        its = K.plans(t, int(a.get("piste", 1)), "audio"); return K.normaliser(t, its, float(a.get("lufs", -14)))
    if act == "isolation_voix":
        return K.isolation_voix(t, int(a.get("piste", 1)), bool(a.get("oui", True)), int(a.get("quantite", 100)))
    if act == "volume":
        its = K.plans(t, int(a.get("piste", 1)), "audio"); return [K.volume(it, float(a["db"])) for it in its]
    raise ValueError(act)

def resolve_ia(a):
    """stabiliser / reframe (plans) ; coupes / sous_titres (timeline). Fonctions Studio, peuvent prendre du temps."""
    r, p = _ctx(); act = a["action"]
    if act in ("stabiliser", "reframe", "masque"):
        t, its = _items(p, a)
        f = {"stabiliser": K.stabiliser, "reframe": K.recadrage_intelligent, "masque": K.masque_magique}[act]
        return [f(it) for it in its]
    t = _tl(p, a.get("timeline"))
    if act == "coupes":
        return K.coupes_auto(p, t)
    if act == "sous_titres":
        return K.sous_titres_auto(p, t, a.get("langue", "FRENCH"), int(a.get("caracteres", 32)))
    raise ValueError(act)

def resolve_rendu(a):
    """action=controle (petit rendu + planche d'images à regarder), export (final, + -14 LUFS), image (PNG à une seconde),
    formats, presets. debut/fin en secondes (optionnels)."""
    r, p = _ctx(); t = _tl(p, a.get("timeline")); act = a.get("action", "controle"); fps = _fps(p)
    if act == "formats": return K.formats_rendu(p)
    if act == "presets": return K.presets_rendu(p)
    if act == "image":
        path = a.get("chemin") or os.path.join(WORK, f"image_{a['seconde']}.png")
        return {"ok": K.image_fixe(p, t, float(a["seconde"]), path, int(fps)), "chemin": path}
    dossier = a.get("dossier") or WORK
    w, h = (int(a.get("w", 540)), int(a.get("h", 960))) if act == "controle" else (int(a.get("w", 1080)), int(a.get("h", 1920)))
    nom = a.get("nom") or ("controle" if act == "controle" else t.GetName().replace("—", "-") + "_brut")
    st, mp4 = K.rendre(p, t, dossier, nom, w, h, a.get("debut"), a.get("fin"), int(fps))
    out = {"statut": st, "fichier": mp4}
    if act == "controle":
        out["planche"] = K.planche_mp4(mp4, os.path.join(dossier, nom + ".jpg"))
    elif a.get("lufs", -14) is not None:
        final = a.get("final") or mp4.replace("_brut", "")
        out["final"] = K.loudnorm_fichier(mp4, final, float(a.get("lufs", -14)))
    return out

def studio_cmd(a):
    """Montage complet depuis un plan.json (voir CLAUDE.md) : commande = monter | effets | look | controle | exporter | tout,
    ou son (analyse du morceau entier, argument morceau, debut) ou planche (argument dossier, temps=[prises])."""
    c = a["commande"]
    if c == "son": S.cmd_son(a["morceau"], a.get("debut")); return "ok"
    if c == "planche": S.cmd_planche(a["dossier"], a.get("temps")); return "ok"
    plan = S.load_plan(a["plan"])
    if c == "monter": S.cmd_monter(plan)
    elif c == "effets": S.cmd_effets(plan)
    elif c == "look": S.cmd_look(plan)
    elif c == "controle": S.cmd_controle(plan, *([a["debut"], a["fin"]] if a.get("debut") is not None else []))
    elif c == "exporter": S.cmd_exporter(plan, bool(a.get("k4")))
    elif c == "tout": S.cmd_monter(plan); S.cmd_effets(plan); S.cmd_look(plan); S.cmd_controle(plan)
    else: raise ValueError(c)
    return "ok"

def resolve_python(a):
    """Accès TOTAL : exécute du code Python avec K (resolve_kit), r (Resolve), p (projet), t (timeline courante),
    fu (Fusion) déjà prêts. Mettre la valeur à rendre dans `resultat`. Pour tout ce qui n'a pas d'outil dédié."""
    r = K.resolve(); p = r.GetProjectManager().GetCurrentProject(); t = p.GetCurrentTimeline() if p else None
    g = {"K": K, "S": S, "r": r, "p": p, "t": t, "fu": r.Fusion(), "os": os, "json": json, "resultat": None}
    exec(a["code"], g)
    return g.get("resultat")


def resolve_bruitages(a):
    """Bruitages GRATUITS CC0 tout faits (Freesound + Openverse), rien n'est généré.
    chercher : requete (anglais), duree_max, nombre, sources → montrer 3-5 choix à l'utilisateur, il choisit.
    telecharger : source, id, nom, dossier → WAV 48 kHz + ligne dans 00_CREDITS.txt.
    poser : comme telecharger puis pose sur une piste audio (a_seconde, piste=2, duree, entree, volume_db)."""
    act = a.get("action", "chercher")
    if act == "chercher":
        return B.chercher(a["requete"], a.get("sources", "freesound,openverse"), a.get("duree_max"),
                          int(a.get("nombre", 5)), not a.get("pas_seulement_cc0"))
    if act not in ("telecharger", "poser"):
        raise ValueError("action = chercher | telecharger | poser")
    son = B.telecharger(a["source"], str(a["id"]), a.get("nom"), a.get("dossier"))
    if act == "telecharger":
        return son
    entree = float(a.get("entree", 0))
    duree = float(a.get("duree") or max(0.05, son["duree_s"] - entree - 0.02))
    plan = resolve_poser({"media": son["chemin"], "a_seconde": float(a.get("a_seconde", 0)), "duree": duree, "entree": entree,
                          "piste": int(a.get("piste", 2)), "audio": True, "timeline": a.get("timeline")})
    if a.get("volume_db") is not None:
        r, p = _ctx(); t = _tl(p, a.get("timeline"))
        its = [it for it in K.plans(t, int(a.get("piste", 2)), "audio") if it.GetName() == os.path.basename(son["chemin"])]
        if its: K.volume(its[-1], float(a["volume_db"]))
    son["plan"] = plan
    return son


def resolve_lire_montage(a):
    """Relit la timeline (ses retouches à la main) et réécrit le plan.json : ordre, entrées, durées, vitesses, ramps."""
    r, p = _ctx(); t = _tl(p, a.get("timeline"))
    return A.lire_montage(p, t, a.get("plan"), a.get("ecrire", True))

def resolve_flash(a):
    """Flash blanc de transition complet (5 aplats 35/70/100/60/25 %) centré sur une ou plusieurs coupes."""
    r, p = _ctx(); t = _tl(p, a.get("timeline"))
    sec = a.get("secondes", a.get("a_seconde"))
    if sec is None:
        raise ValueError("a_seconde (ou secondes = liste)")
    return A.flash(p, t, sec, a.get("piste", 2), a.get("couleur", "white"), a.get("motif"))

def resolve_sauvegarde(a):
    """Copies .drt de la timeline (hors de Resolve, aucun encombrement) : sauver | lister | restaurer (fichier)."""
    r, p = _ctx(); t = _tl(p, a.get("timeline")); act = a.get("action", "lister")
    if act == "sauver":
        return A.sauvegarder(t, a.get("label", "manuel"))
    if act == "lister":
        return A.lister_sauvegardes(t)
    if act == "restaurer":
        return A.restaurer(p, t, a.get("fichier"))
    raise ValueError("action = sauver | lister | restaurer")

def resolve_kicks(a):
    """Marqueurs Mint sur les basses du morceau en A1 (force_min 0-1) ; effacer=true les enlève."""
    r, p = _ctx(); t = _tl(p, a.get("timeline"))
    return A.kicks(p, t, float(a.get("force_min", 0.3)), bool(a.get("effacer")))

def resolve_remplacer(a):
    """Remplace le plan index de V1 par un autre clip, même place et même durée, effets et étalonnage gardés."""
    r, p = _ctx(); t = _tl(p, a.get("timeline"))
    return A.remplacer(p, t, a["index"], a["media"], a.get("entree"), a.get("vitesse"),
                       a.get("garder_effets", True), a.get("garder_etalonnage", True))

def resolve_styles(a):
    """Styles de montage validés, en recettes rejouables. Ne touche jamais à Resolve.
    lister | voir (style) | grille (style, morceau, drop) | preparer (… + timeline, dossier) | verifier (plan)."""
    act = a.get("action", "lister")
    if act == "lister":
        return ST.lister()
    if act == "voir":
        return ST.voir(a["style"])
    if act == "grille":
        return ST.grille(a["style"], a["morceau"], a["drop"], a.get("bpm"), a.get("debut"))
    if act == "preparer":
        return ST.preparer(a["style"], a["morceau"], a["drop"], a["timeline"], a["dossier"], a.get("chutier"),
                           a.get("projet"), a.get("bpm"), a.get("debut"), a.get("fichier"))
    if act == "verifier":
        return ST.verifier(a["plan"], a.get("style"))
    raise ValueError("action = lister | voir | grille | preparer | verifier")


# ───────────────────────── suivi (panneau dans la conversation + extension) ─────────────────────────
JOURNAL = os.path.join(HERE, "monteur", "journal.jsonl")
PANNEAU = os.path.join(HERE, "panneau", "suivi.html")
URI_PANNEAU = "ui://resolve/suivi.html"
SOURCE = os.environ.get("MONTEUR_SOURCE", "Claude")       # qui pilote : « Claude » (la conversation) ou « Extension »

def _noter(outil, args, ok):
    """Une ligne par action dans monteur/journal.jsonl : le panneau de suivi et l'extension lisent le même fichier."""
    if outil in ("resolve_suivi", "resolve_etat", "resolve_tete", "resolve_monteur"):
        return
    try:
        import time
        court = {k: (v if isinstance(v, (int, float, bool)) else str(v)[:60]) for k, v in (args or {}).items() if k != "code"}
        with open(JOURNAL, "a", encoding="utf-8") as f:
            f.write(json.dumps({"quand": time.strftime("%d/%m %H:%M:%S"), "qui": SOURCE, "outil": outil, "avec": court, "ok": ok}, ensure_ascii=False) + chr(10))
    except Exception:
        pass

def _resolve_lance():
    import subprocess
    try:
        return "Resolve.exe" in subprocess.run(["tasklist", "/FI", "IMAGENAME eq Resolve.exe", "/NH"], capture_output=True, text=True,
                                               creationflags=0x08000000, timeout=5).stdout
    except Exception:
        return False

def _bande():
    """La timeline ouverte en petit : chaque piste et ses plans (début, durée en s), les marqueurs, la tête de lecture. Lecture seule."""
    r, p = _ctx(); t = p.GetCurrentTimeline()
    fps = float(p.GetSetting("timelineFrameRate") or 24); d0 = t.GetStartFrame()
    def piste(kind, i):
        out = []
        for it in (t.GetItemListInTrack(kind, i) or [])[:300]:
            out.append({"nom": it.GetName(), "debut_s": round((it.GetStart() - d0) / fps, 3), "duree_s": round(it.GetDuration() / fps, 3)})
        return out
    video = [{"piste": i, "plans": piste("video", i)} for i in range(1, t.GetTrackCount("video") + 1)]
    audio = [{"piste": i, "plans": piste("audio", i)} for i in range(1, t.GetTrackCount("audio") + 1)]
    marq = t.GetMarkers() or {}
    tete = None
    try:
        h, m, s, f = [int(x) for x in t.GetCurrentTimecode().replace(";", ":").split(":")]
        tete = round(((h * 3600 + m * 60 + s) * round(fps) + f - d0) / fps, 3)
    except Exception:
        pass
    return {"nom": t.GetName(), "fps": fps, "duree_s": round((t.GetEndFrame() - d0) / fps, 3), "tete_s": tete,
            "video": [v for v in video if v["plans"]], "audio": [v for v in audio if v["plans"]],
            "marqueurs": [{"s": round(k / fps, 3), "couleur": v.get("color"), "texte": v.get("name")} for k, v in sorted(marq.items())][:400]}

def resolve_voir(a):
    """Une IMAGE du montage, pour le voir sans prendre l'écran : l'image sous la tête de lecture (ou à a_seconde), étalonnée, en PNG.
    Ce n'est pas un rendu : une seule image fixe, dans monteur/_cache/vues. Passe un instant par la page Étalonnage puis revient."""
    import time
    r, p = _ctx(); t = _tl(p, a.get("timeline")); fps = float(p.GetSetting("timelineFrameRate") or 24)
    d = os.path.join(HERE, "monteur", "_cache", "vues"); os.makedirs(d, exist_ok=True)
    avant = r.GetCurrentPage(); tc_avant = t.GetCurrentTimecode()
    secondes = a.get("secondes") or ([a["a_seconde"]] if a.get("a_seconde") is not None else [None])
    vues = []
    try:
        for s in secondes[:24]:
            f = os.path.join(d, f"vue_{int(time.time() * 1000)}.jpg")          # JPG : 20 fois plus léger que le PNG en 4K
            if s is None:
                K.page("color"); time.sleep(0.8); ok = p.ExportCurrentFrameAsStill(f)
            else:
                ok = K.image_fixe(p, t, float(s), f, round(fps))
            if ok and os.path.exists(f):
                vues.append({"a_seconde": s, "chemin": f})
    finally:
        if a.get("secondes") or a.get("a_seconde") is not None:
            try: t.SetCurrentTimecode(tc_avant)
            except Exception: pass
        if avant and avant != "color":
            K.page(avant)
    if not vues:
        raise RuntimeError("Resolve n'a pas donné d'image (timeline vide ou page indisponible).")
    return {"vues": vues, "a_faire": "Lire le(s) fichier(s) image avec Read pour voir l'image ; donner le chemin complet dans la réponse pour l'afficher à l'utilisateur."}

def resolve_tete(a):
    """Tête de lecture : la lire, ou la placer à a_seconde (ne modifie pas le montage)."""
    r, p = _ctx(); t = _tl(p, a.get("timeline")); fps = float(p.GetSetting("timelineFrameRate") or 24)
    if a.get("a_seconde") is not None:
        t.SetCurrentTimecode(K._tc(t, max(0.0, float(a["a_seconde"])), round(fps)))
    return {"timecode": t.GetCurrentTimecode(), "a_seconde": a.get("a_seconde")}

def resolve_suivi(a):
    """Où on en est, sans rien modifier : Resolve (ouvert ? projet, timeline), la demande de l'appli Monteur, les styles, les dernières actions."""
    etat = {"ouvert": False}; montage = None
    if _resolve_lance():
        try:
            e = resolve_etat({}); etat = {"ouvert": True, "projet": e["projet"], "timeline": e["timeline"], "page": e["page"]}
            if e["timeline"] and a.get("montage", True):
                montage = _bande()
        except Exception:
            pass
    demande = None
    try:
        d = json.load(open(os.path.join(HERE, "monteur", "demande.json"), encoding="utf-8"))
        demande = {k: d.get(k) for k in ("quand", "style", "timeline", "plan", "dossier", "morceau", "drop") if k in d}
    except Exception:
        pass
    journal = []
    try:
        for l in open(JOURNAL, encoding="utf-8").read().splitlines()[-int(a.get("combien", 12)):]:
            journal.append(json.loads(l))
    except Exception:
        pass
    return {"resolve": etat, "montage": montage, "demande": demande,
            "styles": [{"id": s["id"], "nom": s["nom"], "en_une_phrase": s["en_une_phrase"], "pour_quelle_musique": s["pour_quelle_musique"]} for s in ST.lister()],
            "dernieres_actions": journal[::-1]}



# ───────────────────────── le panneau « Monteur » dans la conversation (projets Moodix → clips → style → monter) ─────────────────────────
PANNEAU_MONTEUR = os.path.join(HERE, "panneau", "monteur.html")
URI_MONTEUR = "ui://resolve/monteur.html"
PANNEAUX = {URI_PANNEAU: ("Suivi du montage", PANNEAU), URI_MONTEUR: ("Monteur Moodix", PANNEAU_MONTEUR)}
UI = {"resolve_suivi": URI_PANNEAU, "resolve_monteur": URI_MONTEUR}

def _choix_plugin():
    """Le projet Moodix choisi dans le plugin (même choix des deux côtés)."""
    try:
        r = json.load(open(os.path.join(os.environ.get("APPDATA", ""), "Monteur Resolve", "reglages.json"), encoding="utf-8"))
        return {"projet": r.get("projetMoodix") or "", "conversation": r.get("convMoodix") or ""}
    except Exception:
        return {"projet": "", "conversation": ""}

def resolve_monteur(a):
    """Panneau Monteur : action=ouvrir (projets Moodix + styles), fichiers (projet, conversation, genre), vignettes (chemins)."""
    act = a.get("action") or "ouvrir"
    if act == "fichiers":
        return {"fichiers": [{"chemin": f["chemin"], "nom": f["nom"], "genre": f["genre"]}
                             for f in MD.fichiers(a.get("projet") or "", a.get("conversation"), a.get("genre"))]}
    if act == "vignettes":
        return {"vignettes": {c: MD.vignette(c) for c in (a.get("chemins") or [])[:40]}}
    st = []
    for x in ST._tous().values():
        v = x.get("vitrine") or {}
        st.append({"id": x["id"], "nom": v.get("titre") or x.get("nom") or x["id"], "accroche": v.get("accroche") or x.get("en_une_phrase", ""),
                   "plans": len(x.get("creneaux", [])), "duree": round(sum(c.get("s", 0) for c in x.get("creneaux", [])))})
    etat = {"ouvert": False}
    if _resolve_lance():
        try:
            e = resolve_etat({}); etat = {"ouvert": True, "projet": e["projet"], "timeline": e["timeline"]}
        except Exception:
            pass
    return {"moodix": bool(MD.dossier()), "projets": MD.resume(), "choix": _choix_plugin(), "styles": st, "resolve": etat}


TOOLS = {
    "resolve_monteur": (resolve_monteur, "PANNEAU MONTEUR dans la conversation : ses projets Moodix (projet › vidéo), ses clips à cocher, ses styles, et un bouton « Monter ». À ouvrir quand il veut faire un montage ou choisir ses vidéos (« on fait un montage », « montre-moi mes vidéos »). Sans argument = ouvre le panneau. action=fichiers (projet, conversation, genre clip|image) liste les fichiers ; vignettes (chemins) sert au panneau. Ne modifie rien.",
                        {"action": "string", "projet": "string", "conversation": "string", "genre": "string", "chemins": "array"}),
    "resolve_etat": (resolve_etat, "État de Resolve : version, projet, timeline, page, look du nœud Timeline.", {}),
    "resolve_projet": (resolve_projet, "Projets : action=lister|ouvrir|creer|sauver|format_vertical|reglages|exporter_drp|page (nom, chemin, page, valeurs, fps, w, h).",
                       {"action": "string", "nom": "string", "chemin": "string", "page": "string", "valeurs": "object", "fps": "number", "w": "number", "h": "number"}),
    "resolve_medias": (resolve_medias, "Médias (toujours dans Master) : action=lister|importer|infos (chemins, media).",
                       {"action": "string", "chemins": "array", "media": "string"}),
    "resolve_timeline": (resolve_timeline, "Timelines : action=contenu|lister|ouvrir|creer(film_look=true → modèle Film Look Creator 35mm)|dupliquer|supprimer(nom exact)|exporter(format drt/edl/fcpxml/xml/otio/aaf, chemin)|importer|marqueur(seconde,couleur,texte)|pistes(nombre,type).",
                         {"action": "string", "nom": "string", "timeline": "string", "film_look": "boolean", "format": "string", "chemin": "string",
                          "seconde": "number", "couleur": "string", "texte": "string", "note": "string", "nombre": "number", "type": "string"}),
    "resolve_poser": (resolve_poser, "Pose un clip ORIGINAL entier (poignées gardées) : media (chemin ou nom), a_seconde, duree, entree (s dans le clip), piste, vitesse (%), audio (bool), timeline.",
                      {"media": "string", "a_seconde": "number", "duree": "number", "entree": "number", "piste": "number", "vitesse": "number", "audio": "boolean", "timeline": "string"}),
    "resolve_plan": (resolve_plan, "Règle des plans (timeline, piste, type, index ou liste, tous) : proprietes{ZoomX,ZoomY,Pan,Tilt,RotationAngle,Crop*,Opacity,FlipX,DynamicZoomEnabled…}, vitesse, fondu_entree/fondu_sortie (images), couleur, actif, mode_fusion (OVERLAY, SCREEN…), opacite, volume_db, supprimer.",
                     {"timeline": "string", "piste": "number", "type": "string", "index": "any", "tous": "boolean", "proprietes": "object", "vitesse": "number",
                      "fondu_entree": "number", "fondu_sortie": "number", "couleur": "string", "actif": "boolean", "mode_fusion": "string", "opacite": "number", "volume_db": "number", "supprimer": "boolean"}),
    "resolve_effet": (resolve_effet, "Effets Fusion + les ~100 ResolveFX sur des plans : outils=[[nom,{réglages}],…] (Transform, FilmGrain, Glow, HalationPlugin, LensFlareV2, Lightray, UltraSharpen, Vignette, ZoomBlur, CameraShake, FilmLook…), valeur [[image,valeur],…] = keyframes ; retirer=true. Sélection : timeline, piste, index, tous.",
                      {"outils": "array", "retirer": "boolean", "timeline": "string", "piste": "number", "index": "any", "tous": "boolean"}),
    "resolve_reglages_effet": (resolve_reglages_effet, "Liste les réglages d'un outil Fusion/ResolveFX (outil = nom court, ex. FilmGrain).", {"outil": "string", "timeline": "string"}),
    "resolve_resolvefx": (resolve_resolvefx, "Liste des ResolveFX utilisables (nom court → nom français).", {}),
    "resolve_texte": (resolve_texte, "Texte : mode=calque (transparent sur sa piste : texte, a_seconde, duree, piste, taille_px, y_expr) ou mode=plan (Text+ dans la composition : texte, police, taille, x, y, index). Jamais d'insertion qui décale les plans.",
                      {"mode": "string", "texte": "string", "a_seconde": "number", "duree": "number", "piste": "number", "taille_px": "number", "y_expr": "string",
                       "police": "string", "taille": "number", "x": "number", "y": "number", "timeline": "string", "index": "any", "tous": "boolean"}),
    "resolve_aplat": (resolve_aplat, "Aplat de couleur sur sa piste (flash blanc, noir…) : a_seconde, duree, piste, couleur, opacite.",
                      {"a_seconde": "number", "duree": "number", "piste": "number", "couleur": "string", "opacite": "number", "timeline": "string"}),
    "resolve_etalonnage": (resolve_etalonnage, "Étalonnage de plans : lut, cdl{slope,offset,power,saturation}, drx, copier_depuis, version, groupe, exporter_lut, sauver_drx{seconde,dossier,prefixe}, look_timeline=true (lire le nœud Timeline). Film Look Creator = nœud Timeline (timeline créée avec film_look).",
                           {"lut": "string", "cdl": "object", "drx": "string", "copier_depuis": "number", "version": "string", "groupe": "string", "exporter_lut": "string",
                            "sauver_drx": "object", "look_timeline": "boolean", "timeline": "string", "piste": "number", "index": "any", "tous": "boolean"}),
    "resolve_audio": (resolve_audio, "Audio : action=normaliser (lufs) | isolation_voix (oui, quantite) | volume (db) ; piste.",
                      {"action": "string", "lufs": "number", "oui": "boolean", "quantite": "number", "db": "number", "piste": "number", "timeline": "string"}),
    "resolve_ia": (resolve_ia, "IA Studio : action=stabiliser|reframe|masque (plans) ou coupes|sous_titres (timeline, langue FRENCH/ENGLISH…).",
                   {"action": "string", "langue": "string", "caracteres": "number", "timeline": "string", "piste": "number", "index": "any", "tous": "boolean"}),
    "resolve_rendu": (resolve_rendu, "Rendu : action=controle (540x960 + planche à regarder, ne pas l'envoyer) | export (1080x1920 ou w/h, puis -14 LUFS, final) | image (seconde → PNG) | formats | presets ; debut/fin en s, dossier, nom.",
                      {"action": "string", "debut": "number", "fin": "number", "w": "number", "h": "number", "dossier": "string", "nom": "string", "final": "string",
                       "lufs": "number", "seconde": "number", "chemin": "string", "timeline": "string"}),
    "studio": (studio_cmd, "Montage complet sur le beat depuis un plan.json (CLAUDE.md) : commande=son (morceau, debut) | planche (dossier, temps) | monter | effets | look | controle | exporter (k4) | tout (plan).",
               {"commande": "string", "plan": "string", "morceau": "string", "debut": "number", "dossier": "string", "temps": "array", "k4": "boolean", "fin": "number"}),
    "resolve_bruitages": (resolve_bruitages, "Bruitages GRATUITS (CC0, banque Freesound + Openverse, RIEN de généré) : action=chercher (requete en anglais, duree_max, nombre) → proposer les choix à l'utilisateur ; telecharger (source, id, nom, dossier → WAV + 00_CREDITS.txt) ; poser (idem + a_seconde, piste=2, duree, entree, volume_db). Défaut : le dossier des bruitages des réglages.",
                          {"action": "string", "requete": "string", "duree_max": "number", "nombre": "number", "sources": "string", "pas_seulement_cc0": "boolean",
                           "source": "string", "id": "string", "nom": "string", "dossier": "string", "a_seconde": "number", "piste": "number",
                           "duree": "number", "entree": "number", "volume_db": "number", "timeline": "string"}),
    "resolve_lire_montage": (resolve_lire_montage, "Relit la timeline retouchée À LA MAIN par l'utilisateur (ordre, entrées, durées, vitesses, ramps) et réécrit son plan.json (ancien gardé) : à faire AVANT tout studio monter/effets, sinon ses retouches sont écrasées. plan (chemin, sinon trouvé par le nom de la timeline), ecrire=false pour un aperçu.",
                             {"timeline": "string", "plan": "string", "ecrire": "boolean"}),
    "resolve_flash": (resolve_flash, "Flash blanc de transition complet en UN appel : 5 aplats (35 %, 70 %, 100 %, 60 %, 25 %) centrés sur la coupe. a_seconde ou secondes=[…], piste (2), couleur (white), motif=[[décalage_images, images, opacité],…].",
                      {"a_seconde": "number", "secondes": "array", "piste": "number", "couleur": "string", "motif": "array", "timeline": "string"}),
    "resolve_sauvegarde": (resolve_sauvegarde, "Sauvegardes .drt de la timeline (faites aussi AUTOMATIQUEMENT avant chaque modif, toutes les 5 min ; rien n'encombre Resolve) : action=sauver (label) | lister | restaurer (fichier, défaut la plus récente ; l'actuelle est gardée sous « (avant restauration) »).",
                           {"action": "string", "label": "string", "fichier": "string", "timeline": "string"}),
    "resolve_kicks": (resolve_kicks, "Marqueurs couleur Mint sur chaque basse du morceau en A1 (« KICK FORT » si force ≥ 0,75) pour voir où couper / poser un bruitage. force_min (0,3), effacer=true.",
                      {"force_min": "number", "effacer": "boolean", "timeline": "string"}),
    "resolve_remplacer": (resolve_remplacer, "Remplace le plan `index` de V1 par un autre clip (ex. fichier d'une PRISE Moodix, chemin via moodix_library) : même début, même durée, même vitesse, zoom/position, effets Fusion et étalonnage recopiés. entree (s, défaut 0 ou la même si même clip), vitesse. Sauvegarde .drt faite juste avant.",
                          {"index": "number", "media": "string", "entree": "number", "vitesse": "number", "garder_effets": "boolean", "garder_etalonnage": "boolean", "timeline": "string"}),
    "resolve_styles": (resolve_styles, "STYLES DE MONTAGE validés par l'utilisateur, en recettes rejouables (guts = phonk qui cogne, zelda = histoire qui se suit, ectoplasma = balade lente). À utiliser AU DÉBUT de tout nouveau montage, avant studio : action=lister (les styles, à lui proposer en question à boutons) | voir (style → rythme, habillage, interdits, étapes) | grille (style, morceau, drop en s dans le morceau, bpm → le découpage du style recalé sur les basses mesurées du nouveau morceau) | preparer (style, morceau, drop, timeline, dossier, chutier → écrit le brouillon de plan.json, créneaux vides : c'est LUI qui choisit ses clips) | verifier (plan → ce qui respecte ou non le style). Ne touche jamais à Resolve.",
                       {"action": "string", "style": "string", "morceau": "string", "drop": "number", "bpm": "number", "debut": "number",
                        "timeline": "string", "dossier": "string", "chutier": "string", "projet": "string", "fichier": "string", "plan": "string"}),
    "resolve_suivi": (resolve_suivi, "PANNEAU DE SUIVI : où on en est, sans rien modifier (Resolve ouvert ?, projet, timeline, la demande de l'appli Monteur, les styles validés, les dernières actions faites ici ou depuis l'extension de Resolve). À appeler quand il demande « on en est où », au début d'un montage, et après une série d'actions : la conversation affiche le panneau, il peut y cliquer ses choix.",
                      {"combien": "number", "montage": "boolean"}),
    "resolve_tete": (resolve_tete, "Tête de lecture de la timeline : sans argument la lit ; a_seconde la place à ce moment (pour lui montrer un endroit du montage). Ne modifie rien.",
                     {"a_seconde": "number", "timeline": "string"}),
    "resolve_voir": (resolve_voir, "VOIR le montage : exporte UNE image fixe étalonnée (JPG) de la timeline, sous la tête de lecture, ou à a_seconde, ou à plusieurs moments (secondes=[…], 24 max). Ce n'est pas un rendu vidéo. Passe un instant par la page Étalonnage puis revient à la page d'avant et remet la tête de lecture. Lire ensuite l'image (Read) pour juger l'image (cadrage, look, texte, filigrane) et donner son chemin complet dans la réponse.",
                     {"a_seconde": "number", "secondes": "array", "timeline": "string"}),
    "resolve_python": (resolve_python, "ACCÈS TOTAL : exécute du Python avec K (resolve_kit), S (studio), r, p, t, fu prêts ; mettre la réponse dans `resultat`. Pour tout ce qui n'a pas d'outil dédié (API complète de Resolve 21 et de Fusion).",
                       {"code": "string"}),
}
REQUIRED = {"resolve_bruitages": ["action"], "resolve_remplacer": ["index", "media"], "resolve_poser": ["media", "duree"], "resolve_effet": [], "resolve_python": ["code"], "studio": ["commande"],
            "resolve_reglages_effet": ["outil"], "resolve_aplat": ["a_seconde", "duree"], "resolve_audio": ["action"], "resolve_ia": ["action"]}

# outils qui modifient la timeline : une copie .drt est faite avant (au plus toutes les 5 min)
MODIFIENT = {"resolve_poser", "resolve_plan", "resolve_effet", "resolve_texte", "resolve_aplat", "resolve_etalonnage",
             "resolve_audio", "resolve_ia", "resolve_python", "resolve_flash", "resolve_remplacer", "resolve_bruitages", "studio"}

def _schema(props, name):
    T = {"string": {"type": "string"}, "number": {"type": "number"}, "boolean": {"type": "boolean"},
         "object": {"type": "object"}, "array": {"type": "array"}, "any": {}}
    return {"type": "object", "properties": {k: T[v] for k, v in props.items()}, "required": REQUIRED.get(name, [])}


# ───────────────────────── JSON-RPC stdio ─────────────────────────
def _send(msg):
    _out.write(json.dumps(msg, ensure_ascii=False, default=str) + "\n"); _out.flush()

def _handle(m):
    meth, mid = m.get("method"), m.get("id")
    if meth == "initialize":
        return {"protocolVersion": m.get("params", {}).get("protocolVersion", "2024-11-05"),
                "capabilities": {"tools": {}, "resources": {}}, "serverInfo": {"name": "resolve", "version": VERSION},
                "instructions": "DaVinci Resolve Studio 21 complet sans prendre l'écran. Lire d'abord "
                                f"{RG.regles() or 'GUIDE.md'} (règles de l'utilisateur, pièges). "
                                "Nouveau montage : commencer par resolve_styles (lister), lui montrer les styles validés "
                                "(panneau ou question à boutons), il choisit, puis suivre les étapes du style."}
    if meth == "tools/list":
        return {"tools": [{"name": n, "description": d, "inputSchema": _schema(pr, n),
                           **({"_meta": {"ui": {"resourceUri": UI[n]}, "ui/resourceUri": UI[n]}} if n in UI else {})}
                          for n, (f, d, pr) in TOOLS.items()]}
    if meth == "resources/list":
        return {"resources": [{"uri": u, "name": nom, "mimeType": "text/html;profile=mcp-app"} for u, (nom, f) in PANNEAUX.items()]}
    if meth == "resources/templates/list":
        return {"resourceTemplates": []}
    if meth == "resources/read":
        u = m["params"].get("uri")
        if u not in PANNEAUX:
            raise ValueError("ressource inconnue")
        return {"contents": [{"uri": u, "mimeType": "text/html;profile=mcp-app", "text": open(PANNEAUX[u][1], encoding="utf-8").read()}]}
    if meth == "tools/call":
        name = m["params"]["name"]; args = m["params"].get("arguments") or {}
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                if name in MODIFIENT:
                    try:
                        _r = K.resolve(); _p = _r.GetProjectManager().GetCurrentProject()
                        A.auto_sauvegarde(_p and (K.timeline(_p, args["timeline"]) if args.get("timeline") else _p.GetCurrentTimeline()), name)
                    except Exception:
                        pass
                res = TOOLS[name][0](args)
            txt = json.dumps(res, ensure_ascii=False, default=str, indent=1)
            if name == "resolve_monteur":                          # le panneau a tout ; l'IA n'a besoin que du résumé (pas des images)
                txt = (f"{len(res['vignettes'])} vignettes envoyées au panneau." if "vignettes" in res else
                       json.dumps(res["fichiers"], ensure_ascii=False, indent=1) if "fichiers" in res else
                       "Panneau Monteur ouvert (projets Moodix : " + ", ".join(p["nom"] for p in res["projets"]) + "). Il choisit ses clips et son style dedans ; son choix arrive en message.")
            logs = buf.getvalue().strip()
            _noter(name, args, True)
            out = {"content": [{"type": "text", "text": (logs + "\n" if logs else "") + txt}]}
            if name in UI:
                out["structuredContent"] = res
            return out
        except Exception as e:
            _noter(name, args, False)
            return {"content": [{"type": "text", "text": f"ERREUR {type(e).__name__}: {e}\n{buf.getvalue()}\n{traceback.format_exc()[-1500:]}"}],
                    "isError": True}
    if meth == "ping":
        return {}
    return None

def main():
    for line in _in:
        line = line.strip()
        if not line:
            continue
        try:
            m = json.loads(line)
        except Exception:
            continue
        if "id" not in m:              # notification
            continue
        try:
            res = _handle(m)
            if res is None:
                _send({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": f"méthode inconnue {m.get('method')}"}})
            else:
                _send({"jsonrpc": "2.0", "id": m["id"], "result": res})
        except Exception as e:
            _send({"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32603, "message": str(e)}})

if __name__ == "__main__":
    main()
