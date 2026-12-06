"""tester_mcp.py — teste le serveur MCP « resolve » comme Claude l'utilise (JSON-RPC stdio), outil par outil,
dans le projet de test _TEST_MCP_RESOLVE. Ajoute la section MCP à TESTS.md. Rouvre ensuite le projet de départ."""
import json, os, subprocess, sys, time
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
import reglages as RG
SRC = os.environ.get("MCP_TEST_SRC") or os.path.join(RG.lire()["dossier_travail"], "PROJETS", "MONTAGE ECTOPLASMA")   # un dossier avec CLIPS\ et SONS\
A, B = os.path.join(SRC, "CLIPS", "PRISE_570.mp4"), os.path.join(SRC, "CLIPS", "PRISE_591.mp4")
SON = os.path.join(SRC, "SONS", "The Stranglers - Golden Brown (Slowed).mp3")
OUT = os.path.join(HERE, "_tests"); os.makedirs(OUT, exist_ok=True)

srv = subprocess.Popen([sys.executable, os.path.join(HERE, "mcp_resolve.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL, text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
n = 0
def rpc(method, params=None):
    global n; n += 1
    srv.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params or {}}) + "\n"); srv.stdin.flush()
    return json.loads(srv.stdout.readline())

res = []
def call(nom, outil, args, ok=lambda txt: True):
    t = time.time(); r = rpc("tools/call", {"name": outil, "arguments": args})
    txt = r["result"]["content"][0]["text"] if "result" in r else str(r.get("error"))
    good = "result" in r and not r["result"].get("isError") and ok(txt)
    res.append((good, nom, outil, txt.replace("\n", " ")[:150], round(time.time() - t, 1)))
    print("✅" if good else "❌", nom, "—", txt.replace("\n", " ")[:150])
    return txt

init = rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})
srv.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"); srv.stdin.flush()
tools = rpc("tools/list")["result"]["tools"]
res.append((len(tools) >= 17, "handshake MCP + liste des outils", "initialize/tools/list", f"{len(tools)} outils", 0))
print("✅ outils :", [t["name"] for t in tools])

depart = json.loads(call("état (avant)", "resolve_etat", {}))["projet"]
call("ouvrir le projet de test", "resolve_projet", {"action": "creer", "nom": "_TEST_MCP_RESOLVE"}, lambda x: "_TEST_MCP" in x)
call("format vertical", "resolve_projet", {"action": "format_vertical"})
call("importer médias", "resolve_medias", {"action": "importer", "chemins": [A, B, SON]})
call("lister Master", "resolve_medias", {"action": "lister"}, lambda x: "PRISE_570" in x)
call("créer timeline (modèle Film Look)", "resolve_timeline", {"action": "creer", "nom": "MCP_TEST", "film_look": True}, lambda x: "Film Look" in x)
call("poser plan 1", "resolve_poser", {"media": "PRISE_570.mp4", "a_seconde": 0, "duree": 2, "entree": 1})
call("poser plan 2 ralenti 60 %", "resolve_poser", {"media": "PRISE_591.mp4", "a_seconde": 2, "duree": 2, "entree": 0.5, "vitesse": 60}, lambda x: "60" in x)
call("poser le son (entrée 214 s)", "resolve_poser", {"media": SON, "a_seconde": 0, "duree": 4, "entree": 214.0, "audio": True}, lambda x: "214" in x)
call("régler un plan (zoom, couleur, fondu)", "resolve_plan", {"index": 1, "proprietes": {"ZoomX": 1.1, "ZoomY": 1.1}, "couleur": "Orange", "fondu_sortie": 12})
call("liste des ResolveFX", "resolve_resolvefx", {}, lambda x: "FilmGrain" in x)
call("réglages d'un ResolveFX", "resolve_reglages_effet", {"outil": "Glow"}, lambda x: len(x) > 20)
call("effets Fusion + ResolveFX (Transform animé, Grain, Halo)", "resolve_effet",
     {"index": 1, "outils": [["Transform", {"Size": [[0, 1.0], [47, 1.06]]}], ["FilmGrain", {}], ["HalationPlugin", {}]]}, lambda x: "FilmGrain" in x)
call("texte en calque transparent", "resolve_texte", {"mode": "calque", "texte": "MCP OK", "a_seconde": 0.5, "duree": 1, "piste": 4})
call("texte dans un plan", "resolve_texte", {"mode": "plan", "texte": "PLAN", "index": 0})
call("aplat blanc 40 %", "resolve_aplat", {"a_seconde": 3.0, "duree": 0.3, "piste": 5, "couleur": "white", "opacite": 40})
call("LUT + CDL sur tous les plans", "resolve_etalonnage", {"tous": True, "lut": "Fantasy/ectoplasma_film.cube", "cdl": {"saturation": 1.05}}, lambda x: "ectoplasma" in x)
call("lire le look du nœud Timeline", "resolve_etalonnage", {"look_timeline": True}, lambda x: "Film Look" in x)
call("normaliser l'audio -14", "resolve_audio", {"action": "normaliser", "lufs": -14})
call("contenu de la timeline", "resolve_timeline", {"action": "contenu"}, lambda x: "video1" in x and "audio1" in x)
call("marqueur", "resolve_timeline", {"action": "marqueur", "seconde": 2, "texte": "DROP"})
call("exporter la timeline en .drt", "resolve_timeline", {"action": "exporter", "format": "drt", "chemin": os.path.join(OUT, "mcp.drt")})
call("image fixe PNG", "resolve_rendu", {"action": "image", "seconde": 2.5, "chemin": os.path.join(OUT, "mcp.png")}, lambda x: "true" in x.lower())
call("rendu de contrôle + planche", "resolve_rendu", {"action": "controle", "debut": 0, "fin": 4, "dossier": OUT, "nom": "mcp_controle"}, lambda x: "Complete" in x)
call("export final + -14 LUFS", "resolve_rendu", {"action": "export", "debut": 0, "fin": 4, "dossier": OUT, "nom": "mcp_export_brut",
                                                 "final": os.path.join(OUT, "mcp_export.mp4")}, lambda x: "mcp_export.mp4" in x)
call("IA : détection des coupes", "resolve_ia", {"action": "coupes"})
call("accès Python total", "resolve_python", {"code": "resultat = {'timelines': list(K.timelines(p)), 'fusion': fu.GetAttrs()['FUSIONS_Version'] if fu else None}"},
     lambda x: "MCP_TEST" in x)
call("analyse du morceau entier (studio son)", "studio", {"commande": "son", "morceau": SON, "debut": 211.01}, lambda x: "sections" in x)
call("retirer les effets d'un plan", "resolve_effet", {"index": 1, "retirer": True})
call("rouvrir le projet de départ", "resolve_projet", {"action": "ouvrir", "nom": depart if depart and depart != "_TEST_MCP_RESOLVE" else (RG.lire()["projet_resolve"] or None)})
srv.stdin.close(); srv.wait(timeout=30)

ok = sum(1 for x in res if x[0])
md = os.path.join(HERE, "TESTS.md")
txt = open(md, encoding="utf-8").read() if os.path.exists(md) else ""
txt = txt.split("\n## Serveur MCP")[0]
txt += (f"\n## Serveur MCP « resolve » — {time.strftime('%d/%m/%Y %H:%M')}\n\n**{ok}/{len(res)} réussis** (testé en JSON-RPC comme Claude).\n\n"
        "| | Test | Outil | Réponse | s |\n|---|---|---|---|---|\n" +
        "\n".join(f"| {'✅' if g else '❌'} | {nm} | `{o}` | {d.replace('|', '/')} | {s} |" for g, nm, o, d, s in res) + "\n")
open(md, "w", encoding="utf-8").write(txt)
print(f"\n{ok}/{len(res)} réussis → TESTS.md")
