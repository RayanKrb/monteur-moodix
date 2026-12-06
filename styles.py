"""styles.py — les styles de montage validés, en recettes rejouables (outil MCP `resolve_styles`).

  lister    : les styles (dossier styles/*.json), une ligne chacun
  voir      : la recette complète d'un style (rythme, habillage, interdits, étapes)
  grille    : le découpage du style posé sur un NOUVEAU morceau (coupes recalées sur les basses mesurées)
  preparer  : écrit le brouillon de plan.json (créneaux vides : c'est lui qui choisit ses clips)
  verifier  : compare un plan.json aux règles du style, sans rien modifier

Rien ici ne touche à Resolve : on lit des fichiers et on écrit, au plus, un plan.json neuf.
"""
import glob, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
import reglages as RG
STYLES = os.path.join(HERE, "styles")
PLANS = os.path.join(HERE, "plans")
FPS = 24
COURT = 0.2            # aucun plan plus court que ça (5 images)
PELLICULE_PAR_PLAN = {"FilmGrain", "HalationPlugin", "Vignette", "Glow", "FilmLook"}

ETAPES = [
    "1. Questions à boutons : univers, musique, moment fort. Puis `resolve_styles action=voir` pour relire la recette.",
    "2. Clips : `studio commande=planche` sur son dossier CLIPS, et LUI demander ses clips (jamais choisir à sa place).",
    "3. Musique : `studio commande=son` sur le morceau ENTIER, repérer le drop avec lui.",
    "4. `resolve_styles action=grille` (style, morceau, drop) : lui montrer le découpage, créneau par créneau.",
    "5. `resolve_styles action=preparer` : écrit le plan.json ; y mettre ses clips et l'entrée de chaque clip sur la vraie action.",
    "6. `resolve_styles action=verifier` : corriger ce qui est signalé.",
    "7. `resolve_sauvegarde`, puis `studio` monter → effets → look, bruitages (il choisit), boucle. Aucun rendu.",
    "8. Habillage du style (logo officiel, flashs, sons de transition) : une question par décision.",
    "9. Il regarde dans Resolve. Après ses retouches : `resolve_lire_montage` avant de retoucher quoi que ce soit.",
]


# ───────────────────────── lecture des styles ─────────────────────────
def _tous():
    out = {}
    for d in RG.dossiers_styles():                       # ceux du cœur, puis ceux de perso/styles (qui gagnent)
        for f in sorted(glob.glob(os.path.join(d, "*.json"))):
            s = json.load(open(f, encoding="utf-8"))
            out[s["id"]] = s
    if len(out) > 1:                                     # le style d'exemple s'efface dès qu'on a les siens
        out.pop("base", None)
    return out


def style(nom):
    tous = _tous()
    cle = re.sub(r"[^a-z0-9]", "", str(nom or "").lower())
    for i, s in tous.items():
        if cle and (cle == i or cle in re.sub(r"[^a-z0-9]", "", s["nom"].lower())):
            return s
    raise ValueError(f"style inconnu « {nom} » : {', '.join(tous)}")


def _rythme(s):
    d = [c["s"] for c in s["creneaux"]]
    drop = next((i for i, c in enumerate(s["creneaux"]) if c["role"] == "drop"), None)
    return {"plans": len(d), "duree_s": round(sum(d), 2), "plan_moyen_s": round(sum(d) / len(d), 2),
            "plan_le_plus_court_s": min(d), "plan_le_plus_long_s": max(d),
            "drop_a_s": round(sum(d[:drop]), 2) if drop is not None else None,
            "ralentis_40": sum(1 for c in s["creneaux"] if c.get("ramp")),
            "flashs": sum(1 for c in s["creneaux"] if c.get("flash"))}


def lister():
    return [{"id": s["id"], "nom": s["nom"], "reference": s["reference"], "en_une_phrase": s["en_une_phrase"],
             "pour_quelle_musique": s["pour_quelle_musique"], **_rythme(s)} for s in _tous().values()]


def voir(nom):
    s = style(nom)
    return {**s, "rythme": _rythme(s), "etapes": ETAPES}


# ───────────────────────── grille sur un nouveau morceau ─────────────────────────
def _analyse(morceau):
    f = os.path.splitext(morceau)[0] + ".analyse.json"
    if not os.path.exists(f):
        if not os.path.exists(morceau):
            raise FileNotFoundError(morceau)
        import studio as S
        S.cmd_son(morceau)                                # librosa : 10 à 30 s la première fois
    return json.load(open(f, encoding="utf-8"))


def _recale(t, basses, tolerance):
    """La basse mesurée la plus proche de t (la plus forte à distance égale), sinon t tel quel."""
    proches = [(abs(b - t), -f, b) for b, f in basses if abs(b - t) <= tolerance and f >= 0.25]
    return (min(proches)[2], True) if proches else (t, False)


def grille(nom, morceau, drop, bpm=None, debut=None):
    """Découpage du style posé sur `morceau` : `drop` = seconde du drop DANS le morceau.
    Les durées du style sont mises à l'échelle du tempo, puis chaque coupe est recalée sur une basse mesurée."""
    s = style(nom); a = _analyse(morceau)
    basses = [(float(b), float(f)) for b, f in a["basses"]]
    tempo = float(bpm or a.get("tempo_estime") or s["tempo_ref"])
    echelle = s["tempo_ref"] / tempo
    if not bpm and not 0.75 <= echelle <= 1.34:           # tempo estimé double ou moitié : on ne s'y fie pas
        echelle = 1.0
    cr = s["creneaux"]; i_drop = next(i for i, c in enumerate(cr) if c["role"] == "drop")
    drop = float(drop)
    t0 = float(debut) if debut is not None else _recale(drop - sum(c["s"] for c in cr[:i_drop]) * echelle, basses, 0.25)[0]
    if t0 < 0:
        raise ValueError(f"le drop ({drop} s) arrive trop tôt : ce style a besoin de {round(drop - t0, 2)} s avant lui")
    avant = (drop - t0) / max(1e-6, sum(c["s"] for c in cr[:i_drop]))     # l'accroche finit PILE sur le drop
    out, t, sur = [], t0, 0
    for i, c in enumerate(cr):
        cible = t + c["s"] * (avant if i < i_drop else echelle)
        if i == i_drop - 1:
            fin, cale = drop, True
        else:
            fin, cale = _recale(cible, basses, min(0.22, 0.3 * c["s"] * echelle))
        if fin - t < COURT:
            fin, cale = max(cible, t + COURT), False
        fin = round(fin, 3); sur += cale
        if c.get("ramp"):
            lent = round(min(c["ramp"][0] * echelle, (fin - t) * 0.5), 3)
            morceaux = [[round(t + lent, 3), c["ramp"][1]], [fin, 100]]
        else:
            morceaux = [[fin, c.get("vitesse", 100)]]
        out.append({"n": i + 1, "role": c["role"], "de_s": round(t - t0, 2), "a_s": round(fin - t0, 2),
                    "duree_s": round(fin - t, 2), "sur_une_basse": bool(cale), "flash": bool(c.get("flash")),
                    "morceaux": morceaux, "note": c["note"]})
        t = fin
    if t > a["duree"]:
        raise ValueError(f"le morceau finit à {a['duree']} s : il manque {round(t - a['duree'], 1)} s pour ce style à partir de ce drop")
    gb = next((x for x, c in zip(out, cr) if c["role"] == "grosse_basse"), None)
    return {"style": s["id"], "morceau": morceau, "tempo_utilise": round(tempo, 1), "echelle": round(echelle, 3),
            "son_debut": round(t0, 3), "drop": drop, "grosse_basse": round(t0 + gb["de_s"], 3) if gb else None,
            "duree_s": round(t - t0, 2), "coupes_sur_une_basse": f"{sur}/{len(out)}", "creneaux": out,
            "a_dire": "Les coupes pas « sur_une_basse » sont posées à la durée du style : à écouter avec lui (resolve_kicks montre les basses)."}


# ───────────────────────── brouillon de plan.json ─────────────────────────
def preparer(nom, morceau, drop, timeline, dossier, chutier=None, projet=None, bpm=None, debut=None, fichier=None, clips=None):
    """Écrit plans/<timeline>.json : réglages du style + un créneau vide par plan. N'écrase jamais un plan existant.
    clips = [{clip, entree}, …] : SES choix (appli Monteur), un par créneau, None pour un créneau laissé vide."""
    s = style(nom); g = grille(nom, morceau, drop, bpm, debut)
    cible = fichier or os.path.join(PLANS, re.sub(r"[^\w\-]+", "_", timeline).strip("_") + ".json")
    if os.path.exists(cible):
        raise FileExistsError(f"{cible} existe déjà : je ne l'écrase pas (donner un autre `fichier` ou un autre nom de timeline)")
    son = os.path.relpath(morceau, dossier).replace("\\", "/") if os.path.abspath(morceau).lower().startswith(os.path.abspath(dossier).lower()) else morceau
    plan = {"_style": s["id"],
            "_note": f"BROUILLON du style « {s['nom']} » : mettre SES clips (clé clip = CLIPS/PRISE_xxx.mp4) et l'entrée de chaque clip sur la vraie action.",
            "projet_resolve": projet or RG.lire()["projet_resolve"], "timeline": timeline, "chutier": chutier or timeline, "dossier": dossier.replace("\\", "/"),
            "fps": FPS, "son": son, "son_debut": g["son_debut"], "drop": g["drop"], "grosse_basse": g["grosse_basse"],
            **s["plan"], "glow": [], "rayons": {}, "impact_centre": {}, "bruitages": [],
            "_flashs_a_poser_s": [c["de_s"] for c in g["creneaux"] if c["flash"]],
            "plans": [{"prise": None, "clip": None, "entree": max(0.5, float(s["plan"].get("boucle") or 0.5)) if c["n"] == 1 else 0.5,
                       "morceaux": c["morceaux"], "note": c["note"]} for c in g["creneaux"]]}
    if plan["grosse_basse"] is None:
        plan.pop("grosse_basse")
    for pl, ch in zip(plan["plans"], clips or []):
        if ch and ch.get("clip"):
            c = ch["clip"]
            if os.path.abspath(c).lower().startswith(os.path.abspath(dossier).lower() + os.sep):
                c = os.path.relpath(c, dossier).replace("\\", "/")
            m = re.search(r"PRISE_(\d+)", os.path.basename(c))
            pl["clip"], pl["prise"], pl["entree"] = c, int(m.group(1)) if m else None, round(float(ch.get("entree", pl["entree"])), 3)
    if clips:
        plan["_note"] = f"Style « {s['nom']} », clips et entrées choisis par lui dans l'appli Monteur."
    os.makedirs(os.path.dirname(cible), exist_ok=True)
    json.dump(plan, open(cible, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return {"plan": cible, "creneaux": len(plan["plans"]), "duree_s": g["duree_s"], "coupes_sur_une_basse": g["coupes_sur_une_basse"],
            "suite": "Remplir prise / clip / entree de chaque créneau avec SES clips, puis resolve_styles action=verifier."}


# ───────────────────────── vérification (lecture seule) ─────────────────────────
def verifier(chemin_plan, nom=None):
    """Compare un plan.json aux règles du style (clé _style du plan, ou `style`). Ne modifie rien."""
    plan = json.load(open(chemin_plan, encoding="utf-8"))
    s = style(nom or plan.get("_style") or "")
    R = s["plan"]; bons, corriger, savoir = [], [], []
    def test(ok, bon, pas_bon):
        (bons if ok else corriger).append(bon if ok else pas_bon)

    plans = plan.get("plans") or []
    t0 = float(plan.get("son_debut", 0)); drop = plan.get("drop")
    vides = [i + 1 for i, p in enumerate(plans) if not (p.get("clip") or p.get("prise"))]
    test(not vides, "tous les créneaux ont un clip", f"créneaux sans clip : {vides} (c'est lui qui choisit)")
    dossier = plan.get("dossier", "")
    perdus = [p["clip"] for p in plans if p.get("clip") and not os.path.exists(p["clip"] if os.path.isabs(p["clip"]) else os.path.join(dossier, p["clip"]))]
    if perdus:
        corriger.append(f"clips introuvables sur le disque : {perdus}")

    fins, prev, courts = [], t0, []
    for i, p in enumerate(plans):
        fin = float(p["morceaux"][-1][0])
        if fin - prev < COURT - 1e-6:
            courts.append(f"plan {i + 1} ({round(fin - prev, 2)} s)")
        fins.append(fin); prev = fin
    test(not courts, f"aucun plan sous {COURT} s", f"plans trop courts : {courts}")

    ref = _rythme(s)
    savoir.append(f"{len(plans)} plans, {round(prev - t0, 2)} s (le style de référence : {ref['plans']} plans, {ref['duree_s']} s)")
    if abs(len(plans) - ref["plans"]) > max(3, ref["plans"] // 4):
        savoir.append("nombre de plans loin de la référence : le rythme ne sera plus celui du style")

    if drop is not None:
        i_drop = next((i for i, f in enumerate(fins) if abs(f - float(drop)) < 0.5 / FPS), None)
        test(i_drop is not None, "une coupe tombe pile sur le drop", f"aucune coupe sur le drop ({drop} s)")
        if i_drop is not None and i_drop + 1 < len(plans):
            m = plans[i_drop + 1]["morceaux"]
            ramp = len(m) == 2 and float(m[0][1]) <= 45 and float(m[1][1]) >= 95
            veut = any(c.get("ramp") for c in s["creneaux"] if c["role"] == "drop")
            if veut:
                test(ramp, "ralenti 40 % sur le drop puis 100 % dans le même plan", "le plan du drop n'a pas son ralenti 40 % → 100 %")
            else:
                test(not ramp and len(m) == 1, "pas de ralenti sur le drop (voulu dans ce style)", "ralenti sur le drop : ce style n'en veut pas")
    else:
        corriger.append("clé drop absente")

    for cle, texte in (("noir_avant_drop", "images de noir avant le drop"), ("boucle", "boucle de fin (s)"),
                       ("fondu_fin", "fondu de fin"), ("impact", "impact sur les gros cuts")):
        if cle in R:
            test(plan.get(cle) == R[cle], f"{texte} : {R[cle]}", f"{texte} : {plan.get(cle)} au lieu de {R[cle]}")
    if plans and R.get("boucle"):
        besoin = float(plan.get("boucle", R["boucle"])) * float(plans[0]["morceaux"][0][1]) / 100    # au ralenti, la boucle consomme moins de clip
        test(float(plans[0].get("entree", 0)) >= besoin - 0.011,
             "le 1er plan démarre assez loin dans son clip pour la boucle",
             f"le 1er plan doit démarrer à au moins {round(besoin, 2)} s dans son clip (clé entree) pour la boucle")
    fin = [f[0] for f in plan.get("finition") or []]
    test("UltraSharpen" in fin, "netteté par plan (UltraSharpen)", "finition sans UltraSharpen")
    doublons = sorted(PELLICULE_PAR_PLAN & set(fin))
    test(not doublons, "une seule couche pellicule (Film Look Creator sur le nœud Timeline)", f"pellicule en double par plan : {doublons}")
    if plan.get("logo_visible"):
        corriger.append("clé logo_visible : à retirer (le filigrane reste discret)")
    if plan.get("filigrane_tilt") != R.get("filigrane_tilt"):
        savoir.append(f"filigrane_tilt = {plan.get('filigrane_tilt')} (règle du 04/12/2026 : {R.get('filigrane_tilt')}, Zoom 1) : à confirmer avec lui")

    son = plan.get("son") or ""
    son = son if os.path.isabs(son) else os.path.join(dossier, son)
    an = os.path.splitext(son)[0] + ".analyse.json"
    if os.path.exists(an):
        basses = [float(b) for b, f in json.load(open(an, encoding="utf-8"))["basses"]]
        hors = [f"plan {i + 1} → {round(f - t0, 2)} s" for i, f in enumerate(fins[:-1]) if min(abs(f - b) for b in basses) > 1.5 / FPS]
        savoir.append(f"coupes sur une basse mesurée : {len(fins) - 1 - len(hors)}/{len(fins) - 1}" + (f" ; à l'oreille : {hors}" if hors else ""))
    else:
        savoir.append("morceau pas encore analysé (studio commande=son) : coupes non comparées aux basses")
    return {"style": s["id"], "plan": chemin_plan, "ok": not corriger, "bons": bons, "a_corriger": corriger, "a_savoir": savoir,
            "interdits_du_style": s["interdits"]}
