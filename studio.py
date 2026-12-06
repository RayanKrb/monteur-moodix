"""studio.py — boîte à outils « clips Moodix → montage DaVinci Resolve », SANS prendre le contrôle de l'écran.

Usage :  python studio.py <commande> ...
  son      <morceau.mp3> [--debut S]     analyse le morceau ENTIER : sections, voix, basses, refrain → .json à côté
  planche  <dossier CLIPS> [--temps P P…] planche contact numérotée (ou, avec --temps, ce qui se passe de 0 à 4 s)
  monter   <plan.json>                   pose / remplace la timeline (clips ORIGINAUX entiers, vitesses, ramps, son)
  effets   <plan.json>                   Fusion à partir du drop : poussée lente + flash + glow (jamais de pulsation)
  look     <plan.json>                   LUT sur chaque plan + filigrane (le Film Look Creator vient du modèle)
  bruitages <plan.json>                  bruitages calés sur leur pic (drop, grosse basse, fin), pistes A2-A4
  boucle   <plan.json>                   boucle comme Guts : la fin s'enchaîne sur le début (TikTok)
  controle <plan.json> [debut fin]       rendu de contrôle dans _work + planche d'images (ne pas l'envoyer)
  exporter <plan.json> [--4k]            export final 1080x1920 (ou 2160x3840) + son normalisé à -14 LUFS
  tout     <plan.json>                   monter + effets + look + controle

Le plan.json décrit le montage (modèle : plans/ectoplasma_golden_brown.json, détails dans CLAUDE.md).
Tous les temps du plan sont des temps DANS LE MORCEAU (ceux que donne la commande « son »).
"""
import json, math, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.stdout.reconfigure(encoding="utf-8")
API = r"C:\ProgramData\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting"
os.environ.setdefault("RESOLVE_SCRIPT_API", API)
os.environ.setdefault("RESOLVE_SCRIPT_LIB", r"C:\Program Files\Blackmagic Design\DaVinci Resolve\fusionscript.dll")
sys.path.append(os.path.join(API, "Modules"))
LUT_DIR = r"C:\ProgramData\Blackmagic Design\DaVinci Resolve\Support\LUT"


# ───────────────────────────── commun ─────────────────────────────
def load_plan(path):
    plan = json.load(open(path, encoding="utf-8"))
    plan.setdefault("fps", 24)
    plan.setdefault("noir_avant_drop", 0)
    plan.setdefault("fondu_fin", 24)
    plan.setdefault("glow", [])
    plan["_path"] = os.path.abspath(path)
    d = plan["dossier"]
    plan["_work"] = os.path.join(d, "_work")
    os.makedirs(plan["_work"], exist_ok=True)
    return plan

def p_abs(plan, rel):
    return rel if os.path.isabs(rel) else os.path.join(plan["dossier"], rel)

def clip_path(plan, pl):
    return p_abs(plan, pl.get("clip") or f"CLIPS/PRISE_{pl['prise']}.mp4")

def resolve():
    import DaVinciResolveScript as dvr
    for _ in range(15):
        r = dvr.scriptapp("Resolve")
        if r and r.GetProjectManager():
            return r
        time.sleep(2)
    sys.exit("Resolve ne répond pas : l'ouvrir (Studio) puis relancer.")

def projet(r, plan, create=False):
    pm = r.GetProjectManager()
    p = pm.GetCurrentProject()
    name = plan.get("projet_resolve")
    if not name and p:                                           # pas de projet indiqué : celui qui est ouvert
        return p
    if not p or p.GetName() != name:
        p = pm.LoadProject(name) or (pm.CreateProject(name) if create else None)
    if not p:
        sys.exit(f"Projet Resolve « {name} » introuvable (le créer ou corriger projet_resolve).")
    return p

def timeline(p, plan):
    for i in range(p.GetTimelineCount()):
        t = p.GetTimelineByIndex(i + 1)
        if t.GetName() == plan["timeline"]:
            p.SetCurrentTimeline(t)
            return t
    sys.exit(f"Timeline « {plan['timeline']} » absente : lancer d'abord « monter ».")

def norm(p):
    return os.path.normcase(os.path.normpath(p or ""))

def tous_clips(f):
    """Clips d'un chutier et de tous ses sous-chutiers."""
    out = list(f.GetClipList() or [])
    for sub in f.GetSubFolderList() or []:
        out += tous_clips(sub)
    return out

def chutier(mp, plan):
    """Chutier de la vidéo (clé « chutier » du plan, ex. « VIDEO 2 - DRAGON ») : créé si besoin et rendu actif.
    Sans clé : Master. Le son et le filigrane partagés restent dans Master."""
    root = mp.GetRootFolder()
    nom = plan.get("chutier")
    if not nom:
        mp.SetCurrentFolder(root); return root
    f = next((x for x in root.GetSubFolderList() or [] if x.GetName() == nom), None) or mp.AddSubFolder(root, nom)
    mp.SetCurrentFolder(f); return f

def segments(plan):
    """Liste des morceaux posés : dict(prise, src, rec, nf, speed, plan_idx). rec/nf en images d'edit."""
    fps, t0 = plan["fps"], plan["son_debut"]
    E = lambda t: round((t - t0) * fps)
    drop = E(plan["drop"]) if plan.get("drop") else None
    out, prev = [], 0
    for k, pl in enumerate(plan["plans"]):
        src = pl.get("entree", 0.0) * fps
        for end, speed in pl["morceaux"]:
            e = E(end)
            if drop is not None and e == drop and prev < drop and plan["noir_avant_drop"]:
                e -= plan["noir_avant_drop"]                       # trou noir juste avant le drop
            nf = e - prev
            out.append(dict(prise=pl.get("prise"), path=clip_path(plan, pl), src=round(src), rec=prev, nf=nf,
                            speed=speed, k=k, note=pl.get("note", "")))
            src += nf * speed / 100
            prev = E(end)
    return out


# ───────────────────────────── son ─────────────────────────────
def cmd_son(path, debut=None):
    import librosa, numpy as np
    sr, hop = 22050, 512
    y, _ = librosa.load(path, sr=sr, mono=True)
    dur = len(y) / sr
    S = np.abs(librosa.stft(y, hop_length=hop))
    fr = librosa.fft_frequencies(sr=sr)
    low = S[fr < 150].sum(0); low = low / low.max()
    t = librosa.frames_to_time(np.arange(len(low)), sr=sr, hop_length=hop)
    pk = librosa.util.peak_pick(low, pre_max=10, post_max=10, pre_avg=20, post_avg=20, delta=0.12, wait=10)
    basses = [(round(float(t[i]), 2), round(float(low[i]), 2)) for i in pk]
    h, _ = librosa.effects.hpss(y)
    Sh = np.abs(librosa.stft(h, hop_length=hop))
    voix = Sh[(fr > 300) & (fr < 3400)].sum(0)
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    st = int(sr / hop)                                      # ~1 s
    par_s = [(i, round(float(rms[i*st:(i+1)*st].mean() / rms.mean()), 2),
              round(float(voix[i*st:(i+1)*st].mean() / voix.mean()), 2)) for i in range(int(dur))]
    mf = librosa.feature.mfcc(y=y, sr=sr, hop_length=hop)
    sec = [round(float(x), 1) for x in librosa.frames_to_time(
        librosa.segment.agglomerative(mf, max(4, int(dur // 18))), sr=sr, hop_length=hop)]
    tempo = float(np.atleast_1d(librosa.beat.beat_track(y=y, sr=sr)[0])[0])
    # passages chantés forts (voix > 1.25 et énergie > 1.0 pendant >= 8 s)
    forts, cur = [], None
    for s, e, v in par_s:
        ok = v > 1.25 and e > 1.0
        if ok and cur is None: cur = s
        if not ok and cur is not None:
            if s - cur >= 8: forts.append((cur, s))
            cur = None
    res = dict(fichier=path, duree=round(dur, 2), tempo_estime=round(tempo, 1), sections=sec,
               passages_chantes_forts=forts, basses=basses, energie_voix_par_seconde=par_s)
    out = os.path.splitext(path)[0] + ".analyse.json"
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{os.path.basename(path)} : {dur:.1f} s, ~{tempo:.0f} BPM (estimation)")
    print("sections :", sec)
    print("passages chantés forts (meilleurs candidats) :", forts or "aucun net → voir energie_voix_par_seconde")
    if debut is not None:
        print(f"basses à partir de {debut} s (temps morceau → temps edit) :")
        print("  " + "  ".join(f"{b}→{b - debut:.2f}" for b, _ in basses if debut <= b <= debut + 60))
    print("analyse complète :", out)


# ───────────────────────────── planche ─────────────────────────────
def cmd_planche(dossier, temps=None):
    import cv2, glob
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.truetype("arialbd.ttf", 26)
    work = os.path.join(os.path.dirname(os.path.abspath(dossier)), "_work"); os.makedirs(work, exist_ok=True)
    def frame(p, t, w, h):
        cap = cv2.VideoCapture(p); n = int(cap.get(7)); cap.set(1, min(n - 1, int(t * 24))); ok, fr = cap.read()
        return Image.fromarray(cv2.cvtColor(cv2.resize(fr, (w, h)), cv2.COLOR_BGR2RGB))
    if temps:
        T = [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5, 3.95]; W, H = 120, 213
        im = Image.new("RGB", (len(T) * W, len(temps) * H)); d = ImageDraw.Draw(im)
        for r_, p in enumerate(temps):
            for c, t in enumerate(T):
                im.paste(frame(os.path.join(dossier, f"PRISE_{p}.mp4"), t, W, H), (c * W, r_ * H))
                d.text((c * W + 3, r_ * H + 2), f"{p} {t}", fill="yellow", font=ImageFont.truetype("arialbd.ttf", 16))
        out = os.path.join(work, "planche_temps.jpg")
    else:
        fs = sorted(glob.glob(os.path.join(dossier, "*.mp4"))); cols, W, H = 13, 180, 320
        im = Image.new("RGB", (cols * W, ((len(fs) + cols - 1) // cols) * H)); d = ImageDraw.Draw(im)
        for i, p in enumerate(fs):
            x, y = (i % cols) * W, (i // cols) * H
            im.paste(frame(p, 2.0, W, H), (x, y))
            lab = os.path.basename(p).replace("PRISE_", "").replace(".mp4", "")
            d.rectangle([x, y, x + 14 * len(lab) + 10, y + 34], fill="black"); d.text((x + 4, y + 2), lab, fill="yellow", font=f)
        out = os.path.join(work, "planche.jpg")
    im.save(out, quality=88); print(out)


# ───────────────────────────── monter ─────────────────────────────
def cmd_monter(plan):
    r = resolve(); p = projet(r, plan, create=True); mp = p.GetMediaPool(); fps = plan["fps"]
    root = mp.GetRootFolder()
    have = {norm(c.GetClipProperty("File Path")): c for c in tous_clips(root) if c.GetClipProperty("File Path")}
    son = p_abs(plan, plan["son"])
    segs = segments(plan)
    need = sorted({s["path"] for s in segs} | {son})
    miss = [x for x in need if norm(x) not in have]
    chutier(mp, plan)                                                  # un chutier par vidéo (clé « chutier »)
    for it in (mp.ImportMedia(miss) if miss else []) or []:
        have[norm(it.GetClipProperty("File Path"))] = it
    old = [p.GetTimelineByIndex(i + 1) for i in range(p.GetTimelineCount())]
    old = [t for t in old if t.GetName() == plan["timeline"]]
    if old:
        mp.DeleteTimelines(old)                                        # une seule timeline par montage
    p.SetSetting("timelineResolutionWidth", "1080"); p.SetSetting("timelineResolutionHeight", "1920")
    p.SetSetting("timelineFrameRate", str(fps))
    # timeline créée depuis le MODÈLE .drt : son nœud Timeline porte déjà le Film Look Creator 35 mm
    # (posé sur le nœud Timeline, PAS par plan : par plan il délave les rouges)
    modele = os.path.join(HERE, "looks", "MODELE_timeline_FilmLook35mm.drt")
    tl = None
    if plan.get("film_look", True) and os.path.exists(modele):
        tl = mp.ImportTimelineFromFile(modele, {"timelineName": plan["timeline"]})
        if tl and tl.GetName() != plan["timeline"]:
            tl.SetName(plan["timeline"])                       # l'import garde le nom du modèle
    tl = tl or mp.CreateEmptyTimeline(plan["timeline"])
    p.SetCurrentTimeline(tl); t0 = tl.GetStartFrame()
    drop = round((plan["drop"] - plan["son_debut"]) * fps) if plan.get("drop") else None
    for s in segs:
        clip = have[norm(s["path"])]
        n_src = int(clip.GetClipProperty("Frames") or 0)
        it = mp.AppendToTimeline([{"mediaPoolItem": clip, "trackIndex": 1, "mediaType": 1, "startFrame": s["src"],
                                   "endFrame": s["src"] + s["nf"], "recordFrame": t0 + s["rec"]}])[0]
        if s["speed"] != 100:                 # SetSpeed GARDE la durée : on a posé la durée pleine
            it.SetSpeed({"Percentage": float(s["speed"]), "RippleTimeline": False})
            it.SetProperty("RetimeProcess", r.RETIME_OPTICAL_FLOW)
        if clip.GetClipProperty("Resolution") and not clip.GetClipProperty("Resolution").startswith(("1088", "1080")):
            it.SetProperty("ZoomX", 1.02); it.SetProperty("ZoomY", 1.02)   # pi H3 768x1344 : pas de bande
        it.SetClipColor("Orange" if s["speed"] <= 45 else ("Blue" if drop is None or s["rec"] < drop else "Purple"))
        fin_src = s["src"] + s["nf"] * s["speed"] / 100
        warn = f"  ⚠ dépasse la fin du clip ({fin_src / fps:.2f} s > {n_src / fps:.2f} s)" if n_src and fin_src > n_src else ""
        print(f"  {s['rec'] / fps:6.2f} → {(s['rec'] + s['nf']) / fps:6.2f} s  PRISE {s['prise']}  {s['speed']:3d} %  {s['note']}{warn}")
    end = segs[-1]["rec"] + segs[-1]["nf"]
    tl.GetItemListInTrack("video", 1)[-1].SetFades({"FadeOut": plan["fondu_fin"]})
    a = mp.AppendToTimeline([{"mediaPoolItem": have[norm(son)], "trackIndex": 1, "mediaType": 2,
                              "startFrame": round(plan["son_debut"] * fps), "endFrame": round(plan["son_debut"] * fps) + end,
                              "recordFrame": t0}])[0]
    a.SetFades({"FadeOut": plan["fondu_fin"]})
    for key, col, lab in (("drop", "Red", "DROP"), ("grosse_basse", "Red", "GROSSE BASSE")):
        if plan.get(key):
            tl.AddMarker(round((plan[key] - plan["son_debut"]) * fps), col, lab, f"{plan[key]} s dans le morceau", 1)
    r.GetProjectManager().SaveProject()
    print(f"timeline « {plan['timeline']} » : {len(plan['plans'])} plans, {end / fps:.2f} s")


# ───────────────────────────── effets ─────────────────────────────
def espacer_noeuds(path, pas=110):
    """La composition sauvegardée n'a aucune position → tous les nœuds empilés en (0,0) dans la page Fusion.
    On écrit une position par nœud, dans l'ordre de la chaîne (MediaIn … MediaOut), de gauche à droite."""
    import re
    txt = open(path, encoding="utf-8").read()
    lines = txt.split("\n"); out = []; x = 0; depth_tool = None
    for ln in lines:
        m = re.match(r"^(\t\t)(\w+) = ([\w.]+) \{\s*$", ln)
        if m and depth_tool is None:
            depth_tool = m.group(3); out.append(ln); continue          # type de l'outil
        if depth_tool is not None and ln == "\t\t},":
            if depth_tool not in ("BezierSpline", "PolyPath", "XYPath"):  # courbes d'animation : pas de place
                prev = out[-1].rstrip()
                if prev and not prev.endswith((",", "{")):             # ex. « Version = 1 » sans virgule :
                    out[-1] = out[-1].rstrip() + ","                   # sinon le .comp est invalide → vide
                out.append(f"\t\t\tViewInfo = OperatorInfo {{ Pos = {{ {x}, 0 }} }},")
                x += pas
            depth_tool = None
        out.append(ln)
    open(path, "w", encoding="utf-8").write("\n".join(out))

def stats_plan(path, src0, n, k=6):
    """Luminosité et saturation moyennes de la partie utilisée d'un clip (avant étalonnage)."""
    import cv2, numpy as np
    cap = cv2.VideoCapture(path); L, S = [], []
    for j in range(k):
        cap.set(1, int(src0 + n * (j + 0.5) / k)); ok, fr = cap.read()
        if not ok: continue
        hsv = cv2.cvtColor(cv2.resize(fr, (135, 240)), cv2.COLOR_BGR2HSV)
        L.append(hsv[..., 2].mean() / 255); S.append(hsv[..., 1].mean() / 255)
    return (sum(L) / len(L), sum(S) / len(S)) if L else (None, None)

def cmd_effets(plan):
    r = resolve(); p = projet(r, plan); tl = timeline(p, plan); fps = plan["fps"]; t0 = tl.GetStartFrame()
    comps = os.path.join(plan["_work"], "comps"); os.makedirs(comps, exist_ok=True)
    E = lambda t: round((t - plan["son_debut"]) * fps)
    DROP = E(plan["drop"]) if plan.get("drop") else 0
    HITS = [E(plan[k]) for k in ("drop", "grosse_basse") if plan.get(k)]
    items = tl.GetItemListInTrack("video", 1)
    glow = {f"PRISE_{g}.mp4" for g in plan["glow"]}

    # ÉQUILIBRE COULEUR : chaque plan rapproché de la luminosité / saturation MÉDIANES de la vidéo
    # (doux : exposant 0,6 / 0,5, bornes ±15-20 %) → plus de plan trop sombre ou terne à côté d'un autre.
    eq = plan.get("equilibre", True); st = {}
    if eq:
        for i, it in enumerate(items):
            sp = (it.GetSpeed() or {}).get("Percentage", 100) or 100
            st[i] = stats_plan(it.GetMediaPoolItem().GetClipProperty("File Path"), it.GetSourceStartFrame(),
                               max(1, int(it.GetDuration() * sp / 100)))
        Ls = sorted(v[0] for v in st.values() if v[0]); Ss = sorted(v[1] for v in st.values() if v[1])
        tL, tS = Ls[len(Ls) // 2], Ss[len(Ss) // 2]

    vitesse = {"sp": 100.0}     # vitesse du plan en cours

    def keys(tool, inp, vals, temps_comp=False):
        # Sur un plan ralenti/accéléré, la composition Fusion compte en images du CLIP SOURCE (40 % : 6 images de comp
        # pour 15 de timeline). Une courbe écrite en images de timeline n'est alors jouée qu'en partie → saut de
        # cadrage au raccord des 2 morceaux d'un ramp. On ré-échantillonne donc en temps de comp (sauf temps_comp=True).
        sp = vitesse["sp"]
        if not temps_comp and abs(sp - 100) > 0.5 and len(vals) > 1:
            nc = max(1, round((len(vals) - 1) * sp / 100)) + 1
            vals = [vals[min(len(vals) - 1, round(c * 100 / sp))] for c in range(nc - 1)] + [vals[-1]]
        tool.AddModifier(inp, "BezierSpline")
        for f, v in enumerate(vals):
            if f in (0, len(vals) - 1) or abs(v - vals[f - 1]) > 1e-4 or abs(v - vals[min(f + 1, len(vals) - 1)]) > 1e-4:
                tool.SetInput(inp, v, f)

    # finition appliquée à TOUS les plans (même l'accroche et la fin, qui restent sans effet caméra) :
    # ex. "finition": [["UltraSharpen", {}]] → outils Fusion / ResolveFX ajoutés en bout de chaîne
    finition = plan.get("finition") or []
    import resolve_kit as K
    fx = K.resolvefx_disponibles()

    # noms LISIBLES dans la page Fusion (il veut voir ce qui a été fait) — identifiants Fusion : sans accent ni espace
    NOMS = {"UltraSharpen": "NETTETE", "HalationPlugin": "HALO", "Vignette": "VIGNETTE", "FilmGrain": "GRAIN",
            "Glow": "GLOW", "FilmLook": "FILM_LOOK", "LensFlareV2": "FLARE", "Lightray": "RAYONS"}

    def nommer(comp, tool, nom, x):
        tool.SetAttrs({"TOOLS_Name": nom})
        try:
            comp.CurrentFrame.FlowView.SetPos(tool, x, 0)      # nœuds alignés de gauche à droite
        except Exception:
            pass

    def ajouter_finition(comp, last, x0):
        for x, (nom, reglages) in enumerate(finition, start=x0):
            tool = comp.AddTool(fx.get(nom, nom), x, 0)
            K._brancher(tool, last)
            for k, v in (reglages or {}).items():
                tool.SetInput(k, v)
            nommer(comp, tool, NOMS.get(nom, nom.upper()), x)
            last = tool
        return last

    def equilibre(comp, last, i):
        if not eq or not st.get(i, (None,))[0]:
            return last, ""
        L, S = st[i]
        g = min(1.18, max(0.85, (tL / L) ** 0.6)); s = min(1.2, max(0.85, (tS / S) ** 0.5))
        bc = comp.AddTool("BrightnessContrast", 0, 0); K._brancher(bc, last)
        bc.SetInput("Gain", g); bc.SetInput("Saturation", s)
        nommer(comp, bc, "EQUILIBRE_COULEUR", 1)
        return bc, f" + équilibre (lumière ×{g:.2f}, saturation ×{s:.2f})"

    def placer_bouts(comp, mi, mo, x_fin):
        try:
            fv = comp.CurrentFrame.FlowView; fv.SetPos(mi, 0, 0); fv.SetPos(mo, x_fin, 0)
        except Exception:
            pass

    def valider(it, comp, i):
        old = it.GetFusionCompNameList() or []
        path = os.path.join(comps, f"plan_{i:02d}.comp"); comp.Save(path)   # sinon le rendu ignore l'effet
        espacer_noeuds(path)                                                 # nœuds alignés et espacés
        it.ImportFusionComp(path); names = it.GetFusionCompNameList(); it.LoadFusionCompByName(names[-1])
        for o in old + names[:-1]:
            if o != names[-1]: it.DeleteFusionCompByName(o)
        c = it.GetFusionCompByName(names[-1])                       # sécurité : une composition vide = effets perdus
        n_outils = len([x for x in (c.GetToolList(False) or {}).values() if x.ID != "BezierSpline"]) if c else 0
        if n_outils <= 2:
            print(f"  ⚠ PLAN {i} ({it.GetName()}) : composition VIDE après import — vérifier {path}")

    for i, it in enumerate(items):
        a, n = it.GetStart() - t0, it.GetDuration()
        vitesse["sp"] = float((it.GetSpeed() or {}).get("Percentage", 100) or 100)
        if a < DROP or i == len(items) - 1:
            comp = it.AddFusionComp(); mi, mo = comp.FindTool("MediaIn1"), comp.FindTool("MediaOut1")
            comp.Lock(); src, eqt = equilibre(comp, mi, i)
            mo.ConnectInput("Input", ajouter_finition(comp, src, 2))
            placer_bouts(comp, mi, mo, len(finition) + 2); comp.Unlock(); valider(it, comp, i)
            print(f"{i:2d} {a / fps:6.2f}s  {'accroche' if a < DROP else 'fin'} : brut{eqt}{' + finition' if finition else ''}"); continue
        j0 = i
        while j0 > 0 and items[j0 - 1].GetName() == it.GetName() and items[j0 - 1].GetEnd() == items[j0].GetStart(): j0 -= 1
        j1 = i
        while j1 + 1 < len(items) and items[j1 + 1].GetName() == it.GetName() and items[j1 + 1].GetStart() == items[j1].GetEnd(): j1 += 1
        A, N = items[j0].GetStart() - t0, items[j1].GetEnd() - items[j0].GetStart()   # plan entier (ramp = 1 courbe)
        hit = next((h for h in HITS if A <= h < A + N), None)
        size, gain = [], []
        for f0 in range(n):
            fr = f0 + (a - A); u = fr / max(1, N - 1)
            size.append(1.02 + 0.045 * u * u * (3 - 2 * u))                # poussée lente, AUCUNE pulsation
            gain.append(1.0 + (0.6 * math.exp(-(fr - (hit - A)) / 2.0) if hit is not None and fr >= hit - A else 0))
        old = it.GetFusionCompNameList() or []
        comp = it.AddFusionComp(); mi, mo = comp.FindTool("MediaIn1"), comp.FindTool("MediaOut1")
        comp.Lock()
        src, eqt = equilibre(comp, mi, i)
        tr = comp.AddTool("Transform", 1, 0); tr.ConnectInput("Input", src); keys(tr, "Size", size)
        nommer(comp, tr, "POUSSEE_LENTE", 1)
        bc = comp.AddTool("BrightnessContrast", 2, 0); bc.Input = tr.Output; keys(bc, "Gain", gain)
        bc.SetInput("Saturation", 1.08); bc.SetInput("Contrast", 0.05); last = bc
        nommer(comp, bc, "FLASH_LUMIERE" if hit is not None else "LUMIERE", 2)
        x = 3; extra = ""
        # IMPACT (drop, grosse basse) : sur le morceau qui démarre PILE sur le coup — coup de zoom qui se pose en
        # 8 images + flou de zoom qui s'éteint en 6 images. Un seul coup sur un vrai impact, jamais rythmique.
        if plan.get("impact", True) and hit is not None and hit == a:
            force = 1.0 if hit == DROP else float(plan.get("impact_force_grosse_basse", 0.6))
            iz = comp.AddTool("Transform", x, 0); iz.ConnectInput("Input", last)
            # impact écrit en temps de COMP, et qui se pose TOUJOURS avant la fin du morceau (sinon saut au raccord)
            nc = max(2, round(n * vitesse["sp"] / 100)); dz = max(1, min(8, nc - 1))
            keys(iz, "Size", [1.0 + 0.12 * force * (1 - min(1, f / dz)) ** 2 for f in range(nc)], temps_comp=True)
            nommer(comp, iz, "IMPACT_ZOOM", x); last = iz; x += 1
            # flou de zoom NATIF Fusion (DirectionalBlur type Zoom) : le ResolveFX « ZoomBlur » ignore son animation
            # dans Fusion (bloqué à sa 1re valeur → tout le ralenti flou, puis net d'un coup au raccord).
            zb = comp.AddTool("DirectionalBlur", x, 0)
            if zb:
                zb.ConnectInput("Input", last); zb.SetInput("Type", 3)      # 3 = Zoom
                zc = plan.get("impact_centre", {}).get(it.GetName().replace("PRISE_", "").replace(".mp4", ""), [0.5, 0.5])
                zb.SetInput("Center", {1: float(zc[0]), 2: float(zc[1])})
                keys(zb, "Length", [0.08 * force * max(0.0, 1 - f / min(3, dz)) for f in range(nc)], temps_comp=True)
                nommer(comp, zb, "FLOU_IMPACT", x); last = zb; x += 1
            extra += " + IMPACT"
        if it.GetName() in glow:
            sg = comp.AddTool("SoftGlow", x, 0); sg.Input = last.Output; last = sg
            sg.SetInput("Gain", 0.6); sg.SetInput("Threshold", 0.6); nommer(comp, sg, "GLOW", x); x += 1
        # RAYONS de lumière depuis le point lumineux du plan : "rayons": {"586": [x, y], …} (x,y Fusion, y vers le haut)
        ray = (plan.get("rayons") or {}).get(it.GetName().replace("PRISE_", "").replace(".mp4", ""))
        if ray:
            lr = comp.AddTool(fx.get("Lightray", "Lightray"), x, 0)
            if lr:
                K._brancher(lr, last)
                for k, v in {"threshold": 0.55, "length": 0.45, "brightness": 0.22, "soften": 0.1}.items():
                    lr.SetInput(k, v)
                lr.SetInput("xyPosition", {1: float(ray[0]), 2: float(ray[1]), 3: 0.0})
                nommer(comp, lr, "RAYONS", x); last = lr; x += 1; extra += " + rayons"
        last = ajouter_finition(comp, last, x)
        mo.ConnectInput("Input", last); placer_bouts(comp, mi, mo, x + len(finition)); comp.Unlock()
        valider(it, comp, i)
        print(f"{i:2d} {a / fps:6.2f}s  poussée lente{' + glow' if it.GetName() in glow else ''}{' + FLASH' if hit is not None and A == a else ''}"
              f"{extra}{eqt}{' + finition' if finition else ''}  {it.GetName()}")
    r.GetProjectManager().SaveProject()


# ───────────────────────────── look ─────────────────────────────
def cmd_look(plan):
    r = resolve(); p = projet(r, plan); tl = timeline(p, plan); mp = p.GetMediaPool()
    p.RefreshLUTList()
    lut = plan.get("lut")
    if lut and not os.path.exists(os.path.join(LUT_DIR, lut)):
        src = os.path.join(HERE, "looks", os.path.basename(lut))
        if os.path.exists(src):
            os.makedirs(os.path.dirname(os.path.join(LUT_DIR, lut)), exist_ok=True)
            import shutil; shutil.copy(src, os.path.join(LUT_DIR, lut)); p.RefreshLUTList()
    # Film Look Creator : il est sur le nœud Timeline (timeline créée depuis le modèle .drt par « monter »).
    # NE JAMAIS appliquer un .drx au nœud Timeline (plantage de Resolve) ni poser le FLC par plan (rouges délavés).
    tg = tl.GetNodeGraph(); tools = []
    for k in range(1, (tg.GetNumNodes() or 0) + 1):
        tools += tg.GetToolsInNode(k) or []
    flc = any("Film Look" in x for x in tools)
    ok = sum(1 for it in tl.GetItemListInTrack("video", 1) if not lut or it.GetNodeGraph().SetLUT(1, lut))
    print(f"look : LUT {lut or '—'} sur {ok} plans · Film Look Creator 35 mm sur le nœud Timeline : {'oui' if flc else 'NON (timeline pas créée depuis le modèle)'}")
    wm = plan.get("filigrane")
    if wm:
        c = next((c for c in tous_clips(mp.GetRootFolder()) if c.GetName().startswith(wm)), None)
        if not c:
            print(f"filigrane « {wm} » absent du Master : ignoré")
        else:
            while tl.GetTrackCount("video") < 3: tl.AddTrack("video")
            for x in tl.GetItemListInTrack("video", 3) or []: tl.DeleteClips([x])
            # le logo couvre TOUTE la vidéo : on le repose bout à bout s'il est plus court qu'elle
            t0 = tl.GetStartFrame(); fin = tl.GetItemListInTrack("video", 1)[-1].GetEnd(); pos = t0
            n_logo = int(c.GetClipProperty("Frames") or 0) or 10 ** 6
            k = 0
            while pos < fin:
                n = min(fin - pos, n_logo)
                w = mp.AppendToTimeline([{"mediaPoolItem": c, "trackIndex": 3, "mediaType": 1, "startFrame": 0,
                                          "endFrame": n, "recordFrame": pos}])[0]
                w.SetProperty("Tilt", float(plan.get("filigrane_tilt", 360)))
                pos = w.GetEnd(); k += 1
            print(f"filigrane V3 : {k} morceau(x) jusqu'à {(pos - t0) / plan['fps']:.2f} s")
    # LOGO VISIBLE : un filigrane en clip composé peut être à ~5 % d'opacité (invisible) et Resolve ignore les
    # nœuds Fusion posés sur un clip composé → on recrée le logo à l'identique (Bahnschrift Bold Condensed 58,
    # centré en 540,1040) en calque transparent sur V4, plus opaque et avec une ombre douce.
    lv = plan.get("logo_visible")
    if lv:
        logo_visible(plan, p, tl, mp, lv)
    r.GetProjectManager().SaveProject()


def cmd_bruitages(plan):
    """Bruitages calés : le PIC de chaque son tombe pile sur son repère ("drop", "grosse_basse", "fin" = début du
    dernier plan, ou un temps dans le morceau). Pistes audio A2+ (la musique reste seule sur A1), volume en dB.
    plan["bruitages"] = [{"fichier": "SONS/bruitages/sfx_boom.wav", "sur": "drop", "pic": 0.07, "piste": 3, "volume_db": -2}, …]"""
    r = resolve(); p = projet(r, plan); tl = timeline(p, plan); mp = p.GetMediaPool(); fps = plan["fps"]
    t0 = tl.GetStartFrame(); items = tl.GetItemListInTrack("video", 1); fin = items[-1].GetEnd() - t0
    reperes = {"drop": plan.get("drop"), "grosse_basse": plan.get("grosse_basse")}
    root = mp.GetRootFolder(); chutier(mp, plan)
    sons = plan.get("bruitages") or []
    n_pistes = max([b.get("piste", 2) for b in sons] + [1])
    while tl.GetTrackCount("audio") < n_pistes:
        tl.AddTrack("audio", "stereo")
    for k in range(2, tl.GetTrackCount("audio") + 1):                # on repart de zéro (relançable)
        for it in tl.GetItemListInTrack("audio", k) or []:
            tl.DeleteClips([it])
    for b in sons:
        path = p_abs(plan, b["fichier"])
        m = next((c for c in tous_clips(root) if norm(c.GetClipProperty("File Path")) == norm(path)), None) or mp.ImportMedia([path])[0]
        sur = b.get("sur", "drop")
        if sur == "fin":
            cible = items[-1].GetStart() - t0
        else:
            t_morceau = reperes.get(sur) if isinstance(sur, str) else float(sur)
            cible = round((t_morceau - plan["son_debut"]) * fps)
        debut = cible - round(b.get("pic", 0) * fps)
        s0 = max(0, -debut); debut = max(0, debut)
        # durée RÉELLE du son (la propriété « Frames » de Resolve est fausse pour l'audio → tout était coupé à 3 s)
        dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                             capture_output=True, text=True).stdout.strip()
        n_src = round(float(dur or b.get("duree", 3)) * fps)
        n = min(n_src - s0, fin - debut)
        it = mp.AppendToTimeline([{"mediaPoolItem": m, "trackIndex": int(b.get("piste", 2)), "mediaType": 2,
                                   "startFrame": s0, "endFrame": s0 + n, "recordFrame": t0 + debut}])[0]
        it.SetProperty("AudioVolume", float(b.get("volume_db", 0)))
        if b.get("fondu_sortie"): it.SetFades({"FadeOut": int(b["fondu_sortie"])})
        print(f"  A{b.get('piste', 2)}  {debut / fps:6.2f} s  {os.path.basename(path):28s} pic sur {sur} ({cible / fps:.2f} s)  {b.get('volume_db', 0):+.0f} dB")
    for k in range(2, tl.GetTrackCount("audio") + 1):
        tl.SetTrackName("audio", k, {2: "AMBIANCE", 3: "IMPACTS", 4: "SOUFFLES"}.get(k, f"BRUITAGES {k}"))
    r.GetProjectManager().SaveProject()


def cmd_boucle(plan):
    """BOUCLE comme sur Guts : après le dernier plan, on pose les `boucle` s d'images qui PRÉCÈDENT la toute première
    image de la vidéo (même clip, même vitesse) + la musique qui mène pile au début → la vidéo s'enchaîne sur
    elle-même quand TikTok la relance. Il faut que le 1er plan commence au moins `boucle` s après le début de son clip.
    Pas de fondu au noir à la fin (sinon la boucle se voit). Le logo V3 est prolongé sur la queue."""
    r = resolve(); p = projet(r, plan); tl = timeline(p, plan); mp = p.GetMediaPool(); fps = plan["fps"]
    t0 = tl.GetStartFrame(); v1 = tl.GetItemListInTrack("video", 1)
    d = round(float(plan.get("boucle", 0.5)) * fps)
    premier = v1[0]; sp = (premier.GetSpeed() or {}).get("Percentage", 100) or 100
    # queue déjà posée ? (un plan du même clip que le premier, en dernier) → on la retire avant de la refaire
    if len(v1) > 2 and v1[-1].GetName() == premier.GetName() and v1[-1].GetDuration() <= d + 1:
        tl.DeleteClips([v1[-1]]); v1 = tl.GetItemListInTrack("video", 1)
    fin = v1[-1].GetEnd()
    src_debut = premier.GetSourceStartFrame()
    n_src = round(d * sp / 100)
    if src_debut < n_src:
        print(f"⚠ boucle impossible : le 1er plan commence à {src_debut} images de son clip (il en faut {n_src})"); return
    v1[-1].SetFades({"FadeOut": 0})
    q = mp.AppendToTimeline([{"mediaPoolItem": premier.GetMediaPoolItem(), "trackIndex": 1, "mediaType": 1,
                              "startFrame": src_debut - n_src, "endFrame": src_debut - n_src + d, "recordFrame": fin}])[0]
    if sp != 100:
        q.SetSpeed({"Percentage": float(sp), "RippleTimeline": False})
        q.SetProperty("RetimeProcess", r.RETIME_OPTICAL_FLOW)
    q.SetClipColor("Brown")
    # musique : les `boucle` s qui précèdent le début de l'extrait, collées après la fin
    a1 = tl.GetItemListInTrack("audio", 1)
    if len(a1) > 1:
        tl.DeleteClips(a1[1:])
    a1[0].SetFades({"FadeOut": 0})
    son = a1[0].GetMediaPoolItem(); sd = round(plan["son_debut"] * fps)
    mp.AppendToTimeline([{"mediaPoolItem": son, "trackIndex": 1, "mediaType": 2, "startFrame": sd - d, "endFrame": sd,
                          "recordFrame": fin}])
    # logo V3 prolongé
    v3 = tl.GetItemListInTrack("video", 3) or []
    if v3 and v3[-1].GetEnd() < fin + d:
        mp.AppendToTimeline([{"mediaPoolItem": v3[-1].GetMediaPoolItem(), "trackIndex": 3, "mediaType": 1,
                              "startFrame": 0, "endFrame": fin + d - v3[-1].GetEnd(), "recordFrame": v3[-1].GetEnd()}])
        tl.GetItemListInTrack("video", 3)[-1].SetProperty("Tilt", float(plan.get("filigrane_tilt", 360)))
    r.GetProjectManager().SaveProject()
    print(f"boucle : {d / fps:.2f} s ({premier.GetName()} images {src_debut - n_src}→{src_debut}, {sp:.0f} %) après {(fin - t0) / fps:.2f} s"
          f" + musique {plan['son_debut'] - d / fps:.2f}→{plan['son_debut']:.2f} s · durée totale {(fin + d - t0) / fps:.2f} s")


def logo_visible(plan, p, tl, mp, lv):
    import subprocess
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    fps = plan["fps"]; W, H = 1080, 1920
    t0 = tl.GetStartFrame(); fin = tl.GetItemListInTrack("video", 1)[-1].GetEnd(); dur = (fin - t0) / fps
    f = ImageFont.truetype(lv.get("police", "C:/Windows/Fonts/bahnschrift.ttf"), int(lv.get("taille", 58)))
    if lv.get("variante"): f.set_variation_by_name(lv["variante"])
    x, y, op = int(lv.get("x", 540)), int(lv.get("y", 1040)), float(lv.get("opacite", 0.45))
    txt = lv.get("texte", "")
    ombre = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(ombre).text((x + 2, y + 3), txt, font=f, fill=(0, 0, 0, int(255 * float(lv.get("ombre", 0.45)))), anchor="mm")
    ombre = ombre.filter(ImageFilter.GaussianBlur(5))
    texte = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(texte).text((x, y), txt, font=f, fill=(255, 255, 255, int(255 * op)), anchor="mm")
    img = Image.alpha_composite(ombre, texte)
    d = os.path.join(plan["_work"], "logo"); os.makedirs(d, exist_ok=True)
    png = os.path.join(d, "logo_visible.png"); img.save(png)
    mov = os.path.join(d, f"logo_visible_{int(op * 100)}.mov")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", str(fps), "-i", png, "-t", f"{dur + 1:.2f}",
                    "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-alpha_bits", "16", mov], check=True)
    while tl.GetTrackCount("video") < 4: tl.AddTrack("video")
    for it in tl.GetItemListInTrack("video", 4) or []: tl.DeleteClips([it])
    root = mp.GetRootFolder(); mp.SetCurrentFolder(root)
    m = next((c for c in root.GetClipList() if os.path.normcase(c.GetClipProperty("File Path") or "") == os.path.normcase(mov)), None)         or mp.ImportMedia([mov])[0]
    mp.AppendToTimeline([{"mediaPoolItem": m, "trackIndex": 4, "mediaType": 1, "startFrame": 0, "endFrame": fin - t0, "recordFrame": t0}])
    tl.SetTrackName("video", 4, "LOGO")
    print(f"logo visible V4 : « {txt} » {lv.get('variante', '')} {lv.get('taille', 58)} px, opacité {op:.0%}, {dur:.2f} s")


# ───────────────────────────── controle / exporter ─────────────────────────────
def render(r, p, tl, out_dir, name, w, h, a=None, b=None):
    page = r.GetCurrentPage()
    p.SetCurrentRenderFormatAndCodec("mp4", "H264")
    st = {"TargetDir": out_dir, "CustomName": name, "FormatWidth": w, "FormatHeight": h, "ExportVideo": True, "ExportAudio": True}
    if a is not None:
        s0 = tl.GetStartFrame(); st.update(SelectAllFrames=False, MarkIn=s0 + a, MarkOut=s0 + b)
    else:
        st["SelectAllFrames"] = True
    p.SetRenderSettings(st)
    j = p.AddRenderJob(); p.StartRendering(j)
    while p.IsRenderingInProgress(): time.sleep(2)
    stt = p.GetRenderJobStatus(j); p.DeleteRenderJob(j)
    try: tl.ClearMarkInOut("all")
    except Exception: pass
    r.OpenPage(page or "edit")
    return stt, os.path.join(out_dir, name + ".mp4")

def cmd_controle(plan, a=None, b=None):
    import cv2
    from PIL import Image, ImageDraw, ImageFont
    r = resolve(); p = projet(r, plan); tl = timeline(p, plan); fps = plan["fps"]
    fa = round(float(a) * fps) if a else None; fb = round(float(b) * fps) if b else None
    st, mp4 = render(r, p, tl, plan["_work"], "controle", 540, 960, fa, fb)
    print(st, mp4)
    cap = cv2.VideoCapture(mp4); d = cap.get(7) / (cap.get(5) or fps)
    T = [d * k / 15 for k in range(16)]; W, H = 135, 240
    im = Image.new("RGB", (8 * W, 2 * H)); dr = ImageDraw.Draw(im); f = ImageFont.truetype("arialbd.ttf", 15)
    for i, t in enumerate(T):
        cap.set(0, t * 1000); ok, fr = cap.read()
        if not ok: continue
        im.paste(Image.fromarray(cv2.cvtColor(cv2.resize(fr, (W, H)), cv2.COLOR_BGR2RGB)), ((i % 8) * W, (i // 8) * H))
        dr.text(((i % 8) * W + 3, (i // 8) * H + 2), f"{t + (float(a) if a else 0):.1f}s", fill="yellow", font=f)
    out = os.path.join(plan["_work"], "controle.jpg"); im.save(out); print(out)

def cmd_exporter(plan, k4=False):
    r = resolve(); p = projet(r, plan); tl = timeline(p, plan)
    out_dir = os.path.join(plan["dossier"], "EXPORT"); os.makedirs(out_dir, exist_ok=True)
    w, h = (2160, 3840) if k4 else (1080, 1920)
    raw = f"{plan['timeline']}_brut"
    st, mp4 = render(r, p, tl, plan["_work"], raw, w, h)
    final = os.path.join(out_dir, f"{plan['timeline']} - {'4K' if k4 else 'TikTok'}.mp4".replace("—", "-"))
    # -14 LUFS en 2 passes (loudnorm)
    m = subprocess.run(["ffmpeg", "-hide_banner", "-i", mp4, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="ignore").stderr
    js = json.loads(m[m.rfind("{"):m.rfind("}") + 1])
    af = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={js['input_i']}:measured_TP={js['input_tp']}:"
          f"measured_LRA={js['input_lra']}:measured_thresh={js['input_thresh']}:offset={js['target_offset']}:linear=true")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", mp4, "-c:v", "copy", "-af", af, "-c:a", "aac", "-b:a", "320k",
                    "-ar", "48000", final], check=True)
    print(st, "→", final)


# ───────────────────────────── main ─────────────────────────────
if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help", "aide"):
        print(__doc__); sys.exit()
    c = a[0]
    if c == "son":
        cmd_son(a[1], float(a[a.index("--debut") + 1]) if "--debut" in a else None)
    elif c == "planche":
        cmd_planche(a[1], [int(x) for x in a[a.index("--temps") + 1:]] if "--temps" in a else None)
    else:
        plan = load_plan(a[1])
        if c == "monter": cmd_monter(plan)
        elif c == "effets": cmd_effets(plan)
        elif c == "look": cmd_look(plan)
        elif c == "bruitages": cmd_bruitages(plan)
        elif c == "boucle": cmd_boucle(plan)
        elif c == "controle": cmd_controle(plan, *(a[2:4] if len(a) >= 4 else ()))
        elif c == "exporter": cmd_exporter(plan, "--4k" in a)
        elif c == "tout":
            cmd_monter(plan); cmd_effets(plan); cmd_look(plan)
            if plan.get("bruitages"): cmd_bruitages(plan)
            cmd_controle(plan)
        else:
            print(__doc__)
