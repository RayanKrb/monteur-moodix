"""tester_styles.py — teste l'outil `resolve_styles` SANS Resolve : le module styles.py, puis le serveur MCP en JSON-RPC.
Lit les vrais plans et les vraies analyses de morceaux ; n'écrit que dans _tests/ (brouillon supprimé à la fin)."""
import json, os, subprocess, sys
sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import styles as ST

import reglages as RG
P = os.path.join(RG.lire()["dossier_travail"], "PROJETS")        # les morceaux de référence de la personne (couche perso)
ECTO = os.path.join(P, "MONTAGE ECTOPLASMA", "SONS", "The Stranglers - Golden Brown (Slowed).mp3")
ZELDA = os.path.join(P, "VIDEO ZELDA - LA CHUTE D'HYRULE", "SONS", "Mr.Kitty - After Dark.mp3")
OUT = os.path.join(HERE, "_tests"); os.makedirs(OUT, exist_ok=True)
res = []
def t(nom, ok, detail=""):
    res.append(bool(ok)); print("✅" if ok else "❌", nom, "—", str(detail)[:170])

L = ST.lister()
t("3 styles listés", {s["id"] for s in L} == {"guts", "zelda", "ectoplasma"}, [(s["id"], s["plans"], s["duree_s"]) for s in L])
for s in L:
    ref = ST.style(s["id"])
    t(f"{s['id']} : durée et nombre de plans = référence", abs(s["duree_s"] - ref["duree_ref"]) < 0.06 and s["plans"] == ref["nb_plans_ref"],
      f"{s['plans']} plans, {s['duree_s']} s, drop à {s['drop_a_s']} s")
t("style trouvé par son nom approximatif", ST.style("Zelda")["id"] == "zelda" and ST.style("la balade lente")["id"] == "ectoplasma")
try:
    ST.style("inconnu"); t("style inconnu refusé", False)
except ValueError as e:
    t("style inconnu refusé", True, e)

# la grille du style rejouée sur SON morceau de référence doit retomber sur les coupes validées
for nom, son, plan in (("ectoplasma", ECTO, "ectoplasma_golden_brown.json"), ("zelda", ZELDA, "ZELDA_After_Dark_Histoire.json")):
    ref = json.load(open(os.path.join(HERE, "plans", plan), encoding="utf-8"))
    g = ST.grille(nom, son, ref["drop"])
    fins = [p["morceaux"][-1][0] for p in ref["plans"]]
    ecarts = [abs(c["morceaux"][-1][0] - f) for c, f in zip(g["creneaux"], fins)]
    t(f"grille {nom} sur son morceau : début retrouvé", abs(g["son_debut"] - ref["son_debut"]) < 0.3, f"{g['son_debut']} (validé : {ref['son_debut']})")
    t(f"grille {nom} : coupes à moins de 0,3 s des coupes validées", max(ecarts) < 0.3, f"écart max {max(ecarts):.2f} s, sur une basse {g['coupes_sur_une_basse']}")
    v = ST.verifier(os.path.join(HERE, "plans", plan), nom)
    t(f"vérifier le plan validé {nom}", v["ok"], v["a_corriger"] or v["a_savoir"])

# style Guts posé sur un AUTRE morceau (After Dark) : grille complète, drop respecté, ralenti en 2 morceaux
g = ST.grille("guts", ZELDA, 58.31)
drop = next(c for c in g["creneaux"] if c["role"] == "drop")
avant = g["creneaux"][drop["n"] - 2]
t("guts sur un autre morceau : 25 créneaux", len(g["creneaux"]) == 25, f"{g['duree_s']} s, sur une basse {g['coupes_sur_une_basse']}")
t("guts : la coupe avant le drop tombe pile sur le drop", abs(g["son_debut"] + avant["a_s"] - 58.31) < 0.011, avant)
t("guts : ralenti 40 % puis 100 % sur le drop", len(drop["morceaux"]) == 2 and drop["morceaux"][0][1] == 40 and drop["morceaux"][1][1] == 100, drop["morceaux"])
t("guts : aucun plan sous 0,2 s", min(c["duree_s"] for c in g["creneaux"]) >= 0.2, min(c["duree_s"] for c in g["creneaux"]))
try:
    ST.grille("guts", ZELDA, 2.0); t("drop trop tôt refusé", False)
except ValueError as e:
    t("drop trop tôt refusé", True, e)

# brouillon : écrit, jamais écrasé, signalé incomplet par verifier
f = os.path.join(OUT, "_brouillon_style.json")
if os.path.exists(f): os.remove(f)
r = ST.preparer("guts", ZELDA, 58.31, "TEST — style guts", os.path.join(P, "VIDEO ZELDA - LA CHUTE D'HYRULE"), fichier=f)
d = json.load(open(f, encoding="utf-8"))
t("brouillon écrit avec les réglages du style", d["_style"] == "guts" and d["noir_avant_drop"] == 3 and d["boucle"] == 0.5 and len(d["plans"]) == 25
  and d["son"] == "SONS/Mr.Kitty - After Dark.mp3", r)
t("brouillon : aucun clip choisi à sa place", all(p["clip"] is None and p["prise"] is None for p in d["plans"]))
try:
    ST.preparer("guts", ZELDA, 58.31, "TEST — style guts", P, fichier=f); t("brouillon jamais écrasé", False)
except FileExistsError as e:
    t("brouillon jamais écrasé", True, str(e)[-60:])
v = ST.verifier(f)
t("verifier signale les créneaux vides", not v["ok"] and any("sans clip" in x for x in v["a_corriger"]), v["a_corriger"])
t("verifier : le reste du brouillon respecte le style", len(v["a_corriger"]) == 1, v["bons"])

# le serveur MCP, comme Claude l'appelle
srv = subprocess.Popen([sys.executable, os.path.join(HERE, "mcp_resolve.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL, text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
n = 0
def rpc(method, params=None):
    global n; n += 1
    srv.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params or {}}) + "\n"); srv.stdin.flush()
    return json.loads(srv.stdout.readline())
init = rpc("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})
t("MCP : version, consigne des styles dans les instructions", init["result"]["serverInfo"]["version"] == "1.5.0" and "resolve_styles" in init["result"]["instructions"])
tools = rpc("tools/list")["result"]["tools"]
t("MCP : 27 outils dont resolve_styles", len(tools) == 27 and any(x["name"] == "resolve_styles" for x in tools), len(tools))
r = rpc("tools/call", {"name": "resolve_styles", "arguments": {"action": "lister"}})["result"]
t("MCP : lister", not r.get("isError") and "phonk" in r["content"][0]["text"], r["content"][0]["text"][:90].replace("\n", " "))
r = rpc("tools/call", {"name": "resolve_styles", "arguments": {"action": "voir", "style": "zelda"}})["result"]
t("MCP : voir (accents intacts, étapes)", not r.get("isError") and "« éclatées »" in r["content"][0]["text"] and "etapes" in r["content"][0]["text"])
r = rpc("tools/call", {"name": "resolve_styles", "arguments": {"action": "verifier", "plan": f}})["result"]
t("MCP : verifier", not r.get("isError") and "sans clip" in r["content"][0]["text"])
r = rpc("tools/call", {"name": "resolve_styles", "arguments": {"action": "voir", "style": "naruto"}})["result"]
t("MCP : style inconnu → erreur claire", r.get("isError") and "style inconnu" in r["content"][0]["text"])
srv.stdin.close(); srv.wait(timeout=30)
os.remove(f)
print(f"\n{sum(res)}/{len(res)} réussis")
sys.exit(0 if all(res) else 1)
