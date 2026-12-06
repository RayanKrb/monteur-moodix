"""ameliorations.py — outils ajoutés au MCP resolve le 03/12/2026 (après le montage Zelda) :

  lire_montage  : relit la timeline retouchée à la main → plan.json (ses retouches ne sont plus écrasées)
  flash         : flash blanc de transition complet en un appel (5 aplats, motif validé)
  sauvegarde    : copie .drt de la timeline (auto avant chaque modif, toutes les 5 min) ; lister / restaurer
  kicks         : marqueurs sur les basses du morceau (couleur Mint) ; effacer
  remplacer     : remplace un plan par un autre clip (prise Moodix…) à la même place, même durée, effets gardés

Aucune ne déplace ni ne supprime autre chose que ce qu'elle dit. Utilisées par mcp_resolve.py.
"""
import glob, json, os, re, shutil, time

import resolve_kit as K

HERE = os.path.dirname(os.path.abspath(__file__))
PLANS = os.path.join(HERE, "plans")
SAUV = os.path.join(HERE, "_sauvegardes")
WORK = os.path.join(HERE, "_mcp_work")
MOTIF_FLASH = [(-2, 1, 35), (-1, 1, 70), (0, 2, 100), (2, 2, 60), (4, 2, 25)]   # (décalage, images, opacité %)
COULEUR_KICK = "Mint"


def _fps(p):
    try:
        return float(p.GetSetting("timelineFrameRate") or 24)
    except Exception:
        return 24.0


def _norm(x):
    return os.path.normcase(os.path.abspath(x)) if x else ""


def _safe(nom):
    return re.sub(r"[^\w\-]+", "_", nom).strip("_")[:60] or "timeline"


def _speed(it):
    try:
        return float((it.GetSpeed() or {}).get("Percentage", 100))
    except Exception:
        d = it.GetDuration()
        return 100.0 * (it.GetSourceEndFrame() - it.GetSourceStartFrame()) / d if d else 100.0


def _musique(t, fps=24.0):
    """Le morceau en A1 : (chemin, seconde du morceau au début de la timeline)."""
    for it in t.GetItemListInTrack("audio", 1) or []:
        mi = it.GetMediaPoolItem()
        if mi and mi.GetClipProperty("File Path"):
            s0 = t.GetStartFrame()
            return mi.GetClipProperty("File Path"), (it.GetSourceStartFrame() - (it.GetStart() - s0)) / fps
    return None, 0.0


# ═══════════════════════ lire_montage ═══════════════════════
def plan_de_timeline(nom_tl):
    for f in sorted(glob.glob(os.path.join(PLANS, "*.json"))):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        if d.get("timeline") == nom_tl and not re.search(r"_v\d+|_avant_|_trop_", os.path.basename(f)):
            return f
    return None


def lire_montage(p, t, chemin_plan=None, ecrire=True):
    """Relit la piste V1 (ordre, entrée dans le clip, durée, vitesse, ramps) et la réécrit dans le plan.json
    (sauvegarde de l'ancien à côté). Garde les numéros de PRISE et les notes de l'ancien plan."""
    fps = _fps(p); s0 = t.GetStartFrame()
    chemin_plan = chemin_plan or plan_de_timeline(t.GetName())
    ancien = json.load(open(chemin_plan, encoding="utf-8")) if chemin_plan and os.path.exists(chemin_plan) else {}
    son, debut_son = _musique(t, fps)
    son_debut = float(ancien.get("son_debut", round(debut_son, 3)))
    dossier = ancien.get("dossier", "")
    restants = list(ancien.get("plans", []))
    plans, prev, trous = [], None, []
    for it in t.GetItemListInTrack("video", 1) or []:
        mi = it.GetMediaPoolItem()
        chemin = mi.GetClipProperty("File Path") if mi else ""
        rec, dur = it.GetStart() - s0, it.GetDuration()
        src0, src1, vit = it.GetSourceStartFrame(), it.GetSourceEndFrame(), round(_speed(it))
        fin_morceau = round(son_debut + (rec + dur) / fps, 3)
        if prev and prev["_chemin"] == _norm(chemin) and abs(src0 - prev["_src1"]) <= 1 and prev["_fin"] == rec:
            prev["morceaux"].append([fin_morceau, vit])           # ramp : même clip, source continue
            prev["_src1"], prev["_fin"] = src1, rec + dur
            continue
        if plans and prev["_fin"] != rec:
            trous.append(round((prev["_fin"]) / fps, 2))
        rel = os.path.relpath(chemin, dossier).replace("\\", "/") if dossier and _norm(chemin).startswith(_norm(dossier)) else chemin
        old = next((x for x in restants if _norm(os.path.join(dossier, x.get("clip", ""))) == _norm(chemin)), None)
        if old:
            restants.remove(old)
        m = re.search(r"PRISE_(\d+)", os.path.basename(chemin))
        pl = {"prise": (old or {}).get("prise") or (int(m.group(1)) if m else None), "clip": rel,
              "entree": round(src0 / fps, 3), "morceaux": [[fin_morceau, vit]], "note": (old or {}).get("note", ""),
              "_chemin": _norm(chemin), "_src1": src1, "_fin": rec + dur}
        plans.append(pl); prev = pl
    # la boucle de fin (le 1er plan reposé à la fin par studio boucle) n'est pas un plan : boucle la refait
    if ancien.get("boucle") and len(plans) > 2 and plans[-1]["_chemin"] == plans[0]["_chemin"]:
        plans.pop(); prev = plans[-1]
    for pl in plans:
        for k in ("_chemin", "_src1", "_fin"):
            pl.pop(k)
    nouveau = dict(ancien); nouveau["plans"] = plans
    nouveau.setdefault("timeline", t.GetName()); nouveau["son_debut"] = son_debut
    nouveau["_note"] = f"relu depuis la timeline (ses retouches à la main) le {time.strftime('%d/%m/%Y %H:%M')}. " + \
        re.sub(r"^relu depuis la timeline[^.]*\. ", "", ancien.get("_note", ""))
    res = {"plans": len(plans), "duree_s": round(((plans and prev["morceaux"][-1][0]) or son_debut) - son_debut, 2),
           "ordre": [f"{x['prise']} ({len(x['morceaux'])} morceau{'x' if len(x['morceaux']) > 1 else ''})" for x in plans]}
    if trous:
        res["trous_apres_s"] = trous
    if ecrire:
        if not chemin_plan:
            chemin_plan = os.path.join(PLANS, _safe(t.GetName()) + ".json")
        elif os.path.exists(chemin_plan):
            sauv = chemin_plan.replace(".json", f"_avant_lecture_{time.strftime('%Hh%M')}.json")
            shutil.copy2(chemin_plan, sauv); res["ancien_plan_garde"] = sauv
        json.dump(nouveau, open(chemin_plan, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        res["plan"] = chemin_plan
    else:
        res["apercu"] = plans
    return res


# ═══════════════════════ flash ═══════════════════════
def flash(p, t, secondes, piste=2, couleur="white", motif=None):
    fps = _fps(p); out = []
    for s in (secondes if isinstance(secondes, list) else [secondes]):
        f = round(float(s) * fps); poses = []
        for dec, n, op in (motif or MOTIF_FLASH):
            it = K.calque_couleur(p, t, (f + dec) / fps, n / fps, int(piste), WORK, couleur, op, fps=int(fps))
            poses.append(f"{op}%" if it else f"{op}% ÉCHEC (place déjà prise ?)")
        out.append({"coupe_s": round(f / fps, 3), "aplats": poses})
    return out


# ═══════════════════════ sauvegarde ═══════════════════════
_derniere = {}


def sauvegarder(t, label="manuel", garder=30):
    d = os.path.join(SAUV, _safe(t.GetName())); os.makedirs(d, exist_ok=True)
    f = os.path.join(d, f"{time.strftime('%Y-%m-%d_%Hh%M%S')}_{_safe(label)}.drt")
    K.exporter_timeline(t, f, "drt")
    _derniere[t.GetName()] = time.time()
    for vieux in sorted(glob.glob(os.path.join(d, "*.drt")))[:-garder]:
        os.remove(vieux)
    return f if os.path.exists(f) else None


def auto_sauvegarde(t, outil, minutes=5):
    if t and time.time() - _derniere.get(t.GetName(), 0) > minutes * 60:
        try:
            return sauvegarder(t, "auto_avant_" + outil)
        except Exception:
            return None


def lister_sauvegardes(t):
    d = os.path.join(SAUV, _safe(t.GetName()))
    return [os.path.basename(x) for x in sorted(glob.glob(os.path.join(d, "*.drt")), reverse=True)]


def restaurer(p, t, fichier=None):
    """Remet une sauvegarde : la timeline actuelle est d'abord sauvegardée puis renommée « (avant restauration) »,
    la sauvegarde est importée sous le vrai nom. Rien n'est supprimé."""
    nom = t.GetName(); d = os.path.join(SAUV, _safe(nom))
    liste = sorted(glob.glob(os.path.join(d, "*.drt")), reverse=True)
    if not liste:
        raise RuntimeError("aucune sauvegarde pour cette timeline")
    f = os.path.join(d, fichier) if fichier else liste[0]
    if not os.path.exists(f):
        raise RuntimeError(f"sauvegarde introuvable : {fichier} ; dispo : {[os.path.basename(x) for x in liste[:10]]}")
    sauvegarder(t, "avant_restauration")
    t.SetName(f"{nom} (avant restauration {time.strftime('%Hh%M')})")
    nt = K.importer_timeline(p, f, nom)
    if nt and nt.GetName() != nom:
        nt.SetName(nom)
    if nt:
        p.SetCurrentTimeline(nt)
    return {"restauree": os.path.basename(f), "timeline": nom, "ancienne_gardee_sous": t.GetName()}


# ═══════════════════════ kicks ═══════════════════════
def kicks(p, t, force_min=0.3, effacer=False):
    fps = _fps(p)
    if effacer:
        return {"effaces": bool(t.DeleteMarkersByColor(COULEUR_KICK))}
    son, debut = _musique(t, fps)
    if not son:
        raise RuntimeError("pas de morceau en A1")
    analyse = os.path.splitext(son)[0] + ".analyse.json"
    if not os.path.exists(analyse):
        import studio as S
        S.cmd_son(son)                                   # librosa : ~10-30 s la première fois
    basses = json.load(open(analyse, encoding="utf-8"))["basses"]
    t.DeleteMarkersByColor(COULEUR_KICK)
    longueur = t.GetEndFrame() - t.GetStartFrame()
    poses = 0
    for s, force in basses:
        f = round((s - debut) * fps)
        if force >= force_min and 0 <= f < longueur:
            fort = force >= 0.75
            if t.AddMarker(f, COULEUR_KICK, "KICK FORT" if fort else "kick", f"{s} s dans le morceau, force {force}", 1):
                poses += 1
    return {"marqueurs": poses, "couleur": COULEUR_KICK, "morceau": os.path.basename(son), "debut_morceau_s": round(debut, 2)}


# ═══════════════════════ remplacer ═══════════════════════
def remplacer(p, t, index, media, entree=None, vitesse=None, garder_effets=True, garder_etalonnage=True):
    """Remplace le plan `index` de V1 par `media` (chemin) : même début, même durée sur la timeline, même vitesse
    (sauf vitesse=…), zoom/position/couleur de clip gardés, compositions Fusion et étalonnage recopiés."""
    fps = _fps(p); s0 = t.GetStartFrame()
    its = t.GetItemListInTrack("video", 1)
    old = its[int(index)]
    a_s, duree = (old.GetStart() - s0) / fps, old.GetDuration() / fps
    vit = float(vitesse) if vitesse is not None else _speed(old)
    old_path = old.GetMediaPoolItem().GetClipProperty("File Path") if old.GetMediaPoolItem() else ""
    if entree is None:
        entree = old.GetSourceStartFrame() / fps if _norm(old_path) == _norm(media) else 0.0
    m = K.media(p, media) or (K.importer(p, [media]) or {}).get(K._norm(media))
    if not m:
        raise RuntimeError(f"média introuvable : {media}")
    n_src = int(m.GetClipProperty("Frames") or 0)
    if n_src and (entree * fps + duree * fps * vit / 100) > n_src + 1:
        raise RuntimeError(f"clip trop court : il faut {entree + duree * vit / 100:.2f} s de source, il a {n_src / fps:.2f} s "
                           "(baisse entree ou vitesse)")
    props = {}
    for k in ("ZoomX", "ZoomY", "Pan", "Tilt", "RotationAngle", "FlipX", "FlipY", "Opacity"):
        try:
            props[k] = old.GetProperty(k)
        except Exception:
            pass
    couleur = old.GetClipColor()
    comps = []
    if garder_effets:
        for i in range(1, (old.GetFusionCompCount() or 0) + 1):
            c = old.GetFusionCompByIndex(i)
            if c:
                f = os.path.join(WORK, f"remplacer_{index}_{i}.comp")
                c.Save(f); comps.append(f)
    tmp = None
    if garder_etalonnage:                          # copie de l'étalonnage via un plan temporaire sur une piste libre
        haut = t.GetTrackCount("video") + 1
        K.assurer_pistes(t, haut)
        tmp = K.poser(p, t, m, a_s, duree, entree, haut, 100, int(fps))
        if tmp:
            old.CopyGrades([tmp])
    sauvegarder(t, f"avant_remplacer_plan_{index}")
    t.DeleteClips([old], False)
    new = K.poser(p, t, m, a_s, duree, entree, 1, vit, int(fps))
    if not new:
        raise RuntimeError("le nouveau plan n'a pas pu être posé (sauvegarde .drt faite juste avant : resolve_sauvegarde restaurer)")
    for k, v in props.items():
        if v is not None:
            new.SetProperty(k, v)
    if couleur:
        new.SetClipColor(couleur)
    for f in comps:
        new.ImportFusionComp(f)
    if tmp:
        tmp.CopyGrades([new])
        t.DeleteClips([tmp], False)
        try:
            t.DeleteTrack("video", t.GetTrackCount("video"))
        except Exception:
            pass
    return {"plan": int(index), "avant": os.path.basename(old_path), "apres": os.path.basename(media),
            "debut_s": round(a_s, 3), "duree_s": round(duree, 3), "entree_s": round(entree, 3), "vitesse": vit,
            "effets_recopies": len(comps), "etalonnage_recopie": bool(tmp)}
