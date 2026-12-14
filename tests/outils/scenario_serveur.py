"""Rejoue sur le vrai serveur (TestClient, faux maillage, faux OctoPrint) le scénario de scenario_mock.js.

Lancé par comparer_mock.py :  python tests/outils/scenario_serveur.py sortie.json
"""
import json, os, sys, tempfile, threading, time
from pathlib import Path
RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "backend")); sys.path.insert(0, str(RACINE / "tests"))
os.environ["BRAILLE_DATA_DIR"] = tempfile.mkdtemp(prefix="comparaison_")
import httpx
import braille_plates as bp
bp._LOUIS = False
from fastapi.testclient import TestClient
import main
from test_api import FauxServeur, pdf_avec_texte   # le faux OctoPrint et le PDF de fabrication des tests
client = TestClient(main.app)
PDF = pdf_avec_texte("La science aide a observer le monde. " * 20)
COURS = "# Introduction aux sciences\n\n" + "\n\n".join("La science aide à observer le monde numéro %d. Elle pose des questions et cherche." % i for i in range(20)) + "\n"
porte = threading.Event()

class Maillage:
    def export(self, chemin):
        porte.wait(30); Path(chemin).write_bytes(b"solid x\nendsolid x\n")
bp.plate_mesh = lambda *a, **k: Maillage()
main.ouvrir_dans_explorateur = lambda p: None
faux = FauxServeur(cle="k"); main.creer_client_http = faux.client
main.trouver_trancheur = lambda: "prusa-slicer"
main.decouper_gcode = lambda exe, stl, g: g.write_text("G28\n")

out = {"ok": {}, "erreurs": {}}
def corps(r):
    return r.json() if "json" in r.headers.get("content-type", "") else {"_texte": r.text[:50]}
def ok(nom, r):
    assert r.status_code < 300, (nom, r.status_code, r.text[:300]); out["ok"][nom] = corps(r)
def ko(nom, r):
    if r.status_code < 300: out["erreurs"][nom] = "PAS D'ERREUR"; return
    d = r.json().get("detail")
    out["erreurs"][nom] = {"status": r.status_code, **d} if isinstance(d, dict) else {"status": r.status_code, "brut": str(d)[:80]}

ok("etat", client.get("/api/etat")); ok("options", client.get("/api/options"))
r = client.get("/api/reglages"); ok("getReglages", r)
R = {**r.json(), "imprimante": "perso", "plateau_x": 200, "plateau_y": 200, "minutes_par_plaque": 270}
ok("saveReglages", client.put("/api/reglages", json=R))
ok("reinitialiserReglages", client.post("/api/reglages/reinitialiser"))
ok("verifierReglages", client.post("/api/reglages/verifier", json=R))
ok("verifierReglages_hors_plateau", client.post("/api/reglages/verifier", json={**R, "largeur": 300, "hauteur": 300}))
ini = client.get("/api/reglages/ini").text
ok("importerIni", client.post("/api/reglages/ini", files={"fichier": ("reglages.ini", ini.encode(), "text/plain")}))
ok("importer_txt", client.post("/api/import", data={"chapitre": "4", "titre": "Introduction aux sciences"}, files={"fichier": ("cours.txt", COURS.encode())}))
ok("importer_pdf", client.post("/api/import", data={"chapitre": "5", "titre": ""}, files={"fichier": ("exemple_document.pdf", PDF)}))
ok("simulation", client.post("/api/simulation", json={"chapitre": "4", "reglages": R, "selection": "toutes"}))
ok("apercu", client.post("/api/apercu", json={"chapitre": "4", "reglages": R}))
opts = {"apercu_svg": True, "transcription": True, "zip": True, "couverture": False}
r = client.post("/api/generer", json={"chapitre": "4", "reglages": R, "selection": "toutes", "options": opts}); ok("generer", r)
tid = r.json()["tache_id"]
ko("generer_pendant_generation", client.post("/api/generer", json={"chapitre": "4", "reglages": R, "selection": "toutes", "options": {}}))
time.sleep(0.5)
ok("suiviGeneration_en_cours", client.get(f"/api/generer/{tid}"))
porte.set()
while True:
    d = client.get(f"/api/generer/{tid}").json()
    if d["etat"] != "en_cours": break
    time.sleep(0.05)
out["ok"]["suiviGeneration_termine"] = d
ok("annulerGeneration_terminee", client.post(f"/api/generer/{tid}/annuler"))
ok("chapitres", client.get("/api/chapitres", params={"recherche": "", "statut": ""}))
ok("chapitre", client.get("/api/chapitres/4"))
ok("majSuivi", client.patch("/api/chapitres/4/suivi/1", json={"imprimee": True, "lue": True, "duree_reelle_min": 264, "remarque": "ok"}))
ok("ouvrirDossier", client.post("/api/chapitres/4/ouvrir-dossier"))
ok("calibrage", client.post("/api/calibrage", json={"epaisseur": 3, "kit": False}))
ok("appliquerCalibrage", client.post("/api/calibrage/appliquer", json={"bande": 2}))
ok("testerImprimante", client.post("/api/imprimante/test", json={"type": "octoprint", "url": "http://192.168.1.50", "cle_api": "k"}))
faux.cle = "k"
ok("envoyerImprimante", client.post("/api/imprimante/envoyer", json={"chapitre": "4", "fichiers": ["CH4_Plaque_1.stl"], "type": "octoprint", "url": "http://192.168.1.50", "cle_api": "k", "demarrer": True}))
# --- erreurs
ko("importer_chapitre_invalide", client.post("/api/import", data={"chapitre": "a b", "titre": ""}, files={"fichier": ("c.txt", COURS.encode())}))
ko("importer_sans_fichier", client.post("/api/import", data={"chapitre": "6", "titre": ""}))
ko("importer_format", client.post("/api/import", data={"chapitre": "6", "titre": ""}, files={"fichier": ("c.exe", b"x")}))
ko("simulation_chapitre_inconnu", client.post("/api/simulation", json={"chapitre": "99", "reglages": R, "selection": "toutes"}))
ko("simulation_hors_limites", client.post("/api/simulation", json={"chapitre": "4", "reglages": R, "selection": "999"}))
ko("simulation_invalide", client.post("/api/simulation", json={"chapitre": "4", "reglages": R, "selection": "abc"}))
ko("saveReglages_hors_plateau", client.put("/api/reglages", json={**R, "largeur": 300, "hauteur": 300}))
ko("chapitre_inconnu", client.get("/api/chapitres/99"))
ko("majSuivi_plaque_inconnue", client.patch("/api/chapitres/4/suivi/99", json={"lue": True}))
ko("supprimer_inconnu", client.delete("/api/chapitres/99"))
ko("ouvrirDossier_inconnu", client.post("/api/chapitres/99/ouvrir-dossier"))
ko("appliquerCalibrage_invalide", client.post("/api/calibrage/appliquer", json={"bande": 7}))
tst = lambda url: client.post("/api/imprimante/test", json={"type": "octoprint", "url": url, "cle_api": "k"})
ko("tester_adresse_invalide", tst("pas une adresse"))
faux.mode = "injoignable"; ko("tester_inaccessible", tst("http://erreur.local"))
faux.mode = "cle_refusee"; ko("tester_cle_refusee", tst("http://cle.local"))
faux.mode = "ok"
env = lambda **kw: client.post("/api/imprimante/envoyer", json={"chapitre": "4", "fichiers": ["CH4_Plaque_1.stl"], "type": "octoprint", "url": "http://192.168.1.50", "cle_api": "k", "demarrer": True, **kw})
ko("envoyer_aucun_fichier", env(fichiers=[]))
ko("envoyer_chapitre_inconnu", env(chapitre="99", fichiers=["a.stl"]))
faux.mode = "occupee"; ko("envoyer_occupee", env()); faux.mode = "ok"
ko("suivi_tache_inconnue", client.get("/api/generer/zzz"))
ko("annuler_tache_inconnue", client.post("/api/generer/zzz/annuler"))
ok("supprimerChapitre", client.delete("/api/chapitres/4"))
out["urls"] = {"fichier": "/api/fichiers/1/CH1_Plaque_1.stl", "zip": "/api/chapitres/1/zip", "fiche": "/api/chapitres/1/fiche", "exportIni": "/api/reglages/ini"}
json.dump(out, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("serveur :", len(out["ok"]), "réponses,", len(out["erreurs"]), "erreurs")
