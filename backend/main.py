"""Serveur Braille 3D : sert le frontend et expose l'API (http://localhost:8000).

Le contrat est docs/Contrat_API.md. Le moteur (braille_plates.py) n'est pas modifié :
quand un nom ou un message diffère du contrat, c'est ce fichier qui traduit.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import uuid
from configparser import ConfigParser
from datetime import date
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles

import braille_plates as bp

VERSION = "1.0"
FRONTEND = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(title="Braille 3D")


# ======================================================================
# Erreurs du contrat (§ 1.4) et dossier de données (§ 7)
# ======================================================================
def erreur(status, code, message, champ=None):
    """Lève l'erreur au format du contrat : {"detail": {"code", "message", "champ"}}."""
    raise HTTPException(status_code=status,
                        detail={"code": code, "message": message, "champ": champ})


def dossier_donnees() -> Path:
    """Où ranger reglages_plaques.ini, atelier.json et cours/.

    Application figée (.exe) : à côté du .exe. Sinon : dossier `donnees/` à la racine du
    dépôt. La variable BRAILLE_DATA_DIR impose un autre dossier (utilisée par les tests).
    """
    if os.environ.get("BRAILLE_DATA_DIR"):
        d = Path(os.environ["BRAILLE_DATA_DIR"])
    elif getattr(sys, "frozen", False):
        d = Path(sys.executable).parent
    else:
        d = FRONTEND.parent / "donnees"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ======================================================================
# Réglages (lecture seule pour l'instant : /api/etat et /api/import)
# ======================================================================
def lire_ini():
    """-> (Config, section [application]) lus dans reglages_plaques.ini.

    Le contrat dit que load_config ignore la section [application] ; ce n'est pas le cas
    de ce moteur (il refuse tout paramètre inconnu). On la sépare donc avant de lui passer
    le fichier. Fichier absent ou invalide : réglages d'origine (l'état ne doit pas échouer).
    """
    chemin = dossier_donnees() / "reglages_plaques.ini"
    if not chemin.is_file():
        return bp.Config(), {}
    cp = ConfigParser()
    try:
        cp.read(chemin, encoding="utf-8")
        application = dict(cp["application"]) if cp.has_section("application") else {}
        cp.remove_section("application")
        with tempfile.TemporaryDirectory() as tmp:
            sans_app = Path(tmp) / "reglages.ini"
            with open(sans_app, "w", encoding="utf-8") as f:
                cp.write(f)
            return bp.load_config(sans_app, bp.Config()), application
    except (SystemExit, Exception):
        return bp.Config(), {}


def nombre(x):
    """180.0 -> 180 (le contrat montre des entiers pour les dimensions rondes)."""
    return int(x) if isinstance(x, float) and x.is_integer() else x


# ======================================================================
# Atelier : liste des chapitres (atelier.json) et documents importés (cours/)
# ======================================================================
def lire_atelier() -> dict:
    chemin = dossier_donnees() / "atelier.json"
    if chemin.is_file():
        return json.loads(chemin.read_text(encoding="utf-8"))
    return {"chapitres": {}, "dernier_dossier": None}


def ecrire_atelier(atelier: dict):
    chemin = dossier_donnees() / "atelier.json"
    tmp = chemin.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(atelier, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, chemin)                       # jamais de fichier à moitié écrit


@app.get("/api/sante")
def sante():
    return {"statut": "ok"}


# ======================================================================
# 4.1  GET /api/etat
# ======================================================================
MODES = {"fr-bfu-comp6.utb": "Français intégral (CBFU)"}
TABLES_BRAILLE = [{"id": "fr-bfu-comp6.utb", "nom": "Braille français intégral (CBFU)"}]


@app.get("/api/etat")
def etat():
    cfg, application = lire_ini()
    try:
        px, py = (nombre(v) for v in cfg.bed)
    except SystemExit:                            # imprimante "perso" sans plateau
        px = py = None
    atelier = lire_atelier()
    return {
        "version": VERSION,
        "liblouis": bool(bp._louis()),
        "table_braille": cfg.table_braille,
        "mode": MODES.get(cfg.table_braille, cfg.table_braille),
        "premier_lancement": not atelier["chapitres"],
        "configuration_active": {
            "nom_imprimante": application.get("nom_imprimante") or nom_imprimante(cfg.imprimante),
            "plateau_x": px,
            "plateau_y": py,
            "materiau": cfg.materiau,
        },
        "dernier_dossier": atelier.get("dernier_dossier"),
    }


# ======================================================================
# 4.2  GET /api/options
# ======================================================================
# Le moteur écrit sans accents ; le contrat (et les maquettes) les veulent.
NOMS_AFFICHES = {"perso": "Imprimante personnalisée (saisir le plateau)"}
CONSEILS = {
    "PLA": "Recommandé : facile à imprimer et rigide.",
    "PETG": "Plus solide ; des fils sont possibles entre les points.",
    "ABS": "Imprimante fermée conseillée ; odeurs et risque de déformation.",
    "ASA": "Semblable à l’ABS, résiste au soleil.",
    "TPU": "Déconseillé : trop souple, les points s’écrasent.",
}
FORMATS_ACCEPTES = [e for e in (".pdf", ".docx", ".txt", ".md") if e in bp.EXTENSIONS]


def nom_imprimante(id_):
    return NOMS_AFFICHES.get(id_) or bp.IMPRIMANTES.get(id_, (id_,))[0]


def typo(texte: str) -> str:
    """'190-215 C' -> '190–215 °C' ; '30-50 %' -> '30–50 %'."""
    return re.sub(r" C$", " °C", re.sub(r"(\d)-(\d)", r"\1–\2", texte))


@app.get("/api/options")
def options():
    return {
        "imprimantes": [
            {"id": id_, "nom": nom_imprimante(id_), "plateau_x": x, "plateau_y": y}
            for id_, (_, x, y, _) in bp.IMPRIMANTES.items()
        ],
        "materiaux": [
            {"id": id_, "temp_buse": typo(buse), "temp_plateau": typo(plateau),
             "ventilateur": typo(vent), "densite": densite,
             "recommande": conseil.startswith("Recommande"),
             "conseil": CONSEILS.get(id_, conseil)}
            for id_, (buse, plateau, vent, _, conseil, densite) in bp.MATERIAUX.items()
        ],
        "normes": {k: list(v) for k, v in bp.NORMES.items()},
        "tables_braille": TABLES_BRAILLE,
        "formes_point": ["dome", "cylindre"],
        "formats_acceptes": FORMATS_ACCEPTES,
    }


# ======================================================================
# 4.9  POST /api/import
# ======================================================================
VERROU_MOTEUR = threading.Lock()   # bp.IGNORED est global : un import à la fois


TITRE_MAX = 60


def titre_par_defaut(texte: str) -> str:
    """Document sans titre repérable (PDF, .txt brut) : première phrase, 60 caractères au plus
    puis « … » si elle est plus longue."""
    m = re.match(r"(.+?[.!?…])(?:\s|$)", texte)
    phrase = m.group(1) if m else texte
    if len(phrase) > TITRE_MAX:
        return phrase[:TITRE_MAX].rstrip() + "…"
    return phrase


def nb_pages(chemin: Path):
    try:
        import pypdf
        return len(pypdf.PdfReader(str(chemin)).pages)
    except Exception:
        return None


@app.post("/api/import")
def importer(fichier: UploadFile | None = File(None),
             chapitre: str = Form(""),
             titre: str = Form("")):
    # Les champs sont optionnels pour FastAPI : l'erreur au format du contrat vient d'ici,
    # pas de la validation automatique (qui répondrait 422 dans un autre format).
    if not bp.CHAPITRE_OK.fullmatch(chapitre):
        erreur(400, "CHAPITRE_INVALIDE",
               "Le numéro de chapitre ne peut contenir que des lettres, des chiffres "
               "et des tirets (10 au plus).", "chapitre")
    if fichier is None or not fichier.filename:
        erreur(400, "FICHIER_MANQUANT", "Ajoutez un document à transcrire.", "fichier")
    nom = Path(fichier.filename).name
    ext = Path(nom).suffix.lower()
    if ext not in bp.EXTENSIONS:
        erreur(415, "FORMAT_NON_PRIS_EN_CHARGE",
               f"Format non pris en charge : {ext or '(aucun)'} "
               f"(formats acceptés : {', '.join(bp.EXTENSIONS)})", "fichier")

    cours = dossier_donnees() / "cours"
    cours.mkdir(exist_ok=True)
    temporaire = cours / f".import_{uuid.uuid4().hex}{ext}"   # garde l'extension : le moteur s'en sert
    try:
        with open(temporaire, "wb") as sortie:
            shutil.copyfileobj(fichier.file, sortie)

        cfg, _ = lire_ini()
        with VERROU_MOTEUR:
            bp.IGNORED.clear()
            try:
                blocs_moteur = bp.read_blocks(temporaire)
            except SystemExit as e:
                if "ne contient pas de texte" in str(e):
                    erreur(422, "PDF_SANS_TEXTE",
                           "Le PDF ne contient pas de texte (document scanné ?)", "fichier")
                erreur(422, "FICHIER_ILLISIBLE", f"Impossible de lire le fichier : {e}", "fichier")
            except Exception as e:             # PDF / DOCX abîmé
                erreur(422, "FICHIER_ILLISIBLE", f"Impossible de lire le fichier : {e}", "fichier")
            if not blocs_moteur:
                erreur(422, "FICHIER_VIDE", "Le fichier ne contient aucun texte.", "fichier")
            blocs = [{"type": "titre" if genre == "h" else "paragraphe",
                      "texte": texte,
                      "braille": bp.to_braille(texte, cfg.table_braille)}
                     for genre, texte in blocs_moteur]
            ignores = sorted(bp.IGNORED)

        titre = titre.strip() or next((b["texte"] for b in blocs if b["type"] == "titre"),
                                      None) or titre_par_defaut(blocs[0]["texte"])
        taille = temporaire.stat().st_size
        pages = nb_pages(temporaire) if ext == ".pdf" else None

        # Tout a marché : seulement maintenant on remplace l'éventuel chapitre du même numéro.
        for ancien in cours.glob(f"{chapitre}.*"):
            ancien.unlink()
        os.replace(temporaire, cours / f"{chapitre}{ext}")
    finally:
        temporaire.unlink(missing_ok=True)

    atelier = lire_atelier()
    atelier["chapitres"][chapitre] = {
        "chapitre": chapitre, "titre": titre, "fichier_source": nom,
        "fichier_cours": f"cours/{chapitre}{ext}", "date": date.today().isoformat(),
        "statut": "importe", "nb_plaques": 0,
    }
    ecrire_atelier(atelier)

    avertissements = []
    if ignores:
        avertissements.append("Caractères non traduits (ignorés) : " + " ".join(ignores))
    if ext == ".pdf":
        avertissements.append("Les en-têtes, pieds de page et numéros de page répétés ont été retirés.")
    return {
        "chapitre": chapitre,
        "titre": titre,
        "fichier": {"nom": nom, "format": ext[1:], "taille_octets": taille, "pages": pages},
        "statistiques": {
            "titres": sum(b["type"] == "titre" for b in blocs),
            "paragraphes": sum(b["type"] == "paragraphe" for b in blocs),
            "caracteres": sum(len(b["texte"]) for b in blocs),
            "caracteres_utiles": sum(len("".join(b["texte"].split())) for b in blocs),
        },
        "blocs": blocs,
        "caracteres_ignores": ignores,
        "avertissements": avertissements,
    }


# En dernier : "/" sert frontend/index.html, et le reste du dossier (css, js, pages).
# Les routes /api/... déclarées plus haut passent donc en premier.
app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
