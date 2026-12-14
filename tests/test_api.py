"""Tests du serveur FastAPI (backend/main.py), d'après docs/Contrat_API.md."""
import io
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
