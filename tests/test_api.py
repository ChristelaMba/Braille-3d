"""Tests du serveur FastAPI (backend/main.py), d'après docs/Contrat_API.md."""
import io
import shutil
from datetime import date
import json

import pytest
from fastapi.testclient import TestClient

from main import app

client = TestClient(app)

MESSAGE_CHAPITRE = ("Le numéro de chapitre ne peut contenir que des lettres, des chiffres "
                    "et des tirets (10 au plus).")


@pytest.fixture(autouse=True)
def donnees(tmp_path, monkeypatch):
    """Chaque test travaille dans un dossier de données vide (rien n'est écrit dans le dépôt)."""
    d = tmp_path / "donnees"
    monkeypatch.setenv("BRAILLE_DATA_DIR", str(d))
    return d


def atelier(donnees):
    return json.loads((donnees / "atelier.json").read_text(encoding="utf-8"))


def verifier_erreur(r, status, code, champ, message=None):
    """Format d'erreur du contrat (§ 1.4)."""
    assert r.status_code == status, r.text
    detail = r.json()["detail"]
    assert set(detail) == {"code", "message", "champ"}
    assert detail["code"] == code
    assert detail["champ"] == champ
    if message is not None:
        assert detail["message"] == message
    return detail


def pdf_avec_texte(texte: str) -> bytes:
    """Petit PDF d'une page contenant `texte` (police Helvetica)."""
    flux = f"BT /F1 12 Tf 72 700 Td ({texte}) Tj ET".encode("latin-1")
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(flux) + flux + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objets, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objets) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objets) + 1, xref)
    return out


def pdf_blanc() -> bytes:
    pypdf = pytest.importorskip("pypdf")
    w = pypdf.PdfWriter()
    w.add_blank_page(100, 100)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def docx_bytes() -> bytes:
    docx = pytest.importorskip("docx")
    d = docx.Document()
    d.add_heading("Les grandeurs", level=1)
    d.add_paragraph("On mesure une longueur en mètres.")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def importer(nom="cours.txt", contenu=b"# Titre\n\nUn paragraphe.", chapitre="1", titre=None):
    data = {"chapitre": chapitre}
    if titre is not None:
        data["titre"] = titre
    return client.post("/api/import", data=data, files={"fichier": (nom, contenu)})


# ======================================================================
# /api/sante (étape précédente)
# ======================================================================
def test_api_sante():
    r = client.get("/api/sante")
    assert r.status_code == 200
    assert r.json() == {"statut": "ok"}


# ======================================================================
# 4.1  GET /api/etat
# ======================================================================
def test_etat_premier_lancement():
    r = client.get("/api/etat")
    assert r.status_code == 200
    assert r.json() == {
        "version": "1.0",
        "liblouis": False,                       # conftest force la traduction intégrée
        "table_braille": "fr-bfu-comp6.utb",
        "mode": "Français intégral (CBFU)",
        "premier_lancement": True,
        "configuration_active": {
            "nom_imprimante": "Imprimante inconnue (petit plateau courant 180 x 180 mm)",
            "plateau_x": 180, "plateau_y": 180, "materiau": "PLA",
        },
        "dernier_dossier": None,
    }


def test_etat_liblouis_disponible(monkeypatch):
    import braille_plates
    monkeypatch.setattr(braille_plates, "_LOUIS", True)
    assert client.get("/api/etat").json()["liblouis"] is True


def test_etat_lit_le_ini_et_la_section_application(donnees):
    import braille_plates as bp
    donnees.mkdir(parents=True, exist_ok=True)
    ini = donnees / "reglages_plaques.ini"
    bp.write_config(ini, bp.Config(imprimante="perso", plateau_x=200, plateau_y=200, materiau="PETG"))
    ini.write_text(ini.read_text(encoding="utf-8")
                   + "\n[application]\nnom_imprimante = Imprimante de l’école\n", encoding="utf-8")
    conf = client.get("/api/etat").json()["configuration_active"]
    assert conf == {"nom_imprimante": "Imprimante de l’école",
                    "plateau_x": 200, "plateau_y": 200, "materiau": "PETG"}


def test_etat_nom_du_preset_sans_section_application(donnees):
    import braille_plates as bp
    donnees.mkdir(parents=True, exist_ok=True)
    bp.write_config(donnees / "reglages_plaques.ini", bp.Config(imprimante="ender3"))
    conf = client.get("/api/etat").json()["configuration_active"]
    assert conf["nom_imprimante"] == "Creality Ender 3 / Ender 3 V2 / Ender 3 Pro"
    assert (conf["plateau_x"], conf["plateau_y"]) == (220, 220)


def test_etat_ini_invalide_retombe_sur_les_valeurs_d_origine(donnees):
    donnees.mkdir(parents=True, exist_ok=True)
    (donnees / "reglages_plaques.ini").write_text("[plaque]\nbidule = 3\n", encoding="utf-8")
    r = client.get("/api/etat")
    assert r.status_code == 200
    assert r.json()["configuration_active"]["plateau_x"] == 180


def test_etat_premier_lancement_devient_faux_apres_un_import():
    assert client.get("/api/etat").json()["premier_lancement"] is True
    assert importer().status_code == 200
    assert client.get("/api/etat").json()["premier_lancement"] is False


# ======================================================================
# 4.2  GET /api/options
# ======================================================================
def test_options_structure():
    r = client.get("/api/options")
    assert r.status_code == 200
    o = r.json()
    assert set(o) == {"imprimantes", "materiaux", "normes", "tables_braille",
                      "formes_point", "formats_acceptes"}
    assert o["formes_point"] == ["dome", "cylindre"]
    assert o["formats_acceptes"] == [".pdf", ".docx", ".txt", ".md"]
    assert o["tables_braille"] == [{"id": "fr-bfu-comp6.utb", "nom": "Braille français intégral (CBFU)"}]


def test_options_imprimantes():
    imprimantes = client.get("/api/options").json()["imprimantes"]
    assert len(imprimantes) == 12
    assert imprimantes[0] == {"id": "inconnue",
                              "nom": "Imprimante inconnue (petit plateau courant 180 x 180 mm)",
                              "plateau_x": 180, "plateau_y": 180}
    assert imprimantes[-1] == {"id": "perso",
                               "nom": "Imprimante personnalisée (saisir le plateau)",
                               "plateau_x": None, "plateau_y": None}
    assert {"id": "prusa_mk4", "nom": "Prusa MK4 / MK4S / MK3S+",
            "plateau_x": 250, "plateau_y": 210} in imprimantes


def test_options_materiaux():
    materiaux = client.get("/api/options").json()["materiaux"]
    assert [m["id"] for m in materiaux] == ["PLA", "PETG", "ABS", "ASA", "TPU"]
    pla = materiaux[0]
    assert pla == {"id": "PLA", "temp_buse": "190–215 °C", "temp_plateau": "55–60 °C",
                   "ventilateur": "100 %", "densite": 1.24, "recommande": True,
                   "conseil": "Recommandé : facile à imprimer et rigide."}
    assert [m["recommande"] for m in materiaux] == [True, False, False, False, False]
    assert materiaux[1]["ventilateur"] == "30–50 %"


def test_options_normes():
    normes = client.get("/api/options").json()["normes"]
    assert normes == {"diametre_point": [1.2, 1.9], "hauteur_point": [0.4, 1.0],
                      "ecart_points": [2.2, 2.7], "pas_cellule": [5.5, 7.6],
                      "pas_ligne": [9.5, 11.5]}


# ======================================================================
# 4.9  POST /api/import : cas qui réussissent
# ======================================================================
def test_import_txt(donnees):
    texte = "# Introduction aux sciences\n\nLa science aide à observer le monde.\n\nUn deuxième paragraphe."
    r = importer("cours.txt", texte.encode("utf-8"), chapitre="1")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["chapitre"] == "1"
    assert d["titre"] == "Introduction aux sciences"           # vide = premier titre du document
    assert d["fichier"] == {"nom": "cours.txt", "format": "txt",
                            "taille_octets": len(texte.encode("utf-8")), "pages": None}
    assert d["statistiques"] == {
        "titres": 1, "paragraphes": 2,
        "caracteres": len("Introduction aux sciences") + len("La science aide à observer le monde.")
        + len("Un deuxième paragraphe."),
        "caracteres_utiles": len("Introductionauxsciences") + len("Lascienceaideàobserverlemonde.")
        + len("Undeuxièmeparagraphe."),
    }
    assert [b["type"] for b in d["blocs"]] == ["titre", "paragraphe", "paragraphe"]
    assert d["blocs"][1]["texte"] == "La science aide à observer le monde."
    for b in d["blocs"]:
        assert set(b) == {"type", "texte", "braille"}
        assert b["braille"] and all(0x2800 <= ord(c) <= 0x28FF for c in b["braille"])
    assert d["caracteres_ignores"] == []
    assert d["avertissements"] == []
    # le chapitre est créé en statut « importé » et le cours est conservé
    chap = atelier(donnees)["chapitres"]["1"]
    assert chap["statut"] == "importe" and chap["titre"] == "Introduction aux sciences"
    assert (donnees / "cours" / "1.txt").read_text(encoding="utf-8") == texte
    assert [p.name for p in (donnees / "cours").iterdir()] == ["1.txt"]   # pas de fichier temporaire


def test_import_titre_fourni_et_sans_titre_dans_le_document():
    d = importer(contenu=b"Juste un paragraphe.", titre="  Mon chapitre ").json()
    assert d["titre"] == "Mon chapitre"
    d = importer(contenu=b"Juste un paragraphe.").json()
    assert d["titre"] == "Juste un paragraphe."                # repli : première phrase


@pytest.mark.parametrize("texte, attendu", [
    ("Bienvenue au labo. Deuxième phrase.", "Bienvenue au labo."),            # première phrase seulement
    ("Où sont les fichiers ? Sur le disque.", "Où sont les fichiers ?"),
    ("Mesure de 1.5 m sans point final", "Mesure de 1.5 m sans point final"), # pas de coupure dans « 1.5 »
    ("a" * 60 + ". Suite.", "a" * 60 + "…"),                                  # phrase de 61 caractères
    ("a" * 60, "a" * 60),                                                     # 60 exactement : intact
    ("mot " * 30, ("mot " * 30)[:60].rstrip() + "…"),                         # sans ponctuation : tronqué
])
def test_import_titre_par_defaut_premiere_phrase_tronquee(texte, attendu):
    assert importer(contenu=texte.encode("utf-8")).json()["titre"] == attendu


def test_import_titre_par_defaut_pdf_exemple_court():
    texte = ("Atelier Inclusion - Plaquette Braille 3D Bienvenue dans le laboratoire. Suite du texte.")
    d = importer("cours.pdf", pdf_avec_texte(texte)).json()
    assert d["titre"] == "Atelier Inclusion - Plaquette Braille 3D Bienvenue dans le l…"
    assert len(d["titre"]) == 61                                # 60 caractères + « … »


def test_import_titre_d_un_vrai_titre_non_tronque():
    long = "Un titre de chapitre volontairement très long, bien plus de soixante caractères au total"
    d = importer(contenu=f"# {long}\n\nTexte.".encode("utf-8")).json()
    assert d["titre"] == long                                  # la règle ne vaut que sans titre


def test_import_md():
    d = importer("cours.md", b"# Un titre\n\nDu texte.").json()
    assert d["fichier"]["format"] == "md"
    assert d["statistiques"]["titres"] == 1


def test_import_docx():
    d = importer("cours.docx", docx_bytes()).json()
    assert d["fichier"]["format"] == "docx" and d["fichier"]["pages"] is None
    assert [b["type"] for b in d["blocs"]] == ["titre", "paragraphe"]
    assert d["titre"] == "Les grandeurs"
    assert d["avertissements"] == []


def test_import_pdf_avec_texte():
    contenu = pdf_avec_texte("Bonjour le monde.")
    d = importer("cours.pdf", contenu).json()
    assert d["fichier"] == {"nom": "cours.pdf", "format": "pdf",
                            "taille_octets": len(contenu), "pages": 1}
    assert d["blocs"][0]["texte"] == "Bonjour le monde."
    assert "Les en-têtes, pieds de page et numéros de page répétés ont été retirés." in d["avertissements"]


def test_import_caracteres_non_traduits_signales():
    d = importer(contenu="Un signe ※ étrange.".encode("utf-8")).json()
    assert d["caracteres_ignores"] == ["※"]
    assert d["avertissements"] == ["Caractères non traduits (ignorés) : ※"]


def test_import_remplace_le_chapitre_existant(donnees):
    importer("a.txt", b"Premier texte.", chapitre="2", titre="Ancien")
    r = importer("b.md", b"# Nouveau\n\nSecond texte.", chapitre="2")
    assert r.status_code == 200
    chapitres = atelier(donnees)["chapitres"]
    assert list(chapitres) == ["2"]
    assert chapitres["2"]["titre"] == "Nouveau" and chapitres["2"]["fichier_source"] == "b.md"
    assert [p.name for p in (donnees / "cours").iterdir()] == ["2.md"]    # l'ancien .txt a disparu


def test_import_utilise_uniquement_le_nom_du_fichier():
    d = importer("../../dossier/cours.txt", b"Texte.").json()
    assert d["fichier"]["nom"] == "cours.txt"


# ======================================================================
# 4.9  POST /api/import : une erreur du contrat par test
# ======================================================================
@pytest.mark.parametrize("chapitre", ["", "a/b", "ch 1", "../x", "12345678901", "1\n"])
def test_import_erreur_chapitre_invalide(chapitre):
    verifier_erreur(importer(chapitre=chapitre), 400, "CHAPITRE_INVALIDE", "chapitre", MESSAGE_CHAPITRE)


def test_import_erreur_chapitre_absent_de_la_requete():
    r = client.post("/api/import", files={"fichier": ("cours.txt", b"Texte.")})
    verifier_erreur(r, 400, "CHAPITRE_INVALIDE", "chapitre", MESSAGE_CHAPITRE)


def test_import_chapitre_de_dix_caracteres_accepte():
    assert importer(chapitre="abcde_1234").status_code == 200


def test_import_erreur_fichier_manquant():
    r = client.post("/api/import", data={"chapitre": "1"})
    verifier_erreur(r, 400, "FICHIER_MANQUANT", "fichier", "Ajoutez un document à transcrire.")


def test_import_erreur_fichier_manquant_nom_vide():
    r = client.post("/api/import", data={"chapitre": "1"}, files={"fichier": ("", b"")})
    verifier_erreur(r, 400, "FICHIER_MANQUANT", "fichier")


def test_import_chapitre_verifie_avant_le_fichier():
    r = client.post("/api/import", data={"chapitre": "a/b"})
    verifier_erreur(r, 400, "CHAPITRE_INVALIDE", "chapitre")


def test_import_erreur_format_non_pris_en_charge():
    r = importer("cours.odt", b"x")
    verifier_erreur(r, 415, "FORMAT_NON_PRIS_EN_CHARGE", "fichier",
                    "Format non pris en charge : .odt (formats acceptés : .txt, .md, .docx, .pdf)")


def test_import_erreur_format_sans_extension():
    r = importer("cours", b"x")
    verifier_erreur(r, 415, "FORMAT_NON_PRIS_EN_CHARGE", "fichier",
                    "Format non pris en charge : (aucun) (formats acceptés : .txt, .md, .docx, .pdf)")


def test_import_erreur_pdf_sans_texte():
    r = importer("scan.pdf", pdf_blanc())
    verifier_erreur(r, 422, "PDF_SANS_TEXTE", "fichier",
                    "Le PDF ne contient pas de texte (document scanné ?)")


@pytest.mark.parametrize("nom", ["vide.txt", "vide.md"])
def test_import_erreur_fichier_vide(nom):
    r = importer(nom, b"  \n\n \t \n")
    verifier_erreur(r, 422, "FICHIER_VIDE", "fichier", "Le fichier ne contient aucun texte.")


@pytest.mark.parametrize("nom", ["casse.docx", "casse.pdf"])
def test_import_erreur_fichier_illisible(nom):
    d = verifier_erreur(importer(nom, b"ceci n'est pas un vrai fichier"),
                        422, "FICHIER_ILLISIBLE", "fichier")
    assert d["message"].startswith("Impossible de lire le fichier : ")


def test_import_en_erreur_ne_touche_pas_au_chapitre_existant(donnees):
    importer("a.txt", b"# Bon titre\n\nTexte.", chapitre="1")
    assert importer("scan.pdf", pdf_blanc(), chapitre="1").status_code == 422
    assert importer("vide.txt", b"   ", chapitre="1").status_code == 422
    assert atelier(donnees)["chapitres"]["1"]["titre"] == "Bon titre"
    assert [p.name for p in (donnees / "cours").iterdir()] == ["1.txt"]


# ======================================================================
# Réglages (§ 2.1, 2.2 et 4.3 à 4.8)
# ======================================================================
CHAMPS_CONTRAT = [
    "imprimante", "plateau_x", "plateau_y", "diametre_buse", "debit", "largeur", "hauteur",
    "epaisseur", "taille_auto", "marge", "marge_plateau", "entete", "pied", "encoche",
    "trous_reliure", "rayon_coins", "diametre_point", "hauteur_point", "ecart_points",
    "pas_cellule", "pas_ligne", "forme_point", "table_braille", "materiau", "minutes_par_plaque",
    "prix_kg_fcfa", "transcription", "application",
]
ORIGINE = {
    "imprimante": "inconnue", "plateau_x": 0, "plateau_y": 0, "diametre_buse": 0.4, "debit": 0,
    "largeur": 170, "hauteur": 170, "epaisseur": 3, "taille_auto": False, "marge": 10,
    "marge_plateau": 0, "entete": 20, "pied": 15, "encoche": 15, "trous_reliure": 0,
    "rayon_coins": 0, "diametre_point": 1.6, "hauteur_point": 0.8, "ecart_points": 2.5,
    "pas_cellule": 6, "pas_ligne": 10, "forme_point": "dome", "table_braille": "fr-bfu-comp6.utb",
    "materiau": "PLA", "minutes_par_plaque": 0, "prix_kg_fcfa": 20000, "transcription": True,
    "application": {"nom_imprimante": "", "dossier_sortie": ""},
}
PERSO_200 = {"imprimante": "perso", "plateau_x": 200, "plateau_y": 200}
CHAMPS_MEP = {"plateau", "plaque", "caracteres_par_ligne", "lignes_par_plaque",
              "cellules_par_plaque", "tient_sur_plateau", "tourner_90", "espace_libre_mm",
              "avertissements", "erreur"}


def fichier_ini(donnees):
    return donnees / "reglages_plaques.ini"


def envoyer_ini(nom, contenu):
    if isinstance(contenu, str):
        contenu = contenu.encode("utf-8")
    return client.post("/api/reglages/ini", files={"fichier": (nom, contenu)})


def test_champs_du_moteur_tous_dans_le_contrat():
    """Si le moteur gagne un réglage, ce test rappelle de l'ajouter au contrat et au serveur."""
    import braille_plates as bp
    from dataclasses import fields
    moteur = {f.name for f in fields(bp.Config)} - {"plaques"}
    assert moteur <= set(CHAMPS_CONTRAT)


# ---------------------------------------------------------------- 4.3
def test_get_reglages_valeurs_d_origine(donnees):
    r = client.get("/api/reglages")
    assert r.status_code == 200
    assert r.json() == ORIGINE
    assert list(r.json()) == CHAMPS_CONTRAT                 # même ordre que le contrat
    assert not fichier_ini(donnees).exists()                # lire n'écrit rien


def test_get_reglages_lit_le_ini_enregistre(donnees):
    import braille_plates as bp
    donnees.mkdir(parents=True, exist_ok=True)
    bp.write_config(fichier_ini(donnees), bp.Config(imprimante="ender3", largeur=150, materiau="PETG"))
    with open(fichier_ini(donnees), "a", encoding="utf-8") as f:
        f.write("\n[finitions]\ntrous_reliure = 5\nrayon_coins = 3\n"
                "\n[application]\nnom_imprimante = Salle 104 (100 %)\n")
    r = client.get("/api/reglages").json()
    assert (r["imprimante"], r["largeur"], r["materiau"]) == ("ender3", 150, "PETG")
    assert (r["trous_reliure"], r["rayon_coins"]) == (5, 3)
    assert r["application"] == {"nom_imprimante": "Salle 104 (100 %)", "dossier_sortie": ""}


def test_get_reglages_ini_abime_retombe_sur_l_origine(donnees):
    donnees.mkdir(parents=True, exist_ok=True)
    fichier_ini(donnees).write_text("n'importe quoi", encoding="utf-8")
    assert client.get("/api/reglages").json() == ORIGINE


# ---------------------------------------------------------------- 4.4
def test_put_reglages_enregistre_et_renvoie_l_objet(donnees):
    envoi = {**ORIGINE, **PERSO_200, "largeur": 150, "hauteur": 160, "materiau": "PETG",
             "trous_reliure": 5, "rayon_coins": 3, "minutes_par_plaque": 264,
             "transcription": False, "forme_point": "cylindre",
             "application": {"nom_imprimante": "Imprimante de l’école", "dossier_sortie": "D:/plaques"}}
    r = client.put("/api/reglages", json=envoi)
    assert r.status_code == 200, r.text
    assert r.json() == envoi
    assert client.get("/api/reglages").json() == envoi        # relu depuis reglages_plaques.ini
    texte = fichier_ini(donnees).read_text(encoding="utf-8")
    assert "largeur = 150.0" in texte and "[finitions]" in texte and "[application]" in texte
    assert "nom_imprimante = Imprimante de l’école" in texte


def test_put_reglages_champs_absents_valeurs_d_origine_et_champs_inconnus_ignores():
    r = client.put("/api/reglages", json={"largeur": "150,5", "inconnu": 1, "plaques": "1-2"})
    assert r.status_code == 200
    assert r.json() == {**ORIGINE, "largeur": 150.5}          # "150,5" accepté, "plaques" ignoré


def test_put_reglages_met_a_jour_etat():
    client.put("/api/reglages", json={**PERSO_200, "materiau": "ABS",
                                      "application": {"nom_imprimante": "Imprimante de l’école"}})
    assert client.get("/api/etat").json()["configuration_active"] == {
        "nom_imprimante": "Imprimante de l’école", "plateau_x": 200, "plateau_y": 200, "materiau": "ABS"}


def test_put_erreur_plaque_hors_plateau(donnees):
    r = client.put("/api/reglages", json={**PERSO_200, "largeur": 300, "hauteur": 300})
    verifier_erreur(r, 422, "PLAQUE_HORS_PLATEAU", "largeur",
                    "La plaque 300 × 300 mm ne tient pas sur le plateau 200 × 200 mm. "
                    "Réduisez la taille ou cochez « Plus grande plaquette possible ».")
    assert not fichier_ini(donnees).exists()                  # rien d'enregistré


def test_put_erreur_plaque_trop_petite():
    r = client.put("/api/reglages", json={**PERSO_200, "largeur": 30, "hauteur": 30})
    verifier_erreur(r, 422, "PLAQUE_TROP_PETITE", "largeur",
                    "Plaque trop petite : 1 cellule × 0 ligne. Agrandissez la plaque ou réduisez les marges.")


def test_put_erreur_plateau_manquant():
    r = client.put("/api/reglages", json={"imprimante": "perso"})
    verifier_erreur(r, 400, "PLATEAU_MANQUANT", "plateau_x",
                    "Indiquez la largeur et la profondeur du plateau.")


def test_put_erreur_imprimante_inconnue():
    r = client.put("/api/reglages", json={"imprimante": "grille_pain", "largeur": 999})
    verifier_erreur(r, 400, "IMPRIMANTE_INCONNUE", "imprimante", "Imprimante inconnue : grille_pain")


def test_put_erreur_materiau_inconnu():
    r = client.put("/api/reglages", json={"materiau": "BOIS"})
    verifier_erreur(r, 400, "MATERIAU_INCONNU", "materiau",
                    "Matériau inconnu : BOIS (choix : PLA, PETG, ABS, ASA, TPU)")


@pytest.mark.parametrize("corps, champ", [
    ({"largeur": "abc"}, "largeur"),
    ({"taille_auto": None, "marge": [1]}, "marge"),
    ({"pas_cellule": 0}, "pas_cellule"),            # le moteur bouclerait sans fin
    ({"pas_ligne": -3}, "pas_ligne"),
    ({"largeur": 1e9}, "largeur"),                  # le moteur y passerait des heures
    ({"forme_point": "pyramide"}, "forme_point"),
])
def test_put_erreur_reglage_invalide(corps, champ, donnees):
    r = client.put("/api/reglages", json=corps)
    verifier_erreur(r, 400, "REGLAGE_INVALIDE", champ)
    assert not fichier_ini(donnees).exists()


def test_put_erreur_valeur_non_finie():
    r = client.put("/api/reglages", content='{"largeur": NaN}',
                   headers={"Content-Type": "application/json"})
    verifier_erreur(r, 400, "REGLAGE_INVALIDE", "largeur")


def test_put_erreur_corps_qui_n_est_pas_un_objet():
    r = client.put("/api/reglages")
    verifier_erreur(r, 400, "REGLAGE_INVALIDE", None)


def test_put_l_erreur_imprimante_passe_avant_l_erreur_de_plaque():
    r = client.put("/api/reglages", json={"imprimante": "x", "largeur": 999})
    verifier_erreur(r, 400, "IMPRIMANTE_INCONNUE", "imprimante")


# ---------------------------------------------------------------- 4.5
def test_reinitialiser_apres_un_enregistrement(donnees):
    client.put("/api/reglages", json={**PERSO_200, "largeur": 150, "trous_reliure": 5,
                                      "application": {"nom_imprimante": "X"}})
    r = client.post("/api/reglages/reinitialiser")
    assert r.status_code == 200
    assert r.json() == ORIGINE
    assert client.get("/api/reglages").json() == ORIGINE
    texte = fichier_ini(donnees).read_text(encoding="utf-8")                       # .ini réécrit
    assert "largeur = 170" in texte and "largeur = 150" not in texte and "trous_reliure = 0" in texte


def test_reinitialiser_sans_fichier_existant(donnees):
    assert client.post("/api/reglages/reinitialiser").json() == ORIGINE
    assert fichier_ini(donnees).is_file()


# ---------------------------------------------------------------- 4.6
def test_verifier_exemple_du_contrat():
    r = client.post("/api/reglages/verifier", json=PERSO_200)
    assert r.status_code == 200
    assert r.json() == {
        "plateau": {"x": 200, "y": 200},
        "plaque": {"largeur": 170, "hauteur": 170, "epaisseur": 3},
        "caracteres_par_ligne": 25, "lignes_par_plaque": 11, "cellules_par_plaque": 275,
        "tient_sur_plateau": True, "tourner_90": False, "espace_libre_mm": 15,
        "avertissements": [], "erreur": None,
    }


def test_verifier_ne_modifie_rien(donnees):
    client.post("/api/reglages/verifier", json={**PERSO_200, "largeur": 150})
    assert not fichier_ini(donnees).exists()
    assert client.get("/api/reglages").json() == ORIGINE


def test_verifier_plaque_hors_plateau_reste_un_200():
    r = client.post("/api/reglages/verifier", json={**PERSO_200, "largeur": 300, "hauteur": 300})
    assert r.status_code == 200
    d = r.json()
    assert set(d) == CHAMPS_MEP
    assert d["tient_sur_plateau"] is False
    assert d["erreur"] == {
        "code": "PLAQUE_HORS_PLATEAU", "champ": "largeur",
        "message": "La plaque 300 × 300 mm ne tient pas sur le plateau 200 × 200 mm. "
                   "Réduisez la taille ou cochez « Plus grande plaquette possible »."}
    assert d["plaque"]["largeur"] == 300 and d["espace_libre_mm"] == 0


def test_verifier_message_hors_plateau_mentionne_l_espace_libre_demande():
    d = client.post("/api/reglages/verifier",
                    json={**PERSO_200, "largeur": 200, "hauteur": 200, "marge_plateau": 5}).json()
    assert "(en laissant 5 mm d’espace libre autour)" in d["erreur"]["message"]


def test_verifier_plaque_trop_petite_reste_un_200():
    d = client.post("/api/reglages/verifier", json={**PERSO_200, "largeur": 30, "hauteur": 30}).json()
    assert d["tient_sur_plateau"] is False
    assert d["erreur"]["code"] == "PLAQUE_TROP_PETITE" and d["erreur"]["champ"] == "largeur"
    assert (d["caracteres_par_ligne"], d["lignes_par_plaque"]) == (1, 0)


def test_verifier_taille_auto():
    d = client.post("/api/reglages/verifier", json={**PERSO_200, "taille_auto": True}).json()
    assert d["plaque"] == {"largeur": 190, "hauteur": 190, "epaisseur": 3}
    assert d["tient_sur_plateau"] is True and d["espace_libre_mm"] == 5


def test_verifier_espace_libre_est_la_marge_reelle_de_chaque_cote():
    """E5 : « Marge de 15 mm par côté avec la plaquette centrée » = (plateau − plaque) / 2."""
    def libre(**r):
        return client.post("/api/reglages/verifier", json={**PERSO_200, **r}).json()["espace_libre_mm"]
    assert libre() == 15
    assert libre(marge_plateau=5) == 15                       # l'espace demandé ne change pas la marge réelle
    assert libre(largeur=180, hauteur=160) == 10              # le côté le plus serré décide
    assert libre(largeur=171) == 14.5
    assert client.post("/api/reglages/verifier", json={
        "imprimante": "perso", "plateau_x": 180, "plateau_y": 200,
        "largeur": 190, "hauteur": 170}).json()["espace_libre_mm"] == 5   # plaque tournée : (180-170)/2


def test_verifier_plaque_a_tourner():
    d = client.post("/api/reglages/verifier", json={
        "imprimante": "perso", "plateau_x": 180, "plateau_y": 200, "largeur": 190, "hauteur": 170}).json()
    assert d["tient_sur_plateau"] is True and d["tourner_90"] is True
    assert d["avertissements"] == [
        "La plaque ne tient que tournée de 90° : tournez-la dans le logiciel de découpe (trancheur)."]


def test_verifier_avertissements_avec_accents():
    d = client.post("/api/reglages/verifier", json={
        **PERSO_200, "diametre_point": 3, "epaisseur": 1, "materiau": "TPU"}).json()
    assert d["avertissements"] == [
        "diametre_point = 3 mm est hors de la plage usuelle (1.2 à 1.9 mm) : lecture au doigt difficile.",
        "Points trop rapprochés : ils risquent de se coller à l’impression.",
        "Cellules trop rapprochées : le lecteur confondra les lettres.",
        "Épaisseur < 1,5 mm : la plaque risque de se tordre ou de casser.",
        "Déconseillé : trop souple, les points s’écrasent.",
    ]


def test_verifier_avertissement_peu_de_caracteres_par_ligne():
    d = client.post("/api/reglages/verifier", json={**PERSO_200, "largeur": 100, "hauteur": 100}).json()
    assert any(a.startswith("Seulement ") and "caractères par ligne" in a and "coupés" in a
               for a in d["avertissements"])


def test_verifier_erreur_plateau_manquant():
    r = client.post("/api/reglages/verifier", json={"imprimante": "perso"})
    verifier_erreur(r, 400, "PLATEAU_MANQUANT", "plateau_x")


def test_verifier_erreur_imprimante_inconnue():
    r = client.post("/api/reglages/verifier", json={"imprimante": "inconnue_du_contrat"})
    verifier_erreur(r, 400, "IMPRIMANTE_INCONNUE", "imprimante")


def test_verifier_erreur_materiau_inconnu():
    r = client.post("/api/reglages/verifier", json={"materiau": "BOIS"})
    verifier_erreur(r, 400, "MATERIAU_INCONNU", "materiau")


def test_verifier_erreur_valeur_qui_bloquerait_le_moteur():
    r = client.post("/api/reglages/verifier", json={"pas_cellule": 0})   # champ vidé dans le formulaire
    verifier_erreur(r, 400, "REGLAGE_INVALIDE", "pas_cellule")


# ---------------------------------------------------------------- 4.7
def ini_de_test():
    import braille_plates as bp
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "r.ini"
        bp.write_config(p, bp.Config(imprimante="perso", plateau_x=200, plateau_y=210, largeur=160))
        return p.read_text(encoding="utf-8")


def test_import_ini(donnees):
    texte = ini_de_test() + "\n[finitions]\ntrous_reliure = 5\n\n[application]\nnom_imprimante = Atelier\n"
    r = envoyer_ini("mes_reglages.ini", texte)
    assert r.status_code == 200, r.text
    d = r.json()
    assert list(d) == CHAMPS_CONTRAT
    assert (d["imprimante"], d["plateau_x"], d["plateau_y"], d["largeur"]) == ("perso", 200, 210, 160)
    assert (d["trous_reliure"], d["rayon_coins"]) == (5, 0)
    assert d["application"] == {"nom_imprimante": "Atelier", "dossier_sortie": ""}
    # lu mais pas enregistré
    assert not fichier_ini(donnees).exists()
    assert client.get("/api/reglages").json() == ORIGINE


def test_import_ini_partiel_et_extension_en_majuscules():
    d = envoyer_ini("REGLAGES.INI", "[plaque]\nlargeur = 120\n").json()
    assert d == {**ORIGINE, "largeur": 120}


def test_import_ini_enregistre_par_le_bloc_notes():
    texte = "[application]\nnom_imprimante = Imprimante de l’école\n".encode("cp1252")
    assert envoyer_ini("r.ini", texte).json()["application"]["nom_imprimante"] == "Imprimante de l’école"


def test_import_ini_erreur_format_non_pris_en_charge():
    r = envoyer_ini("reglages.txt", "[plaque]\nlargeur = 120\n")
    verifier_erreur(r, 400, "FORMAT_NON_PRIS_EN_CHARGE", "fichier", "Choisissez un fichier de réglages .ini.")


def test_import_ini_erreur_fichier_manquant():
    verifier_erreur(client.post("/api/reglages/ini"), 400, "FICHIER_MANQUANT", "fichier")


def test_import_ini_erreur_parametre_inconnu():
    r = envoyer_ini("reglages.ini", "[plaque]\nlargeur = 120\nxxx = 3\n")
    verifier_erreur(r, 400, "PARAMETRE_INCONNU", None,
                    "reglages.ini : paramètre inconnu 'xxx' (section [plaque])")


@pytest.mark.parametrize("section, cle", [("application", "couleur"), ("finitions", "epaisseur_trou")])
def test_import_ini_erreur_parametre_inconnu_dans_une_section_du_serveur(section, cle):
    r = envoyer_ini("r.ini", f"[{section}]\n{cle} = 1\n")
    verifier_erreur(r, 400, "PARAMETRE_INCONNU", None,
                    f"r.ini : paramètre inconnu '{cle}' (section [{section}])")


@pytest.mark.parametrize("texte", ["[plaque]\nlargeur = beaucoup\n", "[finitions]\ntrous_reliure = grand\n",
                                   "pas de section\nlargeur = 3\n"])
def test_import_ini_erreur_reglage_invalide(texte):
    r = envoyer_ini("r.ini", texte)
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "REGLAGE_INVALIDE"
    assert r.json()["detail"]["message"].startswith("r.ini : ")


# ---------------------------------------------------------------- 4.8
def test_export_ini_sans_fichier_enregistre():
    r = client.get("/api/reglages/ini")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    assert r.headers["content-disposition"] == 'attachment; filename="reglages_plaques.ini"'
    for attendu in ("[imprimante]", "[plaque]", "[braille]", "[impression]", "[finitions]",
                    "[application]", "largeur = 170", "# largeur de la plaque en mm"):
        assert attendu in r.text


def test_export_ini_renvoie_le_fichier_enregistre(donnees):
    client.put("/api/reglages", json={**PERSO_200, "largeur": 150})
    r = client.get("/api/reglages/ini")
    assert r.text == fichier_ini(donnees).read_text(encoding="utf-8")
    assert "largeur = 150.0" in r.text


def test_export_puis_import_redonne_les_memes_reglages():
    envoi = {**ORIGINE, **PERSO_200, "largeur": 150.5, "materiau": "ASA", "trous_reliure": 5,
             "rayon_coins": 3, "taille_auto": True, "forme_point": "cylindre",
             "application": {"nom_imprimante": "Imprimante de l’école", "dossier_sortie": "D:/plaques"}}
    assert client.put("/api/reglages", json=envoi).status_code == 200
    exporte = client.get("/api/reglages/ini").text
    assert envoyer_ini("reglages_plaques.ini", exporte).json() == envoi


# ======================================================================
# 4.10 POST /api/simulation  et  4.11 POST /api/apercu
# ======================================================================
PHRASE = "La science aide à observer le monde. "
COURS_3_PLAQUES = ("# Introduction aux sciences\n\n" + (PHRASE * 7).strip() + "\n\n" + (PHRASE * 7).strip())
PHRASE_LONGUE = "Mot " * 175 + "fin."                     # une seule phrase : elle déborde de plaque en plaque
REG_270 = {**PERSO_200, "minutes_par_plaque": 270}          # l'exemple du contrat : 270 min par plaque
CHAMPS_SIMULATION = {
    "chapitre", "titre", "plaques_total", "plaques_estimees", "plaques_selectionnees",
    "duree_par_plaque_min", "duree_totale_min", "duree_mesuree", "filament_par_plaque_g",
    "filament_total_g", "cout_par_plaque_fcfa", "cout_total_fcfa", "prix_kg_fcfa", "materiau",
    "mise_en_page", "caracteres_ignores", "avertissements",
}
MESSAGE_SELECTION = "Écrivez une plage (1-3) ou une liste (2, 5, 7)."


def creer_cours(texte=COURS_3_PLAQUES, chapitre="1"):
    r = importer("cours.txt", texte.encode("utf-8"), chapitre=chapitre)
    assert r.status_code == 200, r.text
    return r.json()


def simuler(selection="toutes", chapitre="1", reglages=REG_270, **extra):
    corps = {"chapitre": chapitre, "selection": selection, **extra}
    if reglages is not None:
        corps["reglages"] = reglages
    return client.post("/api/simulation", json=corps)


def apercu(chapitre="1", reglages=REG_270, **extra):
    corps = {"chapitre": chapitre, **extra}
    if reglages is not None:
        corps["reglages"] = reglages
    return client.post("/api/apercu", json=corps)


def fichiers_des_donnees(donnees):
    return sorted(p.name for p in donnees.iterdir())


def test_le_cours_de_test_donne_bien_trois_plaques():
    creer_cours()
    assert apercu().json()["plaques_total"] == 3


# ---------------------------------------------------------------- 4.10
def test_simulation_exemple_du_contrat_3_plaques_13_h_30():
    """3 plaques et 13 h 30 (3 × 270 min mesurées) comme dans l'exemple du contrat. Les
    grammes diffèrent : le moteur calcule ~65 g pour une plaque de 170 × 170 × 3 mm en PLA
    (l'exemple du contrat annonce 36 g, ce qui correspondrait à une plaque d'environ 127 × 127)."""
    import braille_plates as bp
    creer_cours()
    r = simuler()
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d) == CHAMPS_SIMULATION
    assert (d["chapitre"], d["titre"]) == ("1", "Introduction aux sciences")
    assert d["plaques_total"] == 3 and d["plaques_selectionnees"] == [1, 2, 3]
    assert d["duree_par_plaque_min"] == 270 and d["duree_totale_min"] == 810     # 13 h 30
    assert d["duree_mesuree"] is True
    assert d["materiau"] == "PLA" and d["prix_kg_fcfa"] == 20000
    # filament et coût : formules du moteur, calculées ici à partir des points de l'aperçu
    points = [p["nb_points"] for p in apercu().json()["plaques"]]
    cfg = bp.Config(imprimante="perso", plateau_x=200, plateau_y=200, minutes_par_plaque=270)
    attendu = round(bp.plate_grams(cfg, bp.compute_layout(cfg), sum(points) / 3))
    assert 60 <= attendu <= 70
    assert d["filament_par_plaque_g"] == attendu and d["filament_total_g"] == 3 * attendu
    assert d["cout_par_plaque_fcfa"] == attendu * 20           # g / 1000 × 20 000 FCFA/kg
    assert d["cout_total_fcfa"] == 3 * attendu * 20
    assert d["caracteres_ignores"] == [] and d["avertissements"] == []


def test_simulation_plaques_estimees_comme_le_moteur():
    stats = creer_cours()["statistiques"]
    d = simuler().json()
    assert d["plaques_estimees"] == -(-stats["caracteres"] // int(275 * 0.96))   # 2 ; découpage réel : 3


def test_simulation_mise_en_page_identique_a_verifier():
    creer_cours()
    d = simuler().json()
    assert d["mise_en_page"] == client.post("/api/reglages/verifier", json=REG_270).json()
    assert (d["mise_en_page"]["caracteres_par_ligne"], d["mise_en_page"]["lignes_par_plaque"]) == (25, 11)


def test_simulation_duree_estimee_quand_elle_n_est_pas_mesuree():
    import braille_plates as bp
    creer_cours()
    d = simuler(reglages=PERSO_200).json()
    assert d["duree_mesuree"] is False
    points = [p["nb_points"] for p in apercu(reglages=PERSO_200).json()["plaques"]]
    cfg = bp.Config(imprimante="perso", plateau_x=200, plateau_y=200)
    attendu = round(bp.minutes_per_plate(cfg, bp.compute_layout(cfg), sum(points) / 3))
    assert d["duree_par_plaque_min"] == attendu and d["duree_totale_min"] == 3 * attendu
    assert attendu != 270


@pytest.mark.parametrize("selection, attendues", [
    ("toutes", [1, 2, 3]), ("TOUTES", [1, 2, 3]), ("", [1, 2, 3]), (None, [1, 2, 3]),
    ("1-2", [1, 2]), ("2", [2]), ("2, 3", [2, 3]), ("3,1", [1, 3]), ("1-2, 2-3", [1, 2, 3]),
    ("3;1", [1, 3]), (" 1 - 3 ", [1, 2, 3]),
])
def test_simulation_selection_valide(selection, attendues):
    creer_cours()
    d = simuler(selection).json()
    n = len(attendues)
    assert d["plaques_selectionnees"] == attendues and d["plaques_total"] == 3
    # durée, filament et coût portent sur les plaques sélectionnées
    assert d["duree_totale_min"] == 270 * n
    assert d["filament_total_g"] == d["filament_par_plaque_g"] * n
    assert d["cout_total_fcfa"] == d["filament_total_g"] * 20


def test_simulation_selection_absente_de_la_requete():
    creer_cours()
    d = client.post("/api/simulation", json={"chapitre": "1", "reglages": REG_270}).json()
    assert d["plaques_selectionnees"] == [1, 2, 3]


@pytest.mark.parametrize("selection", ["4", "0", "0-2", "1-9", "2, 5, 7", "1, 4"])
def test_simulation_erreur_selection_hors_limites(selection):
    creer_cours()
    r = simuler(selection)
    verifier_erreur(r, 400, "SELECTION_HORS_LIMITES", "selection",
                    "Le chapitre ne compte que 3 plaquettes. Saisissez des numéros entre 1 et 3.")


def test_simulation_erreur_selection_hors_limites_chapitre_d_une_plaque():
    creer_cours("Un seul petit paragraphe.", chapitre="petit")
    verifier_erreur(simuler("2", chapitre="petit"), 400, "SELECTION_HORS_LIMITES", "selection",
                    "Le chapitre ne compte qu’une plaquette. Saisissez le numéro 1.")


@pytest.mark.parametrize("selection", ["abc", "3-1", "1-", "-2", "1,,2", "1.5", "2 5", 3, ["1"]])
def test_simulation_erreur_selection_invalide(selection):
    creer_cours()
    verifier_erreur(simuler(selection), 400, "SELECTION_INVALIDE", "selection", MESSAGE_SELECTION)


def test_simulation_erreur_chapitre_introuvable():
    verifier_erreur(simuler(chapitre="9"), 404, "CHAPITRE_INTROUVABLE", "chapitre",
                    "Chapitre 9 introuvable. Importez d’abord le cours.")


def test_simulation_erreur_chapitre_absent_ou_corps_absent():
    verifier_erreur(client.post("/api/simulation", json={"reglages": REG_270}),
                    404, "CHAPITRE_INTROUVABLE", "chapitre")
    verifier_erreur(client.post("/api/simulation"), 400, "REGLAGE_INVALIDE", None)


def test_simulation_erreur_cours_disparu_du_disque(donnees):
    creer_cours()
    (donnees / "cours" / "1.txt").unlink()
    verifier_erreur(simuler(), 404, "CHAPITRE_INTROUVABLE", "chapitre")


def test_simulation_erreur_plaque_hors_plateau():
    creer_cours()
    r = simuler(reglages={**PERSO_200, "largeur": 300, "hauteur": 300})
    verifier_erreur(r, 422, "PLAQUE_HORS_PLATEAU", "largeur",
                    "La plaque 300 × 300 mm ne tient pas sur le plateau 200 × 200 mm. "
                    "Réduisez la taille ou cochez « Plus grande plaquette possible ».")


def test_simulation_erreur_plaque_trop_petite():
    creer_cours()
    r = simuler(reglages={**PERSO_200, "largeur": 30, "hauteur": 30})
    verifier_erreur(r, 422, "PLAQUE_TROP_PETITE", "largeur")


def test_simulation_erreurs_de_reglages():
    creer_cours()
    verifier_erreur(simuler(reglages={"imprimante": "perso"}), 400, "PLATEAU_MANQUANT", "plateau_x")
    verifier_erreur(simuler(reglages={"imprimante": "x"}), 400, "IMPRIMANTE_INCONNUE", "imprimante")
    verifier_erreur(simuler(reglages={"materiau": "BOIS"}), 400, "MATERIAU_INCONNU", "materiau")
    verifier_erreur(simuler(reglages={"pas_cellule": 0}), 400, "REGLAGE_INVALIDE", "pas_cellule")
    verifier_erreur(simuler(reglages="beaucoup"), 400, "REGLAGE_INVALIDE", None)


def test_simulation_l_erreur_de_chapitre_passe_avant_celle_de_reglages_et_de_selection():
    verifier_erreur(simuler("abc", chapitre="9", reglages={"imprimante": "x"}),
                    404, "CHAPITRE_INTROUVABLE", "chapitre")
    creer_cours()
    verifier_erreur(simuler("abc", reglages={"imprimante": "x"}), 400, "IMPRIMANTE_INCONNUE", "imprimante")
    verifier_erreur(simuler("abc", reglages={**PERSO_200, "largeur": 999}), 422, "PLAQUE_HORS_PLATEAU", "largeur")


def test_simulation_sans_reglages_utilise_ceux_enregistres():
    creer_cours()
    client.put("/api/reglages", json={**PERSO_200, "minutes_par_plaque": 100, "prix_kg_fcfa": 30000})
    d = simuler(reglages=None).json()
    assert d["duree_par_plaque_min"] == 100 and d["prix_kg_fcfa"] == 30000


def test_simulation_prix_et_materiau_viennent_des_reglages():
    creer_cours()
    pla = simuler().json()
    d = simuler(reglages={**REG_270, "prix_kg_fcfa": 30000, "materiau": "PETG"}).json()
    assert (d["materiau"], d["prix_kg_fcfa"]) == ("PETG", 30000)
    assert d["filament_par_plaque_g"] >= pla["filament_par_plaque_g"]          # PETG : 1,27 g/cm³ contre 1,24
    assert d["cout_par_plaque_fcfa"] == d["filament_par_plaque_g"] * 30


def test_simulation_caracteres_non_traduits_signales():
    creer_cours("# Titre\n\nUn signe ※ étrange.", chapitre="2")
    d = simuler(chapitre="2").json()
    assert d["caracteres_ignores"] == ["※"]
    assert d["avertissements"] == ["1 caractère non traduit : ※"]
    creer_cours("# Titre\n\nDeux signes ※ et ☃ étranges.", chapitre="3")
    d = simuler(chapitre="3").json()
    assert d["caracteres_ignores"] == ["※", "☃"]                # triés par code Unicode
    assert d["avertissements"] == ["2 caractères non traduits : ※ ☃"]


def test_simulation_avertissements_de_mise_en_page_avant_les_caracteres_non_traduits():
    creer_cours("# Titre\n\nUn signe ※.", chapitre="2")
    d = simuler(chapitre="2", reglages={**REG_270, "epaisseur": 1}).json()
    assert d["avertissements"][0].startswith("Épaisseur < 1,5 mm")
    assert d["avertissements"][-1] == "1 caractère non traduit : ※"


def test_simulation_n_ecrit_aucun_fichier(donnees):
    creer_cours()
    avant = fichiers_des_donnees(donnees)
    assert simuler().status_code == 200 and apercu().status_code == 200
    assert fichiers_des_donnees(donnees) == avant == ["atelier.json", "cours"]
    assert [p.name for p in (donnees / "cours").iterdir()] == ["1.txt"]


def test_arrondi_demi_vers_le_haut():
    from main import arrondi
    assert [arrondi(x) for x in (0.4, 0.5, 2.5, 35.6, 36.0)] == [0, 1, 3, 36, 36]


# ---------------------------------------------------------------- 4.11
def test_apercu_structure():
    creer_cours()
    r = apercu()
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d) == {"chapitre", "titre", "plaques_total", "mise_en_page", "plaques"}
    assert (d["chapitre"], d["titre"], d["plaques_total"]) == ("1", "Introduction aux sciences", 3)
    assert d["mise_en_page"] == client.post("/api/reglages/verifier", json=REG_270).json()
    assert [p["numero"] for p in d["plaques"]] == [1, 2, 3]
    for p in d["plaques"]:
        assert set(p) == {"numero", "entete", "lignes", "suite_precedente", "suite_suivante",
                          "nb_points", "svg"}
        assert set(p["entete"]) == {"texte", "braille", "titre", "titre_braille"}
        assert 1 <= len(p["lignes"]) <= 11
        for ligne in p["lignes"]:
            assert set(ligne) == {"texte", "braille"}
            assert 1 <= len(ligne["braille"]) <= 25
            assert all(0x2800 <= ord(c) <= 0x28FF for c in ligne["braille"])


def test_apercu_entete_en_clair_et_en_braille():
    import braille_plates as bp
    creer_cours()
    plaques = apercu().json()["plaques"]
    for i, p in enumerate(plaques, 1):
        assert p["entete"]["texte"] == f"CH 1 - PLAQUE {i} / 3"
        assert p["entete"]["braille"] == bp.to_braille(f"CH 1 - PLAQUE {i} / 3")
        assert p["entete"]["titre"] == "Introduction aux sciences"
        assert p["entete"]["titre_braille"] == bp.to_braille("Introduction aux sciences")


def test_apercu_lignes_identiques_au_decoupage_du_moteur(donnees):
    """Texte en clair et braille de chaque ligne = pack(build_lines(...)) du moteur."""
    import braille_plates as bp
    creer_cours()
    cfg = bp.Config(imprimante="perso", plateau_x=200, plateau_y=200)
    lay = bp.compute_layout(cfg)
    attendu = bp.pack(bp.build_lines(bp.read_blocks(donnees / "cours" / "1.txt"), lay.cols,
                                     cfg.table_braille), lay.rows)
    plaques = apercu().json()["plaques"]
    assert len(plaques) == len(attendu)
    for p, e in zip(plaques, attendu):
        assert [l["braille"] for l in p["lignes"]] == e["lines"]
        assert [l["texte"] for l in p["lignes"]] == e["src"]
        assert (p["suite_precedente"], p["suite_suivante"]) == (e["prev"], e["next"])
    assert plaques[0]["lignes"][0]["texte"].startswith("Introduction")


def test_apercu_svg_de_chaque_plaque():
    import re as regex
    creer_cours()
    for p in apercu().json()["plaques"]:
        svg = p["svg"]
        assert svg.startswith('<svg xmlns="http://www.w3.org/2000/svg" viewBox="')
        assert svg.rstrip().endswith("</svg>")
        balise = svg[:svg.index(">")]
        assert 'width="100%"' in balise and "height=" not in balise     # mis à l'échelle par le front
        assert len(regex.findall(r"<circle ", svg)) == p["nb_points"] > 0


def test_apercu_phrase_qui_continue_sur_la_plaque_suivante():
    creer_cours(PHRASE_LONGUE, chapitre="long")
    plaques = apercu(chapitre="long").json()["plaques"]
    assert len(plaques) >= 3
    assert [(p["suite_precedente"], p["suite_suivante"]) for p in plaques] == \
        [(False, True)] + [(True, True)] * (len(plaques) - 2) + [(True, False)]


def test_apercu_ignore_la_selection():
    creer_cours()
    d = apercu(selection="abc").json()                      # « comme /api/simulation (sans la sélection) »
    assert d["plaques_total"] == 3


def test_apercu_taille_auto_change_le_decoupage():
    creer_cours()
    petit = apercu(reglages={**PERSO_200, "largeur": 100, "hauteur": 100}).json()
    assert petit["plaques_total"] > 3
    assert petit["mise_en_page"]["caracteres_par_ligne"] < 25


def test_apercu_erreurs():
    verifier_erreur(apercu(chapitre="9"), 404, "CHAPITRE_INTROUVABLE", "chapitre",
                    "Chapitre 9 introuvable. Importez d’abord le cours.")
    creer_cours()
    verifier_erreur(apercu(reglages={**PERSO_200, "largeur": 300, "hauteur": 300}),
                    422, "PLAQUE_HORS_PLATEAU", "largeur")
    verifier_erreur(apercu(reglages={**PERSO_200, "largeur": 30, "hauteur": 30}),
                    422, "PLAQUE_TROP_PETITE", "largeur")
    verifier_erreur(apercu(reglages={"imprimante": "perso"}), 400, "PLATEAU_MANQUANT", "plateau_x")
    verifier_erreur(apercu(reglages={"imprimante": "x"}), 400, "IMPRIMANTE_INCONNUE", "imprimante")
    verifier_erreur(apercu(reglages={"materiau": "BOIS"}), 400, "MATERIAU_INCONNU", "materiau")
    verifier_erreur(client.post("/api/apercu"), 400, "REGLAGE_INVALIDE", None)


def test_apercu_sans_reglages_utilise_ceux_enregistres():
    creer_cours()
    client.put("/api/reglages", json={**PERSO_200, "largeur": 100, "hauteur": 100})
    d = apercu(reglages=None).json()
    assert d["mise_en_page"]["plaque"]["largeur"] == 100 and d["plaques_total"] > 3


# ======================================================================
# 4.12 à 4.14  Génération   et   4.20 à 4.22  Téléchargements
# ======================================================================
import io
import shutil
from datetime import date
import struct
import threading
import time
import zipfile
from pathlib import Path

import main

PETIT_COURS = "# Petit cours\n\nUn paragraphe."                 # une seule plaque
MSG_ECHEC = ("Impossible de générer les plaquettes. Aucun fichier partiel n’a été conservé. "
             "Vérifiez le dossier de sortie et les réglages.")
MSG_ANNULE = "Génération annulée. Aucun fichier partiel n’a été conservé."
CHAMPS_SUIVI = {"tache_id", "chapitre", "etat", "plaque_courante", "plaques_a_generer", "progression",
                "plaques", "dossier", "fichiers", "erreur"}


class Controle:
    """Remplace la création du maillage 3D : chaque plaque s'arrête à l'export tant que le test
    ne la laisse pas passer. Permet de regarder l'avancement ou d'annuler à un moment précis."""

    def __init__(self):
        self.arrivee = threading.Semaphore(0)       # +1 chaque fois qu'une plaque arrive à l'export
        self.permis = threading.Semaphore(0)        # +1 = une plaque a le droit de finir
        self.ouvert = threading.Event()             # tout passe (fin de test)

    def attendre_plaque(self, delai=20):
        assert self.arrivee.acquire(timeout=delai), "aucune plaque n'est arrivée à l'export"

    def pas_de_plaque(self, delai=0.4):
        return not self.arrivee.acquire(timeout=delai)

    def laisser_passer(self, n=1):
        for _ in range(n):
            self.permis.release()

    def tout_ouvrir(self):
        self.ouvert.set()

    def fermer(self):
        self.ouvert.clear()


@pytest.fixture
def controle(monkeypatch):
    import braille_plates as bp
    ctrl = Controle()

    class FauxMaillage:
        def export(self, chemin):
            ctrl.arrivee.release()
            while not ctrl.ouvert.is_set() and not ctrl.permis.acquire(timeout=0.05):
                pass
            Path(chemin).write_bytes(b"solid faux\nendsolid faux\n")

    monkeypatch.setattr(bp, "plate_mesh", lambda *a, **k: FauxMaillage())
    yield ctrl
    ctrl.tout_ouvrir()                              # débloque un éventuel thread resté en attente


@pytest.fixture(autouse=True)
def aucune_generation_ne_survit(donnees, monkeypatch):
    yield
    for t in list(main.TACHES.values()):
        t.annulation.set()
        if t.thread:
            t.thread.join(timeout=30)
    main.TACHES.clear()


def lancer(chapitre="1", reglages=REG_270, selection="toutes", options=None, **extra):
    corps = {"chapitre": chapitre, "selection": selection, **extra}
    if reglages is not None:
        corps["reglages"] = reglages
    if options is not None:
        corps["options"] = options
    return client.post("/api/generer", json=corps)


def suivi(tache_id):
    return client.get(f"/api/generer/{tache_id}")


def attendre_fin(tache_id, delai=60):
    fin = time.time() + delai
    while time.time() < fin:
        d = suivi(tache_id).json()
        if d["etat"] != "en_cours":
            return d
        time.sleep(0.02)
    raise AssertionError("la génération ne se termine pas")


def generer(**kw):
    r = lancer(**kw)
    assert r.status_code == 202, r.text
    return attendre_fin(r.json()["tache_id"])


def annuler_en_arriere_plan(tache_id):
    """POST /annuler attend la fin du nettoyage : on le lance dans un thread pour pouvoir
    débloquer la plaque en cours pendant ce temps."""
    resultat = []
    fil = threading.Thread(target=lambda: resultat.append(
        TestClient(app).post(f"/api/generer/{tache_id}/annuler")))
    fil.start()
    fin = time.time() + 10
    while not main.TACHES[tache_id].annulation.is_set() and time.time() < fin:
        time.sleep(0.01)
    return fil, resultat


def noms(dossier):
    return sorted(p.name for p in Path(dossier).iterdir())


def chapitre_genere(texte=COURS_3_PLAQUES, chapitre="1", **kw):
    creer_cours(texte, chapitre=chapitre)
    d = generer(chapitre=chapitre, **kw)
    assert d["etat"] == "termine", d
    return d


# ---------------------------------------------------------------- 4.12 + 4.13
def test_generer_repond_202_puis_ne_laisse_que_le_dossier_final(faux_stl, donnees):
    creer_cours()
    r = lancer()
    assert r.status_code == 202
    assert set(r.json()) == {"tache_id", "plaques_a_generer", "dossier"}
    assert r.json()["plaques_a_generer"] == 3 and r.json()["dossier"] == "plaques_CH1"
    assert attendre_fin(r.json()["tache_id"])["etat"] == "termine"
    assert noms(donnees) == ["atelier.json", "cours", "plaques_CH1"]    # aucun dossier de travail


def test_generation_reelle_d_un_petit_cours_et_stl_valide(donnees):
    """Vraie génération (moteur, trimesh, manifold) puis contrôle du STL produit."""
    import trimesh
    creer_cours(PETIT_COURS)
    r = lancer()
    assert r.status_code == 202
    d = attendre_fin(r.json()["tache_id"])
    assert d["etat"] == "termine" and d["progression"] == 100 and d["erreur"] is None
    assert d["plaque_courante"] == 1 and d["plaques_a_generer"] == 1
    assert [(p["numero"], p["etat"]) for p in d["plaques"]] == [(1, "termine")]
    assert [(f["nom"], f["type"], f["plaque"]) for f in d["fichiers"]] == [
        ("CH1_Plaque_1.stl", "stl", 1), ("CH1_Plaque_1.svg", "svg", 1), ("CH1_Plaque_1.txt", "txt", 1),
        ("CH1_recapitulatif.txt", "recapitulatif", None), ("CH1_fiche_impression.md", "fiche", None),
        ("CH1_plaques.zip", "zip", None)]
    dossier = donnees / "plaques_CH1"
    assert noms(dossier) == sorted(f["nom"] for f in d["fichiers"])
    for f in d["fichiers"]:
        assert f["taille_octets"] == (dossier / f["nom"]).stat().st_size > 0
        assert f["url"] == ("/api/chapitres/1/zip" if f["type"] == "zip" else f"/api/fichiers/1/{f['nom']}")

    # --- le STL téléchargé est un vrai maillage de plaque
    stl = client.get("/api/fichiers/1/CH1_Plaque_1.stl").content
    assert stl == (dossier / "CH1_Plaque_1.stl").read_bytes()
    triangles = struct.unpack("<I", stl[80:84])[0]
    assert triangles > 1000 and len(stl) == 84 + 50 * triangles          # STL binaire bien formé
    maillage = trimesh.load(io.BytesIO(stl), file_type="stl")
    assert maillage.is_watertight and maillage.is_winding_consistent     # fermé, faces cohérentes
    assert maillage.volume > 0
    assert [round(x, 2) for x in maillage.extents] == [170.0, 170.0, 3.8]   # 170 × 170, 3 mm + points de 0,8 mm
    # le nombre de points annoncé est celui du dessin SVG
    svg = client.get("/api/fichiers/1/CH1_Plaque_1.svg").text
    assert svg.count("<circle ") == d["plaques"][0]["nb_points"] > 0
    assert "ligne 2 : Un paragraphe." in client.get("/api/fichiers/1/CH1_Plaque_1.txt").text
    assert "RECAPITULATIF" in client.get("/api/fichiers/1/CH1_recapitulatif.txt").text


def test_avancement_en_direct_plaque_par_plaque(controle):
    creer_cours()
    tid = lancer().json()["tache_id"]
    controle.attendre_plaque()                      # la plaque 1 est en cours de création
    d = suivi(tid).json()
    assert set(d) == CHAMPS_SUIVI
    assert (d["etat"], d["plaque_courante"], d["plaques_a_generer"], d["progression"]) == ("en_cours", 1, 3, 0)
    assert [(p["numero"], p["fichier"], p["etat"], p["nb_points"]) for p in d["plaques"]] == [
        (1, "CH1_Plaque_1.stl", "en_cours", None), (2, "CH1_Plaque_2.stl", "en_attente", None),
        (3, "CH1_Plaque_3.stl", "en_attente", None)]
    assert (d["dossier"], d["fichiers"], d["erreur"], d["chapitre"], d["tache_id"]) == \
        ("plaques_CH1", [], None, "1", tid)

    controle.laisser_passer()                       # la plaque 1 se termine, la 2 démarre
    controle.attendre_plaque()
    d = suivi(tid).json()
    assert (d["etat"], d["plaque_courante"], d["progression"]) == ("en_cours", 2, 33)
    assert [p["etat"] for p in d["plaques"]] == ["termine", "en_cours", "en_attente"]
    assert d["plaques"][0]["nb_points"] > 0 and d["plaques"][1]["nb_points"] is None

    controle.laisser_passer(2)
    d = attendre_fin(tid)
    assert (d["etat"], d["progression"], d["plaque_courante"]) == ("termine", 100, 3)
    assert [p["etat"] for p in d["plaques"]] == ["termine"] * 3 and all(p["nb_points"] for p in d["plaques"])
    assert len(d["fichiers"]) == 12                  # 3 × (stl, svg, txt) + récapitulatif, fiche, zip


def test_la_progression_n_atteint_100_qu_a_la_fin():
    t = main.Tache("1", [1, 2], 2, Path("."))
    t.faites = {1: 10, 2: 20}                       # toutes les plaques sont écrites, fiche et zip pas encore
    assert t.instantane()["progression"] == 99 and t.instantane()["etat"] == "en_cours"
    t.finir("termine")
    assert t.instantane()["progression"] == 100


def test_generation_d_une_selection_de_plaques(faux_stl, donnees):
    creer_cours()
    d = generer(chapitre="1", selection="2-3")
    assert [(p["numero"], p["etat"]) for p in d["plaques"]] == [(2, "termine"), (3, "termine")]
    assert d["plaques_a_generer"] == 2 and d["plaque_courante"] == 2
    assert noms(donnees / "plaques_CH1") == [
        "CH1_Plaque_2.stl", "CH1_Plaque_2.svg", "CH1_Plaque_2.txt", "CH1_Plaque_3.stl",
        "CH1_Plaque_3.svg", "CH1_Plaque_3.txt", "CH1_fiche_impression.md", "CH1_plaques.zip",
        "CH1_recapitulatif.txt"]
    assert "CH 1 - PLAQUE 2 / 3" in (donnees / "plaques_CH1" / "CH1_Plaque_2.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("options, absents, presents", [
    (None, [], ["svg", "txt", "zip"]),                                   # par défaut : tout
    ({"apercu_svg": False}, ["svg"], ["txt", "zip"]),
    ({"transcription": False}, ["txt"], ["svg", "zip"]),
    ({"zip": False}, ["zip"], ["svg", "txt"]),
    ({"apercu_svg": False, "transcription": False, "zip": False, "couverture": True}, ["svg", "txt", "zip"], []),
])
def test_options_de_generation(options, absents, presents, faux_stl, donnees):
    d = chapitre_genere("# Petit\n\nUn paragraphe.", options=options)
    types = {f["type"] for f in d["fichiers"]}
    assert types >= {"stl", "recapitulatif", "fiche"}
    assert not types & set(absents) and types >= set(presents)
    plaques = {Path(n).suffix[1:] for n in noms(donnees / "plaques_CH1") if "_Plaque_" in n or n.endswith(".zip")}
    assert not plaques & set(absents)             # (le récapitulatif .txt reste, il n'est pas une transcription)


def test_la_transcription_suit_les_reglages_quand_l_option_est_absente(faux_stl):
    d = chapitre_genere("# Petit\n\nUn paragraphe.", reglages={**REG_270, "transcription": False})
    assert "txt" not in {f["type"] for f in d["fichiers"] if f["plaque"]}
    d = generer(reglages={**REG_270, "transcription": False}, options={"transcription": True})
    assert "txt" in {f["type"] for f in d["fichiers"]}


def test_generation_met_a_jour_le_chapitre_et_l_etat(faux_stl, donnees):
    creer_cours()
    assert client.get("/api/etat").json()["dernier_dossier"] is None
    generer(chapitre="1", reglages={**REG_270, "application": {"nom_imprimante": "Atelier"}})
    chap = atelier(donnees)["chapitres"]["1"]
    assert (chap["statut"], chap["nb_plaques"], chap["plaques_generees"], chap["dossier"]) == \
        ("genere", 3, [1, 2, 3], "plaques_CH1")
    assert chap["dossier_chemin"] == str(donnees / "plaques_CH1")
    assert chap["reglages"]["minutes_par_plaque"] == 270
    assert chap["reglages"]["application"]["nom_imprimante"] == "Atelier"
    assert client.get("/api/etat").json()["dernier_dossier"] == "plaques_CH1"
    creer_cours("# Autre\n\nUn texte.", chapitre="2")
    generer(chapitre="2")
    assert client.get("/api/etat").json()["dernier_dossier"] == "plaques_CH2"


def test_la_fiche_d_impression_porte_le_nom_du_fichier_d_origine(faux_stl, donnees):
    importer("cours_sciences.txt", PETIT_COURS.encode("utf-8"))
    generer()
    fiche = (donnees / "plaques_CH1" / "CH1_fiche_impression.md").read_text(encoding="utf-8")
    assert "- Cours : cours_sciences.txt" in fiche


def test_regenerer_remplace_le_dossier_precedent(faux_stl, donnees):
    chapitre_genere()
    assert "CH1_Plaque_1.stl" in noms(donnees / "plaques_CH1")
    assert generer(chapitre="1", selection="2")["etat"] == "termine"
    assert noms(donnees / "plaques_CH1") == [
        "CH1_Plaque_2.stl", "CH1_Plaque_2.svg", "CH1_Plaque_2.txt", "CH1_fiche_impression.md",
        "CH1_plaques.zip", "CH1_recapitulatif.txt"]
    assert atelier(donnees)["chapitres"]["1"]["plaques_generees"] == [2]


def test_les_restes_d_une_generation_interrompue_sont_supprimes(faux_stl, donnees):
    creer_cours()
    reste = donnees / ".gen_abandonne_CH1"
    reste.mkdir()
    (reste / "CH1_Plaque_1.stl").write_bytes(b"x")
    generer(chapitre="1")
    assert noms(donnees) == ["atelier.json", "cours", "plaques_CH1"]


def test_dossier_de_sortie_choisi_dans_les_reglages(faux_stl, tmp_path, donnees):
    creer_cours(PETIT_COURS)
    sortie = tmp_path / "ailleurs" / "plaques"
    d = generer(reglages={**REG_270, "application": {"dossier_sortie": str(sortie)}})
    assert d["etat"] == "termine" and d["dossier"] == "plaques_CH1"
    assert (sortie / "plaques_CH1" / "CH1_Plaque_1.stl").is_file()
    assert not (donnees / "plaques_CH1").exists()
    assert client.get("/api/fichiers/1/CH1_Plaque_1.stl").status_code == 200       # retrouvé malgré tout
    generer(reglages={**REG_270, "application": {"dossier_sortie": "relatif"}})
    assert (donnees / "relatif" / "plaques_CH1" / "CH1_Plaque_1.stl").is_file()     # relatif : dans les données


# ---------------------------------------------------------------- une seule génération à la fois
def test_une_seule_generation_a_la_fois(controle):
    creer_cours()
    creer_cours("# Autre\n\nUn texte.", chapitre="2")
    premiere = lancer().json()["tache_id"]
    controle.attendre_plaque()
    for tentative in (lancer(), lancer(chapitre="2")):
        verifier_erreur(tentative, 409, "GENERATION_EN_COURS", None,
                        "Une génération est déjà en cours. Attendez la fin ou annulez-la.")
    assert suivi(premiere).json()["etat"] == "en_cours"            # la première n'est pas touchée
    assert len(main.TACHES) == 1
    fil, reponse = annuler_en_arriere_plan(premiere)
    controle.tout_ouvrir()
    fil.join(timeout=30)
    assert reponse[0].json()["etat"] == "annule"
    controle.fermer()
    controle.laisser_passer(10)
    assert lancer(chapitre="2").status_code == 202                  # de nouveau possible


# ---------------------------------------------------------------- 4.14 annulation
def test_annulation_apres_la_plaque_en_cours_et_dossier_propre(controle, donnees):
    creer_cours()
    tid = lancer().json()["tache_id"]
    controle.attendre_plaque()
    controle.laisser_passer()                                       # plaque 1 écrite
    controle.attendre_plaque()                                      # plaque 2 en cours
    fil, reponse = annuler_en_arriere_plan(tid)
    assert any(p.name.startswith(".gen_") for p in donnees.iterdir())   # des fichiers existent déjà
    controle.laisser_passer()                                       # la plaque 2 se termine, puis on s'arrête
    fil.join(timeout=30)
    assert reponse[0].status_code == 200
    assert reponse[0].json() == {"tache_id": tid, "etat": "annule", "message": MSG_ANNULE}
    assert controle.pas_de_plaque()                                 # la plaque 3 n'a jamais démarré
    d = suivi(tid).json()
    assert (d["etat"], d["fichiers"], d["erreur"]) == ("annule", [], None)
    assert noms(donnees) == ["atelier.json", "cours"]               # rien : ni plaques_CH1 ni dossier de travail
    assert atelier(donnees)["chapitres"]["1"]["statut"] == "importe"
    assert client.get("/api/etat").json()["dernier_dossier"] is None


def test_annulation_avant_la_fin_de_la_premiere_plaque(controle, donnees):
    creer_cours()
    tid = lancer().json()["tache_id"]
    controle.attendre_plaque()
    fil, reponse = annuler_en_arriere_plan(tid)
    controle.laisser_passer()
    fil.join(timeout=30)
    assert reponse[0].json()["etat"] == "annule"
    assert noms(donnees) == ["atelier.json", "cours"]


def test_annulation_ne_touche_pas_a_la_generation_precedente(controle, donnees):
    controle.tout_ouvrir()
    chapitre_genere()
    dossier = donnees / "plaques_CH1"
    avant = {n: (dossier / n).read_bytes() for n in noms(dossier)}
    controle.fermer()
    tid = lancer().json()["tache_id"]                               # on régénère…
    controle.attendre_plaque()
    fil, reponse = annuler_en_arriere_plan(tid)                     # …puis on annule
    controle.tout_ouvrir()
    fil.join(timeout=30)
    assert reponse[0].json()["etat"] == "annule"
    assert {n: (dossier / n).read_bytes() for n in noms(dossier)} == avant
    assert noms(donnees) == ["atelier.json", "cours", "plaques_CH1"]
    assert client.get("/api/fichiers/1/CH1_Plaque_1.stl").status_code == 200


def test_annuler_une_generation_terminee_puis_deux_fois_une_annulee(controle, donnees):
    creer_cours(PETIT_COURS)
    controle.tout_ouvrir()
    tid = lancer().json()["tache_id"]
    assert attendre_fin(tid)["etat"] == "termine"
    r = client.post(f"/api/generer/{tid}/annuler")
    assert r.status_code == 200
    assert r.json() == {"tache_id": tid, "etat": "termine",
                        "message": "La génération est déjà terminée : rien n’a été annulé."}
    assert (donnees / "plaques_CH1" / "CH1_Plaque_1.stl").is_file()   # les fichiers restent

    controle.fermer()
    tid2 = lancer().json()["tache_id"]
    controle.attendre_plaque()
    fil, _ = annuler_en_arriere_plan(tid2)
    controle.tout_ouvrir()
    fil.join(timeout=30)
    deuxieme = client.post(f"/api/generer/{tid2}/annuler")
    assert deuxieme.json() == {"tache_id": tid2, "etat": "annule", "message": MSG_ANNULE}


def test_tache_introuvable():
    verifier_erreur(client.get("/api/generer/inconnue"), 404, "TACHE_INTROUVABLE", None, "Génération introuvable.")
    verifier_erreur(client.post("/api/generer/inconnue/annuler"), 404, "TACHE_INTROUVABLE", None)


# ---------------------------------------------------------------- échec (E8-x)
def test_echec_de_generation(monkeypatch, donnees):
    import braille_plates as bp
    creer_cours()

    def casse(*a, **k):
        raise RuntimeError("disque plein")
    monkeypatch.setattr(bp, "plate_mesh", casse)
    d = generer(chapitre="1")
    assert d["etat"] == "erreur" and d["fichiers"] == []
    assert d["erreur"] == {"code": "GENERATION_ECHOUEE", "champ": None, "message": MSG_ECHEC}
    assert noms(donnees) == ["atelier.json", "cours"]              # aucun fichier partiel
    assert atelier(donnees)["chapitres"]["1"]["statut"] == "importe"
    assert client.get("/api/etat").json()["dernier_dossier"] is None
    r = client.post(f"/api/generer/{d['tache_id']}/annuler").json()
    assert r["etat"] == "erreur" and "aucun fichier partiel" in r["message"]


def test_apres_un_echec_une_nouvelle_generation_est_possible(monkeypatch, faux_stl):
    import braille_plates as bp
    creer_cours(PETIT_COURS)
    fonctionne = bp.plate_mesh
    monkeypatch.setattr(bp, "plate_mesh", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boum")))
    assert generer()["etat"] == "erreur"
    monkeypatch.setattr(bp, "plate_mesh", fonctionne)
    assert generer()["etat"] == "termine"


# ---------------------------------------------------------------- erreurs au lancement
def test_generer_erreurs_comme_la_simulation(donnees):
    verifier_erreur(lancer(chapitre="9"), 404, "CHAPITRE_INTROUVABLE", "chapitre",
                    "Chapitre 9 introuvable. Importez d’abord le cours.")
    creer_cours()
    verifier_erreur(lancer(selection="2, 5, 7"), 400, "SELECTION_HORS_LIMITES", "selection",
                    "Le chapitre ne compte que 3 plaquettes. Saisissez des numéros entre 1 et 3.")
    verifier_erreur(lancer(selection="abc"), 400, "SELECTION_INVALIDE", "selection", MESSAGE_SELECTION)
    verifier_erreur(lancer(reglages={**PERSO_200, "largeur": 300, "hauteur": 300}),
                    422, "PLAQUE_HORS_PLATEAU", "largeur")
    verifier_erreur(lancer(reglages={**PERSO_200, "largeur": 30, "hauteur": 30}),
                    422, "PLAQUE_TROP_PETITE", "largeur")
    verifier_erreur(lancer(reglages={"imprimante": "perso"}), 400, "PLATEAU_MANQUANT", "plateau_x")
    verifier_erreur(lancer(reglages={"imprimante": "x"}), 400, "IMPRIMANTE_INCONNUE", "imprimante")
    verifier_erreur(lancer(reglages={"materiau": "BOIS"}), 400, "MATERIAU_INCONNU", "materiau")
    verifier_erreur(lancer(options="oui"), 400, "REGLAGE_INVALIDE", "options")
    verifier_erreur(lancer(options={"zip": "oui"}), 400, "REGLAGE_INVALIDE", "options")
    verifier_erreur(client.post("/api/generer"), 400, "REGLAGE_INVALIDE", None)
    assert main.TACHES == {} and noms(donnees) == ["atelier.json", "cours"]    # rien n'a démarré


def test_generer_erreur_dossier_inaccessible(tmp_path):
    creer_cours(PETIT_COURS)
    un_fichier = tmp_path / "pas_un_dossier"
    un_fichier.write_text("x")
    r = lancer(reglages={**REG_270, "application": {"dossier_sortie": str(un_fichier / "sortie")}})
    verifier_erreur(r, 500, "DOSSIER_INACCESSIBLE", None,
                    "Impossible d’écrire dans le dossier de sortie. Choisissez un autre dossier.")
    assert main.TACHES == {}


# ---------------------------------------------------------------- 4.22 fichiers
def test_telecharger_un_fichier(faux_stl, donnees):
    chapitre_genere()
    dossier = donnees / "plaques_CH1"
    for nom, mime in [("CH1_Plaque_1.stl", "model/stl"), ("CH1_Plaque_1.svg", "image/svg+xml"),
                      ("CH1_Plaque_1.txt", "text/plain"), ("CH1_recapitulatif.txt", "text/plain"),
                      ("CH1_fiche_impression.md", "text/markdown"), ("CH1_plaques.zip", "application/zip")]:
        r = client.get(f"/api/fichiers/1/{nom}")
        assert r.status_code == 200, nom
        assert r.content == (dossier / nom).read_bytes()
        assert r.headers["content-type"].startswith(mime)
        assert r.headers["content-disposition"] == f'attachment; filename="{nom}"'


@pytest.mark.parametrize("nom", [
    "..%2Fatelier.json", "..%2F..%2Fatelier.json", "%2e%2e%2fatelier.json", "%2e%2e%2f%2e%2e%2fatelier.json",
    "..%5Catelier.json", "%2e%2e", "CH1_Plaque_1.stl%3Astream", "C%3A%5CWindows%5Cwin.ini",
    "%2Fetc%2Fpasswd", "sous%2FCH1_Plaque_1.stl", ".gen_x", "CH1_Plaque_1.stl%20", "CH1_Plaque_1.stl%00.txt",
])
def test_fichiers_refuse_les_chemins_detournes(nom, faux_stl, donnees):
    chapitre_genere()
    r = client.get(f"/api/fichiers/1/{nom}")
    verifier_erreur(r, 404, "FICHIER_INTROUVABLE", None, "Fichier introuvable.")
    assert "chapitres" not in r.text                                  # jamais le contenu d'atelier.json


@pytest.mark.parametrize("numero", ["..%2Fcours", "%2e%2e", "1%2F..%2Fcours", "inconnu", "calibrage"])
def test_fichiers_refuse_un_numero_de_chapitre_detourne(numero, faux_stl, donnees):
    chapitre_genere()
    verifier_erreur(client.get(f"/api/fichiers/{numero}/1.txt"), 404, "FICHIER_INTROUVABLE", None)
    verifier_erreur(client.get(f"/api/fichiers/{numero}/atelier.json"), 404, "FICHIER_INTROUVABLE", None)


def test_fichiers_seulement_les_extensions_du_contrat(faux_stl, donnees):
    chapitre_genere()
    (donnees / "plaques_CH1" / "secret.json").write_text("{}")
    (donnees / "plaques_CH1" / "outil.py").write_text("print(1)")
    verifier_erreur(client.get("/api/fichiers/1/secret.json"), 404, "FICHIER_INTROUVABLE", None)
    verifier_erreur(client.get("/api/fichiers/1/outil.py"), 404, "FICHIER_INTROUVABLE", None)
    verifier_erreur(client.get("/api/fichiers/1/CH1_Plaque_9.stl"), 404, "FICHIER_INTROUVABLE", None)


def test_fichiers_d_un_chapitre_jamais_genere():
    creer_cours()
    verifier_erreur(client.get("/api/fichiers/1/CH1_Plaque_1.stl"), 404, "FICHIER_INTROUVABLE", None)


def test_fichiers_plaque_de_calibrage(donnees):
    verifier_erreur(client.get("/api/fichiers/calibrage/CALIBRAGE.stl"), 404, "FICHIER_INTROUVABLE", None)
    (donnees / "calibrage").mkdir()
    (donnees / "calibrage" / "CALIBRAGE.stl").write_bytes(b"solid calibrage\nendsolid calibrage\n")
    r = client.get("/api/fichiers/calibrage/CALIBRAGE.stl")
    assert r.status_code == 200 and r.content.startswith(b"solid calibrage")
    verifier_erreur(client.get("/api/fichiers/calibrage/..%2Fatelier.json"), 404, "FICHIER_INTROUVABLE", None)


# ---------------------------------------------------------------- 4.20 zip
def test_telecharger_le_zip_du_chapitre(faux_stl, donnees):
    chapitre_genere()
    r = client.get("/api/chapitres/1/zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert r.headers["content-disposition"] == 'attachment; filename="CH1_plaques.zip"'
    assert r.content == (donnees / "plaques_CH1" / "CH1_plaques.zip").read_bytes()
    contenu = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "CH1_Plaque_1.stl" in contenu and "CH1_fiche_impression.md" in contenu
    assert "CH1_recapitulatif.txt" in contenu and len(contenu) == 11


def test_le_zip_est_cree_a_la_volee_s_il_n_existe_pas(faux_stl, donnees):
    chapitre_genere(options={"zip": False})
    assert not (donnees / "plaques_CH1" / "CH1_plaques.zip").exists()
    r = client.get("/api/chapitres/1/zip")
    assert r.status_code == 200
    contenu = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert len(contenu) == 11 and "CH1_plaques.zip" not in contenu
    assert (donnees / "plaques_CH1" / "CH1_plaques.zip").is_file()


def test_zip_et_fiche_chapitre_introuvable_ou_jamais_genere():
    message = "Chapitre 9 introuvable. Importez d’abord le cours."
    verifier_erreur(client.get("/api/chapitres/9/zip"), 404, "CHAPITRE_INTROUVABLE", "chapitre", message)
    verifier_erreur(client.get("/api/chapitres/9/fiche"), 404, "CHAPITRE_INTROUVABLE", "chapitre", message)
    creer_cours()
    verifier_erreur(client.get("/api/chapitres/1/zip"), 404, "CHAPITRE_INTROUVABLE", "chapitre")
    verifier_erreur(client.get("/api/chapitres/1/fiche"), 404, "CHAPITRE_INTROUVABLE", "chapitre")


# ---------------------------------------------------------------- 4.21 fiche
def test_fiche_d_impression_en_html(faux_stl):
    chapitre_genere()
    r = client.get("/api/chapitres/1/fiche")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    page = r.text
    assert page.startswith("<!DOCTYPE html>") and '<html lang="fr">' in page
    assert "<title>Fiche d&#x27;impression - CH 1 : Introduction aux sciences</title>" in page
    assert "<h1>Fiche d&#x27;impression - CH 1 : Introduction aux sciences</h1>" in page
    assert "<h2>Reglages</h2>" in page and "<h2>Plaques</h2>" in page
    assert "<pre>=== RECAPITULATIF ===" in page
    assert "<th>Imprimee ☐</th>" in page and "<th>Lue au toucher ☐</th>" in page
    assert page.count("<td>☐</td>") == 6                               # 2 cases × 3 plaques
    assert "<td>CH1_Plaque_1.stl</td>" in page and "<strong>Total (3 plaque(s))</strong>" in page
    assert "window.print()" in page and "@media print" in page


def test_fiche_protege_contre_le_html_injecte(faux_stl):
    importer("cours.txt", PETIT_COURS.encode(), titre="<script>alert(1)</script> & <b>gras</b>")
    generer()
    page = client.get("/api/chapitres/1/fiche").text
    assert "<script>alert(1)" not in page and "<b>gras</b>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt; &amp; &lt;b&gt;gras&lt;/b&gt;" in page


def test_fiche_introuvable_dans_le_dossier(faux_stl, donnees):
    chapitre_genere()
    (donnees / "plaques_CH1" / "CH1_fiche_impression.md").unlink()
    verifier_erreur(client.get("/api/chapitres/1/fiche"), 404, "FICHIER_INTROUVABLE", None)


def test_conversion_markdown_de_la_fiche():
    md = ("# Titre <un>\n\n- Cours : a.pdf\n- Chapitre : **1**\n\n## Section\n\n```\nligne <1>\n  ligne 2\n```\n\n"
          "Un `code` et du texte & plus.\n\n| A | B [ ] |\n|---|---|\n| 1 | [ ] |\n| **Total** | 2 |\n\nFin.\n")
    page = main.fiche_en_html(md)
    assert "<h1>Titre &lt;un&gt;</h1>" in page and "<title>Titre &lt;un&gt;</title>" in page
    assert "<ul><li>Cours : a.pdf</li><li>Chapitre : <strong>1</strong></li></ul>" in page
    assert "<h2>Section</h2>" in page
    assert "<pre>ligne &lt;1&gt;\n  ligne 2</pre>" in page
    assert "<p>Un <code>code</code> et du texte &amp; plus.</p>" in page
    assert "<thead><tr><th>A</th><th>B ☐</th></tr></thead>" in page
    assert "<tr><td>1</td><td>☐</td></tr>" in page and "<tr><td><strong>Total</strong></td><td>2</td></tr>" in page
    assert "---" not in page and "<p>Fin.</p>" in page
    assert "<h1>" not in main.fiche_en_html("")                          # vide : pas d'erreur


def test_liste_des_fichiers_dans_l_ordre_du_contrat(faux_stl):
    d = chapitre_genere("# Petit\n\nUn paragraphe.")
    assert [f["nom"] for f in d["fichiers"]] == [
        "CH1_Plaque_1.stl", "CH1_Plaque_1.svg", "CH1_Plaque_1.txt", "CH1_recapitulatif.txt",
        "CH1_fiche_impression.md", "CH1_plaques.zip"]
    assert all(set(f) == {"nom", "type", "plaque", "taille_octets", "url"} for f in d["fichiers"])


# ======================================================================
# 4.15 à 4.19  Chapitres   et   4.23 / 4.24  Calibrage
# ======================================================================
@pytest.fixture(autouse=True)
def explorateur(monkeypatch):
    """Jamais de vraie fenêtre d'explorateur pendant les tests : on note le dossier demandé."""
    ouverts = []
    monkeypatch.setattr(main, "ouvrir_dans_explorateur", ouverts.append)
    return ouverts


def liste(**params):
    r = client.get("/api/chapitres", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def detail(n="1"):
    r = client.get(f"/api/chapitres/{n}")
    assert r.status_code == 200, r.text
    return r.json()


def suivre(n, numero, corps):
    return client.patch(f"/api/chapitres/{n}/suivi/{numero}", json=corps)


CHAMPS_RESUME = {"chapitre", "titre", "fichier_source", "date", "nb_plaques", "duree_totale_min",
                 "cout_total_fcfa", "statut", "plaques_imprimees", "dossier"}


# ---------------------------------------------------------------- 4.15 liste
def test_liste_vide_au_depart():
    assert liste() == {"total": 0, "chapitres": []}


def test_un_chapitre_seulement_importe_n_est_pas_dans_la_liste():
    creer_cours()
    assert liste() == {"total": 0, "chapitres": []}


def test_liste_d_un_chapitre_genere(faux_stl):
    chapitre_genere()
    r = liste()
    assert r["total"] == 1 and set(r["chapitres"][0]) == CHAMPS_RESUME
    c = r["chapitres"][0]
    assert (c["chapitre"], c["titre"], c["nb_plaques"], c["statut"], c["plaques_imprimees"], c["dossier"]) == \
        ("1", "Introduction aux sciences", 3, "genere", 0, "plaques_CH1")
    assert c["fichier_source"] == "cours.txt" and c["date"] == date.today().isoformat()
    assert c["duree_totale_min"] == 810                               # 3 plaques × 270 min (réglages)
    plaques = detail()["plaques"]                                     # chaque plaque a son nombre de points
    assert c["cout_total_fcfa"] == sum(p["cout_fcfa"] for p in plaques) > 0


def test_liste_les_chiffres_suivent_les_reglages_du_chapitre(faux_stl):
    creer_cours()
    generer(chapitre="1", reglages={**REG_270, "minutes_par_plaque": 100, "prix_kg_fcfa": 40000})
    c = liste()["chapitres"][0]
    assert c["duree_totale_min"] == 300
    p = detail()["plaques"][0]
    assert p["duree_estimee_min"] == 100 and p["cout_fcfa"] == arrondi_test(p["filament_g"] * 40)
    client.put("/api/reglages", json={**REG_270, "minutes_par_plaque": 999})   # réglages par défaut : sans effet
    assert liste()["chapitres"][0]["duree_totale_min"] == 300


def arrondi_test(x):
    return int(x + 0.5)


def test_liste_du_plus_recent_au_plus_ancien(faux_stl, donnees):
    for n in ("1", "2", "3"):
        creer_cours("# Cours\n\nUn texte.", chapitre=n)
    for n in ("2", "3", "1"):                                         # ordre de génération : 2, 3, 1
        generer(chapitre=n)
    assert [c["chapitre"] for c in liste()["chapitres"]] == ["1", "3", "2"]
    a = atelier(donnees)                                              # même jour : on départage à l'heure
    a["chapitres"]["2"]["date_generation"] = "2026-01-01"
    ecrire = main.ecrire_atelier
    ecrire(a)
    assert [c["chapitre"] for c in liste()["chapitres"]] == ["1", "3", "2"]
    a["chapitres"]["1"]["date_generation"] = "2025-01-01"
    ecrire(a)
    assert [c["chapitre"] for c in liste()["chapitres"]] == ["3", "2", "1"]


def test_liste_recherche_par_titre_ou_numero(faux_stl):
    importer("a.txt", b"Le cycle de l eau.", chapitre="1", titre="Le cycle de l'eau")
    importer("b.txt", b"Les etats.", chapitre="12", titre="Les états de la matière")
    generer(chapitre="1")
    generer(chapitre="12")
    assert {c["chapitre"] for c in liste(recherche="CYCLE")["chapitres"]} == {"1"}
    assert {c["chapitre"] for c in liste(recherche="états")["chapitres"]} == {"12"}
    assert {c["chapitre"] for c in liste(recherche="12")["chapitres"]} == {"12"}
    assert {c["chapitre"] for c in liste(recherche="1")["chapitres"]} == {"1", "12"}
    assert liste(recherche="zzz") == {"total": 0, "chapitres": []}
    assert liste(recherche="  ")["total"] == 2                       # recherche vide = pas de filtre


def test_liste_filtre_par_statut(faux_stl):
    for n in ("1", "2", "3"):
        chapitre_genere("# Cours\n\nUn texte.", chapitre=n)
    suivre("2", 1, {"imprimee": True})                                # chapitre 2 : 1 plaque sur 1 -> imprimé
    suivre("3", 1, {"imprimee": False})
    assert {c["chapitre"] for c in liste(statut="genere")["chapitres"]} == {"1", "3"}
    assert [c["chapitre"] for c in liste(statut="imprime")["chapitres"]] == ["2"]
    assert liste(statut="en_impression")["total"] == 0
    assert liste(statut="imprime", recherche="zzz")["total"] == 0
    assert liste(statut="importe")["total"] == 0                      # jamais dans la liste
    assert liste(statut="nimporte_quoi")["total"] == 0


def test_chapitre_dont_le_dossier_a_disparu_n_est_plus_liste(faux_stl, donnees):
    chapitre_genere()
    shutil.rmtree(donnees / "plaques_CH1")
    assert liste()["total"] == 0
    verifier_erreur(client.get("/api/chapitres/1"), 404, "CHAPITRE_INTROUVABLE", "chapitre")


# ---------------------------------------------------------------- 4.16 détail
def test_detail_d_un_chapitre(faux_stl):
    chapitre_genere()
    d = detail()
    assert set(d) == CHAMPS_RESUME | {"reglages", "impression", "plaques", "fichiers"}
    assert {k: d[k] for k in CHAMPS_RESUME} == liste()["chapitres"][0]
    assert d["reglages"]["minutes_par_plaque"] == 270 and d["reglages"]["imprimante"] == "perso"
    assert d["reglages"]["plateau_x"] == 200
    imp = d["impression"]
    assert set(imp) == {"nom_imprimante", "plateau_x", "plateau_y", "materiau", "temp_buse", "temp_plateau",
                        "hauteur_couche", "remplissage", "filament_total_g"}
    assert (imp["plateau_x"], imp["plateau_y"], imp["materiau"]) == (200, 200, "PLA")
    assert imp["nom_imprimante"] == "Imprimante personnalisée (saisir le plateau)"
    assert imp["temp_buse"] == "190–215 °C" and imp["temp_plateau"] == "55–60 °C"
    assert imp["hauteur_couche"] == "0,12 mm (calibrage : 0,10 mm)" and imp["remplissage"] == "15–20 %"
    assert [p["numero"] for p in d["plaques"]] == [1, 2, 3]
    p = d["plaques"][0]
    assert set(p) == {"numero", "fichier", "url", "duree_estimee_min", "filament_g", "cout_fcfa",
                      "imprimee", "lue", "duree_reelle_min", "remarque"}
    assert (p["fichier"], p["url"], p["duree_estimee_min"]) == \
        ("CH1_Plaque_1.stl", "/api/fichiers/1/CH1_Plaque_1.stl", 270)
    assert (p["imprimee"], p["lue"], p["duree_reelle_min"], p["remarque"]) == (False, False, None, "")
    assert imp["filament_total_g"] == sum(x["filament_g"] for x in d["plaques"]) > 0
    assert len(d["fichiers"]) == 12 and d["fichiers"][0]["nom"] == "CH1_Plaque_1.stl"
    for f in d["fichiers"]:                                           # les liens du détail fonctionnent
        assert client.get(f["url"]).status_code == 200
    assert client.get(p["url"]).status_code == 200


def test_detail_nom_d_imprimante_des_reglages(faux_stl):
    creer_cours()
    generer(reglages={**REG_270, "application": {"nom_imprimante": "Imprimante de l’école"}})
    assert detail()["impression"]["nom_imprimante"] == "Imprimante de l’école"


def test_detail_d_une_generation_partielle(faux_stl):
    creer_cours()
    generer(chapitre="1", selection="2-3")
    d = detail()
    assert d["nb_plaques"] == 2 and [p["numero"] for p in d["plaques"]] == [2, 3]
    assert d["duree_totale_min"] == 540
    suivre("1", 2, {"imprimee": True})
    suivre("1", 3, {"imprimee": True})
    assert detail()["statut"] == "imprime"                            # sur les plaques générées
    verifier_erreur(suivre("1", 1, {"imprimee": True}), 404, "PLAQUE_INTROUVABLE", "numero")


def test_detail_chapitre_introuvable_ou_jamais_genere():
    message = "Chapitre 9 introuvable. Importez d’abord le cours."
    verifier_erreur(client.get("/api/chapitres/9"), 404, "CHAPITRE_INTROUVABLE", "chapitre", message)
    creer_cours()
    verifier_erreur(client.get("/api/chapitres/1"), 404, "CHAPITRE_INTROUVABLE", "chapitre")


def test_detail_d_un_chapitre_genere_avant_les_chiffres_enregistres(faux_stl, donnees):
    chapitre_genere()
    a = atelier(donnees)
    del a["chapitres"]["1"]["plaques_chiffres"]                       # ancienne version d'atelier.json
    main.ecrire_atelier(a)
    p = detail()["plaques"][0]
    assert p["duree_estimee_min"] == 270 and p["filament_g"] > 0


# ---------------------------------------------------------------- 4.19 suivi
def test_cocher_une_plaque_et_statut_du_chapitre(faux_stl):
    chapitre_genere()
    r = suivre("1", 1, {"imprimee": True, "lue": True, "duree_reelle_min": 264, "remarque": "Points lisibles"})
    assert r.status_code == 200
    assert r.json() == detail()["plaques"][0]
    assert (r.json()["imprimee"], r.json()["lue"], r.json()["duree_reelle_min"], r.json()["remarque"]) == \
        (True, True, 264, "Points lisibles")
    d = detail()
    assert (d["statut"], d["plaques_imprimees"]) == ("en_impression", 1)
    assert [c["statut"] for c in liste()["chapitres"]] == ["en_impression"]
    suivre("1", 2, {"imprimee": True})
    assert detail()["statut"] == "en_impression"
    suivre("1", 3, {"imprimee": True})
    d = detail()
    assert (d["statut"], d["plaques_imprimees"]) == ("imprime", 3)
    suivre("1", 3, {"imprimee": False})                               # on décoche : retour en arrière
    assert detail()["statut"] == "en_impression"
    suivre("1", 1, {"imprimee": False}); suivre("1", 2, {"imprimee": False})
    assert detail()["statut"] == "genere"


def test_suivi_seuls_les_champs_envoyes_changent(faux_stl):
    chapitre_genere()
    suivre("1", 2, {"lue": True, "remarque": "  à revoir  "})
    p = detail()["plaques"][1]
    assert (p["imprimee"], p["lue"], p["remarque"], p["duree_reelle_min"]) == (False, True, "à revoir", None)
    suivre("1", 2, {"duree_reelle_min": 12.6})
    assert detail()["plaques"][1]["duree_reelle_min"] == 13 and detail()["plaques"][1]["remarque"] == "à revoir"
    suivre("1", 2, {"duree_reelle_min": None, "remarque": None, "inconnu": 1})   # null efface, champ inconnu ignoré
    p = detail()["plaques"][1]
    assert (p["duree_reelle_min"], p["remarque"], p["lue"]) == (None, "", True)
    assert suivre("1", 2, {}).json() == p                                       # rien à changer : la ligne telle quelle
    assert [x["remarque"] for x in detail()["plaques"]] == ["", "", ""]         # les autres plaques : intactes


def test_suivi_est_enregistre_dans_atelier_json(faux_stl, donnees):
    chapitre_genere()
    suivre("1", 1, {"imprimee": True, "remarque": "ok"})
    chap = atelier(donnees)["chapitres"]["1"]
    assert chap["suivi"]["1"]["imprimee"] is True and chap["statut"] == "en_impression"


def test_regenerer_remet_le_suivi_a_zero(faux_stl):
    chapitre_genere()
    suivre("1", 1, {"imprimee": True, "remarque": "ok"})
    generer(chapitre="1")
    d = detail()
    assert (d["statut"], d["plaques_imprimees"], d["plaques"][0]["remarque"]) == ("genere", 0, "")


@pytest.mark.parametrize("corps, champ", [
    ({"imprimee": "oui"}, "imprimee"), ({"imprimee": 1}, "imprimee"), ({"lue": None}, "lue"),
    ({"duree_reelle_min": -5}, "duree_reelle_min"), ({"duree_reelle_min": "abc"}, "duree_reelle_min"),
    ({"duree_reelle_min": True}, "duree_reelle_min"), ({"duree_reelle_min": 1e9}, "duree_reelle_min"),
    ({"remarque": 12}, "remarque"), ({"remarque": "x" * 501}, "remarque"),
])
def test_suivi_valeurs_invalides(corps, champ, faux_stl):
    chapitre_genere()
    verifier_erreur(suivre("1", 1, corps), 400, "REGLAGE_INVALIDE", champ)
    assert detail()["plaques"][0]["imprimee"] is False                # rien n'a été enregistré


def test_suivi_corps_absent_ou_pas_un_objet(faux_stl):
    chapitre_genere()
    verifier_erreur(client.patch("/api/chapitres/1/suivi/1"), 400, "REGLAGE_INVALIDE", None)


def test_suivi_erreurs_404(faux_stl):
    verifier_erreur(suivre("9", 1, {"lue": True}), 404, "CHAPITRE_INTROUVABLE", "chapitre")
    creer_cours()
    verifier_erreur(suivre("1", 1, {"lue": True}), 404, "CHAPITRE_INTROUVABLE", "chapitre")   # pas généré
    generer(chapitre="1")
    for numero in ("0", "4", "99", "abc", "-1", "1.5"):
        verifier_erreur(suivre("1", numero, {"lue": True}), 404, "PLAQUE_INTROUVABLE", "numero",
                        f"La plaque {numero} n’existe pas.")


# ---------------------------------------------------------------- 4.17 suppression
def test_supprimer_un_chapitre_et_ses_fichiers(faux_stl, donnees):
    chapitre_genere()
    chapitre_genere("# Autre\n\nUn texte.", chapitre="2")
    assert client.get("/api/etat").json()["dernier_dossier"] == "plaques_CH2"
    r = client.delete("/api/chapitres/1")
    assert r.status_code == 200 and r.json() == {"ok": True, "message": "Chapitre 1 et ses fichiers supprimés."}
    assert noms(donnees) == ["atelier.json", "cours", "plaques_CH2"]
    assert noms(donnees / "cours") == ["2.txt"]                       # la copie du document part avec le chapitre
    assert sorted(atelier(donnees)["chapitres"]) == ["2"]
    assert [c["chapitre"] for c in liste()["chapitres"]] == ["2"]
    verifier_erreur(client.get("/api/chapitres/1"), 404, "CHAPITRE_INTROUVABLE", "chapitre")
    verifier_erreur(client.get("/api/fichiers/1/CH1_Plaque_1.stl"), 404, "FICHIER_INTROUVABLE", None)
    verifier_erreur(client.get("/api/chapitres/1/zip"), 404, "CHAPITRE_INTROUVABLE", "chapitre")
    assert client.get("/api/etat").json()["dernier_dossier"] == "plaques_CH2"     # celui du chapitre 2 : conservé
    client.delete("/api/chapitres/2")
    assert client.get("/api/etat").json()["dernier_dossier"] is None
    assert client.get("/api/etat").json()["premier_lancement"] is True
    assert noms(donnees) == ["atelier.json", "cours"]


def test_supprimer_un_chapitre_seulement_importe(donnees):
    creer_cours()
    assert client.delete("/api/chapitres/1").status_code == 200
    assert noms(donnees / "cours") == [] and atelier(donnees)["chapitres"] == {}


def test_supprimer_un_dossier_de_sortie_personnalise(faux_stl, tmp_path, donnees):
    creer_cours(PETIT_COURS)
    sortie = tmp_path / "ailleurs"
    generer(reglages={**REG_270, "application": {"dossier_sortie": str(sortie)}})
    (sortie / "autre_fichier.txt").write_text("à garder")
    client.delete("/api/chapitres/1")
    assert noms(sortie) == ["autre_fichier.txt"]                      # seul plaques_CH1 est supprimé


def test_supprimer_ne_touche_pas_un_dossier_qui_n_est_pas_plaques_chn(faux_stl, donnees, tmp_path):
    chapitre_genere()
    precieux = tmp_path / "mes_documents"
    precieux.mkdir()
    (precieux / "important.txt").write_text("x")
    a = atelier(donnees)
    a["chapitres"]["1"]["dossier_chemin"] = str(precieux)             # atelier.json modifié à la main
    main.ecrire_atelier(a)
    assert client.delete("/api/chapitres/1").status_code == 200
    assert (precieux / "important.txt").is_file()


def test_supprimer_chapitre_introuvable():
    verifier_erreur(client.delete("/api/chapitres/9"), 404, "CHAPITRE_INTROUVABLE", "chapitre",
                    "Chapitre 9 introuvable. Importez d’abord le cours.")


def test_supprimer_pendant_la_generation_du_chapitre(controle, donnees):
    creer_cours()
    creer_cours("# Autre\n\nUn texte.", chapitre="2")
    controle.tout_ouvrir()
    chapitre_genere("# Deux\n\nUn texte.", chapitre="2")
    controle.fermer()
    tid = lancer(chapitre="1").json()["tache_id"]
    controle.attendre_plaque()
    verifier_erreur(client.delete("/api/chapitres/1"), 409, "GENERATION_EN_COURS", None)
    assert client.delete("/api/chapitres/2").status_code == 200       # un autre chapitre : possible
    fil, _ = annuler_en_arriere_plan(tid)
    controle.tout_ouvrir()
    fil.join(timeout=30)
    assert client.delete("/api/chapitres/1").status_code == 200       # la génération est finie : possible


def test_suppression_impossible_le_chapitre_reste(faux_stl, monkeypatch, donnees):
    chapitre_genere()

    def refuse(*a, **k):
        raise PermissionError("fichier ouvert")
    with monkeypatch.context() as m:
        m.setattr(main.shutil, "rmtree", refuse)
        verifier_erreur(client.delete("/api/chapitres/1"), 500, "DOSSIER_INACCESSIBLE", None,
                        "Impossible de supprimer le dossier du chapitre. Fermez-le dans l’explorateur puis réessayez.")
    assert detail()["chapitre"] == "1"                                # rien n'est perdu


# ---------------------------------------------------------------- 4.18 ouvrir le dossier
def test_ouvrir_le_dossier(faux_stl, explorateur, donnees):
    chapitre_genere()
    r = client.post("/api/chapitres/1/ouvrir-dossier")
    assert r.status_code == 200 and r.json() == {"ok": True, "dossier": "plaques_CH1"}
    assert explorateur == [donnees / "plaques_CH1"]


def test_ouvrir_le_dossier_erreurs(faux_stl, explorateur, monkeypatch):
    verifier_erreur(client.post("/api/chapitres/9/ouvrir-dossier"), 404, "CHAPITRE_INTROUVABLE", "chapitre")
    creer_cours()
    verifier_erreur(client.post("/api/chapitres/1/ouvrir-dossier"), 404, "CHAPITRE_INTROUVABLE", "chapitre")
    generer(chapitre="1")

    def impossible(chemin):
        raise OSError("pas d'explorateur")
    monkeypatch.setattr(main, "ouvrir_dans_explorateur", impossible)
    verifier_erreur(client.post("/api/chapitres/1/ouvrir-dossier"), 500, "DOSSIER_INACCESSIBLE", None,
                    "Impossible d’ouvrir le dossier. Vérifiez qu’il existe encore.")
    assert explorateur == []


# ---------------------------------------------------------------- 4.23 calibrage
def calibrer(**corps):
    return client.post("/api/calibrage", json=corps)


def test_calibrage_reel_et_stl_valide(donnees):
    import trimesh
    r = calibrer(epaisseur=3, kit=False)
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d) == {"dimensions", "duree_estimee_min", "hauteur_couche", "premiere_couche", "bandes",
                      "fichiers", "consigne"}
    assert d["dimensions"] == {"largeur": 90, "hauteur": 50, "epaisseur": 3}
    assert 30 <= d["duree_estimee_min"] <= 120                         # « environ 1 h » (kit d'impression)
    assert (d["hauteur_couche"], d["premiere_couche"]) == ("0,10 mm", "0,20 mm")
    assert d["bandes"] == [
        {"bande": 1, "nom": "Points fins", "diametre_point": 1.4, "hauteur_point": 0.6},
        {"bande": 2, "nom": "Standard", "diametre_point": 1.6, "hauteur_point": 0.8},
        {"bande": 3, "nom": "Points larges", "diametre_point": 1.8, "hauteur_point": 0.9}]
    assert d["fichiers"] == [{"nom": "CALIBRAGE.stl", "type": "stl", "url": "/api/fichiers/calibrage/CALIBRAGE.stl"},
                             {"nom": "CALIBRAGE.svg", "type": "svg", "url": "/api/fichiers/calibrage/CALIBRAGE.svg"}]
    assert d["consigne"] == "Touchez les 3 bandes et choisissez la plus lisible."
    assert noms(donnees / "calibrage") == ["CALIBRAGE.stl", "CALIBRAGE.svg"]    # pas de dossier de travail

    stl = client.get(d["fichiers"][0]["url"])
    assert stl.status_code == 200 and stl.headers["content-type"].startswith("model/stl")
    maillage = trimesh.load(io.BytesIO(stl.content), file_type="stl")
    assert maillage.is_watertight and maillage.is_winding_consistent and maillage.volume > 0
    assert [round(x, 2) for x in maillage.extents[:2]] == [90.0, 50.0]
    assert 3.8 <= maillage.extents[2] <= 4.2                          # 3 mm + points de la bande 3 (0,9) et chiffres
    svg = client.get(d["fichiers"][1]["url"])
    assert svg.status_code == 200 and svg.headers["content-type"].startswith("image/svg+xml")
    assert svg.text.count("<circle ") > 30 and "<polygon" in svg.text


def test_calibrage_epaisseur_et_valeurs_par_defaut(donnees):
    assert calibrer(epaisseur=4).json()["dimensions"]["epaisseur"] == 4
    assert calibrer(epaisseur="2,5").json()["dimensions"]["epaisseur"] == 2.5
    assert client.post("/api/calibrage").json()["dimensions"]["epaisseur"] == 3          # sans corps : défaut
    client.put("/api/reglages", json={**REG_270, "epaisseur": 3.5})
    assert calibrer().json()["dimensions"]["epaisseur"] == 3.5                           # épaisseur par défaut
    assert calibrer(epaisseur=None).json()["dimensions"]["epaisseur"] == 3.5


def test_calibrage_la_duree_suit_l_epaisseur_et_le_debit(donnees):
    minces = calibrer(epaisseur=2).json()["duree_estimee_min"]
    epais = calibrer(epaisseur=8).json()["duree_estimee_min"]
    assert minces < epais
    client.put("/api/reglages", json={**REG_270, "debit": 1})
    assert calibrer(epaisseur=3).json()["duree_estimee_min"] > epais    # débit très faible : bien plus long


def test_calibrage_remplace_les_fichiers_precedents(donnees):
    calibrer(epaisseur=2)
    avant = (donnees / "calibrage" / "CALIBRAGE.stl").read_bytes()
    calibrer(epaisseur=5)
    assert (donnees / "calibrage" / "CALIBRAGE.stl").read_bytes() != avant
    assert noms(donnees / "calibrage") == ["CALIBRAGE.stl", "CALIBRAGE.svg"]


def test_calibrage_kit_accepte_mais_sans_effet(donnees):
    assert calibrer(kit=True).json()["fichiers"] == calibrer(kit=False).json()["fichiers"]
    assert noms(donnees / "calibrage") == ["CALIBRAGE.stl", "CALIBRAGE.svg"]


@pytest.mark.parametrize("corps, champ", [
    ({"epaisseur": 0}, "epaisseur"), ({"epaisseur": -3}, "epaisseur"), ({"epaisseur": 11}, "epaisseur"),
    ({"epaisseur": "abc"}, "epaisseur"), ({"epaisseur": True}, "epaisseur"), ({"epaisseur": "nan"}, "epaisseur"),
    ({"epaisseur": [3]}, "epaisseur"), ({"kit": "oui"}, "kit"), ({"kit": 1}, "kit"),
])
def test_calibrage_valeurs_invalides(corps, champ, donnees):
    verifier_erreur(calibrer(**corps), 400, "REGLAGE_INVALIDE", champ)
    assert not (donnees / "calibrage").exists()                       # rien n'a été écrit


def test_calibrage_echec_du_moteur(monkeypatch, donnees):
    def casse(*a, **k):
        raise RuntimeError("manifold a échoué")
    monkeypatch.setattr(main.bp, "calibration_mesh", casse)
    verifier_erreur(calibrer(), 500, "CALIBRAGE_ECHOUE", None, "Impossible de créer la plaque de calibrage. Réessayez.")
    assert noms(donnees / "calibrage") == []                          # ni fichier partiel ni dossier de travail


def test_calibrage_dossier_inaccessible(donnees):
    donnees.mkdir(parents=True, exist_ok=True)
    (donnees / "calibrage").write_text("je suis un fichier, pas un dossier")
    verifier_erreur(calibrer(), 500, "DOSSIER_INACCESSIBLE", None,
                    "Impossible d’écrire dans le dossier de sortie. Choisissez un autre dossier.")


def test_calibrage_pendant_une_generation(controle):
    creer_cours()
    tid = lancer().json()["tache_id"]
    controle.attendre_plaque()
    assert calibrer().status_code == 200                              # ne dépend pas du moteur occupé
    fil, _ = annuler_en_arriere_plan(tid)
    controle.tout_ouvrir()
    fil.join(timeout=30)


# ---------------------------------------------------------------- 4.24 appliquer
@pytest.mark.parametrize("bande, diametre, hauteur", [(1, 1.4, 0.6), (2, 1.6, 0.8), (3, 1.8, 0.9)])
def test_appliquer_une_bande(bande, diametre, hauteur, donnees):
    client.put("/api/reglages", json={**REG_270, "materiau": "PETG"})
    r = client.post("/api/calibrage/appliquer", json={"bande": bande})
    assert r.status_code == 200
    assert (r.json()["diametre_point"], r.json()["hauteur_point"]) == (diametre, hauteur)
    assert r.json() == client.get("/api/reglages").json()              # ce sont bien les réglages enregistrés
    assert r.json()["materiau"] == "PETG" and r.json()["minutes_par_plaque"] == 270    # le reste ne bouge pas
    ini = client.get("/api/reglages/ini").text
    assert f"diametre_point = {diametre:g}" in ini and f"hauteur_point = {hauteur:g}" in ini


def test_appliquer_une_bande_envoyee_en_texte(donnees):
    assert client.post("/api/calibrage/appliquer", json={"bande": "3"}).json()["diametre_point"] == 1.8


def test_appliquer_une_bande_sert_aux_generations_suivantes(faux_stl, donnees):
    client.post("/api/calibrage/appliquer", json={"bande": 3})
    creer_cours(PETIT_COURS)
    d = generer(reglages=None)                                         # sans réglages : ceux par défaut
    assert d["etat"] == "termine"
    assert detail()["reglages"]["diametre_point"] == 1.8


@pytest.mark.parametrize("corps", [{"bande": 0}, {"bande": 4}, {"bande": -1}, {"bande": "x"}, {"bande": 2.5},
                                   {"bande": True}, {"bande": None}, {"bande": [2]}, {}, {"autre": 1}])
def test_appliquer_une_bande_invalide(corps, donnees):
    verifier_erreur(client.post("/api/calibrage/appliquer", json=corps), 400, "BANDE_INVALIDE", "bande",
                    "Choisissez la bande 1, 2 ou 3.")
    assert client.get("/api/reglages").json()["diametre_point"] == 1.6      # inchangé


def test_appliquer_sans_corps(donnees):
    verifier_erreur(client.post("/api/calibrage/appliquer"), 400, "BANDE_INVALIDE", "bande")


# ---------------------------------------------------------------- corps JSON invalide : 400 au format du contrat
ROUTES_JSON = [("post", "/api/generer"), ("post", "/api/simulation"), ("post", "/api/apercu"),
               ("post", "/api/reglages/verifier"), ("put", "/api/reglages"), ("post", "/api/calibrage"),
               ("post", "/api/calibrage/appliquer"), ("patch", "/api/chapitres/1/suivi/1")]


@pytest.mark.parametrize("methode, url", ROUTES_JSON)
@pytest.mark.parametrize("contenu", ["[1, 2]", '"texte"', "42", "{cassé"])
def test_corps_json_invalide_donne_un_400_du_contrat(methode, url, contenu):
    r = getattr(client, methode)(url, content=contenu, headers={"Content-Type": "application/json"})
    verifier_erreur(r, 400, "REGLAGE_INVALIDE", None, "Envoyez la requête au format JSON (un objet).")


# ======================================================================
# 4.25 et 4.26  Imprimante (faux serveur OctoPrint / Moonraker, aucun appel réseau)
# ======================================================================
import logging
import re as _re
import subprocess

import httpx

URL = "http://192.168.1.50"
CLE = "CLE-SECRETE-0123456789ABCDEF"
MSG_INACCESSIBLE = "Imprimante inaccessible sur http://192.168.1.50. Vérifiez qu’elle est allumée et sur le même réseau."
MSG_ADRESSE = "Indiquez une adresse comme http://192.168.1.50 ou http://octopi.local"
MSG_CLE_REFUSEE = "La clé API est refusée par l’imprimante. Vérifiez-la dans les réglages d’OctoPrint."
MSG_OCCUPEE = "L’imprimante est déjà en train d’imprimer."
MSG_TRANCHEUR = ("PrusaSlicer n’est pas installé sur cet ordinateur. "
                 "Téléchargez les STL et ouvrez-les dans votre trancheur.")


class FauxServeur:
    """Imprimante imaginaire : répond comme OctoPrint (ou Moonraker) à travers httpx.MockTransport.
    `mode` : ok | cle_refusee | injoignable | delai | erreur_500 | pas_une_imprimante | occupee."""

    def __init__(self, type_="octoprint", cle=CLE):
        self.type, self.cle, self.mode = type_, cle, "ok"
        self.requetes, self.fichiers_recus = [], []

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.repondre), timeout=httpx.Timeout(6.0))

    def repondre(self, requete):
        self.requetes.append(requete)
        if self.mode == "injoignable":
            raise httpx.ConnectError("connexion refusée", request=requete)
        if self.mode == "delai":
            raise httpx.ReadTimeout("délai dépassé", request=requete)
        if self.mode == "erreur_500":
            return httpx.Response(500, text="Internal Server Error")
        if self.mode == "pas_une_imprimante":
            return httpx.Response(200, text="<html>Bienvenue sur la box</html>")
        if self.mode == "cle_refusee" or (self.type == "octoprint" and requete.headers.get("x-api-key") != self.cle):
            return httpx.Response(403 if self.mode == "cle_refusee" else 401, text="Forbidden")
        chemin = requete.url.path
        if self.type == "octoprint" and chemin == "/api/version" and requete.method == "GET":
            return httpx.Response(200, json={"api": "0.1", "server": "1.10.2", "text": "OctoPrint 1.10.2"})
        if self.type == "moonraker" and chemin == "/server/info" and requete.method == "GET":
            return httpx.Response(200, json={"result": {"klippy_state": "ready", "moonraker_version": "v0.8.0"}})
        envoi = {"octoprint": "/api/files/local", "moonraker": "/server/files/upload"}[self.type]
        if chemin == envoi and requete.method == "POST":
            if self.mode == "occupee":
                return httpx.Response(409, json={"error": "Printer is not operational"})
            corps = requete.content
            nom = _re.search(rb'filename="([^"]+)"', corps)[1].decode()
            champs = {m[1].decode(): m[2].decode() for m in
                      _re.finditer(rb'name="(print|select)"\r\n\r\n([^\r]*)\r\n', corps)}
            self.fichiers_recus.append({"nom": nom, "octets": len(corps), **champs,
                                        "gcode": corps.split(b"\r\n\r\n", 1)[1]})
            return httpx.Response(201, json={"done": True})
        return httpx.Response(404, text="Not Found")


@pytest.fixture
def imprimante(monkeypatch):
    faux = FauxServeur()
    monkeypatch.setattr(main, "creer_client_http", faux.client)
    return faux


@pytest.fixture(autouse=True)
def pas_de_vrai_reseau(monkeypatch):
    """Tout test qui n'installe pas un faux serveur échoue au lieu d'appeler une vraie imprimante."""
    def interdit():
        raise AssertionError("appel réseau réel vers l'imprimante")
    monkeypatch.setattr(main, "creer_client_http", interdit)


@pytest.fixture
def trancheur(monkeypatch):
    """Faux PrusaSlicer : écrit un G-code contenant le nom du STL."""
    appels = []

    def decoupe(exe, stl, gcode):
        appels.append((exe, stl.name, gcode.name))
        gcode.write_text(f"; G-code de {stl.name}\nG28\n", encoding="utf-8")
    monkeypatch.setattr(main, "trouver_trancheur", lambda: "prusa-slicer")
    monkeypatch.setattr(main, "decouper_gcode", decoupe)
    return appels


def sonder(**corps):
    return client.post("/api/imprimante/test", json={"type": "octoprint", "url": URL, "cle_api": CLE, **corps})


def envoyer(**corps):
    base = {"chapitre": "1", "fichiers": ["CH1_Plaque_1.stl"], "type": "octoprint", "url": URL,
            "cle_api": CLE, "demarrer": True}
    return client.post("/api/imprimante/envoyer", json={**base, **corps})


# ---------------------------------------------------------------- 4.25 test de connexion
def test_connexion_octoprint_reussie(imprimante):
    r = sonder()
    assert r.status_code == 200
    assert r.json() == {"statut": "en_ligne", "type": "octoprint", "version": "1.10.2",
                        "message": "Connexion réussie. L’imprimante répond sur le réseau local."}
    assert len(imprimante.requetes) == 1
    appel = imprimante.requetes[0]
    assert (appel.method, str(appel.url), appel.headers["x-api-key"]) == ("GET", URL + "/api/version", CLE)


def test_connexion_moonraker_reussie(imprimante):
    imprimante.type = "moonraker"
    r = sonder(type="moonraker")
    assert r.status_code == 200 and r.json()["type"] == "moonraker" and r.json()["version"] == "v0.8.0"
    assert str(imprimante.requetes[0].url) == URL + "/server/info"


def test_connexion_type_par_defaut_octoprint_et_adresse_nettoyee(imprimante):
    r = client.post("/api/imprimante/test", json={"url": "  http://octopi.local:5000/ ", "cle_api": CLE})
    assert r.status_code == 200 and r.json()["type"] == "octoprint"
    assert str(imprimante.requetes[0].url) == "http://octopi.local:5000/api/version"
    imprimante.requetes.clear()
    client.post("/api/imprimante/test", json={"url": "https://exemple.org/octoprint/", "cle_api": CLE})
    assert str(imprimante.requetes[0].url) == "https://exemple.org/octoprint/api/version"     # derrière un proxy


def test_connexion_sans_cle_api_pour_moonraker(imprimante):
    imprimante.type = "moonraker"
    assert sonder(type="moonraker", cle_api="").status_code == 200
    assert "x-api-key" not in imprimante.requetes[0].headers
    assert client.post("/api/imprimante/test", json={"type": "moonraker", "url": URL}).status_code == 200


def test_connexion_imprimante_injoignable(imprimante):
    imprimante.mode = "injoignable"
    verifier_erreur(sonder(), 502, "IMPRIMANTE_INACCESSIBLE", "url", MSG_INACCESSIBLE)


def test_connexion_delai_depasse(imprimante):
    imprimante.mode = "delai"
    verifier_erreur(sonder(), 502, "IMPRIMANTE_INACCESSIBLE", "url", MSG_INACCESSIBLE)


def test_connexion_cle_api_refusee(imprimante):
    imprimante.mode = "cle_refusee"
    verifier_erreur(sonder(), 502, "CLE_API_REFUSEE", "cle_api", MSG_CLE_REFUSEE)
    imprimante.mode = "ok"
    verifier_erreur(sonder(cle_api="mauvaise-cle"), 502, "CLE_API_REFUSEE", "cle_api", MSG_CLE_REFUSEE)
    verifier_erreur(sonder(cle_api=""), 502, "CLE_API_REFUSEE", "cle_api")


@pytest.mark.parametrize("mode", ["erreur_500", "pas_une_imprimante"])
def test_connexion_reponse_inattendue(mode, imprimante):
    imprimante.mode = mode
    verifier_erreur(sonder(), 502, "IMPRIMANTE_INACCESSIBLE", "url", MSG_INACCESSIBLE)


@pytest.mark.parametrize("url", [None, "", "   ", 5, "192.168.1.50", "ftp://192.168.1.50", "http://", "http:///x",
                                 "javascript:alert(1)", "http://un domaine.local", "http://h:99999",
                                 "http://h:abc", "http://moi:secret@192.168.1.50", "http://h/?a=1", "http://h/#x",
                                 "http://" + "a" * 300, "file:///etc/passwd"])
def test_connexion_adresse_invalide(url, imprimante):
    verifier_erreur(client.post("/api/imprimante/test", json={"type": "octoprint", "url": url, "cle_api": CLE}),
                    400, "ADRESSE_INVALIDE", "url", MSG_ADRESSE)
    assert imprimante.requetes == []                                   # aucune requête n'est partie


def test_connexion_adresse_absente(imprimante):
    verifier_erreur(client.post("/api/imprimante/test", json={"type": "octoprint"}), 400, "ADRESSE_INVALIDE", "url")


@pytest.mark.parametrize("corps, champ", [({"type": "pronterface"}, "type"), ({"type": 3}, "type"),
                                          ({"cle_api": 12}, "cle_api"), ({"cle_api": "a\nb"}, "cle_api"),
                                          ({"cle_api": "x" * 201}, "cle_api")])
def test_connexion_autres_valeurs_invalides(corps, champ, imprimante):
    verifier_erreur(sonder(**corps), 400, "REGLAGE_INVALIDE", champ)
    assert imprimante.requetes == []


# ---------------------------------------------------------------- 4.26 envoi
def test_envoi_d_une_plaque_octoprint(faux_stl, trancheur, imprimante):
    chapitre_genere()
    r = envoyer()
    assert r.status_code == 200, r.text
    assert r.json() == {
        "statut": "envoye",
        "envois": [{"fichier": "CH1_Plaque_1.stl", "gcode": "CH1_Plaque_1.gcode", "etat": "envoye"}],
        "message": "1 fichier(s) envoyé(s) sur http://192.168.1.50, impression démarrée."}
    assert trancheur == [("prusa-slicer", "CH1_Plaque_1.stl", "CH1_Plaque_1.gcode")]
    recu, = imprimante.fichiers_recus
    assert recu["nom"] == "CH1_Plaque_1.gcode" and recu["print"] == "true" and recu["select"] == "true"
    assert b"G-code de CH1_Plaque_1.stl" in recu["gcode"]
    appel = imprimante.requetes[0]
    assert (appel.method, str(appel.url), appel.headers["x-api-key"]) == ("POST", URL + "/api/files/local", CLE)


def test_envoi_sans_demarrer_l_impression(faux_stl, trancheur, imprimante):
    chapitre_genere()
    r = envoyer(demarrer=False)
    assert r.json()["message"] == "1 fichier(s) envoyé(s) sur http://192.168.1.50 (file d’attente)."
    assert imprimante.fichiers_recus[0]["print"] == "false" and imprimante.fichiers_recus[0]["select"] == "false"
    envoyer(demarrer=None) if False else None
    assert envoyer().json()["statut"] == "envoye"                      # demarrer vaut true par défaut
    r = client.post("/api/imprimante/envoyer", json={"chapitre": "1", "fichiers": ["CH1_Plaque_1.stl"], "url": URL,
                                                     "cle_api": CLE})
    assert r.status_code == 200 and imprimante.fichiers_recus[-1]["print"] == "true"


def test_envoi_de_plusieurs_plaques_seule_la_premiere_demarre(faux_stl, trancheur, imprimante):
    chapitre_genere()
    r = envoyer(fichiers=["CH1_Plaque_2.stl", "CH1_Plaque_1.stl", "CH1_Plaque_2.stl", "CH1_Plaque_3.stl"])
    assert r.status_code == 200
    assert [e["fichier"] for e in r.json()["envois"]] == ["CH1_Plaque_2.stl", "CH1_Plaque_1.stl", "CH1_Plaque_3.stl"]
    assert r.json()["message"] == \
        "3 fichier(s) envoyé(s) sur http://192.168.1.50, impression de la première plaquette démarrée."
    assert [f["print"] for f in imprimante.fichiers_recus] == ["true", "false", "false"]
    assert [f["nom"] for f in imprimante.fichiers_recus] == \
        ["CH1_Plaque_2.gcode", "CH1_Plaque_1.gcode", "CH1_Plaque_3.gcode"]


def test_envoi_moonraker(faux_stl, trancheur, imprimante):
    imprimante.type = "moonraker"
    chapitre_genere()
    r = envoyer(type="moonraker", cle_api="")
    assert r.status_code == 200
    assert str(imprimante.requetes[0].url) == URL + "/server/files/upload"
    assert imprimante.fichiers_recus[0]["print"] == "true" and "x-api-key" not in imprimante.requetes[0].headers


def test_envoi_les_gcode_ne_restent_pas_sur_le_disque(faux_stl, trancheur, imprimante, donnees):
    chapitre_genere()
    avant = noms(donnees / "plaques_CH1")
    envoyer()
    assert noms(donnees / "plaques_CH1") == avant                      # aucun .gcode dans le dossier du chapitre
    assert not list(donnees.rglob("*.gcode"))


@pytest.mark.parametrize("mode, code, champ", [("injoignable", "IMPRIMANTE_INACCESSIBLE", "url"),
                                                ("delai", "IMPRIMANTE_INACCESSIBLE", "url"),
                                                ("cle_refusee", "CLE_API_REFUSEE", "cle_api"),
                                                ("erreur_500", "IMPRIMANTE_INACCESSIBLE", "url")])
def test_envoi_erreurs_de_l_imprimante(mode, code, champ, faux_stl, trancheur, imprimante):
    chapitre_genere()
    imprimante.mode = mode
    r = envoyer()
    verifier_erreur(r, 502, code, champ, MSG_INACCESSIBLE if code == "IMPRIMANTE_INACCESSIBLE" else MSG_CLE_REFUSEE)
    assert imprimante.fichiers_recus == []


def test_envoi_imprimante_occupee(faux_stl, trancheur, imprimante):
    chapitre_genere()
    imprimante.mode = "occupee"
    verifier_erreur(envoyer(), 409, "IMPRIMANTE_OCCUPEE", None, MSG_OCCUPEE)
    assert imprimante.fichiers_recus == []
    imprimante.mode = "ok"
    assert envoyer().status_code == 200                                # elle a fini : l'envoi repasse


def test_envoi_imprimante_occupee_apres_un_premier_fichier(faux_stl, trancheur, imprimante):
    chapitre_genere()
    ok = imprimante.repondre
    deja = []

    def occupee_au_deuxieme(requete):
        if deja:
            return httpx.Response(409, json={"error": "busy"})
        deja.append(1)
        return ok(requete)
    main.creer_client_http = lambda: httpx.Client(transport=httpx.MockTransport(occupee_au_deuxieme))
    r = envoyer(fichiers=["CH1_Plaque_1.stl", "CH1_Plaque_2.stl"])
    verifier_erreur(r, 409, "IMPRIMANTE_OCCUPEE", None, MSG_OCCUPEE + " 1 fichier(s) avaient déjà été envoyés.")


def test_le_test_de_connexion_ne_confond_pas_409_et_inaccessible(imprimante, monkeypatch):
    monkeypatch.setattr(main, "creer_client_http", lambda: httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(409, text="conflit"))))
    verifier_erreur(sonder(), 409, "IMPRIMANTE_OCCUPEE", None, MSG_OCCUPEE)


def test_envoi_cle_api_fausse_au_moment_de_l_envoi(faux_stl, trancheur, imprimante):
    chapitre_genere()
    verifier_erreur(envoyer(cle_api="pas-la-bonne"), 502, "CLE_API_REFUSEE", "cle_api", MSG_CLE_REFUSEE)


def test_envoi_interrompu_signale_les_fichiers_deja_partis(faux_stl, trancheur, imprimante):
    chapitre_genere()
    envoyes = []
    ok = imprimante.repondre

    def coupe_au_deuxieme(requete):
        if len(envoyes) == 1:
            raise httpx.ConnectError("réseau coupé", request=requete)
        envoyes.append(1)
        return ok(requete)
    imprimante.client = lambda: httpx.Client(transport=httpx.MockTransport(coupe_au_deuxieme))
    main.creer_client_http = imprimante.client                         # (monkeypatch du fixture : restauré à la fin)
    r = envoyer(fichiers=["CH1_Plaque_1.stl", "CH1_Plaque_2.stl", "CH1_Plaque_3.stl"])
    verifier_erreur(r, 502, "IMPRIMANTE_INACCESSIBLE", "url", MSG_INACCESSIBLE + " 1 fichier(s) avaient déjà été envoyés.")
    assert [f["nom"] for f in imprimante.fichiers_recus] == ["CH1_Plaque_1.gcode"]


def test_envoi_trancheur_absent(faux_stl, imprimante, monkeypatch):
    chapitre_genere()
    monkeypatch.setattr(main, "trouver_trancheur", lambda: None)
    verifier_erreur(envoyer(), 500, "TRANCHEUR_ABSENT", None, MSG_TRANCHEUR)
    assert imprimante.requetes == []                                   # on ne contacte pas l'imprimante pour rien


def test_envoi_trancheur_disparu_pendant_la_decoupe(faux_stl, imprimante, monkeypatch):
    chapitre_genere()
    monkeypatch.setattr(main, "trouver_trancheur", lambda: "prusa-slicer")

    def disparu(*a):
        raise FileNotFoundError("prusa-slicer")
    monkeypatch.setattr(main, "decouper_gcode", disparu)
    verifier_erreur(envoyer(), 500, "TRANCHEUR_ABSENT", None, MSG_TRANCHEUR)


@pytest.mark.parametrize("panne", [subprocess.CalledProcessError(1, "prusa-slicer", stderr=b"Erreur C:\\secret"),
                                   subprocess.TimeoutExpired("prusa-slicer", 600), PermissionError("refusé")])
def test_envoi_decoupe_echouee(panne, faux_stl, imprimante, monkeypatch):
    chapitre_genere()
    monkeypatch.setattr(main, "trouver_trancheur", lambda: "prusa-slicer")

    def echoue(*a):
        raise panne
    monkeypatch.setattr(main, "decouper_gcode", echoue)
    r = verifier_erreur(envoyer(), 500, "DECOUPE_ECHOUEE", "fichiers") or None
    assert "C:\\secret" not in client.post("/api/imprimante/envoyer", json={
        "chapitre": "1", "fichiers": ["CH1_Plaque_1.stl"], "url": URL}).text      # pas de sortie du trancheur
    assert imprimante.requetes == []


def test_envoi_decoupe_qui_ne_produit_rien(faux_stl, imprimante, monkeypatch):
    chapitre_genere()
    monkeypatch.setattr(main, "trouver_trancheur", lambda: "prusa-slicer")
    monkeypatch.setattr(main, "decouper_gcode", lambda exe, stl, gcode: None)     # pas de fichier .gcode
    verifier_erreur(envoyer(), 500, "DECOUPE_ECHOUEE", "fichiers",
                    "La découpe de « CH1_Plaque_1.stl » en G-code a échoué. "
                    "Vérifiez PrusaSlicer, ou téléchargez le STL et ouvrez-le dans votre trancheur.")


def test_la_commande_du_trancheur_est_celle_du_contrat(monkeypatch, tmp_path):
    monkeypatch.delenv("PRUSA_PROFIL", raising=False)
    appels = []
    monkeypatch.setattr(main.subprocess, "run", lambda cmd, **kw: appels.append((cmd, kw)))
    main.decouper_gcode("C:/PrusaSlicer/prusa-slicer.exe", tmp_path / "a.stl", tmp_path / "a.gcode")
    cmd, kw = appels[0]
    assert cmd == ["C:/PrusaSlicer/prusa-slicer.exe", "--export-gcode", "--layer-height", "0.12",
                   "-o", str(tmp_path / "a.gcode"), str(tmp_path / "a.stl")]
    assert kw["check"] is True and kw["capture_output"] is True and kw["timeout"] == 600 and "shell" not in kw


def test_la_commande_du_trancheur_avec_un_profil(monkeypatch, tmp_path):
    profil = tmp_path / "ma_machine.ini"
    profil.write_text("[print]\n")
    monkeypatch.setenv("PRUSA_PROFIL", str(profil))
    appels = []
    monkeypatch.setattr(main.subprocess, "run", lambda cmd, **kw: appels.append(cmd))
    main.decouper_gcode("prusa-slicer", tmp_path / "a.stl", tmp_path / "a.gcode")
    assert appels[0] == ["prusa-slicer", "--export-gcode", "--load", str(profil), "--layer-height", "0.12",
                         "-o", str(tmp_path / "a.gcode"), str(tmp_path / "a.stl")]
    assert appels[0].index("--load") < appels[0].index("--layer-height")      # la hauteur de couche l'emporte
    monkeypatch.setenv("PRUSA_PROFIL", "   ")                                  # vide : comme si elle n'existait pas
    main.decouper_gcode("prusa-slicer", tmp_path / "a.stl", tmp_path / "a.gcode")
    assert "--load" not in appels[1]


def test_envoi_profil_prusaslicer_introuvable(faux_stl, imprimante, monkeypatch, tmp_path):
    chapitre_genere()
    monkeypatch.setenv("PRUSA_PROFIL", str(tmp_path / "n_existe_pas.ini"))
    monkeypatch.setattr(main, "trouver_trancheur", lambda: "prusa-slicer")
    monkeypatch.setattr(main.subprocess, "run", lambda *a, **k: pytest.fail("PrusaSlicer ne doit pas être lancé"))
    r = envoyer()
    verifier_erreur(r, 500, "DECOUPE_ECHOUEE", "fichiers")                     # et non TRANCHEUR_ABSENT
    assert str(tmp_path) not in r.text and imprimante.requetes == []


def test_trouver_le_trancheur(monkeypatch):
    monkeypatch.delenv("PRUSA_SLICER", raising=False)
    monkeypatch.setattr(main.shutil, "which", lambda nom: "/usr/bin/prusa-slicer" if nom == "prusa-slicer" else None)
    assert main.trouver_trancheur() == "/usr/bin/prusa-slicer"
    monkeypatch.setattr(main.shutil, "which", lambda nom: None)
    assert main.trouver_trancheur() is None
    monkeypatch.setenv("PRUSA_SLICER", "D:/outils/prusa.exe")
    assert main.trouver_trancheur() == "D:/outils/prusa.exe"


def test_envoi_erreurs_de_saisie(faux_stl, trancheur, imprimante):
    verifier_erreur(envoyer(chapitre="9"), 404, "CHAPITRE_INTROUVABLE", "chapitre",
                    "Chapitre 9 introuvable. Importez d’abord le cours.")
    creer_cours()
    verifier_erreur(envoyer(), 404, "CHAPITRE_INTROUVABLE", "chapitre")          # importé, pas généré
    generer(chapitre="1")
    verifier_erreur(envoyer(fichiers=[]), 400, "AUCUN_FICHIER", "fichiers", "Choisissez au moins une plaquette à envoyer.")
    verifier_erreur(client.post("/api/imprimante/envoyer", json={"chapitre": "1", "url": URL}),
                    400, "AUCUN_FICHIER", "fichiers")
    verifier_erreur(envoyer(fichiers="CH1_Plaque_1.stl"), 400, "REGLAGE_INVALIDE", "fichiers")
    verifier_erreur(envoyer(fichiers=[1]), 400, "REGLAGE_INVALIDE", "fichiers")
    verifier_erreur(envoyer(url="pas une adresse"), 400, "ADRESSE_INVALIDE", "url", MSG_ADRESSE)
    verifier_erreur(envoyer(type="pronterface"), 400, "REGLAGE_INVALIDE", "type")
    verifier_erreur(envoyer(demarrer="oui"), 400, "REGLAGE_INVALIDE", "demarrer")
    verifier_erreur(envoyer(cle_api=7), 400, "REGLAGE_INVALIDE", "cle_api")
    assert imprimante.requetes == [] and imprimante.fichiers_recus == []


@pytest.mark.parametrize("nom", ["CH1_Plaque_9.stl", "CH1_Plaque_1.svg", "CH1_Plaque_1.txt", "CH1_plaques.zip",
                                 "atelier.json", "../atelier.json", "..\\atelier.json", "sous/CH1_Plaque_1.stl",
                                 "C:\\Windows\\x.stl", "/etc/passwd", "..", ""])
def test_envoi_seuls_les_stl_du_chapitre(nom, faux_stl, trancheur, imprimante):
    chapitre_genere()
    r = envoyer(fichiers=["CH1_Plaque_1.stl", nom])                      # un nom refusé annule tout l'envoi
    assert r.status_code == 404 and r.json()["detail"]["code"] == "FICHIER_INTROUVABLE"
    assert r.json()["detail"]["champ"] == "fichiers"
    assert imprimante.requetes == [] and trancheur == []


def test_envoi_pendant_une_generation_est_possible(controle, trancheur, imprimante):
    controle.tout_ouvrir()
    chapitre_genere("# Deux\n\nUn texte.", chapitre="2")
    controle.fermer()
    creer_cours()
    tid = lancer(chapitre="1").json()["tache_id"]
    controle.attendre_plaque()
    assert envoyer(chapitre="2", fichiers=["CH2_Plaque_1.stl"]).status_code == 200
    fil, _ = annuler_en_arriere_plan(tid)
    controle.tout_ouvrir()
    fil.join(timeout=30)


# ---------------------------------------------------------------- la clé API ne fuit jamais
def toutes_les_reponses_et_journaux(faux_stl, trancheur, imprimante, caplog):
    chapitre_genere()
    caplog.set_level(logging.DEBUG)
    textes = []
    for mode in ("ok", "cle_refusee", "injoignable", "delai", "erreur_500", "pas_une_imprimante", "occupee"):
        imprimante.mode = mode
        for r in (sonder(), envoyer(), envoyer(demarrer=False), sonder(url="n'importe quoi"),
                  envoyer(fichiers=["inconnu.stl"]), sonder(type="x")):
            textes.append(r.text)
            textes.append(str(dict(r.headers)))
    imprimante.mode = "ok"
    imprimante.type = "moonraker"
    textes.append(sonder(type="moonraker").text)
    return textes


def test_la_cle_api_n_apparait_ni_dans_les_reponses_ni_dans_les_journaux(faux_stl, trancheur, imprimante, caplog):
    textes = toutes_les_reponses_et_journaux(faux_stl, trancheur, imprimante, caplog)
    assert len(textes) > 40
    assert not [t for t in textes if CLE in t or CLE.lower() in t.lower()]
    journal_complet = caplog.text + " ".join(r.getMessage() for r in caplog.records) \
        + " ".join(str(r.args) for r in caplog.records)
    assert "imprimante" in journal_complet.lower()                       # les incidents sont bien journalisés…
    assert CLE not in journal_complet and CLE[:10] not in journal_complet   # …sans la clé


def test_la_cle_api_n_est_pas_enregistree(faux_stl, trancheur, imprimante, donnees):
    chapitre_genere()
    sonder()
    envoyer()
    for fichier in donnees.rglob("*"):
        if fichier.is_file() and fichier.suffix in (".json", ".ini", ".txt", ".md"):
            assert CLE not in fichier.read_text(encoding="utf-8", errors="ignore"), fichier
    assert CLE not in client.get("/api/reglages").text and CLE not in client.get("/api/etat").text
    assert CLE not in client.get("/api/reglages/ini").text


# ======================================================================
# Parcours complet, comme une vraie utilisatrice (PDF -> impression -> suppression)
# ======================================================================
PHRASES_PDF = ("La science aide a observer le monde. Elle pose des questions et cherche des reponses. "
               "Un scientifique observe, propose une hypothese, puis la verifie. ") * 5


def test_parcours_complet_d_une_utilisatrice(donnees, explorateur):
    import trimesh

    # 1. Premier lancement : rien dans l'atelier.
    etat = client.get("/api/etat").json()
    assert etat["premier_lancement"] is True and etat["dernier_dossier"] is None
    assert client.get("/api/chapitres").json() == {"total": 0, "chapitres": []}
    opts = client.get("/api/options").json()
    assert ".pdf" in opts["formats_acceptes"] and "perso" in [i["id"] for i in opts["imprimantes"]]

    # 2. Import d'un cours PDF.
    r = importer("cours_sciences.pdf", pdf_avec_texte(PHRASES_PDF), chapitre="1", titre="Les sciences")
    assert r.status_code == 200, r.text
    imp = r.json()
    assert (imp["chapitre"], imp["titre"], imp["fichier"]["format"], imp["fichier"]["pages"]) == \
        ("1", "Les sciences", "pdf", 1)
    assert imp["statistiques"]["caracteres"] > 500 and imp["blocs"][0]["braille"]
    assert client.get("/api/etat").json()["premier_lancement"] is False

    # 3. Réglages : plateau perso, enregistrés, puis vérifiés en direct.
    reglages = {**client.get("/api/reglages").json(), "imprimante": "perso", "plateau_x": 200, "plateau_y": 200,
                "minutes_par_plaque": 270, "application": {"nom_imprimante": "Imprimante de l’école", "dossier_sortie": ""}}
    assert client.put("/api/reglages", json=reglages).json()["plateau_x"] == 200
    mep = client.post("/api/reglages/verifier", json=reglages).json()
    assert mep["tient_sur_plateau"] is True and mep["espace_libre_mm"] == 15
    assert client.get("/api/etat").json()["configuration_active"]["nom_imprimante"] == "Imprimante de l’école"

    # 4. Simulation puis aperçu.
    sim = client.post("/api/simulation", json={"chapitre": "1", "selection": "toutes"}).json()
    n = sim["plaques_total"]
    assert n >= 2 and sim["plaques_selectionnees"] == list(range(1, n + 1))
    assert (sim["duree_par_plaque_min"], sim["duree_totale_min"]) == (270, 270 * n)
    ap = client.post("/api/apercu", json={"chapitre": "1"}).json()
    assert ap["plaques_total"] == n and [p["numero"] for p in ap["plaques"]] == list(range(1, n + 1))
    assert ap["plaques"][0]["svg"].startswith("<svg") and ap["plaques"][0]["entete"]["texte"] == f"CH 1 - PLAQUE 1 / {n}"
    points_apercu = [p["nb_points"] for p in ap["plaques"]]
    assert all(points_apercu)

    # 5. Génération réelle (vrais STL), avec suivi de l'avancement.
    r = client.post("/api/generer", json={"chapitre": "1", "selection": "toutes"})
    assert r.status_code == 202 and r.json()["plaques_a_generer"] == n
    tid = r.json()["tache_id"]
    verifier_erreur(client.post("/api/generer", json={"chapitre": "1"}), 409, "GENERATION_EN_COURS", None)
    progressions = []
    fin = time.time() + 120
    while time.time() < fin:
        d = client.get(f"/api/generer/{tid}").json()
        progressions.append(d["progression"])
        if d["etat"] != "en_cours":
            break
        time.sleep(0.05)
    assert d["etat"] == "termine" and d["progression"] == 100 and d["erreur"] is None
    assert progressions == sorted(progressions) and progressions[0] < 100    # la barre ne recule jamais
    assert [p["nb_points"] for p in d["plaques"]] == points_apercu            # l'aperçu annonçait les bons points
    assert len(d["fichiers"]) == 3 * n + 3

    # 6. Téléchargements : STL valide, ZIP, fiche imprimable.
    for f in d["fichiers"]:
        assert client.get(f["url"]).status_code == 200, f["url"]
    stl = client.get("/api/fichiers/1/CH1_Plaque_1.stl").content
    maillage = trimesh.load(io.BytesIO(stl), file_type="stl")
    assert maillage.is_watertight and maillage.volume > 0 and round(maillage.extents[0]) == 170
    with zipfile.ZipFile(io.BytesIO(client.get("/api/chapitres/1/zip").content)) as z:
        assert f"CH1_Plaque_{n}.stl" in z.namelist() and "CH1_fiche_impression.md" in z.namelist()
        assert z.testzip() is None
    fiche = client.get("/api/chapitres/1/fiche")
    assert fiche.headers["content-type"].startswith("text/html") and "Les sciences" in fiche.text
    assert "Cours : cours_sciences.pdf" in fiche.text

    # 7. Historique et détail.
    assert client.get("/api/etat").json()["dernier_dossier"] == "plaques_CH1"
    liste = client.get("/api/chapitres", params={"recherche": "sciences"}).json()
    assert liste["total"] == 1 and liste["chapitres"][0]["statut"] == "genere"
    assert liste["chapitres"][0]["nb_plaques"] == n and liste["chapitres"][0]["duree_totale_min"] == 270 * n
    det = client.get("/api/chapitres/1").json()
    assert abs(det["impression"]["filament_total_g"] - sim["filament_total_g"]) <= n     # même estimation que la simulation
    assert abs(det["cout_total_fcfa"] - sim["cout_total_fcfa"]) <= n * 25
    assert client.post("/api/chapitres/1/ouvrir-dossier").json() == {"ok": True, "dossier": "plaques_CH1"}
    assert explorateur == [donnees / "plaques_CH1"]

    # 8. Suivi d'impression : une plaque imprimée, puis toutes.
    r = client.patch("/api/chapitres/1/suivi/1", json={"imprimee": True, "lue": True, "duree_reelle_min": 264,
                                                       "remarque": "Points lisibles"})
    assert r.json()["imprimee"] is True and r.json()["duree_reelle_min"] == 264
    assert client.get("/api/chapitres/1").json()["statut"] == "en_impression"
    for i in range(2, n + 1):
        client.patch(f"/api/chapitres/1/suivi/{i}", json={"imprimee": True})
    fin_suivi = client.get("/api/chapitres").json()["chapitres"][0]
    assert (fin_suivi["statut"], fin_suivi["plaques_imprimees"]) == ("imprime", n)

    # 9. Suppression : plus rien, retour au premier lancement.
    assert client.delete("/api/chapitres/1").json() == {"ok": True, "message": "Chapitre 1 et ses fichiers supprimés."}
    assert client.get("/api/chapitres").json()["total"] == 0
    verifier_erreur(client.get("/api/chapitres/1"), 404, "CHAPITRE_INTROUVABLE", "chapitre")
    verifier_erreur(client.get("/api/fichiers/1/CH1_Plaque_1.stl"), 404, "FICHIER_INTROUVABLE", None)
    etat = client.get("/api/etat").json()
    assert etat["premier_lancement"] is True and etat["dernier_dossier"] is None
    assert [p.name for p in donnees.iterdir() if p.name.startswith(("plaques_", ".gen_"))] == []
    assert list((donnees / "cours").iterdir()) == []


# ---------------------------------------------------------------- le serveur sert aussi le front (§ 1.1)
def test_le_serveur_sert_le_front():
    r = client.get("/")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert client.get("/js/mock.js").status_code == 200


# ---------------------------------------------------------------- adresse de l'API inconnue : format du contrat
@pytest.mark.parametrize("methode, url", [("get", "/api/inconnue"), ("post", "/api/chapitres/1/inconnu"),
                                          ("delete", "/api/etat"), ("post", "/api/etat"), ("put", "/api/generer/x"),
                                          ("get", "/api/")])
def test_adresse_de_l_api_inconnue(methode, url):
    r = getattr(client, methode)(url)
    verifier_erreur(r, 404, "ROUTE_INCONNUE", None, "Cette adresse de l’API n’existe pas.")


def test_les_pages_du_front_inconnues_gardent_la_reponse_standard():
    r = client.get("/page_qui_n_existe_pas.html")
    assert r.status_code == 404 and "ROUTE_INCONNUE" not in r.text


def test_les_erreurs_du_contrat_ne_sont_pas_modifiees_par_le_gestionnaire_404():
    verifier_erreur(client.get("/api/chapitres/9"), 404, "CHAPITRE_INTROUVABLE", "chapitre")
    verifier_erreur(client.get("/api/generer/zzz"), 404, "TACHE_INTROUVABLE", None)
