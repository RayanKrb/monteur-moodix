"""tester.py — teste TOUTES les capacités de resolve_kit dans un projet Resolve à part (_TEST_MCP_RESOLVE).

Ne touche à aucun projet de l'utilisateur : sauvegarde le projet ouvert, travaille dans le projet de test,
puis rouvre le projet de départ. Résultats : TESTS.md (✅ / ❌ + détail) et _tests/ (fichiers produits).
Usage : python tester.py [--rapide]   (--rapide saute les fonctions IA longues)
"""
import os, sys, time, traceback, json
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import resolve_kit as K

RAPIDE = "--rapide" in sys.argv
OUT = os.path.join(HERE, "_tests"); os.makedirs(OUT, exist_ok=True)
import reglages as RG
SRC = os.environ.get("MCP_TEST_SRC") or os.path.join(RG.lire()["dossier_travail"], "PROJETS", "MONTAGE ECTOPLASMA")   # un dossier avec CLIPS\ et SONS\
CLIP_A, CLIP_B = os.path.join(SRC, "CLIPS", "PRISE_570.mp4"), os.path.join(SRC, "CLIPS", "PRISE_591.mp4")
SON = os.path.join(SRC, "SONS", "The Stranglers - Golden Brown (Slowed).mp3")
PROJET = "_TEST_MCP_RESOLVE"
res = []

def test(nom, fn):
    t = time.time()
    try:
        v = fn(); ok = bool(v) if not isinstance(v, tuple) else bool(v[0])
        det = v[1] if isinstance(v, tuple) else v
        res.append((ok, nom, str(det)[:160], round(time.time() - t, 1)))
    except Exception as e:
        res.append((False, nom, f"{type(e).__name__}: {e}"[:160], round(time.time() - t, 1)))
    print(("✅" if res[-1][0] else "❌"), nom, "—", res[-1][2])

r = K.resolve(); pm = r.GetProjectManager()
depart = pm.GetCurrentProject().GetName() if pm.GetCurrentProject() else None
pm.SaveProject()
S = {}

test("connexion Resolve Studio", lambda: (r.IsStudio(), r.GetVersionString()))
test("projet de test (créer/ouvrir)", lambda: (S.setdefault("p", K.connecter(PROJET)[1]).GetName() == PROJET, PROJET))
p = S["p"]
test("format vertical 1080x1920 24 i/s", lambda: (all(K.format_vertical(p).values()), K.format_vertical(p)))
test("import dans Master", lambda: (len(S.setdefault("m", K.importer(p, [CLIP_A, CLIP_B, SON]))) >= 3, len(S["m"])))
mA, mB, mS = (S["m"][K._norm(x)] for x in (CLIP_A, CLIP_B, SON))
test("infos média", lambda: (K.infos_media(mA)["Resolution"], K.infos_media(mA)))
test("timeline depuis modèle (Film Look Creator)", lambda: (
    any("Film Look" in str(x) for x in K.look_timeline(S.setdefault("t", K.timeline_depuis_modele(p, "TEST")))),
    K.look_timeline(S["t"])))
t = S["t"]
test("poser un clip original (2 s, entrée 1 s)", lambda: (
    (S.setdefault("a", K.poser(p, t, mA, 0, 2.0, 1.0))).GetDuration() == 48, S["a"].GetDuration()))
test("poser un clip ralenti à 60 % (durée gardée)", lambda: (
    (S.setdefault("b", K.poser(p, t, mB, 2.0, 2.0, 0.5, vitesse=60))).GetSpeed().get("Percentage") == 60
    and S["b"].GetDuration() == 48, (S["b"].GetSpeed(), S["b"].GetDuration())))
test("poser le son avec point d'entrée (211 s)", lambda: (
    abs((S.setdefault("s", K.poser_son(p, t, mS, 0, 4.0, 211.01))).GetSourceStartFrame() / 24 - 211.01) < 0.1,
    S["s"].GetSourceStartFrame() / 24))
a, b = S["a"], S["b"]
S["v1"] = [(i.GetName(), i.GetDuration()) for i in K.plans(t, 1)]
test("propriétés (zoom, pan, rotation, recadrage)", lambda: (
    K.proprietes(a, ZoomX=1.2, ZoomY=1.2, Pan=40.0, RotationAngle=3.0, CropTop=10.0) and
    abs(a.GetProperty("ZoomX") - 1.2) < 1e-3, {k: a.GetProperty(k) for k in ("ZoomX", "Pan", "RotationAngle", "CropTop")}))
test("remettre les propriétés à zéro", lambda: (
    K.proprietes(a, ZoomX=1.0, ZoomY=1.0, Pan=0.0, RotationAngle=0.0, CropTop=0.0), "ok"))
test("fondus image", lambda: (K.fondus(b, 0, 12), b.GetFades()))
test("marqueur", lambda: (K.marqueur(t, 1.0, "Red", "TEST", "note"), t.GetMarkers()))
test("couleur de plan", lambda: (K.couleur_plan(a, "Orange"), a.GetClipColor()))
test("ResolveFX disponibles dans Fusion", lambda: (
    len(S.setdefault("fx", K.resolvefx_disponibles())) > 100, f"{len(S['fx']) // 2} effets"))
test("Fusion : Transform animé + Grain + Glow sur un plan", lambda: (
    len(K.effet_plan(b, [("Transform", {"Size": [(0, 1.0), (47, 1.08)]}), ("FilmGrain", {}), ("Glow", {})],
                     os.path.join(OUT, "test_fx.comp"))) == 3, b.GetFusionCompNameList()))
test("Fusion : Film Look Creator sur un plan (outil ResolveFX)", lambda: (
    len(K.effet_plan(a, [("FilmLook", {})], os.path.join(OUT, "test_flc.comp"))) == 1, a.GetFusionCompNameList()))
test("réglages d'un ResolveFX (FilmGrain)", lambda: (
    S.setdefault("rg", K.reglages_outil(b.GetFusionCompByName(b.GetFusionCompNameList()[-1]).FindTool("FilmGrain1")
                                         or list(b.GetFusionCompByName(b.GetFusionCompNameList()[-1]).GetToolList(False, "ofx.com.blackmagicdesign.resolvefx.FilmGrain").values())[0])),
    list(S["rg"].values())[:12]))
test("LUT sur un plan", lambda: (K.lut(b, "Fantasy/ectoplasma_film.cube"), b.GetNodeGraph().GetLUT(1)))
test("CDL sur un plan", lambda: (K.cdl(a, slope=(1.05, 1.0, 0.95), saturation=1.1), "slope 1.05/1/0.95"))
test("version couleur", lambda: (K.version_couleur(a, "variante B"), a.GetVersionNameList(0)))
test("groupe couleur", lambda: (K.groupe_couleur(p, "TEST_GROUPE", [a, b])[0], [g.GetName() for g in p.GetColorGroupsList()]))
test("exporter le LUT d'un plan", lambda: (K.exporter_lut(b, os.path.join(OUT, "lut_plan.cube"), t=t),
                                            os.path.exists(os.path.join(OUT, "lut_plan.cube"))))
test("image fixe étalonnée (PNG)", lambda: (K.image_fixe(p, t, 2.5, os.path.join(OUT, "image.png")),
                                            os.path.exists(os.path.join(OUT, "image.png"))))
test("sauver un étalonnage en .drx", lambda: (K.sauver_still_drx(p, t, 2.5, OUT, "grade_test"), os.listdir(OUT)))
test("appliquer un .drx à un plan", lambda: (
    K.grade_drx(a, next(os.path.join(OUT, f) for f in os.listdir(OUT) if f.startswith("grade_test") and f.endswith(".drx"))),
    K.outils_noeuds(a.GetNodeGraph())))
test("copier l'étalonnage d'un plan à l'autre", lambda: (K.copier_etalonnage(b, [a]), K.outils_noeuds(a.GetNodeGraph())))
test("volume audio du plan son", lambda: (K.volume(S["s"], -3.0), S["s"].GetProperty("AudioVolume")))
test("normaliser l'audio (-14 LUFS)", lambda: (K.normaliser(t, [S["s"]], -14.0), t.GetNormalizeAudioModes()))
test("texte dans la composition d'un plan (Text+ + Merge)", lambda: (
    bool(K.texte_sur_plan(b, "TEST PLAN", os.path.join(OUT, "test_txt.comp"))), b.GetFusionCompNameList()))
test("texte en calque transparent sur sa piste (V4)", lambda: (
    bool(S.setdefault("ct", K.calque_texte(p, t, "TEST CALQUE", 0.5, 1.5, 4, OUT))), K.plans(t, 4) and
    [(i.GetName(), (i.GetStart() - t.GetStartFrame()) / 24) for i in K.plans(t, 4)]))
test("aplat de couleur sur sa piste (V5, 50 %)", lambda: (bool(K.calque_couleur(p, t, 3.5, 0.5, 5, OUT, "white", 50)),
    [(i.GetName(), (i.GetStart() - t.GetStartFrame()) / 24) for i in K.plans(t, 5)]))
test("V1 intacte après textes/aplats (rien poussé ni coupé)", lambda: (
    [(i.GetName(), i.GetDuration()) for i in K.plans(t, 1)] == S["v1"], [(i.GetName(), i.GetDuration()) for i in K.plans(t, 1)]))
test("transition (fondu enchaîné, sur une copie)", lambda: (
    bool(K.transition(K.plans(K.dupliquer_timeline(t, "TEST_TRANSITION"), 1)[0], "Cross Dissolve", "end", 12)), "ok"))
K.timeline(p, "TEST")
test("exporter timeline .drt / .edl / .fcpxml / .otio", lambda: (
    all(K.exporter_timeline(t, os.path.join(OUT, f"tl.{x}"), x) for x in ("drt", "edl", "fcpxml", "otio")),
    [f for f in os.listdir(OUT) if f.startswith("tl.")]))
test("importer une timeline .drt", lambda: (bool(K.importer_timeline(p, os.path.join(OUT, "tl.drt"), "TEST_IMPORT")),
                                            list(K.timelines(p))))
test("dupliquer une timeline", lambda: (bool(K.dupliquer_timeline(t, "TEST_COPIE")), list(K.timelines(p))))
test("clip composé", lambda: (bool(K.clip_compose(K.timeline(p, "TEST_COPIE"), K.plans(K.timeline(p, "TEST_COPIE"))[:2], "COMPO")), "ok"))
K.timeline(p, "TEST")
test("formats et codecs de rendu", lambda: (bool(S.setdefault("fmt", K.formats_rendu(p))), list(S["fmt"])[:10]))
test("presets de rendu", lambda: (bool(K.presets_rendu(p)), K.presets_rendu(p)[:8]))
test("rendu d'un extrait (0 → 4 s, 540x960)", lambda: (
    (S.setdefault("rd", K.rendre(p, t, OUT, "rendu_test", 540, 960, 0, 4)))[0].get("JobStatus") == "Complete", S["rd"]))
test("planche de contrôle du rendu", lambda: (os.path.exists(K.planche_mp4(S["rd"][1], os.path.join(OUT, "rendu_test.jpg"))), "ok"))
test("son à -14 LUFS (ffmpeg 2 passes)", lambda: (os.path.exists(K.loudnorm_fichier(S["rd"][1], os.path.join(OUT, "rendu_test_14lufs.mp4"))), "ok"))
test("sauvegarde du projet en .drp", lambda: (K.exporter_projet(PROJET, os.path.join(OUT, "projet_test.drp")), "ok"))
if not RAPIDE:
    v = K.timeline_vide(p, "TEST_IA"); x = K.poser(p, v, mB, 0, 3.0, 0.5)
    test("IA : stabilisation", lambda: (K.stabiliser(x), "ok"))
    test("IA : Smart Reframe", lambda: (K.recadrage_intelligent(x), "ok"))
    test("IA : détection des coupes (page Montage, attendue)", lambda: K.coupes_auto(p, v))
    test("timeline + plan pour les sous-titres", lambda: (
        bool(K.poser(p, S.setdefault("v2", K.timeline_vide(p, "TEST_SOUS_TITRES")), mB, 0, 4.0, 0)), "ok"))
    test("son posé pour les sous-titres", lambda: (bool(K.poser_son(p, S["v2"], mS, 0, 10.0, 214.0)),
                                                    [i.GetName() for i in K.plans(S["v2"], 1, "audio")]))
    test("IA : sous-titres depuis l'audio (anglais)", lambda: K.sous_titres_auto(p, S["v2"], "ENGLISH"))
K.sauver()

# rapport
ok = sum(1 for x in res if x[0])
lines = [f"# Tests resolve_kit — {time.strftime('%d/%m/%Y %H:%M')} — Resolve {r.GetVersionString()}",
         "", f"**{ok}/{len(res)} réussis.** Projet de test : `{PROJET}` (à part, aucun projet utilisateur touché).", "",
         "| | Capacité | Détail | s |", "|---|---|---|---|"]
lines += [f"| {'✅' if o else '❌'} | {n} | {d.replace('|', '/')} | {s} |" for o, n, d, s in res]
open(os.path.join(HERE, "TESTS.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
print(f"\n{ok}/{len(res)} réussis → TESTS.md")
depart = depart if depart and depart != PROJET else (RG.lire()["projet_resolve"] or None)
pm.LoadProject(depart); print("projet rouvert :", depart)
