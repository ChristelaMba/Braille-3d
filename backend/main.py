"""Serveur Braille 3D : sert le frontend et expose l'API (http://localhost:8000).

Le contrat est docs/Contrat_API.md. Le moteur (braille_plates.py) n'est pas modifié :
quand un nom ou un message diffère du contrat, c'est ce fichier qui traduit.
"""
import json
import math
import os
import re
import shutil
import sys
import tempfile
import threading
import uuid
from configparser import ConfigParser, Error as ConfigError
from dataclasses import fields, replace
from datetime import date
from pathlib import Path

from fastapi import Body, FastAPI, File, Form, HTTPException, Response, UploadFile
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
        cfg, _, _ = lire_reglages()
    else:
        cfg, _, _ = lire_corps_reglages(corps["reglages"])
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


# En dernier : "/" sert frontend/index.html, et le reste du dossier (css, js, pages).
# Les routes /api/... déclarées plus haut passent donc en premier.
app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
