"""resolve_kit.py — tout DaVinci Resolve Studio 21 par script, SANS prendre le contrôle de l'écran.

    import sys; sys.path.insert(0, r"<dossier du MCP>")
    from resolve_kit import *
    r, p = connecter("Mon projet")            # ouvre (ou crée) le projet
    tl = timeline_depuis_modele(p, "Ma timeline")

Chaque fonction a été testée par tester.py (résultats dans TESTS.md). Domaines :
  connexion/projets · médias (Master) · timelines · plans (placement, vitesse, transform, fondus, transitions)
  · textes/générateurs · Fusion + les 103 ResolveFX par plan · étalonnage (LUT, CDL, DRX, groupes, versions)
  · audio · IA Studio (reframe, stabilisation, sous-titres, coupes) · rendu / images fixes / échanges (DRT, XML, EDL, OTIO)
Pièges connus : voir CLAUDE.md (section API).
"""
import os, sys, time

API = r"C:\ProgramData\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting"
os.environ.setdefault("RESOLVE_SCRIPT_API", API)
os.environ.setdefault("RESOLVE_SCRIPT_LIB", r"C:\Program Files\Blackmagic Design\DaVinci Resolve\fusionscript.dll")
sys.path.append(os.path.join(API, "Modules"))
HERE = os.path.dirname(os.path.abspath(__file__))
LUT_DIR = r"C:\ProgramData\Blackmagic Design\DaVinci Resolve\Support\LUT"
MODELE_FLC = os.path.join(HERE, "looks", "MODELE_timeline_FilmLook35mm.drt")
_R = None


# ═══════════════════════════ connexion / projets ═══════════════════════════
def resolve():
    """Objet Resolve (attend jusqu'à 30 s qu'il réponde, par ex. après un redémarrage)."""
    global _R
    import DaVinciResolveScript as dvr
    for _ in range(15):
        _R = dvr.scriptapp("Resolve")
        if _R and _R.GetProjectManager():
            return _R
        time.sleep(2)
    raise RuntimeError("Resolve ne répond pas : l'ouvrir (Studio).")

def connecter(nom_projet=None, creer=True):
    """(resolve, projet). Sans nom : le projet ouvert. Avec nom : l'ouvre, ou le crée si absent."""
    r = resolve(); pm = r.GetProjectManager(); p = pm.GetCurrentProject()
    if nom_projet and (not p or p.GetName() != nom_projet):
        pm.SaveProject()
        p = pm.LoadProject(nom_projet) or (pm.CreateProject(nom_projet) if creer else None)
    if not p:
        raise RuntimeError(f"projet « {nom_projet} » introuvable")
    return r, p

def sauver():
    resolve().GetProjectManager().SaveProject()

def lister_projets():
    return resolve().GetProjectManager().GetProjectListInCurrentFolder()

def reglages_projet(p, **kv):
    """Ex. reglages_projet(p, timelineResolutionWidth="1080", timelineResolutionHeight="1920", timelineFrameRate="24")."""
    return {k: p.SetSetting(k, str(v)) for k, v in kv.items()}

def format_vertical(p, fps=24, w=1080, h=1920):
    return reglages_projet(p, timelineResolutionWidth=w, timelineResolutionHeight=h, timelineFrameRate=fps)

def exporter_projet(nom, chemin_drp):
    """Sauvegarde .drp d'un projet (filet de sécurité avant gros changement)."""
    return resolve().GetProjectManager().ExportProject(nom, chemin_drp, False)

def page(nom):
    """media, cut, edit, fusion, color, fairlight, deliver."""
    return resolve().OpenPage(nom)


# ═══════════════════════════ médias (toujours dans Master) ═══════════════════════════
def _norm(x):
    return os.path.normcase(os.path.normpath(x or ""))

def master(p):
    mp = p.GetMediaPool(); root = mp.GetRootFolder(); mp.SetCurrentFolder(root)
    return mp, root

def importer(p, chemins):
    """Importe dans Master ce qui n'y est pas encore. Retourne {chemin normalisé: MediaPoolItem} pour tout Master."""
    mp, root = master(p)
    have = {_norm(c.GetClipProperty("File Path")): c for c in root.GetClipList() if c.GetClipProperty("File Path")}
    miss = [c for c in chemins if _norm(c) not in have]
    for it in (mp.ImportMedia(miss) if miss else []) or []:
        have[_norm(it.GetClipProperty("File Path"))] = it
    return have

def media(p, chemin_ou_nom):
    """MediaPoolItem de Master par chemin complet ou par nom (ex. « Mon filigrane »)."""
    _, root = master(p)
    for c in root.GetClipList():
        if _norm(c.GetClipProperty("File Path")) == _norm(chemin_ou_nom) or c.GetName() == chemin_ou_nom \
                or c.GetName().startswith(chemin_ou_nom):
            return c
    return None

def infos_media(item):
    k = ("File Path", "Resolution", "FPS", "Frames", "Duration", "Video Codec", "Audio Ch")
    return {x: item.GetClipProperty(x) for x in k}


# ═══════════════════════════ timelines ═══════════════════════════
def timelines(p):
    return {p.GetTimelineByIndex(i + 1).GetName(): p.GetTimelineByIndex(i + 1) for i in range(p.GetTimelineCount())}

def timeline(p, nom):
    t = timelines(p).get(nom)
    if t:
        p.SetCurrentTimeline(t)
    return t

def supprimer_timeline(p, nom):
    """Supprime UNE timeline par son nom exact (jamais en masse)."""
    t = timelines(p).get(nom)
    if not t:
        return False
    autres = [x for n, x in timelines(p).items() if n != nom]
    if autres:
        p.SetCurrentTimeline(autres[0])
    return p.GetMediaPool().DeleteTimelines([t])

def timeline_vide(p, nom, remplacer=True):
    if remplacer:
        supprimer_timeline(p, nom)
    t = p.GetMediaPool().CreateEmptyTimeline(nom); p.SetCurrentTimeline(t); return t

def timeline_depuis_modele(p, nom, modele=MODELE_FLC, remplacer=True):
    """Timeline vide dont le nœud Timeline porte déjà le Film Look Creator 35 mm (modèle .drt)."""
    if remplacer:
        supprimer_timeline(p, nom)
    t = p.GetMediaPool().ImportTimelineFromFile(modele, {"timelineName": nom}) if os.path.exists(modele) else None
    if t and t.GetName() != nom:
        t.SetName(nom)
    t = t or p.GetMediaPool().CreateEmptyTimeline(nom)
    p.SetCurrentTimeline(t)
    return t

def dupliquer_timeline(t, nom):
    return t.DuplicateTimeline(nom)

def exporter_timeline(t, chemin, fmt="drt"):
    """fmt : drt, edl, fcpxml, xml (FCP7), otio, aaf, csv."""
    r = resolve()
    T = {"drt": r.EXPORT_DRT, "edl": r.EXPORT_EDL, "fcpxml": r.EXPORT_FCPXML_1_10, "xml": r.EXPORT_FCP_7_XML,
         "otio": r.EXPORT_OTIO, "aaf": r.EXPORT_AAF, "csv": r.EXPORT_TEXT_CSV}
    sub = r.EXPORT_AAF_NEW if fmt == "aaf" else (r.EXPORT_NONE if fmt in ("edl",) else None)
    if os.path.exists(chemin):            # Resolve refuse d'écraser : on remplace
        os.remove(chemin)
    return t.Export(chemin, T[fmt], sub) if sub is not None else t.Export(chemin, T[fmt])

def importer_timeline(p, chemin, nom=None):
    t = p.GetMediaPool().ImportTimelineFromFile(chemin, {"timelineName": nom} if nom else {})
    if t and nom and t.GetName() != nom:
        t.SetName(nom)
    return t

def pistes(t, kind="video"):
    return {k: t.GetTrackName(kind, k) for k in range(1, t.GetTrackCount(kind) + 1)}

def assurer_pistes(t, n, kind="video"):
    while t.GetTrackCount(kind) < n:
        t.AddTrack(kind)

def marqueur(t, seconde, couleur="Red", nom="", note="", fps=24):
    return t.AddMarker(round(seconde * fps), couleur, nom, note, 1)

def plans(t, piste=1, kind="video"):
    return t.GetItemListInTrack(kind, piste) or []

def tete_de_lecture(t, timecode):
    return t.SetCurrentTimecode(timecode)

def clip_compose(t, items, nom):
    return t.CreateCompoundClip(items, {"name": nom})


# ═══════════════════════════ plans ═══════════════════════════
def poser(p, t, media_item, a_seconde, duree, entree=0.0, piste=1, vitesse=100, fps=24, audio=False):
    """Pose un clip ORIGINAL entier (poignées gardées) : à a_seconde sur la timeline, pendant duree (s),
    à partir de entree (s) dans le clip, ralenti/accéléré à vitesse %. SetSpeed garde la durée → durée pleine posée."""
    mp = p.GetMediaPool(); t0 = t.GetStartFrame(); nf = round(duree * fps); s0 = round(entree * fps)
    info = [{"mediaPoolItem": media_item, "trackIndex": piste, "mediaType": 2 if audio else 1,
             "startFrame": s0, "endFrame": s0 + nf, "recordFrame": t0 + round(a_seconde * fps)}]
    try:
        it = mp.AppendToTimeline(info)
    except Exception:                      # Resolve encore occupé (changement de page, analyse) : on retente
        time.sleep(2); p.SetCurrentTimeline(t); it = mp.AppendToTimeline(info)
    it = it[0] if it else None
    if it and vitesse != 100:
        vitesse_plan(it, vitesse)
    return it

def poser_son(p, t, media_item, a_seconde, duree, entree=0.0, piste=1, fps=24):
    return poser(p, t, media_item, a_seconde, duree, entree, piste, 100, fps, audio=True)

def vitesse_plan(it, pourcent, optical_flow=True):
    ok = it.SetSpeed({"Percentage": float(pourcent), "RippleTimeline": False})
    if optical_flow:
        it.SetProperty("RetimeProcess", resolve().RETIME_OPTICAL_FLOW)
    return ok

def proprietes(it, **kv):
    """Toutes les propriétés d'un plan en un appel. Clés : Pan, Tilt, ZoomX, ZoomY, ZoomGang, RotationAngle,
    AnchorPointX/Y, Pitch, Yaw, FlipX, FlipY, CropLeft/Right/Top/Bottom, CropSoftness, Opacity, CompositeMode,
    DynamicZoomEnabled, DynamicZoomEase, RetimeProcess, MotionEstimation, Scaling, ResizeFilter, Distortion,
    AudioVolume, AudioPan, AudioPitchSemiTones, AudioVoiceIsolationEnabled/Amount…"""
    ok = it.SetProperties(kv)
    if not ok:                                   # repli clé par clé (SetProperties = tout ou rien)
        ok = {k: it.SetProperty(k, v) for k, v in kv.items()}
    return ok

def mode_fusion(it, nom="OVERLAY", opacite=None):
    """nom : NORMAL, ADD, SCREEN, OVERLAY, SOFTLIGHT, MULTIPLY, LIGHTEN, DARKEN… (constantes COMPOSITE_*)."""
    it.SetProperty("CompositeMode", getattr(resolve(), "COMPOSITE_" + nom.upper()))
    if opacite is not None:
        it.SetProperty("Opacity", float(opacite))

def fondus(it, entree=0, sortie=0):
    return it.SetFades({"FadeIn": int(entree), "FadeOut": int(sortie)})

def transition(it, type_="Cross Dissolve", position="end", duree=None, categorie="simple", alignement="center"):
    """L'utilisateur n'aime pas les fondus entre plans sur ses edits : à n'utiliser que s'il le demande."""
    o = {"type": type_, "category": categorie, "position": position, "alignment": alignement}
    if duree:
        o["duration"] = int(duree)
    return it.AddTransition(o)

def couleur_plan(it, c="Orange"):
    return it.SetClipColor(c)

def activer(it, oui=True):
    return it.SetClipEnabled(oui)


# ═══════════════════════════ textes / générateurs ═══════════════════════════
# ⚠ InsertTitleIntoTimeline / InsertFusionTitleIntoTimeline / InsertGeneratorIntoTimeline insèrent DANS V1 en
#   poussant et coupant les plans (testé le 02/12/2026), et refusent si V1 est verrouillée → NE PAS LES UTILISER.
#   Deux méthodes sûres à la place :

def texte_sur_plan(it, contenu, chemin_comp, police="Arial Black", taille=0.08, x=0.5, y=0.85,
                   couleur=(1, 1, 1), contour=0.0):
    """Texte DANS la composition Fusion du plan (Text+ fusionné par-dessus l'image) : modifiable dans Resolve."""
    comp = composition(it); mi, mo = comp.FindTool("MediaIn1"), comp.FindTool("MediaOut1")
    comp.Lock()
    tx = comp.AddTool("TextPlus", 1, 1)
    tx.SetInput("StyledText", contenu); tx.SetInput("Font", police); tx.SetInput("Size", float(taille))
    tx.SetInput("Center", {1: x, 2: y})
    tx.SetInput("Red1", couleur[0]); tx.SetInput("Green1", couleur[1]); tx.SetInput("Blue1", couleur[2])
    if contour:
        tx.SetInput("Enabled2", 1); tx.SetInput("Thickness2", float(contour))
    mg = comp.AddTool("Merge", 2, 0)
    mg.ConnectInput("Background", mi); mg.ConnectInput("Foreground", tx)
    mo.ConnectInput("Input", mg)
    comp.Unlock()
    valider_composition(it, comp, chemin_comp)
    return tx

def calque_texte(p, t, contenu, a_seconde, duree, piste, dossier, police=r"C\:/Windows/Fonts/arialbd.ttf",
                 taille=72, y="h*0.82", couleur="white", contour=6, w=1080, h=1920, fps=24):
    """Texte en calque transparent (ProRes 4444) posé sur SA piste, à la seconde près, sans rien décaler."""
    import subprocess
    os.makedirs(dossier, exist_ok=True)
    nom = "texte_" + "".join(c for c in contenu if c.isalnum())[:24] + f"_{int(a_seconde * 100)}.mov"
    out = os.path.join(dossier, nom)
    txt = contenu.replace("\\", "\\\\").replace(":", "\\:").replace("'", "’")
    vf = (f"drawtext=fontfile='{police}':text='{txt}':fontsize={taille}:fontcolor={couleur}:"
          f"borderw={contour}:bordercolor=black:x=(w-text_w)/2:y={y}")
    # l'alpha doit exister DÈS la source (format=rgba dans la source lavfi), sinon fond noir dans Resolve
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                    "-i", f"color=c=black@0.0:s={w}x{h}:r={fps}:d={duree},format=rgba",
                    "-vf", vf, "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le",
                    "-alpha_bits", "16", out], check=True)
    assurer_pistes(t, piste)
    m = importer(p, [out])[_norm(out)]
    return poser(p, t, m, a_seconde, duree, 0, piste=piste, fps=fps)

def calque_couleur(p, t, a_seconde, duree, piste, dossier, couleur="black", opacite=100, w=1080, h=1920, fps=24):
    """Aplat de couleur (noir, blanc…) sur sa piste, ex. flash blanc ou noir de transition."""
    import subprocess
    os.makedirs(dossier, exist_ok=True)
    out = os.path.join(dossier, f"aplat_{couleur}_{w}x{h}.mov")
    if not os.path.exists(out):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={couleur}:s={w}x{h}:r={fps}:d=10",
                        "-c:v", "prores_ks", "-profile:v", "3", out], check=True)
    assurer_pistes(t, piste)
    it = poser(p, t, importer(p, [out])[_norm(out)], a_seconde, duree, 0, piste=piste, fps=fps)
    if it and opacite != 100:
        it.SetProperty("Opacity", float(opacite))
    return it

def _tc(t, s, fps=24):
    f = t.GetStartFrame() + round(s * fps)
    return f"{f // (3600 * fps):02d}:{(f // (60 * fps)) % 60:02d}:{(f // fps) % 60:02d}:{f % fps:02d}"


# ═══════════════════════════ Fusion + ResolveFX par plan ═══════════════════════════
def resolvefx_disponibles():
    """{nom court: id Fusion} des 103 ResolveFX/OFX utilisables dans une composition (ex. 'FilmGrain')."""
    fu = resolve().Fusion(); out = {}
    for v in (fu.GetRegList(1) or {}).values():
        try:
            a = v.GetAttrs(); i = a.get("REGS_ID") or ""
        except Exception:
            continue
        if i.startswith("ofx."):
            out[i.split(".")[-1]] = i; out[a.get("REGS_Name", i)] = i
    return out

def composition(it, neuve=True):
    """Composition Fusion du plan (une neuve par défaut ; les anciennes seront retirées par valider_composition)."""
    if neuve:
        return it.AddFusionComp()
    n = it.GetFusionCompCount()
    return it.GetFusionCompByIndex(n) if n else it.AddFusionComp()

def _brancher(tool, source):
    """Branche l'image principale : l'entrée s'appelle Input (outils Fusion) ou Source (ResolveFX)."""
    noms = [v.GetAttrs().get("INPS_ID") for v in (tool.GetInputList() or {}).values()
            if v.GetAttrs().get("INPS_DataType") == "Image"]
    for n in ("Input", "Source", "Background") + tuple(noms):
        if n in noms and tool.ConnectInput(n, source):
            return n
    return None

def chaine_fusion(comp, outils):
    """Ajoute une chaîne d'outils entre MediaIn1 et MediaOut1.
    outils = [("Transform", {"Size": 1.1}), ("FilmGrain", {...}), ("ofx.com.blackmagicdesign.resolvefx.Glow", {})…]
    Un nom court de ResolveFX (FilmGrain, Glow, HalationPlugin, LensFlareV2, Lightray, UltraSharpen, Vignette…)
    est traduit tout seul. Valeur = liste [(image, valeur), …] → keyframes. Retourne la liste des outils."""
    fx = resolvefx_disponibles()
    mi, mo = comp.FindTool("MediaIn1"), comp.FindTool("MediaOut1")
    comp.Lock(); last, made = mi, []
    for x, (nom, reglages) in enumerate(outils, start=1):
        tool = comp.AddTool(nom, x, 0) if not nom.startswith("ofx.") else None    # outil Fusion natif d'abord
        tool = tool or comp.AddTool(fx.get(nom, nom), x, 0)                    # sinon le ResolveFX du même nom
        if tool is None:
            comp.Unlock(); raise RuntimeError(f"outil Fusion inconnu : {nom}")
        _brancher(tool, last)
        for k, v in (reglages or {}).items():
            if isinstance(v, list):
                tool.AddModifier(k, "BezierSpline")
                for f, val in v:
                    tool.SetInput(k, val, f)
            else:
                tool.SetInput(k, v)
        made.append(tool); last = tool
    mo.ConnectInput("Input", last)
    comp.Unlock()
    return made

def valider_composition(it, comp, chemin):
    """OBLIGATOIRE : sinon le rendu ignore l'effet. Sauve, réimporte, active, retire les anciennes."""
    old = it.GetFusionCompNameList() or []
    comp.Save(chemin); it.ImportFusionComp(chemin)
    names = it.GetFusionCompNameList(); it.LoadFusionCompByName(names[-1])
    for o in old + names[:-1]:
        if o != names[-1]:
            it.DeleteFusionCompByName(o)
    return names[-1]

def effet_plan(it, outils, chemin_comp):
    """Raccourci : composition neuve + chaîne + validation. Ex. effet_plan(it, [("FilmGrain", {})], "c:/…/p1.comp")."""
    comp = composition(it); made = chaine_fusion(comp, outils); valider_composition(it, comp, chemin_comp)
    return made

def reglages_outil(tool):
    """Noms des réglages d'un outil Fusion / ResolveFX (pour savoir quoi régler)."""
    return {k: v.GetAttrs().get("INPS_Name") for k, v in (tool.GetInputList() or {}).items()}


# ═══════════════════════════ étalonnage ═══════════════════════════
def lut(it, chemin_relatif, noeud=1):
    """chemin relatif au dossier LUT de Resolve, ex. 'Fantasy/ectoplasma_film.cube' (copié s'il manque)."""
    full = os.path.join(LUT_DIR, chemin_relatif)
    if not os.path.exists(full):
        src = os.path.join(HERE, "looks", os.path.basename(chemin_relatif))
        if os.path.exists(src):
            import shutil; os.makedirs(os.path.dirname(full), exist_ok=True); shutil.copy(src, full)
            resolve().GetProjectManager().GetCurrentProject().RefreshLUTList()
    return it.GetNodeGraph().SetLUT(noeud, chemin_relatif)

def cdl(it, slope=(1, 1, 1), offset=(0, 0, 0), power=(1, 1, 1), saturation=1.0, noeud=1):
    f = lambda v: " ".join(str(x) for x in v)
    return it.SetCDL({"NodeIndex": str(noeud), "Slope": f(slope), "Offset": f(offset), "Power": f(power),
                      "Saturation": str(saturation)})

def grade_drx(it, chemin_drx, mode=0):
    """Applique un étalonnage sauvegardé (.drx) à un PLAN. Jamais au nœud Timeline (plantage)."""
    return it.GetNodeGraph().ApplyGradeFromDRX(chemin_drx, mode)

def outils_noeuds(graph):
    return [graph.GetToolsInNode(k) for k in range(1, (graph.GetNumNodes() or 0) + 1)]

def look_timeline(t):
    """Outils posés sur le nœud Timeline (ex. ['OFX : Film Look Creator'])."""
    return outils_noeuds(t.GetNodeGraph())

def copier_etalonnage(source_it, cibles):
    return source_it.CopyGrades(cibles)

def groupe_couleur(p, nom, items):
    g = next((x for x in p.GetColorGroupsList() or [] if x.GetName() == nom), None) or p.AddColorGroup(nom)
    return all(it.AssignToColorGroup(g) for it in items), g

def version_couleur(it, nom):
    return it.AddVersion(nom, 0)

def exporter_lut(it, chemin, taille=33, t=None, fps=24):
    """Exporte l'étalonnage d'un plan en LUT .cube. Il faut être sur la page Étalonnage, tête de lecture sur le plan."""
    r = resolve(); page("color")
    if t is not None:
        f = it.GetStart() + 1
        t.SetCurrentTimecode(f"{f // (3600 * fps):02d}:{(f // (60 * fps)) % 60:02d}:{(f // fps) % 60:02d}:{f % fps:02d}")
    return it.ExportLUT({17: r.EXPORT_LUT_17PTCUBE, 33: r.EXPORT_LUT_33PTCUBE, 65: r.EXPORT_LUT_65PTCUBE}[taille], chemin)

def image_fixe(p, t, seconde, chemin_png, fps=24):
    """Exporte l'image (étalonnée) à cette seconde. Passe par la page Étalonnage."""
    page("color"); time.sleep(0.5); tc = _tc(t, seconde, fps)
    for _ in range(10):                      # la page Étalonnage met un instant à suivre la tête de lecture
        t.SetCurrentTimecode(tc); time.sleep(0.4)
        if t.GetCurrentTimecode() == tc:
            break
    time.sleep(0.8)
    return p.ExportCurrentFrameAsStill(chemin_png)

def sauver_still_drx(p, t, seconde, dossier, prefixe, fps=24):
    """Grade du plan sous la tête de lecture → .drx (réutilisable par grade_drx)."""
    page("color"); t.SetCurrentTimecode(_tc(t, seconde, fps))
    s = t.GrabStill(); al = p.GetGallery().GetCurrentStillAlbum()
    return al.ExportStills([s], dossier, prefixe, "drx")


# ═══════════════════════════ audio ═══════════════════════════
def volume(it, db):
    return it.SetProperty("AudioVolume", float(db))

def normaliser(t, items, lufs=-14.0):
    modes = t.GetNormalizeAudioModes() or []
    m = next((x for x in modes if "ITU" in x or "BS" in x), modes[0] if modes else None)
    o = {"targetLoudness": float(lufs)}
    if m: o["normalizationMode"] = m
    return t.NormalizeAudioLevel(items, o)

def isolation_voix(t, piste, oui=True, quantite=100):
    return t.SetVoiceIsolationState(piste, {"isEnabled": oui, "amount": int(quantite)})

def loudnorm_fichier(src, dst, lufs=-14, tp=-1.5):
    """Normalise un MP4 rendu à -14 LUFS (2 passes ffmpeg), vidéo copiée sans réencodage."""
    import json, subprocess
    m = subprocess.run(["ffmpeg", "-hide_banner", "-i", src, "-af", f"loudnorm=I={lufs}:TP={tp}:LRA=11:print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="ignore").stderr
    js = json.loads(m[m.rfind("{"):m.rfind("}") + 1])
    af = (f"loudnorm=I={lufs}:TP={tp}:LRA=11:measured_I={js['input_i']}:measured_TP={js['input_tp']}:"
          f"measured_LRA={js['input_lra']}:measured_thresh={js['input_thresh']}:offset={js['target_offset']}:linear=true")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-c:v", "copy", "-af", af, "-c:a", "aac", "-b:a", "320k",
                    "-ar", "48000", dst], check=True)
    return dst


# ═══════════════════════════ IA Studio ═══════════════════════════
def recadrage_intelligent(it):
    """Smart Reframe (16:9 → 9:16 qui suit le sujet). Le plan doit être dans une timeline verticale."""
    return it.SmartReframe()

def stabiliser(it):
    return it.Stabilize()

def _attendre(fn_statut, max_s=900):
    """Attend une tâche de fond Resolve jusqu'à un état final (Complete/Failed…). 'Inactive' > 15 s = rien lancé."""
    t0 = time.time(); st = {}
    while time.time() - t0 < max_s:
        st = fn_statut() or {}
        js = str(st.get("JobStatus", ""))
        if js in ("Complete", "Completed", "Failed", "Cancelled", "Error"):
            return st
        if js == "Inactive" and time.time() - t0 > 15:
            return st
        time.sleep(2)
    return st

def coupes_auto(p, t):
    """Détection des coupes : uniquement depuis la page Montage, tâche de fond → on attend la fin."""
    page("edit"); p.SetCurrentTimeline(t); time.sleep(1)
    ok = t.DetectSceneCuts()
    if not ok:                             # premier appel juste après le changement de page : on retente
        time.sleep(3); ok = t.DetectSceneCuts()
    if not ok:
        return False, p.GetDetectSceneCutsStatus()
    st = _attendre(p.GetDetectSceneCutsStatus)
    return st.get("JobStatus") in ("Complete", "Completed"), st

def sous_titres_auto(p, t, langue="FRENCH", caracteres=32):
    """Sous-titres depuis l'audio de la timeline (page Montage, il faut un son sur A1). Attend la fin."""
    r = resolve(); page("edit"); p.SetCurrentTimeline(t)
    ok = t.CreateSubtitlesFromAudio({r.SUBTITLE_LANGUAGE: getattr(r, "AUTO_CAPTION_" + langue),
                                     r.SUBTITLE_CHARS_PER_LINE: caracteres})
    st = _attendre(p.GetCreateSubtitlesFromAudioStatus)
    return bool(ok) or t.GetTrackCount("subtitle") > 0, (st, t.GetTrackCount("subtitle"))

def masque_magique(it, sens="BI"):
    return it.CreateMagicMask(sens)


# ═══════════════════════════ rendu ═══════════════════════════
def rendre(p, t, dossier, nom, w=1080, h=1920, debut=None, fin=None, fps=24, fmt="mp4", codec="H264", attendre=True,
           kbps=None):
    """Rend la timeline (ou de debut à fin en secondes). Revient à la page d'avant et efface les marques.
    kbps : débit vidéo (ex. 80000 = master 4K, 20000 = 1080p). Sans débit, Resolve reprend le réglage du projet
    (« Qualité maximale » = ~600 Mb/s → 2,5 Go pour 30 s en 4K : à éviter)."""
    r = resolve(); avant = r.GetCurrentPage()
    if fmt == "mp4" and codec == "H264":                      # encodeur NVIDIA si dispo (plus rapide)
        cs = p.GetRenderCodecs("mp4") or {}
        codec = next((v for k, v in cs.items() if "H.264" in k and "NVIDIA" in k), codec)
    p.SetCurrentRenderFormatAndCodec(fmt, codec)
    st = {"TargetDir": dossier, "CustomName": nom, "FormatWidth": w, "FormatHeight": h,
          "ExportVideo": True, "ExportAudio": True}
    if debut is not None:
        s0 = t.GetStartFrame(); st.update(SelectAllFrames=False, MarkIn=s0 + round(debut * fps), MarkOut=s0 + round(fin * fps))
    else:
        st["SelectAllFrames"] = True
    p.SetRenderSettings(st)
    if kbps:
        p.SetRenderSettings({"VideoQuality": int(kbps)})
    j = p.AddRenderJob(); p.StartRendering(j)
    if not attendre:
        return j
    while p.IsRenderingInProgress():
        time.sleep(1)
    s = p.GetRenderJobStatus(j); p.DeleteRenderJob(j)
    try: t.ClearMarkInOut("all")
    except Exception: pass
    r.OpenPage(avant or "edit")
    return s, os.path.join(dossier, f"{nom}.{fmt}")

def formats_rendu(p):
    return {f: p.GetRenderCodecs(e) for f, e in (p.GetRenderFormats() or {}).items()}

def presets_rendu(p):
    return p.GetRenderPresetList()

def export_rapide(p, preset="H.264", dossier=None, nom=None):
    o = {}
    if dossier: o["TargetDir"] = dossier
    if nom: o["CustomName"] = nom
    return p.RenderWithQuickExport(preset, o)


# ═══════════════════════════ contrôle visuel ═══════════════════════════
def planche_mp4(mp4, sortie, n=16, cols=8, w=135, h=240):
    """Planche d'images d'un rendu (pour vérifier soi-même, ne pas l'envoyer)."""
    import cv2
    from PIL import Image, ImageDraw, ImageFont
    cap = cv2.VideoCapture(mp4); fps = cap.get(5) or 24; d = cap.get(7) / fps
    im = Image.new("RGB", (cols * w, ((n + cols - 1) // cols) * h)); dr = ImageDraw.Draw(im)
    f = ImageFont.truetype("arialbd.ttf", 15)
    for i in range(n):
        t = d * i / max(1, n - 1) * 0.999; cap.set(0, t * 1000); ok, fr = cap.read()
        if not ok: continue
        im.paste(Image.fromarray(cv2.cvtColor(cv2.resize(fr, (w, h)), cv2.COLOR_BGR2RGB)), ((i % cols) * w, (i // cols) * h))
        dr.text(((i % cols) * w + 3, (i // cols) * h + 2), f"{t:.1f}s", fill="yellow", font=f)
    im.save(sortie); return sortie
