"""Serveur Braille 3D : sert le frontend et expose l'API (http://localhost:8000).

Le contrat est docs/Contrat_API.md. Le moteur (braille_plates.py) n'est pas modifié :
quand un nom ou un message diffère du contrat, c'est ce fichier qui traduit.
"""
import html
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
from configparser import ConfigParser, Error as ConfigError
from dataclasses import fields, replace
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx
from fastapi import Body, FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

import braille_plates as bp

VERSION = "1.0"
if getattr(sys, "frozen", False):                  # .exe PyInstaller : frontend/ est copié dans son dossier interne
    FRONTEND = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "frontend"
else:
    FRONTEND = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(title="Braille 3D")


# ======================================================================
# Erreurs du contrat (§ 1.4) et dossier de données (§ 7)
# ======================================================================
def erreur(status, code, message, champ=None):
    """Lève l'erreur au format du contrat : {"detail": {"code", "message", "champ"}}."""
    raise HTTPException(status_code=status,
                        detail={"code": code, "message": message, "champ": champ})


@app.exception_handler(RequestValidationError)
async def requete_invalide(request, exc):
    """Corps JSON absent de forme (liste, texte, JSON cassé) : même format que les autres erreurs, en 400.
    Sans ça FastAPI répondrait 422 avec son propre format."""
    return JSONResponse(status_code=400, content={"detail": {
        "code": "REGLAGE_INVALIDE", "message": "Envoyez la requête au format JSON (un objet).", "champ": None}})


@app.exception_handler(StarletteHTTPException)
async def http_erreur(request, exc):
    """Adresse /api/... qui n'existe pas (ou mauvaise méthode) : 404 au format du contrat au lieu du
    texte brut de FastAPI. Les erreurs du contrat (detail = objet) et les pages du front passent telles quelles."""
    if exc.status_code in (404, 405) and isinstance(exc.detail, str) and request.url.path.startswith("/api/"):
        return JSONResponse(status_code=404, content={"detail": {
            "code": "ROUTE_INCONNUE", "message": "Cette adresse de l’API n’existe pas.", "champ": None}})
    return await http_exception_handler(request, exc)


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
# Réglages : objet Reglages (§ 2.1) <-> Config du moteur <-> reglages_plaques.ini
# ======================================================================
CHAMPS_MOTEUR = {f.name: f for f in fields(bp.Config)}

# Ordre et noms du contrat (§ 2.1), sans le bloc "application" ; `plaques` du moteur n'y est pas
# (la sélection de plaques voyage avec chaque simulation / génération).
REGLAGES_CHAMPS = (
    "imprimante", "plateau_x", "plateau_y", "diametre_buse", "debit",
    "largeur", "hauteur", "epaisseur", "taille_auto", "marge", "marge_plateau",
    "entete", "pied", "encoche", "trous_reliure", "rayon_coins",
    "diametre_point", "hauteur_point", "ecart_points", "pas_cellule", "pas_ligne",
    "forme_point", "table_braille", "materiau", "minutes_par_plaque", "prix_kg_fcfa",
    "transcription",
)
# Champs du contrat que ce moteur n'a pas encore (F18, F19) : le serveur les garde à part,
# dans la section [finitions] du .ini. Dès que le moteur les aura, ils passeront dans Config.
FINITIONS_SERVEUR = tuple(k for k in ("trous_reliure", "rayon_coins") if k not in CHAMPS_MOTEUR)
APPLICATION_DEFAUT = {"nom_imprimante": "", "dossier_sortie": ""}
FORMES_POINT = ("dome", "cylindre")
# Garde-fous : le moteur boucle sans fin si pas_cellule <= 0, et très longtemps si une
# dimension est énorme. Ces limites évitent de bloquer le serveur sur une saisie absurde.
BORNES = {"pas_cellule": (1, 100), "pas_ligne": (1, 100), "largeur": (None, 5000),
          "hauteur": (None, 5000), "plateau_x": (None, 5000), "plateau_y": (None, 5000)}
NOM_INI = "reglages_plaques.ini"


def nombre(x):
    """180.0 -> 180 (le contrat montre des entiers pour les dimensions rondes)."""
    return int(x) if isinstance(x, float) and x.is_integer() else x


def reglages_origine():
    return bp.Config(), {k: 0.0 for k in FINITIONS_SERVEUR}, dict(APPLICATION_DEFAUT)


def reglages_json(cfg, finitions, application) -> dict:
    """Config (+ parties gardées par le serveur) -> objet Reglages du contrat."""
    out = {}
    for k in REGLAGES_CHAMPS:
        v = getattr(cfg, k) if k in CHAMPS_MOTEUR else finitions[k]
        out[k] = nombre(v)
    out["application"] = dict(application)
    return out


def une_ligne(valeur) -> str:
    return " ".join(str(valeur).split())          # une valeur de .ini tient sur une ligne


def serialiser_ini(cfg, finitions, application) -> str:
    """Texte du .ini : fichier commenté de write_config + sections gardées par le serveur."""
    with tempfile.TemporaryDirectory() as tmp:
        chemin = Path(tmp) / NOM_INI              # le nom apparaît dans l'en-tête commenté
        bp.write_config(chemin, cfg)
        texte = chemin.read_text(encoding="utf-8")
    if FINITIONS_SERVEUR:
        texte += ("# Finitions (trous de reliure, coins arrondis, en mm ; 0 = aucun)\n[finitions]\n"
                  + "".join(f"{k} = {nombre(float(finitions[k]))}\n" for k in FINITIONS_SERVEUR) + "\n")
    texte += ("# Application (ignorée par la ligne de commande du moteur)\n[application]\n"
              + "".join(f"{k} = {une_ligne(application[k])}\n" for k in APPLICATION_DEFAUT))
    return texte


def ecrire_texte(chemin: Path, texte: str):
    tmp = chemin.with_suffix(".tmp")
    tmp.write_text(texte, encoding="utf-8")
    os.replace(tmp, chemin)                       # jamais de fichier à moitié écrit


def enregistrer_reglages(cfg, finitions, application):
    ecrire_texte(dossier_donnees() / NOM_INI, serialiser_ini(cfg, finitions, application))


def analyser_ini(texte: str, nom: str):
    """Texte d'un .ini -> (Config, finitions, application), à partir des valeurs d'origine.

    Les sections [application] et [finitions] sont lues ici ; le reste va à load_config du
    moteur. (Le contrat dit que load_config ignore [application] : ce n'est pas le cas de ce
    moteur, qui refuse tout paramètre inconnu.) Erreurs au format du contrat.
    """
    cp = ConfigParser(interpolation=None)
    try:
        cp.read_string(texte)
    except ConfigError:
        erreur(400, "REGLAGE_INVALIDE", f"{nom} : fichier de réglages illisible "
               "(il doit contenir des sections [..] et des lignes « nom = valeur »).", "fichier")
    cfg0, finitions, application = reglages_origine()
    for section, permis in (("application", APPLICATION_DEFAUT), ("finitions", FINITIONS_SERVEUR)):
        if not cp.has_section(section):
            continue
        for k, v in cp.items(section):
            if k not in permis:
                erreur(400, "PARAMETRE_INCONNU", f"{nom} : paramètre inconnu '{k}' (section [{section}])")
            if section == "application":
                application[k] = une_ligne(v)
            else:
                try:
                    finitions[k] = float(v.replace(",", "."))
                except ValueError:
                    erreur(400, "REGLAGE_INVALIDE", f"{nom} : valeur invalide pour '{k}' : {v}")
        cp.remove_section(section)
    with tempfile.TemporaryDirectory() as tmp:
        sans_serveur = Path(tmp) / NOM_INI
        with open(sans_serveur, "w", encoding="utf-8") as f:
            cp.write(f)
        try:
            cfg = bp.load_config(sans_serveur, cfg0)
        except SystemExit as e:
            m = re.search(r"parametre inconnu '(.*)' \(section \[(.*)\]\)", str(e))
            if m:
                erreur(400, "PARAMETRE_INCONNU",
                       f"{nom} : paramètre inconnu '{m[1]}' (section [{m[2]}])")
            erreur(400, "REGLAGE_INVALIDE", f"{nom} : {e}")
        except (ValueError, ConfigError) as e:
            erreur(400, "REGLAGE_INVALIDE", f"{nom} : une valeur est invalide ({e}).")
    return cfg, finitions, application


def lire_reglages():
    """Réglages par défaut enregistrés (reglages_plaques.ini), ou ceux d'origine.

    Fichier absent ou abîmé (modifié à la main) : réglages d'origine, pour que l'application
    reste utilisable ; un nouvel enregistrement réécrit le fichier.
    """
    chemin = dossier_donnees() / NOM_INI
    if not chemin.is_file():
        return reglages_origine()
    try:
        return analyser_ini(chemin.read_text(encoding="utf-8-sig"), NOM_INI)
    except (HTTPException, UnicodeDecodeError):
        return reglages_origine()


def lire_corps_reglages(corps):
    """Objet Reglages reçu en JSON -> (Config, finitions, application).

    Comme au § 7 du contrat : les champs absents prennent la valeur d'origine, les champs
    inconnus sont ignorés. Les valeurs sont converties par le moteur (_convert).
    """
    if not isinstance(corps, dict):
        erreur(400, "REGLAGE_INVALIDE", "Envoyez un objet Reglages au format JSON.")
    cfg0, finitions, application = reglages_origine()
    changements = {}
    for k, v in corps.items():
        if k in CHAMPS_MOTEUR and k != "plaques":
            champ = CHAMPS_MOTEUR[k]
        elif k in FINITIONS_SERVEUR:
            champ = None
        else:
            continue
        try:
            valeur = float(str(v).replace(",", ".")) if champ is None else bp._convert(champ, v)
        except (ValueError, TypeError):
            erreur(400, "REGLAGE_INVALIDE", f"Valeur invalide pour « {k} » : {v}", k)
        if isinstance(valeur, float) and not math.isfinite(valeur):
            erreur(400, "REGLAGE_INVALIDE", f"Valeur invalide pour « {k} » : {v}", k)
        if champ is None:
            finitions[k] = valeur
        else:
            changements[k] = valeur
    if isinstance(corps.get("application"), dict):
        for k in APPLICATION_DEFAUT:
            if k in corps["application"]:
                application[k] = une_ligne(corps["application"][k])
    return replace(cfg0, **changements), finitions, application


def verifier_config(cfg):
    """Erreurs HTTP 400 du contrat : imprimante, matériau, plateau, valeurs impossibles."""
    try:
        cfg.preset()
    except SystemExit:
        erreur(400, "IMPRIMANTE_INCONNUE", f"Imprimante inconnue : {cfg.imprimante}", "imprimante")
    if cfg.materiau not in bp.MATERIAUX:
        erreur(400, "MATERIAU_INCONNU",
               f"Matériau inconnu : {cfg.materiau} (choix : {', '.join(bp.MATERIAUX)})", "materiau")
    try:
        cfg.bed
    except SystemExit:
        erreur(400, "PLATEAU_MANQUANT", "Indiquez la largeur et la profondeur du plateau.", "plateau_x")
    if cfg.forme_point not in FORMES_POINT:
        erreur(400, "REGLAGE_INVALIDE",
               f"Forme de point inconnue : {cfg.forme_point} (choix : {', '.join(FORMES_POINT)})",
               "forme_point")
    for k, (bas, haut) in BORNES.items():
        v = getattr(cfg, k)
        if (bas is not None and v < bas) or (haut is not None and v > haut):
            plage = f"au moins {bas} mm" if haut is None else f"au plus {haut} mm" if bas is None \
                else f"entre {bas} et {haut} mm"
            erreur(400, "REGLAGE_INVALIDE", f"« {k} » doit être {plage}.", k)


# ----------------------------------------------------------------------
# MiseEnPage (§ 2.2) : compute_layout du moteur, traduit pour le contrat
# ----------------------------------------------------------------------
# Le moteur écrit sans accents ; on les remet (contrat § 7). Sans effet si le moteur en a déjà.
ACCENTS = (
    ("tournee de 90 degres", "tournée de 90°"), ("decoupe", "découpe"), ("regler", "régler"),
    ("caracteres", "caractères"), ("coupes.", "coupés."), (" a ", " à "),
    ("rapproches", "rapprochés"), ("rapprochees", "rapprochées"), ("l'impression", "l’impression"),
    ("mal formes", "mal formés"), ("prevoir >=", "prévoir ≥"), ("Epaisseur", "Épaisseur"),
    ("En-tete tres court", "En-tête très court"), ("tronque.", "tronqué."),
)


def accentuer(message: str) -> str:
    if message == bp.MATERIAUX["TPU"][4]:         # avertissement TPU : même texte que /api/options
        return CONSEILS["TPU"]
    for sans, avec in ACCENTS:
        message = message.replace(sans, avec)
    return message


def plaque_demandee(cfg):
    """Dimensions de plaque que compute_layout aurait utilisées (pour décrire une erreur)."""
    bx, by = cfg.bed
    if cfg.taille_auto:
        m = max(5, cfg.marge_plateau)
        return bx - 2 * m, by - 2 * m
    return cfg.largeur, cfg.hauteur


def mise_en_page_json(cfg, plaque, cols, rows, tient, tourner, libre, avertissements, err):
    bx, by = cfg.bed
    return {
        "plateau": {"x": nombre(bx), "y": nombre(by)},
        "plaque": {"largeur": nombre(float(plaque[0])), "hauteur": nombre(float(plaque[1])),
                   "epaisseur": nombre(cfg.epaisseur)},
        "caracteres_par_ligne": cols,
        "lignes_par_plaque": rows,
        "cellules_par_plaque": cols * rows,
        "tient_sur_plateau": tient,
        "tourner_90": tourner,
        "espace_libre_mm": nombre(float(libre)),
        "avertissements": avertissements,
        "erreur": err,
    }


def calculer_mise_en_page(cfg) -> dict:
    return mise_en_page_et_layout(cfg)[0]


def mise_en_page_et_layout(cfg):
    """compute_layout -> (objet MiseEnPage, Layout du moteur ; None si la plaque est impossible).

    Une plaque impossible n'est pas une erreur HTTP : elle est décrite dans `erreur` (§ 2.2) ;
    l'appelant décide quoi en faire."""
    verifier_config(cfg)
    try:
        lay = bp.compute_layout(cfg)
    except SystemExit as e:
        msg = str(e)
        m = re.search(r"La plaque (\S+) x (\S+) mm ne tient pas sur le plateau (\S+) x (\S+) mm", msg)
        if m:
            libre = (f" (en laissant {cfg.marge_plateau:g} mm d’espace libre autour)"
                     if cfg.marge_plateau > 0 else "")
            err = {"code": "PLAQUE_HORS_PLATEAU", "champ": "largeur",
                   "message": f"La plaque {m[1]} × {m[2]} mm ne tient pas sur le plateau "
                              f"{m[3]} × {m[4]} mm{libre}. Réduisez la taille ou cochez "
                              "« Plus grande plaquette possible »."}
            return mise_en_page_json(cfg, (float(m[1]), float(m[2])), 0, 0, False, False, 0, [], err), None
        m = re.search(r"Plaque trop petite : (\d+) cellules x (\d+) lignes", msg)
        if m:
            cols, rows = int(m[1]), int(m[2])
            err = {"code": "PLAQUE_TROP_PETITE", "champ": "largeur",
                   "message": f"Plaque trop petite : {cols} cellule{'s' if cols > 1 else ''} × "
                              f"{rows} ligne{'s' if rows > 1 else ''}. "
                              "Agrandissez la plaque ou réduisez les marges."}
            return mise_en_page_json(cfg, plaque_demandee(cfg), cols, rows, False, False, 0, [], err), None
        erreur(400, "REGLAGE_INVALIDE", accentuer(msg))
    bx, by = cfg.bed
    W, H = (lay.H, lay.W) if lay.rotate_hint else (lay.W, lay.H)     # sens réel sur le plateau
    libre = max(0, min(bx - W, by - H) / 2)       # marge réelle de chaque côté, plaquette centrée (E5)
    return mise_en_page_json(cfg, (lay.W, lay.H), lay.cols, lay.rows, True, lay.rotate_hint,
                             libre, [accentuer(w) for w in lay.warnings], None), lay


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
    cfg, _, application = lire_reglages()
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
# 4.3 à 4.8  Réglages
# ======================================================================
@app.get("/api/reglages")
def get_reglages():
    return reglages_json(*lire_reglages())


@app.put("/api/reglages")
def put_reglages(corps: dict | None = Body(None)):
    cfg, finitions, application = lire_corps_reglages(corps)
    mep = calculer_mise_en_page(cfg)                  # 400 si imprimante/matériau/plateau
    if mep["erreur"]:                                 # 422 : la plaque ne convient pas
        e = mep["erreur"]
        erreur(422, e["code"], e["message"], e["champ"])
    enregistrer_reglages(cfg, finitions, application)
    return reglages_json(cfg, finitions, application)


@app.post("/api/reglages/reinitialiser")
def reinitialiser_reglages():
    origine = reglages_origine()
    enregistrer_reglages(*origine)
    return reglages_json(*origine)


@app.post("/api/reglages/verifier")
def verifier_reglages(corps: dict | None = Body(None)):
    cfg, _, _ = lire_corps_reglages(corps)
    return calculer_mise_en_page(cfg)                 # 200 même si la plaque ne tient pas


@app.post("/api/reglages/ini")
def importer_ini(fichier: UploadFile | None = File(None)):
    message = "Choisissez un fichier de réglages .ini."
    if fichier is None or not fichier.filename:
        erreur(400, "FICHIER_MANQUANT", message, "fichier")
    nom = Path(fichier.filename).name
    if Path(nom).suffix.lower() != ".ini":
        erreur(400, "FORMAT_NON_PRIS_EN_CHARGE", message, "fichier")
    brut = fichier.file.read()
    try:
        texte = brut.decode("utf-8-sig")
    except UnicodeDecodeError:
        texte = brut.decode("cp1252", errors="replace")   # .ini enregistré par le Bloc-notes
    return reglages_json(*analyser_ini(texte, nom))       # lu, pas enregistré


@app.get("/api/reglages/ini")
def exporter_ini():
    chemin = dossier_donnees() / NOM_INI
    texte = serialiser_ini(*reglages_origine())
    if chemin.is_file():
        try:                                           # le fichier enregistré, tel quel
            analyser_ini(chemin.read_text(encoding="utf-8-sig"), NOM_INI)
            texte = chemin.read_text(encoding="utf-8-sig")
        except (HTTPException, UnicodeDecodeError):
            pass
    return Response(texte, media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{NOM_INI}"'})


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

        cfg, _, _ = lire_reglages()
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

    with VERROU_ATELIER:                          # la génération écrit aussi atelier.json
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


# ======================================================================
# 4.10 POST /api/simulation  et  4.11 POST /api/apercu
# ======================================================================
MESSAGE_SELECTION = "Écrivez une plage (1-3) ou une liste (2, 5, 7)."


def arrondi(x) -> int:
    return int(math.floor(x + 0.5))               # 2,5 -> 3 (round() de Python donnerait 2)


def trouver_chapitre(corps):
    """-> (numéro, fiche du chapitre, chemin du cours). 404 CHAPITRE_INTROUVABLE sinon."""
    if not isinstance(corps, dict):
        erreur(400, "REGLAGE_INVALIDE", "Envoyez la requête au format JSON.")
    numero = str(corps.get("chapitre", "")).strip()
    fiche = lire_atelier()["chapitres"].get(numero)
    chemin = dossier_donnees() / fiche["fichier_cours"] if fiche else None
    if not fiche or not chemin.is_file():
        erreur(404, "CHAPITRE_INTROUVABLE",
               f"Chapitre {numero} introuvable. Importez d’abord le cours.", "chapitre")
    return numero, fiche, chemin


def decouper_chapitre(corps):
    """Le découpage complet du moteur (comme generate(..., simulation=True)), sans écrire de fichier.

    Les erreurs sont celles du contrat, dans l'ordre : chapitre (404), réglages (400), plaque
    impossible (422). Renvoie un dict : cfg, lay, mep, plaques, feats, titre, textes, ignores...
    """
    numero, fiche, chemin = trouver_chapitre(corps)
    if corps.get("reglages") is None:             # pas de réglages envoyés : ceux enregistrés
        cfg, finitions, application = lire_reglages()
    else:
        cfg, finitions, application = lire_corps_reglages(corps["reglages"])
    mep, lay = mise_en_page_et_layout(cfg)
    if mep["erreur"]:
        e = mep["erreur"]
        erreur(422, e["code"], e["message"], e["champ"])
    with VERROU_MOTEUR:                           # bp.IGNORED est global
        bp.IGNORED.clear()
        try:
            blocs = bp.read_blocks(chemin)
        except (SystemExit, Exception) as e:      # le cours a été lu à l'import : fichier abîmé depuis
            erreur(422, "FICHIER_ILLISIBLE", f"Impossible de lire le fichier : {e}", "fichier")
        items = bp.build_lines(blocs, lay.cols, cfg.table_braille)
        plaques = bp.pack(items, lay.rows)
        total = len(plaques)
        titre = fiche["titre"]
        ligne_titre = (bp.wrap(bp.to_braille(titre, cfg.table_braille), 999) or [""])[0]
        feats = [bp.plate_features(cfg, lay, p, bp.plate_header(cfg, numero, i, total, ligne_titre), i)
                 for i, p in enumerate(plaques, 1)]
        ignores = sorted(bp.IGNORED)
    return {"numero": numero, "titre": titre, "cfg": cfg, "lay": lay, "mep": mep,
            "finitions": finitions, "application": application,
            "blocs": blocs, "items": items, "plaques": plaques, "feats": feats,
            "ligne_titre": ligne_titre, "ignores": ignores}


def numeros_selection(selection, total) -> list:
    """'toutes', '1-3' ou '2, 5, 7' -> numéros de plaques (parse_plaques du moteur)."""
    if selection is None or (isinstance(selection, str) and selection.strip().lower() in ("", "toutes")):
        spec = ""
    elif isinstance(selection, str):
        spec = selection
    else:
        erreur(400, "SELECTION_INVALIDE", MESSAGE_SELECTION, "selection")
    try:
        return bp.parse_plaques(spec, total)
    except SystemExit as e:
        msg = str(e)
        if "n'existe pas" in msg:
            hors = True
        else:                                     # 0 (ou 0-3) : numéro hors limites, pas une faute de frappe
            m = re.search(r"'(.*?)' \(exemples", msg)
            hors = bool(m and re.fullmatch(r"0+(\s*-\s*\d+)?", m[1].strip()))
        if hors:
            erreur(400, "SELECTION_HORS_LIMITES",
                   f"Le chapitre ne compte que {total} plaquettes. Saisissez des numéros entre 1 et {total}."
                   if total > 1 else
                   "Le chapitre ne compte qu’une plaquette. Saisissez le numéro 1.", "selection")
        erreur(400, "SELECTION_INVALIDE", MESSAGE_SELECTION, "selection")


def avertissement_non_traduits(ignores):
    n = len(ignores)
    return f"{n} caractère{'s' if n > 1 else ''} non traduit{'s' if n > 1 else ''} : " + " ".join(ignores)


@app.post("/api/simulation")
def simulation(corps: dict | None = Body(None)):
    d = decouper_chapitre(corps)
    cfg, lay, plaques, feats = d["cfg"], d["lay"], d["plaques"], d["feats"]
    total = len(plaques)
    choisies = numeros_selection(corps.get("selection"), total)
    n = len(choisies)

    # Mêmes calculs que generate() : durée et masse pour le nombre moyen de points d'une plaque.
    points_moyens = sum(len(f[0]) for f in feats) / max(1, total)
    minutes = arrondi(bp.minutes_per_plate(cfg, lay, points_moyens))
    grammes = arrondi(bp.plate_grams(cfg, lay, points_moyens))      # entier, comme au § 1.3
    capacite_utile = int(lay.capacity * 0.96)
    n_caracteres = sum(len(texte) for _, texte in d["blocs"])
    return {
        "chapitre": d["numero"],
        "titre": d["titre"],
        "plaques_total": total,
        "plaques_estimees": -(-n_caracteres // capacite_utile),
        "plaques_selectionnees": choisies,
        "duree_par_plaque_min": minutes,
        "duree_totale_min": minutes * n,
        "duree_mesuree": cfg.minutes_par_plaque > 0,
        "filament_par_plaque_g": grammes,
        "filament_total_g": grammes * n,
        "cout_par_plaque_fcfa": arrondi(bp.plate_cost(cfg, grammes)),
        "cout_total_fcfa": arrondi(bp.plate_cost(cfg, grammes * n)),
        "prix_kg_fcfa": nombre(cfg.prix_kg_fcfa),
        "materiau": cfg.materiau,
        "mise_en_page": d["mep"],
        "caracteres_ignores": d["ignores"],
        "avertissements": d["mep"]["avertissements"]
        + ([avertissement_non_traduits(d["ignores"])] if d["ignores"] else []),
    }


def svg_plaque(cfg, lay, pts, boxes) -> str:
    """plate_svg du moteur écrit dans un fichier : on le relit. Largeur 100 % pour que le
    front le mette à l'échelle (vignette ou vue détaillée) ; le viewBox garde les proportions."""
    with tempfile.TemporaryDirectory() as tmp:
        chemin = Path(tmp) / "plaque.svg"
        bp.plate_svg(cfg, lay, pts, boxes, chemin)
        svg = chemin.read_text(encoding="utf-8")
    return re.sub(r' width="[^"]*" height="[^"]*"', ' width="100%"', svg, count=1)


@app.post("/api/apercu")
def apercu(corps: dict | None = Body(None)):
    d = decouper_chapitre(corps)
    cfg, lay, numero, titre = d["cfg"], d["lay"], d["numero"], d["titre"]
    total = len(d["plaques"])
    plaques = []
    with VERROU_MOTEUR:
        for i, (plaque, (pts, boxes)) in enumerate(zip(d["plaques"], d["feats"]), 1):
            entete = bp.plate_header(cfg, numero, i, total, d["ligne_titre"])
            plaques.append({
                "numero": i,
                "entete": {"texte": f"CH {numero} - PLAQUE {i} / {total}",
                           "braille": entete[0],
                           "titre": titre,
                           "titre_braille": d["ligne_titre"]},
                # texte vide = la ligne ne contient que la fin d'un mot coupé (cf. transcription F10)
                "lignes": [{"texte": texte, "braille": braille}
                           for braille, texte in zip(plaque["lines"], plaque["src"])],
                "suite_precedente": plaque["prev"],
                "suite_suivante": plaque["next"],
                "nb_points": len(pts),
                "svg": svg_plaque(cfg, lay, pts, boxes),
            })
    return {"chapitre": numero, "titre": titre, "plaques_total": total,
            "mise_en_page": d["mep"], "plaques": plaques}


# ======================================================================
# 4.12 à 4.14  Génération en arrière-plan (une seule à la fois)
# ======================================================================
journal = logging.getLogger("braille3d")

MSG_ECHEC = ("Impossible de générer les plaquettes. Aucun fichier partiel n’a été conservé. "
             "Vérifiez le dossier de sortie et les réglages.")
MSG_ANNULE = "Génération annulée. Aucun fichier partiel n’a été conservé."
MSG_DOSSIER = "Impossible d’écrire dans le dossier de sortie. Choisissez un autre dossier."
MSG_DEJA_EN_COURS = "Une génération est déjà en cours. Attendez la fin ou annulez-la."
PREFIXE_TRAVAIL = ".gen_"                          # dossiers de travail, jamais visibles du front
VERROU_TACHES = threading.Lock()
VERROU_ATELIER = threading.Lock()                  # atelier.json : lecture puis écriture d'un bloc
TACHES: dict = {}


class Annulation(Exception):
    """Levée dans le journal du moteur pour l'arrêter après la plaque en cours."""


class Tache:
    def __init__(self, chapitre, numeros, total, base):
        self.id = uuid.uuid4().hex[:8]
        self.chapitre = chapitre
        self.numeros = numeros                      # plaques à générer, ex. [2, 3]
        self.total = total                          # plaques du chapitre
        self.dossier = f"plaques_CH{chapitre}"      # nom affiché (contrat : « plaques_CH1 »)
        self.final = base / self.dossier
        self.travail = base / f"{PREFIXE_TRAVAIL}{self.id}_CH{chapitre}"
        self.etat = "en_cours"
        self.faites = {}                            # numéro de plaque -> nombre de points
        self.fichiers = []
        self.erreur = None
        self.annulation = threading.Event()
        self.thread = None
        self.verrou = threading.Lock()

    def marquer(self, plaque, points):
        with self.verrou:
            self.faites[plaque] = points

    def finir(self, etat, fichiers=None, erreur=None):
        with self.verrou:
            self.etat, self.fichiers, self.erreur = etat, fichiers or [], erreur

    def instantane(self) -> dict:
        with self.verrou:
            restantes = [n for n in self.numeros if n not in self.faites]
            fini = self.etat == "termine"
            courante = restantes[0] if restantes and self.etat == "en_cours" else None
            plaques = [{
                "numero": n, "fichier": f"CH{self.chapitre}_Plaque_{n}.stl",
                "etat": "termine" if fini or n in self.faites else "en_cours" if n == courante else "en_attente",
                "nb_points": self.faites.get(n),
            } for n in self.numeros]
            position = len(self.numeros) if fini or not restantes else self.numeros.index(restantes[0]) + 1
            return {
                "tache_id": self.id, "chapitre": self.chapitre, "etat": self.etat,
                "plaque_courante": position, "plaques_a_generer": len(self.numeros),
                # 100 seulement une fois la fiche et l'archive écrites (état « termine »)
                "progression": 100 if fini else min(99, arrondi(100 * len(self.faites) / len(self.numeros))),
                "plaques": plaques, "dossier": self.dossier,
                "fichiers": list(self.fichiers), "erreur": self.erreur,
            }


def tache_en_cours() -> bool:
    return any(t.etat == "en_cours" for t in list(TACHES.values()))


def dossier_de_sortie(application) -> Path:
    """Dossier qui recevra plaques_CHn : celui choisi dans les réglages, sinon le dossier de données."""
    choisi = str(application.get("dossier_sortie") or "").strip()
    base = dossier_donnees()
    if choisi:
        base = Path(choisi) if Path(choisi).is_absolute() else base / choisi
    try:
        base.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=base):       # on sait écrire ici
            pass
    except (OSError, ValueError):
        erreur(500, "DOSSIER_INACCESSIBLE", MSG_DOSSIER)
    return base


def lire_options(brut, cfg) -> dict:
    """Cases « Options de génération » de E5. Absentes : aperçu SVG et ZIP actifs, transcription
    comme dans les réglages. `couverture` est acceptée mais le moteur ne la fait pas encore."""
    if brut is None:
        brut = {}
    if not isinstance(brut, dict):
        erreur(400, "REGLAGE_INVALIDE", "Les options de génération doivent être un objet.", "options")
    options = {"apercu_svg": True, "transcription": cfg.transcription, "zip": True, "couverture": False}
    for cle in options:
        if cle in brut:
            if not isinstance(brut[cle], bool):
                erreur(400, "REGLAGE_INVALIDE", f"L’option « {cle} » doit valoir true ou false.", "options")
            options[cle] = brut[cle]
    return options


ORDRE_PLAQUE = {"stl": 0, "svg": 1, "txt": 2}


def lister_fichiers(numero, dossier: Path) -> list:
    """Objets Fichier (§ 2.3) d'un dossier généré : plaque par plaque, puis fichiers du chapitre."""
    plaques, autres = [], []
    for f in dossier.iterdir():
        m = re.fullmatch(rf"CH{re.escape(numero)}_Plaque_(\d+)\.(stl|svg|txt)", f.name)
        if f.is_file() and m:
            plaques.append((int(m[1]), ORDRE_PLAQUE[m[2]], f, m[2]))
    for nom, genre in ((f"CH{numero}_recapitulatif.txt", "recapitulatif"),
                       (f"CH{numero}_fiche_impression.md", "fiche"),
                       (f"CH{numero}_plaques.zip", "zip")):
        if (dossier / nom).is_file():
            autres.append((None, 0, dossier / nom, genre))
    return [{
        "nom": f.name, "type": genre, "plaque": plaque, "taille_octets": f.stat().st_size,
        "url": f"/api/chapitres/{numero}/zip" if genre == "zip" else f"/api/fichiers/{numero}/{f.name}",
    } for plaque, _, f, genre in sorted(plaques) + autres]


def publier_generation(t, reglages):
    """Le dossier de travail devient plaques_CHn (l'ancien est remplacé) et le chapitre est mis à jour."""
    lay = mise_en_page_et_layout(reglages[0])[1]
    chiffres = {str(n): calculer_chiffres(reglages[0], lay, t.faites.get(n, 0)) for n in t.numeros}
    with VERROU_ATELIER:
        if t.final.exists():
            shutil.rmtree(t.final)
        os.replace(t.travail, t.final)
        atelier = lire_atelier()
        fiche = atelier["chapitres"].get(t.chapitre)
        if fiche is not None:
            fiche.update({"statut": "genere", "nb_plaques": t.total, "plaques_generees": t.numeros,
                          "dossier": t.dossier, "dossier_chemin": str(t.final),
                          "date_generation": date.today().isoformat(),
                          "genere_a": datetime.now().isoformat(),
                          "reglages": reglages_json(*reglages),
                          "plaques_chiffres": chiffres,
                          "suivi": {}})                 # nouvelles plaques : le suivi repart de zéro
        atelier["dernier_dossier"] = t.dossier
        ecrire_atelier(atelier)
    return lister_fichiers(t.chapitre, t.final)


def executer_generation(t, cfg, cours, nom_source, titre, options, reglages):
    """Corps du thread : generate() du moteur, suivi par son journal (`log`)."""
    def suivre(ligne):
        if t.annulation.is_set():                   # l'annulation prend effet après la plaque en cours
            raise Annulation()
        m = re.match(r"\s*plaque (\d+)/\d+ : (\d+) points", ligne)
        if m:
            t.marquer(int(m[1]), int(m[2]))

    try:
        with VERROU_MOTEUR, tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / nom_source             # « Cours : cours_sciences.pdf » dans la fiche
            try:
                shutil.copyfile(cours, source)
            except OSError:                             # nom inutilisable sur ce système
                source = cours
            bp.generate(str(source), t.chapitre, titre, t.travail, cfg, apercu=options["apercu_svg"],
                        log=suivre, zip_archive=options["zip"])
        if t.annulation.is_set():
            raise Annulation()
        fichiers = publier_generation(t, reglages)
        t.finir("termine", fichiers=fichiers)
    except Annulation:
        shutil.rmtree(t.travail, ignore_errors=True)
        t.finir("annule")
    except (Exception, SystemExit):
        journal.exception("Échec de la génération du chapitre %s", t.chapitre)
        shutil.rmtree(t.travail, ignore_errors=True)
        t.finir("erreur", erreur={"code": "GENERATION_ECHOUEE", "champ": None, "message": MSG_ECHEC})
    finally:
        shutil.rmtree(t.travail, ignore_errors=True)


@app.post("/api/generer", status_code=202)
def generer(corps: dict | None = Body(None)):
    if tache_en_cours():                            # avant tout calcul : le moteur serait occupé
        erreur(409, "GENERATION_EN_COURS", MSG_DEJA_EN_COURS)
    d = decouper_chapitre(corps)                    # 404, 400, 422 : comme /api/simulation
    total = len(d["plaques"])
    choisies = numeros_selection(corps.get("selection"), total)
    options = lire_options(corps.get("options"), d["cfg"])
    base = dossier_de_sortie(d["application"])
    cfg = replace(d["cfg"], plaques="" if len(choisies) == total else bp._liste_plaques(choisies),
                  transcription=options["transcription"])
    with VERROU_TACHES:
        if tache_en_cours():
            erreur(409, "GENERATION_EN_COURS", MSG_DEJA_EN_COURS)
        for ancien in base.glob(f"{PREFIXE_TRAVAIL}*"):   # restes d'une génération interrompue
            shutil.rmtree(ancien, ignore_errors=True)
        t = Tache(d["numero"], choisies, total, base)
        for vieux in [k for k, v in TACHES.items() if v.etat != "en_cours"][:-20]:
            del TACHES[vieux]                       # on ne garde que les 20 dernières tâches terminées
        TACHES[t.id] = t
    fiche = lire_atelier()["chapitres"][d["numero"]]
    t.thread = threading.Thread(
        target=executer_generation, daemon=True, name=f"generation-{t.id}",
        args=(t, cfg, dossier_donnees() / fiche["fichier_cours"], fiche["fichier_source"], d["titre"],
              options, (d["cfg"], d["finitions"], d["application"])))
    t.thread.start()
    return {"tache_id": t.id, "plaques_a_generer": len(choisies), "dossier": t.dossier}


def trouver_tache(tache_id) -> Tache:
    t = TACHES.get(tache_id)
    if t is None:
        erreur(404, "TACHE_INTROUVABLE", "Génération introuvable.")
    return t


@app.get("/api/generer/{tache_id}")
def suivi_generation(tache_id: str):
    return trouver_tache(tache_id).instantane()


@app.post("/api/generer/{tache_id}/annuler")
def annuler_generation(tache_id: str):
    t = trouver_tache(tache_id)
    if t.etat == "en_cours":
        t.annulation.set()
        t.thread.join(timeout=300)                  # on répond une fois le dossier nettoyé
    messages = {
        "annule": MSG_ANNULE,
        "termine": "La génération est déjà terminée : rien n’a été annulé.",
        "erreur": "La génération s’est déjà arrêtée sur une erreur : aucun fichier partiel n’a été conservé.",
        "en_cours": "L’annulation est en cours : la plaquette en cours se termine, puis les fichiers sont supprimés.",
    }
    return {"tache_id": t.id, "etat": t.etat, "message": messages[t.etat]}


# ======================================================================
# 4.20 à 4.22  Téléchargements
# ======================================================================
EXTENSIONS_TELECHARGEABLES = {
    ".stl": "model/stl", ".svg": "image/svg+xml", ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8", ".zip": "application/zip",
}
NOM_SIMPLE = re.compile(r"[0-9A-Za-z_][0-9A-Za-z_.-]*")     # ni « / », ni « \ », ni « : », ni « .. »


def dossier_genere(numero):
    """Dossier plaques_CHn d'un chapitre généré (ou None)."""
    fiche = lire_atelier()["chapitres"].get(numero)
    if fiche and fiche.get("dossier_chemin"):
        dossier = Path(fiche["dossier_chemin"])
        return dossier if dossier.is_dir() else None
    return None


@app.get("/api/fichiers/{numero}/{nom:path}")
def telecharger_fichier(numero: str, nom: str):
    dossier = dossier_donnees() / "calibrage" if numero == "calibrage" else dossier_genere(numero)
    chemin = dossier / nom if dossier is not None and NOM_SIMPLE.fullmatch(nom) else None
    if (chemin is None or chemin.suffix.lower() not in EXTENSIONS_TELECHARGEABLES
            or not chemin.is_file() or chemin.resolve().parent != dossier.resolve()):
        erreur(404, "FICHIER_INTROUVABLE", "Fichier introuvable.")
    return FileResponse(chemin, filename=nom, media_type=EXTENSIONS_TELECHARGEABLES[chemin.suffix.lower()])


@app.get("/api/chapitres/{numero}/zip")
def telecharger_zip(numero: str):
    dossier = dossier_genere(numero)
    if dossier is None:
        erreur(404, "CHAPITRE_INTROUVABLE", f"Chapitre {numero} introuvable. Importez d’abord le cours.", "chapitre")
    chemin = dossier / f"CH{numero}_plaques.zip"
    if not chemin.is_file():                        # pas encore d'archive : on la crée
        contenu = sorted(f for f in dossier.iterdir() if f.is_file() and f.suffix.lower() != ".zip")
        if not contenu:
            erreur(404, "FICHIER_INTROUVABLE", "Fichier introuvable.")
        bp.make_zip(chemin, contenu)
    return FileResponse(chemin, filename=chemin.name, media_type="application/zip")


def inline(texte: str) -> str:
    """`code` et **gras** d'une ligne de Markdown (le texte est d'abord protégé)."""
    texte = html.escape(texte)
    texte = re.sub(r"`([^`]+)`", r"<code>\1</code>", texte)
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", texte)


def fiche_en_html(markdown: str) -> str:
    """Fiche d'impression (Markdown écrit par fiche_text du moteur) -> page HTML imprimable.
    Ne gère que ce que fiche_text produit : titres, liste, bloc de code, tableau, paragraphes."""
    corps, lignes, i = [], markdown.splitlines(), 0
    while i < len(lignes):
        ligne = lignes[i]
        if ligne.startswith("```"):                 # bloc de code : récapitulatif du moteur
            bloc, i = [], i + 1
            while i < len(lignes) and not lignes[i].startswith("```"):
                bloc.append(html.escape(lignes[i])); i += 1
            corps.append("<pre>" + "\n".join(bloc) + "</pre>")
        elif ligne.startswith("## "):
            corps.append(f"<h2>{inline(ligne[3:])}</h2>")
        elif ligne.startswith("# "):
            corps.append(f"<h1>{inline(ligne[2:])}</h1>")
        elif ligne.startswith("- "):
            items = []
            while i < len(lignes) and lignes[i].startswith("- "):
                items.append(f"<li>{inline(lignes[i][2:])}</li>"); i += 1
            corps.append("<ul>" + "".join(items) + "</ul>"); continue
        elif ligne.startswith("|"):
            rangs = []
            while i < len(lignes) and lignes[i].startswith("|"):
                cellules = [c.strip() for c in lignes[i].strip().strip("|").split("|")]
                if not all(set(c) <= set("-: ") for c in cellules):    # saute la ligne « |---|---| »
                    rangs.append(cellules)
                i += 1
            case = lambda c: inline(c).replace("[ ]", "☐")
            tete = "".join(f"<th>{case(c)}</th>" for c in rangs[0])
            lignes_html = ["<tr>" + "".join(f"<td>{case(c)}</td>" for c in r) + "</tr>" for r in rangs[1:]]
            corps.append(f"<table><thead><tr>{tete}</tr></thead><tbody>{''.join(lignes_html)}</tbody></table>")
            continue
        elif ligne.strip():
            corps.append(f"<p>{inline(ligne)}</p>")
        i += 1
    titre = next((re.sub(r"<[^>]+>", "", c) for c in corps if c.startswith("<h1>")), "Fiche d’impression")
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titre}</title>
<style>
  body {{ font-family: Arial, Helvetica, sans-serif; max-width: 190mm; margin: 1.5rem auto; padding: 0 1rem; color: #111; line-height: 1.45; }}
  h1 {{ font-size: 1.5rem; }} h2 {{ font-size: 1.15rem; margin-top: 1.6rem; border-bottom: 1px solid #999; }}
  pre {{ background: #f4f4f4; padding: .6rem; font-size: .85rem; white-space: pre-wrap; }}
  table {{ border-collapse: collapse; width: 100%; font-size: .9rem; }}
  th, td {{ border: 1px solid #555; padding: .3rem .45rem; text-align: left; }} th {{ background: #e8e8e8; }}
  button {{ font-size: 1rem; padding: .5rem 1rem; margin-bottom: 1rem; }}
  @media print {{ button {{ display: none; }} body {{ margin: 0; }} }}
</style>
</head>
<body>
<button onclick="window.print()">Imprimer ou enregistrer en PDF</button>
{chr(10).join(corps)}
</body>
</html>
"""


@app.get("/api/chapitres/{numero}/fiche")
def fiche_impression(numero: str):
    dossier = dossier_genere(numero)
    if dossier is None:
        erreur(404, "CHAPITRE_INTROUVABLE", f"Chapitre {numero} introuvable. Importez d’abord le cours.", "chapitre")
    fiche = dossier / f"CH{numero}_fiche_impression.md"
    if not fiche.is_file():
        erreur(404, "FICHIER_INTROUVABLE", "Fichier introuvable.")
    return HTMLResponse(fiche_en_html(fiche.read_text(encoding="utf-8")))


# ======================================================================
# 4.15 à 4.19  Chapitres : liste, détail, suppression, dossier, suivi d'impression
# ======================================================================
SUIVI_VIDE = {"imprimee": False, "lue": False, "duree_reelle_min": None, "remarque": ""}
REMARQUE_MAX = 500
IMPRESSION_COUCHE = "0,12 mm (calibrage : 0,10 mm)"       # conseils du moteur (fiche d'impression)
IMPRESSION_REMPLISSAGE = "15–20 %"
MSG_DOSSIER_OUVERTURE = "Impossible d’ouvrir le dossier. Vérifiez qu’il existe encore."
MSG_DOSSIER_SUPPRESSION = "Impossible de supprimer le dossier du chapitre. Fermez-le dans l’explorateur puis réessayez."


def chapitre_introuvable(numero):
    erreur(404, "CHAPITRE_INTROUVABLE", f"Chapitre {numero} introuvable. Importez d’abord le cours.", "chapitre")


def fiche_generee(numero) -> dict:
    """Fiche atelier.json d'un chapitre dont les plaquettes sont générées et dont le dossier existe encore."""
    fiche = lire_atelier()["chapitres"].get(numero)
    if not fiche or not fiche.get("plaques_generees") or dossier_genere(numero) is None:
        chapitre_introuvable(numero)
    return fiche


def statut_chapitre(fiche) -> str:
    """§ 2.4 : se calcule sur les plaques générées."""
    generees = fiche.get("plaques_generees") or []
    if not generees:
        return "importe"
    suivi = fiche.get("suivi") or {}
    imprimees = sum(1 for n in generees if suivi.get(str(n), {}).get("imprimee"))
    if imprimees == 0:
        return "genere"
    return "imprime" if imprimees == len(generees) else "en_impression"


def calculer_chiffres(cfg, lay, points) -> dict:
    """Durée, masse et coût d'une plaque : les calculs de generate() (voir /api/simulation)."""
    grammes = arrondi(bp.plate_grams(cfg, lay, points))
    return {"points": points, "duree_min": arrondi(bp.minutes_per_plate(cfg, lay, points)),
            "filament_g": grammes, "cout_fcfa": arrondi(bp.plate_cost(cfg, grammes))}


def reglages_du_chapitre(fiche):
    """(Config, MiseEnPage, Layout) des réglages enregistrés à la génération."""
    cfg = lire_corps_reglages(fiche.get("reglages") or {})[0]
    mep, lay = mise_en_page_et_layout(cfg)
    return cfg, mep, lay


def chiffres_plaque(fiche, numero) -> dict:
    enregistres = (fiche.get("plaques_chiffres") or {}).get(str(numero))
    if enregistres:
        return enregistres
    cfg, _, lay = reglages_du_chapitre(fiche)       # chapitre généré avant l'enregistrement des chiffres
    return calculer_chiffres(cfg, lay, 0) if lay else {"points": 0, "duree_min": 0, "filament_g": 0, "cout_fcfa": 0}


def resume_chapitre(numero, fiche) -> dict:
    generees = fiche["plaques_generees"]
    chiffres = [chiffres_plaque(fiche, n) for n in generees]
    suivi = fiche.get("suivi") or {}
    return {
        "chapitre": numero, "titre": fiche["titre"], "fichier_source": fiche["fichier_source"],
        "date": fiche.get("date_generation") or fiche["date"],
        "nb_plaques": len(generees),
        "duree_totale_min": sum(c["duree_min"] for c in chiffres),
        "cout_total_fcfa": sum(c["cout_fcfa"] for c in chiffres),
        "statut": statut_chapitre(fiche),
        "plaques_imprimees": sum(1 for n in generees if suivi.get(str(n), {}).get("imprimee")),
        "dossier": fiche["dossier"],
    }


def ligne_plaque(numero, fiche, n) -> dict:
    nom = f"CH{numero}_Plaque_{n}.stl"
    c = chiffres_plaque(fiche, n)
    s = {**SUIVI_VIDE, **(fiche.get("suivi") or {}).get(str(n), {})}
    return {"numero": n, "fichier": nom, "url": f"/api/fichiers/{numero}/{nom}",
            "duree_estimee_min": c["duree_min"], "filament_g": c["filament_g"], "cout_fcfa": c["cout_fcfa"],
            "imprimee": s["imprimee"], "lue": s["lue"],
            "duree_reelle_min": s["duree_reelle_min"], "remarque": s["remarque"]}


@app.get("/api/chapitres")
def liste_chapitres(recherche: str | None = None, statut: str | None = None):
    q = (recherche or "").strip().lower()
    trouves = []
    for numero, fiche in lire_atelier()["chapitres"].items():
        if not fiche.get("plaques_generees") or dossier_genere(numero) is None:
            continue                                # seulement importés : pas dans la liste (§ 4.15)
        r = resume_chapitre(numero, fiche)
        if q and q not in r["titre"].lower() and q not in numero.lower():
            continue
        if statut and r["statut"] != statut:
            continue
        trouves.append((r["date"], fiche.get("genere_a", ""), r))
    trouves.sort(key=lambda t: t[:2], reverse=True)           # du plus récent au plus ancien
    return {"total": len(trouves), "chapitres": [t[2] for t in trouves]}


@app.get("/api/chapitres/{numero}")
def un_chapitre(numero: str):
    fiche = fiche_generee(numero)
    cfg, mep, _ = reglages_du_chapitre(fiche)
    generees = fiche["plaques_generees"]
    plaques = [ligne_plaque(numero, fiche, n) for n in generees]
    application = (fiche.get("reglages") or {}).get("application") or {}
    buse, plateau = bp.MATERIAUX[cfg.materiau][0], bp.MATERIAUX[cfg.materiau][1]
    return {
        **resume_chapitre(numero, fiche),
        "reglages": fiche.get("reglages"),
        "impression": {
            "nom_imprimante": application.get("nom_imprimante") or nom_imprimante(cfg.imprimante),
            "plateau_x": mep["plateau"]["x"], "plateau_y": mep["plateau"]["y"],
            "materiau": cfg.materiau, "temp_buse": typo(buse), "temp_plateau": typo(plateau),
            "hauteur_couche": IMPRESSION_COUCHE, "remplissage": IMPRESSION_REMPLISSAGE,
            "filament_total_g": sum(p["filament_g"] for p in plaques),
        },
        "plaques": plaques,
        "fichiers": lister_fichiers(numero, dossier_genere(numero)),
    }


@app.delete("/api/chapitres/{numero}")
def supprimer_chapitre(numero: str):
    with VERROU_TACHES:                             # pas de suppression pendant la génération du chapitre
        if any(t.chapitre == numero and t.etat == "en_cours" for t in TACHES.values()):
            erreur(409, "GENERATION_EN_COURS", MSG_DEJA_EN_COURS)
        with VERROU_ATELIER:
            atelier = lire_atelier()
            fiche = atelier["chapitres"].get(numero)
            if fiche is None:
                chapitre_introuvable(numero)
            dossier = dossier_genere(numero)        # le dossier d'abord : s'il résiste, le chapitre reste
            if dossier is not None and dossier.name == f"plaques_CH{numero}":
                try:
                    shutil.rmtree(dossier)
                except OSError:
                    erreur(500, "DOSSIER_INACCESSIBLE", MSG_DOSSIER_SUPPRESSION)
            cours = dossier_donnees() / str(fiche.get("fichier_cours") or "")
            if fiche.get("fichier_cours") and cours.parent == dossier_donnees() / "cours":
                cours.unlink(missing_ok=True)       # la copie du document importé
            del atelier["chapitres"][numero]
            if atelier.get("dernier_dossier") == fiche.get("dossier"):
                atelier["dernier_dossier"] = None
            ecrire_atelier(atelier)
    return {"ok": True, "message": f"Chapitre {numero} et ses fichiers supprimés."}


def ouvrir_dans_explorateur(chemin: Path):
    """os.startfile : le serveur tourne sur le même PC que l'utilisateur (Windows)."""
    os.startfile(str(chemin))                       # type: ignore[attr-defined]


@app.post("/api/chapitres/{numero}/ouvrir-dossier")
def ouvrir_dossier(numero: str):
    fiche = fiche_generee(numero)
    try:
        ouvrir_dans_explorateur(dossier_genere(numero))
    except (OSError, AttributeError):               # AttributeError : pas de startfile hors Windows
        erreur(500, "DOSSIER_INACCESSIBLE", MSG_DOSSIER_OUVERTURE)
    return {"ok": True, "dossier": fiche["dossier"]}


def lire_suivi(corps) -> dict:
    """Champs modifiables d'une ligne de suivi ; ceux qui ne changent pas sont absents (§ 4.19)."""
    if not isinstance(corps, dict):
        erreur(400, "REGLAGE_INVALIDE", "Envoyez les champs à modifier au format JSON.")
    suivi = {}
    for champ in ("imprimee", "lue"):
        if champ in corps:
            if not isinstance(corps[champ], bool):
                erreur(400, "REGLAGE_INVALIDE", f"« {champ} » doit valoir true ou false.", champ)
            suivi[champ] = corps[champ]
    if "duree_reelle_min" in corps:
        v = corps["duree_reelle_min"]
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))
                              or not math.isfinite(v) or v < 0 or v > 100000):
            erreur(400, "REGLAGE_INVALIDE", "La durée réelle doit être un nombre de minutes positif.", "duree_reelle_min")
        suivi["duree_reelle_min"] = None if v is None else arrondi(v)
    if "remarque" in corps:
        v = corps["remarque"]
        if v is None:
            v = ""
        if not isinstance(v, str) or len(v.strip()) > REMARQUE_MAX:
            erreur(400, "REGLAGE_INVALIDE", f"La remarque doit être un texte de {REMARQUE_MAX} caractères au plus.", "remarque")
        suivi["remarque"] = v.strip()
    return suivi


@app.patch("/api/chapitres/{numero}/suivi/{plaque}")
def modifier_suivi(numero: str, plaque: str, corps: dict | None = Body(None)):
    fiche_generee(numero)
    modif = lire_suivi(corps)
    with VERROU_ATELIER:
        atelier = lire_atelier()
        fiche = atelier["chapitres"].get(numero)
        if not fiche or not fiche.get("plaques_generees"):
            chapitre_introuvable(numero)
        if not plaque.isdigit() or int(plaque) not in fiche["plaques_generees"]:
            erreur(404, "PLAQUE_INTROUVABLE", f"La plaque {plaque} n’existe pas.", "numero")
        n = int(plaque)
        ligne = fiche.setdefault("suivi", {}).setdefault(str(n), dict(SUIVI_VIDE))
        ligne.update(modif)
        fiche["statut"] = statut_chapitre(fiche)
        ecrire_atelier(atelier)
    return ligne_plaque(numero, fiche, n)


# ======================================================================
# 4.23 et 4.24  Plaque de calibrage (F11)
# ======================================================================
BANDES_NOMS = ("Points fins", "Standard", "Points larges")
CALIBRAGE_COUCHE, CALIBRAGE_PREMIERE = "0,10 mm", "0,20 mm"
CALIBRAGE_CONSIGNE = "Touchez les 3 bandes et choisissez la plus lisible."
MSG_BANDE = "Choisissez la bande 1, 2 ou 3."
EPAISSEUR_CALIBRAGE = (1, 10)


def lire_epaisseur(corps, defaut) -> float:
    if "epaisseur" not in corps or corps["epaisseur"] is None:
        return defaut
    v = corps["epaisseur"]
    try:
        if isinstance(v, bool):
            raise ValueError
        v = float(str(v).replace(",", "."))
    except ValueError:
        v = math.nan
    if not (EPAISSEUR_CALIBRAGE[0] <= v <= EPAISSEUR_CALIBRAGE[1]):
        erreur(400, "REGLAGE_INVALIDE",
               f"L’épaisseur doit être comprise entre {EPAISSEUR_CALIBRAGE[0]} et {EPAISSEUR_CALIBRAGE[1]} mm.", "epaisseur")
    return v


@app.post("/api/calibrage")
def calibrage(corps: dict | None = Body(None)):
    if corps is None:
        corps = {}
    if not isinstance(corps, dict):
        erreur(400, "REGLAGE_INVALIDE", "Envoyez la requête au format JSON.")
    if "kit" in corps and not isinstance(corps["kit"], bool):
        erreur(400, "REGLAGE_INVALIDE", "L’option « kit » doit valoir true ou false.", "kit")
    cfg = lire_reglages()[0]
    epaisseur = lire_epaisseur(corps, cfg.epaisseur)
    cfg = replace(cfg, epaisseur=epaisseur)

    dossier = dossier_donnees() / "calibrage"
    travail = None
    try:
        dossier.mkdir(parents=True, exist_ok=True)
        travail = Path(tempfile.mkdtemp(prefix=".cal_", dir=dossier))
        bp.calibration(travail, cfg, apercu=True, log=lambda *_: None)
        for nom in ("CALIBRAGE.stl", "CALIBRAGE.svg"):
            os.replace(travail / nom, dossier / nom)         # les anciens fichiers sont remplacés d'un coup
    except OSError:
        erreur(500, "DOSSIER_INACCESSIBLE", MSG_DOSSIER)
    except Exception:
        journal.exception("Échec de la plaque de calibrage")
        erreur(500, "CALIBRAGE_ECHOUE", "Impossible de créer la plaque de calibrage. Réessayez.")
    finally:
        if travail is not None:
            shutil.rmtree(travail, ignore_errors=True)

    # Durée : même estimation que pour une plaque (volume / débit), sur la plaque 90 × 50 mm.
    bandes, _ = bp.calibration_features(cfg)
    points = sum(len(pts) for _, pts in bandes)
    calc = replace(cfg, minutes_par_plaque=0, encoche=bp.CALIBRAGE_COIN)
    forme = SimpleNamespace(W=bp.CALIBRAGE_W, H=bp.CALIBRAGE_H)
    try:
        minutes = arrondi(bp.minutes_per_plate(calc, forme, points))
    except SystemExit:                                       # imprimante « perso » sans plateau
        minutes = arrondi(bp.minutes_per_plate(replace(bp.Config(), epaisseur=epaisseur), forme, points))
    return {
        "dimensions": {"largeur": nombre(bp.CALIBRAGE_W), "hauteur": nombre(bp.CALIBRAGE_H),
                       "epaisseur": nombre(epaisseur)},
        "duree_estimee_min": minutes,
        "hauteur_couche": CALIBRAGE_COUCHE, "premiere_couche": CALIBRAGE_PREMIERE,
        "bandes": [{"bande": i, "nom": BANDES_NOMS[i - 1], "diametre_point": d, "hauteur_point": h}
                   for i, (d, h) in enumerate(bp.CALIBRAGE_BANDES, 1)],
        "fichiers": [{"nom": nom, "type": nom[-3:], "url": f"/api/fichiers/calibrage/{nom}"}
                     for nom in ("CALIBRAGE.stl", "CALIBRAGE.svg")],
        "consigne": CALIBRAGE_CONSIGNE,
    }


@app.post("/api/calibrage/appliquer")
def appliquer_calibrage(corps: dict | None = Body(None)):
    bande = corps.get("bande") if isinstance(corps, dict) else None
    if isinstance(bande, str) and bande.strip().isdigit():
        bande = int(bande)
    if isinstance(bande, bool) or not isinstance(bande, int) or not 1 <= bande <= len(bp.CALIBRAGE_BANDES):
        erreur(400, "BANDE_INVALIDE", MSG_BANDE, "bande")
    diametre, hauteur = bp.CALIBRAGE_BANDES[bande - 1]
    cfg, finitions, application = lire_reglages()
    cfg = replace(cfg, diametre_point=diametre, hauteur_point=hauteur)
    enregistrer_reglages(cfg, finitions, application)
    return reglages_json(cfg, finitions, application)


# ======================================================================
# 4.25 et 4.26  Imprimante du réseau (OctoPrint, Moonraker/Klipper)
# ======================================================================
TYPES_IMPRIMANTE = {"octoprint": "OctoPrint", "moonraker": "Moonraker"}
MSG_ADRESSE = "Indiquez une adresse comme http://192.168.1.50 ou http://octopi.local"
MSG_CLE_REFUSEE = "La clé API est refusée par l’imprimante. Vérifiez-la dans les réglages d’OctoPrint."
MSG_TRANCHEUR = ("PrusaSlicer n’est pas installé sur cet ordinateur. "
                 "Téléchargez les STL et ouvrez-les dans votre trancheur.")
MSG_OCCUPEE = "L’imprimante est déjà en train d’imprimer."
MSG_AUCUN_FICHIER = "Choisissez au moins une plaquette à envoyer."
DELAI_TEST = httpx.Timeout(6.0)                             # connexion, réponse : 6 s au plus
DELAI_ENVOI = httpx.Timeout(60.0, connect=6.0)             # un G-code de quelques Mo sur le réseau local
DELAI_DECOUPE = 600                                        # secondes, pour une plaque
HAUTEUR_COUCHE = "0.12"
CLE_API_MAX = 200


def creer_client_http() -> httpx.Client:
    """Le seul endroit où le serveur ouvre une connexion vers l'imprimante (les tests le remplacent)."""
    return httpx.Client(timeout=DELAI_TEST, follow_redirects=False)


def trouver_trancheur():
    """Chemin de PrusaSlicer en ligne de commande (PATH, ou variable PRUSA_SLICER), sinon None."""
    return (os.environ.get("PRUSA_SLICER")
            or shutil.which("prusa-slicer") or shutil.which("prusa-slicer-console"))


def decouper_gcode(trancheur, stl: Path, gcode: Path):
    """Commande de la § 4.26 : prusa-slicer --export-gcode --layer-height 0.12. Lève OSError si le
    programme est introuvable, CalledProcessError ou TimeoutExpired s'il échoue."""
    profil = os.environ.get("PRUSA_PROFIL", "").strip()     # profil .ini exporté de PrusaSlicer (imprimante, filament)
    if profil and not Path(profil).is_file():
        raise OSError("profil PrusaSlicer introuvable")      # DECOUPE_ECHOUEE (pas TRANCHEUR_ABSENT)
    option_profil = ["--load", profil] if profil else []     # avant --layer-height : la hauteur de couche l'emporte
    subprocess.run([trancheur, "--export-gcode", *option_profil, "--layer-height", HAUTEUR_COUCHE,
                    "-o", str(gcode), str(stl)], check=True, capture_output=True, timeout=DELAI_DECOUPE)


def adresse_imprimante(brut) -> str:
    """http://192.168.1.50/ -> http://192.168.1.50 (ADRESSE_INVALIDE si ce n'est pas une adresse web)."""
    invalide = lambda: erreur(400, "ADRESSE_INVALIDE", MSG_ADRESSE, "url")
    if not isinstance(brut, str) or not brut.strip() or len(brut.strip()) > 200:
        invalide()
    adresse = brut.strip()
    try:
        p = urlsplit(adresse)
        port = p.port                                       # lève ValueError si le port est faux
    except ValueError:
        invalide()
    if (p.scheme not in ("http", "https") or not p.hostname or p.username is not None
            or p.password is not None or p.query or p.fragment or re.search(r"\s", adresse)):
        invalide()
    return f"{p.scheme}://{p.netloc}{p.path.rstrip('/')}"


def lire_imprimante(corps):
    """(type, adresse, clé API) d'une requête. La clé API ne sort jamais de cette fonction vers une réponse."""
    if not isinstance(corps, dict):
        erreur(400, "REGLAGE_INVALIDE", "Envoyez la requête au format JSON (un objet).")
    type_ = corps.get("type") or "octoprint"
    if type_ not in TYPES_IMPRIMANTE:
        erreur(400, "REGLAGE_INVALIDE", "Choisissez OctoPrint ou Moonraker.", "type")
    adresse = adresse_imprimante(corps.get("url"))
    cle = corps.get("cle_api")
    cle = "" if cle is None else cle
    if not isinstance(cle, str) or len(cle.strip()) > CLE_API_MAX or not cle.strip().isprintable():
        erreur(400, "REGLAGE_INVALIDE", "La clé API n’est pas valide.", "cle_api")
    return type_, adresse, cle.strip()


def imprimante_inaccessible(adresse, deja=0):
    suite = f" {deja} fichier(s) avaient déjà été envoyés." if deja else ""
    erreur(502, "IMPRIMANTE_INACCESSIBLE",
           f"Imprimante inaccessible sur {adresse}. Vérifiez qu’elle est allumée et sur le même réseau.{suite}", "url")


def appeler_imprimante(requete, adresse, deja=0):
    """Exécute un appel HTTP vers l'imprimante et traduit les échecs en erreurs du contrat.
    Journal : seulement le type d'incident, jamais l'adresse complète, l'en-tête ni la réponse."""
    try:
        reponse = requete()
    except httpx.TimeoutException:
        journal.warning("Imprimante : délai dépassé")
        imprimante_inaccessible(adresse, deja)
    except (httpx.HTTPError, ValueError) as e:
        journal.warning("Imprimante : %s", type(e).__name__)
        imprimante_inaccessible(adresse, deja)
    if reponse.status_code in (401, 403):
        erreur(502, "CLE_API_REFUSEE", MSG_CLE_REFUSEE, "cle_api")
    if reponse.status_code == 409:                           # OctoPrint : imprimante occupée ou fichier verrouillé
        suite = f" {deja} fichier(s) avaient déjà été envoyés." if deja else ""
        erreur(409, "IMPRIMANTE_OCCUPEE", MSG_OCCUPEE + suite)
    if not 200 <= reponse.status_code < 300:
        journal.warning("Imprimante : réponse %s", reponse.status_code)
        imprimante_inaccessible(adresse, deja)
    return reponse


def entetes_imprimante(cle):
    return {"X-Api-Key": cle} if cle else {}


def version_imprimante(type_, reponse):
    """Numéro de version annoncé par l'imprimante ; None si la réponse n'est pas celle d'une imprimante."""
    try:
        data = reponse.json()
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    if type_ == "octoprint":
        v = data.get("server") or data.get("text")
    else:
        resultat = data.get("result")
        v = resultat.get("moonraker_version") if isinstance(resultat, dict) else None
    return str(v)[:50] if v else None


@app.post("/api/imprimante/test")
def tester_imprimante(corps: dict | None = Body(None)):
    type_, adresse, cle = lire_imprimante(corps)
    chemin = "/api/version" if type_ == "octoprint" else "/server/info"
    with creer_client_http() as http:
        reponse = appeler_imprimante(
            lambda: http.get(adresse + chemin, headers=entetes_imprimante(cle), timeout=DELAI_TEST), adresse)
    version = version_imprimante(type_, reponse)
    if version is None:                                      # un autre site web a répondu
        imprimante_inaccessible(adresse)
    return {"statut": "en_ligne", "type": type_, "version": version,
            "message": "Connexion réussie. L’imprimante répond sur le réseau local."}


def lire_fichiers_a_envoyer(corps, dossier: Path) -> list:
    brut = corps.get("fichiers")
    if brut is None or brut == []:
        erreur(400, "AUCUN_FICHIER", MSG_AUCUN_FICHIER, "fichiers")
    if not isinstance(brut, list) or not all(isinstance(x, str) for x in brut):
        erreur(400, "REGLAGE_INVALIDE", "« fichiers » doit être une liste de noms de fichiers.", "fichiers")
    noms = list(dict.fromkeys(brut))                         # sans doublon, dans l'ordre demandé
    for nom in noms:
        chemin = dossier / nom if NOM_SIMPLE.fullmatch(nom) else None
        if (chemin is None or chemin.suffix.lower() != ".stl" or not chemin.is_file()
                or chemin.resolve().parent != dossier.resolve()):
            erreur(404, "FICHIER_INTROUVABLE", f"Le fichier « {nom[:80]} » n’existe pas dans ce chapitre.", "fichiers")
    return noms


@app.post("/api/imprimante/envoyer")
def envoyer_imprimante(corps: dict | None = Body(None)):
    if not isinstance(corps, dict):
        erreur(400, "REGLAGE_INVALIDE", "Envoyez la requête au format JSON (un objet).")
    numero = str(corps.get("chapitre", "")).strip()
    fiche_generee(numero)                                    # 404 CHAPITRE_INTROUVABLE
    dossier = dossier_genere(numero)
    noms = lire_fichiers_a_envoyer(corps, dossier)           # 400 AUCUN_FICHIER, 404 FICHIER_INTROUVABLE
    type_, adresse, cle = lire_imprimante(corps)             # 400 ADRESSE_INVALIDE
    demarrer = corps.get("demarrer", True)
    if not isinstance(demarrer, bool):
        erreur(400, "REGLAGE_INVALIDE", "« demarrer » doit valoir true ou false.", "demarrer")
    trancheur = trouver_trancheur()
    if not trancheur:
        erreur(500, "TRANCHEUR_ABSENT", MSG_TRANCHEUR)

    envois = []
    with tempfile.TemporaryDirectory(prefix="gcode_") as tmp, creer_client_http() as http:
        for i, nom in enumerate(noms):
            gcode = Path(tmp) / (Path(nom).stem + ".gcode")
            try:
                decouper_gcode(trancheur, dossier / nom, gcode)
                if not gcode.is_file() or gcode.stat().st_size == 0:
                    raise OSError("G-code vide")
            except FileNotFoundError:
                erreur(500, "TRANCHEUR_ABSENT", MSG_TRANCHEUR)
            except (OSError, subprocess.SubprocessError) as e:
                journal.warning("Découpe de %s : %s", nom, type(e).__name__)
                erreur(500, "DECOUPE_ECHOUEE", f"La découpe de « {nom} » en G-code a échoué. "
                       "Vérifiez PrusaSlicer, ou téléchargez le STL et ouvrez-le dans votre trancheur.", "fichiers")
            lancer_maintenant = demarrer and i == 0          # une seule impression à la fois sur la machine
            with open(gcode, "rb") as f:
                contenu = f.read()
            if type_ == "octoprint":
                url, data = adresse + "/api/files/local", {
                    "select": "true" if lancer_maintenant else "false",
                    "print": "true" if lancer_maintenant else "false"}
            else:
                url, data = adresse + "/server/files/upload", {"print": "true" if lancer_maintenant else "false"}
            appeler_imprimante(
                lambda: http.post(url, headers=entetes_imprimante(cle), data=data, timeout=DELAI_ENVOI,
                                  files={"file": (gcode.name, contenu, "application/octet-stream")}),
                adresse, deja=len(envois))
            envois.append({"fichier": nom, "gcode": gcode.name, "etat": "envoye"})

    suite = (", impression démarrée." if len(noms) == 1 else ", impression de la première plaquette démarrée."
             ) if demarrer else " (file d’attente)."
    return {"statut": "envoye", "envois": envois,
            "message": f"{len(envois)} fichier(s) envoyé(s) sur {adresse}{suite}"}


# En dernier : "/" sert frontend/index.html, et le reste du dossier (css, js, pages).
# Les routes /api/... déclarées plus haut passent donc en premier.
app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
