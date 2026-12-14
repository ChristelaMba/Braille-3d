"""braille_plates.py - cours (texte) -> plaques braille 3D (fichiers STL).

Toutes les dimensions sont en millimetres. Par defaut la plaque fait 170 x 170 x 3 mm
pour tenir sur n'importe quelle imprimante courante (plateau >= 180 x 180 mm).
Format du plan (Ender 3) : --imprimante ender3 --largeur 220 --hauteur 180.
Points braille standard : 1,6 mm de diametre, 0,8 mm de haut, cellules de 6 mm,
lignes de 10 mm. L'utilisateur peut tout
changer : imprimante, taille et epaisseur des plaques, materiau, marges,
dimensions des points. Le nombre de caracteres par ligne et de lignes par
plaque est recalcule automatiquement.

Utilisation rapide :
    python braille_plates.py cours.txt 1 "L'ordinateur"
    python braille_plates.py cours.txt 1 "L'ordinateur" --imprimante bambu_a1 --materiau PETG
    python braille_plates.py cours.txt 1 "Titre" --largeur 200 --hauteur 150 --epaisseur 2.5
    python braille_plates.py cours.txt 1 "Titre" --config mes_reglages.ini
    python braille_plates.py --creer-config mes_reglages.ini   (fichier a modifier)
    python braille_plates.py --liste                           (imprimantes, materiaux)
    python braille_plates.py --fenetre                         (petite fenetre)
Options utiles : --simulation (recapitulatif sans generer), --apercu (image SVG
de chaque plaque, pour verifier sans imprimer).
Autres options :
    --plaques 1-3 | 2,5,7   ne generer que ces plaques (numerotation globale conservee)
    --sans-transcription    ne pas ecrire CHn_Plaque_i.txt (texte en clair de chaque plaque)
    --zip                   archive CHn_plaques.zip (STL, SVG, TXT, fiche, recapitulatif)
    --calibrage             CALIBRAGE.stl : plaque de 3 bandes pour choisir la taille des points
Fichiers : CHn_Plaque_i.stl/.svg/.txt, CHn_recapitulatif.txt, CHn_fiche_impression.md
(tableau a cocher pour suivre l'impression).

Dependances : pip install numpy trimesh shapely manifold3d mapbox_earcut
Facultatif : liblouis (traduction braille officielle), pypdf (.pdf), python-docx (.docx)
"""
import argparse, configparser, math, re, sys, unicodedata
from dataclasses import dataclass, fields, replace
from pathlib import Path

# ======================================================================
# 1. PRESETS : imprimantes et materiaux
# ======================================================================
# plateau_x, plateau_y en mm ; debit = debit de plastique "realiste" en mm3/s
# (sert seulement a estimer la duree ; le logiciel de decoupe donne la vraie duree)
IMPRIMANTES = {
    "inconnue":     ("Imprimante inconnue (petit plateau courant 180 x 180 mm)", 180, 180, 6),
    "ender3":       ("Creality Ender 3 / Ender 3 V2 / Ender 3 Pro", 220, 220, 5),
    "ender3v3":     ("Creality Ender 3 V3 / V3 SE / V3 KE",         220, 220, 12),
    "k1":           ("Creality K1 / K1C",                           220, 220, 18),
    "prusa_mk4":    ("Prusa MK4 / MK4S / MK3S+",                    250, 210, 12),
    "prusa_mini":   ("Prusa MINI+",                                 180, 180, 8),
    "bambu_a1":     ("Bambu Lab A1",                                256, 256, 18),
    "bambu_a1mini": ("Bambu Lab A1 mini",                           180, 180, 18),
    "bambu_p1s":    ("Bambu Lab P1S / P1P / X1C",                   256, 256, 20),
    "kobra2":       ("Anycubic Kobra 2 / Kobra 2 Neo",              220, 220, 10),
    "neptune4":     ("Elegoo Neptune 4 / 4 Pro",                    225, 225, 12),
    "perso":        ("Imprimante personnalisee (saisir plateau_x / plateau_y)", None, None, 8),
}

# temperature buse, temperature plateau, ventilateur, facteur de vitesse, conseil, densite (g/cm3)
MATERIAUX = {
    "PLA":  ("190-215 C", "55-60 C",  "100 %",  1.0,
             "Recommande. Le plus facile, rigide, sans odeur. Ideal pour le braille.", 1.24),
    "PETG": ("230-245 C", "70-85 C",  "30-50 %", 0.8,
             "Plus solide et resistant a la chaleur ; un peu de fils possibles entre les points.", 1.27),
    "ABS":  ("240-255 C", "95-110 C", "0-20 %", 0.9,
             "Imprimante fermee conseillee ; odeurs ; peut se deformer (gauchir).", 1.04),
    "ASA":  ("240-260 C", "90-105 C", "0-30 %", 0.9,
             "Comme l'ABS mais resiste au soleil ; imprimante fermee conseillee.", 1.07),
    "TPU":  ("220-235 C", "40-60 C",  "50 %",   0.3,
             "Deconseille : matiere souple, les points s'ecrasent sous le doigt.", 1.21),
}

# Normes braille usuelles (Marburg / NF / ADA) - servent aux avertissements
NORMES = {
    "diametre_point": (1.2, 1.9),   # mm
    "hauteur_point":  (0.4, 1.0),   # 0,5 mm en embossage papier, plus en impression 3D
    "ecart_points":   (2.2, 2.7),
    "pas_cellule":    (5.5, 7.6),
    "pas_ligne":      (9.5, 11.5),
}


# ======================================================================
# 2. CONFIGURATION (une seule source de verite)
# ======================================================================
@dataclass
class Config:
    # --- imprimante ---
    imprimante: str = "inconnue"  # par defaut : tient sur toutes les imprimantes courantes
    plateau_x: float = 0          # 0 = valeur du preset
    plateau_y: float = 0
    diametre_buse: float = 0.4
    debit: float = 0              # mm3/s ; 0 = valeur du preset
    # --- plaque ---
    largeur: float = 170          # 170 x 170 : tient sur un plateau de 180 x 180 (le plus petit courant)
    hauteur: float = 170
    epaisseur: float = 3.0
    taille_auto: bool = False     # True = plaque la plus grande possible sur le plateau
    marge: float = 10             # bord de plaque -> premier point
    marge_plateau: float = 0      # espace a laisser libre autour de la plaque sur le plateau
    entete: float = 20            # zone d'en-tete (2 lignes braille)
    pied: float = 15              # zone de pied de page (numero + "...")
    encoche: float = 15           # coin haut-droit coupe (0 = pas d'encoche)
    # --- braille ---
    diametre_point: float = 1.6
    hauteur_point: float = 0.8
    ecart_points: float = 2.5     # entre 2 points d'une meme cellule
    pas_cellule: float = 6.0      # d'une cellule a la suivante
    pas_ligne: float = 10.0       # d'une ligne a la suivante
    forme_point: str = "dome"     # "dome" (arrondi, plus agreable) ou "cylindre"
    table_braille: str = "fr-bfu-comp6.utb"
    # --- impression ---
    materiau: str = "PLA"
    minutes_par_plaque: float = 0  # 0 = estimation automatique ; sinon valeur mesuree
    plaques: str = ""             # "" = toutes ; "1-3" ou "2,5,7" = seulement ces plaques
    prix_kg_fcfa: float = 20000   # prix d'un kg de filament, pour estimer le cout
    transcription: bool = True    # ecrit CHn_Plaque_i.txt (texte en clair de chaque plaque)

    # ---- valeurs calculees ----
    def preset(self):
        if self.imprimante not in IMPRIMANTES:
            raise SystemExit(f"Imprimante inconnue : {self.imprimante}. "
                             f"Choix : {', '.join(IMPRIMANTES)}")
        return IMPRIMANTES[self.imprimante]

    @property
    def bed(self):
        _, px, py, _ = self.preset()
        x, y = self.plateau_x or px, self.plateau_y or py
        if not x or not y:
            raise SystemExit("Imprimante 'perso' : indiquez plateau_x et plateau_y (en mm).")
        return float(x), float(y)

    @property
    def flow(self):
        return (self.debit or self.preset()[3]) * MATERIAUX[self.materiau][3]

    @property
    def cell_w(self):  # largeur physique d'une cellule (bord a bord)
        return self.ecart_points + self.diametre_point

    @property
    def cell_h(self):
        return 2 * self.ecart_points + self.diametre_point


def _convert(f, value):
    if f.type in (bool, "bool"):
        return str(value).strip().lower() in ("1", "true", "oui", "vrai", "yes")
    if f.type in (float, "float"):
        return float(str(value).replace(",", "."))
    return str(value).strip()


SECTIONS = {
    "imprimante": ["imprimante", "plateau_x", "plateau_y", "diametre_buse", "debit"],
    "plaque": ["largeur", "hauteur", "epaisseur", "taille_auto", "marge", "marge_plateau",
               "entete", "pied", "encoche"],
    "braille": ["diametre_point", "hauteur_point", "ecart_points", "pas_cellule",
                "pas_ligne", "forme_point", "table_braille"],
    "impression": ["materiau", "minutes_par_plaque", "plaques", "transcription",
                   "prix_kg_fcfa"],
}

AIDE = {
    "imprimante": "modele (voir --liste) ; 'perso' pour saisir le plateau a la main",
    "plateau_x": "largeur utile du plateau en mm (0 = valeur du modele)",
    "plateau_y": "profondeur utile du plateau en mm (0 = valeur du modele)",
    "diametre_buse": "diametre de la buse (0.4 mm sur presque toutes les imprimantes)",
    "debit": "debit realiste en mm3/s pour estimer la duree (0 = valeur du modele)",
    "largeur": "largeur de la plaque en mm",
    "hauteur": "hauteur (profondeur) de la plaque en mm",
    "epaisseur": "epaisseur du support, sans les points (2 a 3 mm conseille)",
    "taille_auto": "oui = plaque la plus grande possible sur le plateau",
    "marge": "espace vide entre le bord de la plaque et le texte",
    "marge_plateau": "espace a laisser libre autour de la plaque sur le plateau (0 = la plaque peut aller jusqu'au bord)",
    "entete": "hauteur reservee a l'en-tete (numero de plaque + titre)",
    "pied": "hauteur reservee au pied de page (numero en relief + '...')",
    "encoche": "taille du coin coupe en haut a droite (repere d'orientation), 0 = aucun",
    "diametre_point": "diametre d'un point braille (norme : 1,4 a 1,6 mm)",
    "hauteur_point": "hauteur d'un point (0,5 mm sur papier ; 0,6 a 0,8 mm en impression 3D)",
    "ecart_points": "distance entre deux points d'une meme cellule (norme : 2,5 mm)",
    "pas_cellule": "distance d'une lettre a la suivante (norme : 6 a 6,2 mm)",
    "pas_ligne": "distance d'une ligne a la suivante (norme : 10 mm)",
    "forme_point": "dome (arrondi, conseille) ou cylindre",
    "table_braille": "table liblouis utilisee si liblouis est installe",
    "materiau": "PLA, PETG, ABS, ASA ou TPU",
    "minutes_par_plaque": "duree reelle mesuree (0 = estimation automatique)",
    "plaques": "numeros des plaques a generer, ex. 1-3 ou 2,5,7 (vide = toutes)",
    "prix_kg_fcfa": "prix d'un kg de filament en FCFA (sert a estimer le cout des plaques)",
    "transcription": "oui = ecrit un fichier .txt avec le texte en clair de chaque plaque",
}


def write_config(path, cfg=None):
    cfg = cfg or Config()
    lines = ["# Reglages des plaques braille. Modifiez les valeurs puis lancez :",
             "#   python braille_plates.py cours.txt 1 \"Titre\" --config " + Path(path).name,
             "# Toutes les dimensions sont en millimetres.", ""]
    for sec, keys in SECTIONS.items():
        lines.append(f"[{sec}]")
        for k in keys:
            v = getattr(cfg, k)
            if isinstance(v, bool): v = "oui" if v else "non"
            lines += [f"# {AIDE[k]}", f"{k} = {v}"]
        lines.append("")
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def load_config(path, cfg):
    cp = configparser.ConfigParser()
    if not cp.read(path, encoding="utf-8"):
        raise SystemExit(f"Fichier de configuration introuvable : {path}")
    byname = {f.name: f for f in fields(Config)}
    changes = {}
    for sec in cp.sections():
        for k, v in cp.items(sec):
            if k not in byname:
                raise SystemExit(f"{path} : parametre inconnu '{k}' (section [{sec}])")
            changes[k] = _convert(byname[k], v)
    return replace(cfg, **changes)


# ======================================================================
# 3. MISE EN PAGE CALCULEE A PARTIR DE LA CONFIGURATION
# ======================================================================
@dataclass
class Layout:
    W: float; H: float; cols: int; rows: int
    head_lines: list      # [(y_centre_rangee_1, nb_cellules), ...]
    body_top: float       # y du centre de la rangee du haut, ligne 0
    warnings: list
    rotate_hint: bool = False

    @property
    def capacity(self):
        return self.cols * self.rows


def _fits_notch(cfg, W, H, x, y):
    """True si un point de centre (x, y) reste hors de l'encoche (+1 mm de securite)."""
    r = cfg.diametre_point / 2
    if cfg.encoche <= 0: return True
    return (x + r) + (y + r) <= W + H - cfg.encoche - 1.0 * math.sqrt(2)


def _cells_on_line(cfg, W, H, y_top):
    """Nombre de cellules qui tiennent sur une ligne dont la rangee du haut est a y_top."""
    r, n = cfg.diametre_point / 2, 0
    while True:
        x_right = cfg.marge + r + n * cfg.pas_cellule + cfg.ecart_points
        if x_right + r > W - cfg.marge or not _fits_notch(cfg, W, H, x_right, y_top):
            return n
        n += 1


def compute_layout(cfg):
    warn = []
    bx, by = cfg.bed
    free_x, free_y = bx - 2 * cfg.marge_plateau, by - 2 * cfg.marge_plateau
    W, H = cfg.largeur, cfg.hauteur
    if cfg.taille_auto:                       # on garde au moins 5 mm de chaque cote
        W, H = bx - 2 * max(5, cfg.marge_plateau), by - 2 * max(5, cfg.marge_plateau)
    rotate = False
    if not (W <= free_x and H <= free_y):
        if H <= free_x and W <= free_y:
            rotate = True
            warn.append("La plaque ne tient que tournee de 90 degres : tournez-la dans le "
                        "logiciel de decoupe (trancheur).")
        else:
            raise SystemExit(
                f"La plaque {W:g} x {H:g} mm ne tient pas sur le plateau {bx:g} x {by:g} mm "
                f"(avec {cfg.marge_plateau:g} mm de marge). Reduisez largeur/hauteur ou "
                f"utilisez --taille-auto.")
    if max(W, H) > max(free_x, free_y) - 6:
        warn.append("La plaque occupe presque tout le plateau : bien regler (niveler) le "
                    "plateau, et pas de bordure (brim) possible.")
    r = cfg.diametre_point / 2
    # en-tete : autant de lignes (max 2) que la zone le permet
    n_head = 0 if cfg.entete < cfg.cell_h else min(2, int((cfg.entete - cfg.cell_h) // cfg.pas_ligne) + 1)
    head = []
    for k in range(n_head):
        y = H - cfg.marge - r - k * cfg.pas_ligne
        head.append((y, _cells_on_line(cfg, W, H, y)))
    # corps du texte
    body_top = H - cfg.marge - cfg.entete - r
    zone_h = H - 2 * cfg.marge - cfg.entete - cfg.pied
    rows = int((zone_h - cfg.cell_h) // cfg.pas_ligne) + 1 if zone_h >= cfg.cell_h else 0
    cols = _cells_on_line(cfg, W, H, body_top)
    if rows < 1 or cols < 1:
        raise SystemExit(f"Plaque trop petite : {cols} cellules x {rows} lignes. "
                         "Agrandissez la plaque ou reduisez les marges.")
    if cols < 15:
        warn.append(f"Seulement {cols} caracteres par ligne : beaucoup de mots seront coupes.")

    # controles de normes et d'imprimabilite
    for k, (lo, hi) in NORMES.items():
        v = getattr(cfg, k)
        if not lo <= v <= hi:
            warn.append(f"{k} = {v:g} mm est hors de la plage usuelle ({lo:g} a {hi:g} mm) : "
                        "lecture au doigt difficile.")
    if cfg.ecart_points - cfg.diametre_point < 0.6:
        warn.append("Points trop rapproches : ils risquent de se coller a l'impression.")
    if cfg.pas_cellule - cfg.cell_w < 1.5:
        warn.append("Cellules trop rapprochees : le lecteur confondra les lettres.")
    if cfg.diametre_point < 2.5 * cfg.diametre_buse:
        warn.append(f"Points de {cfg.diametre_point:g} mm pour une buse de "
                    f"{cfg.diametre_buse:g} mm : points mal formes (prevoir >= "
                    f"{2.5*cfg.diametre_buse:.1f} mm ou une buse plus fine).")
    if cfg.epaisseur < 1.5:
        warn.append("Epaisseur < 1,5 mm : la plaque risque de se tordre ou de casser.")
    if cfg.materiau == "TPU":
        warn.append(MATERIAUX["TPU"][4])
    if head and head[0][1] < 20:
        warn.append("En-tete tres court : le titre sera tronque.")
    return Layout(W, H, cols, rows, head, body_top, warn, rotate)


# ======================================================================
# 4. TEXTE -> BRAILLE
# ======================================================================
BLANK = "⠀"
ELLIPSIS = "⠲⠲⠲"
_FB = dict(zip("abcdefghijklmnopqrstuvwxyz", "⠁⠃⠉⠙⠑⠋⠛⠓⠊⠚⠅⠇⠍⠝⠕⠏⠟⠗⠎⠞⠥⠧⠺⠭⠽⠵"))
_FB.update({"é": "⠿", "à": "⠷", "è": "⠮", "ù": "⠾", "â": "⠡", "ê": "⠣", "î": "⠩", "ô": "⠹",
            "û": "⠱", "ç": "⠯", "ë": "⠫", "ï": "⠻", "ü": "⠳", "œ": "⠪", "æ": "⠁⠑",
            ".": "⠲", ",": "⠂", ";": "⠆", ":": "⠒", "?": "⠢", "!": "⠖", "'": "⠄",
            "-": "⠤", "(": "⠦", ")": "⠴", '"': "⠶", "«": "⠶", "»": "⠶", "/": "⠌",
            "%": "⠐⠬", "€": "⠘⠑", "@": "⠜", "&": "⠐⠿", "+": "⠠⠖", "=": "⠠⠶", "*": "⠔",
            "[": "⠘⠦", "]": "⠴⠃", "°": "⠐⠕", "#": "⠐⠼", "_": "⠐⠤", "<": "⠐⠣", ">": "⠐⠜",
            "–": "⠤⠤", "—": "⠸⠤", "•": "⠸⠲"})
# Chiffres en braille francais : prefixe numerique + notation Antoine
_DIG = dict(zip("1234567890", "⠡⠣⠩⠹⠱⠫⠻⠳⠪⠼"))
CAP, CAPS_WORD, NUM = "⠨", "⠨⠨", "⠠"

_CLEAN = {"’": "'", "‘": "'", "ʼ": "'", "“": '"', "”": '"',
          " ": " ", " ": " ", " ": " ", "­": "", "•": "•"}


def clean_text(text):
    text = "".join(_CLEAN.get(c, c) for c in unicodedata.normalize("NFC", text))
    # NFKC pour les ligatures (ﬁ), exposants, "…" -> "..." ; on garde œ/æ
    return "".join(unicodedata.normalize("NFKC", c) if c not in "œŒæÆ•«»" else c for c in text)


IGNORED = set()   # caracteres qu'on n'a pas su traduire (signales a la fin)
_LOUIS = None


def _louis():
    global _LOUIS
    if _LOUIS is None:
        try:
            import louis
            _LOUIS = louis
        except Exception:
            _LOUIS = False
    return _LOUIS


def to_braille(text, table="fr-bfu-comp6.utb"):
    """Texte -> braille Unicode. liblouis si installe, sinon repli integre (braille
    francais integral, sans abreges)."""
    text = clean_text(text)
    louis = _louis()
    if louis:
        try:
            # IMPORTANT : sans ce mode, liblouis renvoie des caracteres ASCII et
            # aucun point n'etait genere (bug de la version precedente).
            out = louis.translateString([table], text, mode=louis.dotsIO | louis.ucBrl)
            return out.replace(" ", BLANK)
        except Exception as e:
            print(f"[liblouis indisponible : {e} -> traduction integree]", file=sys.stderr)
    out = []
    for word in re.split(r"(\s+)", text):
        if not word: continue
        if word.isspace():
            out.append(BLANK); continue
        letters = [c for c in word if c.isalpha()]
        all_caps = len(letters) > 1 and all(c.isupper() for c in letters)
        if all_caps: out.append(CAPS_WORD)
        in_num = False
        for i, ch in enumerate(word):
            if ch.isdigit():
                out.append(("" if in_num else NUM) + _DIG[ch]); in_num = True; continue
            if in_num and ch in ",." and i + 1 < len(word) and word[i + 1].isdigit():
                out.append(_FB[ch]); continue          # 12,5 : la virgule reste dans le nombre
            in_num = False
            low = ch.lower()
            if low in _FB:
                out.append((CAP if ch.isupper() and not all_caps else "") + _FB[low])
            else:
                IGNORED.add(ch)
    return "".join(out)


def wrap(braille, width):
    """Retourne une liste de lignes de <= width cellules."""
    lines, cur = [], ""
    for w in re.split(f"[ {BLANK}]+", braille.strip(" " + BLANK)):
        while len(w) > width:                       # mot trop long : coupe dure
            if cur: lines.append(cur); cur = ""
            lines.append(w[:width]); w = w[width:]
        if not w: continue
        if not cur: cur = w
        elif len(cur) + 1 + len(w) <= width: cur += BLANK + w
        else: lines.append(cur); cur = w
    if cur: lines.append(cur)
    return lines


# ======================================================================
# 5. LECTURE DU COURS (.txt / .md / .docx / .pdf)
# ======================================================================
def _read_raw(path):
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".docx":
        try:
            import docx
        except ImportError:
            raise SystemExit("Pour lire un .docx : pip install python-docx")
        out = []
        for para in docx.Document(p).paragraphs:
            t = para.text.strip()
            if not t: continue
            out.append(("# " + t) if para.style.name.lower().startswith(("heading", "titre")) else t)
        return "\n\n".join(out)
    if ext == ".pdf":
        try:
            import pypdf
        except ImportError:
            raise SystemExit("Pour lire un .pdf : pip install pypdf")
        pages = [pg.extract_text() or "" for pg in pypdf.PdfReader(str(p)).pages]
        if not "".join(pages).strip():
            raise SystemExit("Le PDF ne contient pas de texte (document scanne ?)")
        # supprime les en-tetes / pieds de page repetes sur la plupart des pages
        from collections import Counter
        cnt = Counter(l.strip() for pg in pages for l in set(pg.splitlines()) if l.strip())
        rep = {l for l, n in cnt.items() if len(pages) > 2 and n >= len(pages) / 2}
        pages = ["\n".join(l for l in pg.splitlines()
                           if l.strip() not in rep and not re.search(r"Page \d+\s*$", l))
                 for pg in pages]
        return "\n\n".join(pages)
    data = p.read_bytes()
    for enc in ("utf-8-sig", "cp1252"):             # F08 : encodage inconnu -> on essaie les autres
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1")                   # accepte tous les octets


EXTENSIONS = (".txt", ".md", ".docx", ".pdf")
CHAPITRE_OK = re.compile(r"^[0-9A-Za-z_-]{1,10}$")


def check_inputs(txt_path, chapter_no):
    """F08 : verifie le fichier et le numero de chapitre avant d'ecrire quoi que ce soit."""
    if not CHAPITRE_OK.match(str(chapter_no)):
        raise SystemExit(f"Numero de chapitre invalide : '{chapter_no}' (1 a 10 caracteres : "
                         "lettres, chiffres, - ou _ ; il sert dans les noms de fichiers)")
    p = Path(txt_path)
    if not p.is_file():
        raise SystemExit(f"Fichier introuvable : {txt_path}")
    if p.suffix.lower() not in EXTENSIONS:
        raise SystemExit(f"Format non pris en charge : {p.suffix or '(aucune extension)'} "
                         f"(formats acceptes : {', '.join(EXTENSIONS)})")


def read_blocks(path):
    """'# Titre' = titre ; blocs separes par une ligne vide = paragraphes."""
    raw = _read_raw(path)
    blocks = []
    for chunk in re.split(r"\n\s*\n", raw):
        t = " ".join(chunk.split())
        if t.startswith("#"): blocks.append(("h", t.lstrip("#").strip()))
        elif t: blocks.append(("p", t))
    return blocks


def _word_pairs(sentence, table):
    """Phrase -> [[mot_braille, mot_source], ...], traduit mot a mot (F10)."""
    pairs, pend = [], ""
    for sw in sentence.split():
        bw = to_braille(sw, table).strip(" " + BLANK)
        if not bw:                                  # mot sans cellule : on garde son texte
            pend = (pend + " " + sw).strip(); continue
        pairs.append([bw, (pend + " " + sw).strip()]); pend = ""
    if pend:
        if pairs: pairs[-1][1] += " " + pend
        else: pairs.append(["", pend])
    return pairs


def _fill_lines(words, cols, kind):
    """words = [(mot_braille, fin_de_phrase, mot_source)] ->
    lignes (braille, fin, type, source, coupes). coupes = fins de phrase au milieu de la
    ligne : ((nb_cellules, source_avant, source_apres), ...), pour que pack puisse y couper."""
    items, cur, curs, flag, cuts = [], "", [], False, []

    def emit(braille, fl):
        cc = tuple((n, " ".join(curs[:k]), " ".join(curs[k:])) for n, k in cuts
                   if n < len(braille))
        items.append((braille, fl, kind, " ".join(curs), cc))
    for w, end, src in words:                       # remplissage mot a mot
        if cur and len(cur) + 1 + len(w) > cols:
            emit(cur, flag); cur, curs, cuts = "", [], []
        elif cur and flag:                          # la phrase precedente finit en milieu de ligne
            cuts.append((len(cur), len(curs)))
        cur = w if not cur else cur + BLANK + w
        curs.append(src)
        while len(cur) > cols:                      # mot plus long qu'une ligne
            emit(cur[:cols], False); cur, curs, cuts = cur[cols:], [], []
        flag = end
    if cur: emit(cur, flag)
    return items


def build_lines(blocks, cols, table):
    """-> liste de (ligne_braille, fin_de_phrase, type, texte_source)."""
    items = []
    for kind, text in blocks:
        if _louis():                                # liblouis : traduction de la phrase entiere,
            start = len(items)                      # transcription au niveau du paragraphe
            if kind == "h":
                items += [(l, True, "h", "") for l in wrap(to_braille(text, table), cols)]
            else:
                words = []
                for s in re.split(r"(?<=[.!?])\s+", text):
                    ws = re.split(f"[ {BLANK}]+", to_braille(s, table).strip(" " + BLANK))
                    words += [(w, i == len(ws) - 1, "") for i, w in enumerate(ws) if w]
                items += _fill_lines(words, cols, "p")
            if len(items) > start:
                items[start] = items[start][:3] + (text, ())
            continue
        if kind == "h":
            words = [(b, True, src) for b, src in _word_pairs(text, table) if b]
            items += _fill_lines(words, cols, "h")
            continue
        words = []
        for s in re.split(r"(?<=[.!?])\s+", text):
            ps = [(b, src) for b, src in _word_pairs(s, table) if b]
            words += [(b, i == len(ps) - 1, src) for i, (b, src) in enumerate(ps)]
        items += _fill_lines(words, cols, "p")
    return items


def pack(items, rows):
    """Remplit les plaques ligne par ligne sans couper une phrase si possible."""
    plates, cur, cont, queue = [], [], False, list(items)

    def flush(mid):
        nonlocal cur, cont
        plates.append({"lines": [l[0] for l in cur], "src": [l[3] for l in cur],
                       "prev": cont, "next": mid})
        cur, cont = [], mid
    while queue:
        line = queue.pop(0)
        if line[2] == "h" and cur and rows - len(cur) < min(3, rows):
            flush(False)                            # pas de titre orphelin en bas
        if len(cur) == rows:
            if cur[-1][1]:
                flush(False)
            else:                                   # au milieu d'une phrase
                ends = [n for n, l in enumerate(cur) if l[1]]
                cutl = [n for n, l in enumerate(cur) if len(l) > 4 and l[4]]
                best = max(ends + cutl, default=-1)
                if best >= rows // 2:               # recule a la derniere fin de phrase
                    if best in ends:
                        queue = cur[best + 1:] + [line] + queue
                        cur = cur[:best + 1]
                    else:                           # fin de phrase au milieu de la ligne best
                        L = cur[best]
                        n, avant, apres = L[4][-1]
                        tete = (L[0][:n], True, L[2], avant, ())
                        queue = [(L[0][n + 1:], L[1], L[2], apres, ())] + cur[best + 1:]                                 + [line] + queue
                        cur = cur[:best] + [tete]
                    flush(False); continue
                flush(True)                         # phrase trop longue : '...'
        cur.append(line)
    if cur: flush(False)
    return plates


# ======================================================================
# 6. GEOMETRIE 3D
# ======================================================================
def dots_of(ch):
    b = ord(ch) - 0x2800
    for bit in range(6):
        if b >> bit & 1:
            yield (0 if bit < 3 else 1), bit % 3    # (colonne, rangee)


def line_dots(cfg, text, x0, y_top):
    """Centres des points d'une ligne. x0 = centre de la colonne gauche de la 1re cellule."""
    pts = []
    for c, ch in enumerate(text):
        if "⠁" <= ch <= "⠿":
            for col, row in dots_of(ch):
                pts.append((x0 + c * cfg.pas_cellule + col * cfg.ecart_points,
                            y_top - row * cfg.ecart_points))
    return pts


SEG = {0: "abcdef", 1: "bc", 2: "abdeg", 3: "abcdg", 4: "bcfg", 5: "acdfg", 6: "acdefg",
       7: "abc", 8: "abcdefg", 9: "abcdfg"}


def digit_boxes(d, x, y, w=5.0, h=10.0, t=1.4):
    m = {"a": (x, y + h - t, x + w, y + h), "g": (x, y + h/2 - t/2, x + w, y + h/2 + t/2),
         "d": (x, y, x + w, y + t), "f": (x, y + h/2, x + t, y + h), "e": (x, y, x + t, y + h/2),
         "b": (x + w - t, y + h/2, x + w, y + h), "c": (x + w - t, y, x + w, y + h/2)}
    return [m[s] for s in SEG[d]]


def plate_features(cfg, lay, plate, header_lines, number):
    """Calcule (sans 3D) tout ce qui est en relief : points + segments du numero."""
    r = cfg.diametre_point / 2
    x0 = cfg.marge + r
    pts = []
    for (y, ncell), hl in zip(lay.head_lines, header_lines):
        pts += line_dots(cfg, hl[:ncell], x0, y)
    for i, ln in enumerate(plate["lines"][:lay.rows]):
        pts += line_dots(cfg, ln, x0, lay.body_top - i * cfg.pas_ligne)
    # pied de page : numero en gros chiffres 7 segments + "..." de continuation
    dh = max(4.0, min(10.0, cfg.pied - 3))
    dw, step = dh / 2, dh / 2 + 2
    y_num = cfg.marge
    y_ell = cfg.marge + dh / 2 + cfg.ecart_points       # "..." centre sur le numero
    ell_w = 2 * cfg.pas_cellule + cfg.cell_w
    if plate["prev"]: pts += line_dots(cfg, ELLIPSIS, x0, y_ell)
    if plate["next"]: pts += line_dots(cfg, ELLIPSIS, lay.W - cfg.marge - ell_w + r, y_ell)
    s = str(number)
    sx = lay.W / 2 - (len(s) * step - 2) / 2
    boxes = []
    for k, d in enumerate(s):
        boxes += digit_boxes(int(d), sx + k * step, y_num, w=dw, h=dh, t=max(1.0, dh * 0.14))
    return pts, boxes


def _dot_template(cfg):
    import numpy as np, trimesh
    r, h, sink = cfg.diametre_point / 2, cfg.hauteur_point, 0.3   # 0,3 mm enfonce dans la plaque
    if cfg.forme_point == "cylindre":
        m = trimesh.creation.cylinder(radius=r, height=h + sink, sections=16)
        m.apply_translation([0, 0, (h + sink) / 2 - sink])
        return m
    # dome = calotte spherique posee sur un petit cylindre enfonce
    R = (r * r + h * h) / (2 * h)
    prof = [(0, -sink), (r, -sink), (r, 0)]
    a0 = math.asin(min(1.0, r / R))
    for k in range(1, 7):
        a = a0 * (1 - k / 6)
        prof.append((R * math.sin(a), h - R + R * math.cos(a)))
    prof = np.array(prof)
    return trimesh.creation.revolve(prof, sections=16)


def plate_mesh(cfg, lay, pts, boxes):
    import trimesh
    from shapely.geometry import Polygon
    W, H, T, N = lay.W, lay.H, cfg.epaisseur, cfg.encoche
    outline = [(0, 0), (W, 0), (W, H - N), (W - N, H), (0, H)] if N > 0 else \
              [(0, 0), (W, 0), (W, H), (0, H)]
    parts = [trimesh.creation.extrude_polygon(Polygon(outline), T)]
    base = _dot_template(cfg)
    for px, py in pts:
        m = base.copy(); m.apply_translation([px, py, T]); parts.append(m)
    for (a, b, c, e) in boxes:
        hb = cfg.hauteur_point + 0.3
        bx = trimesh.creation.box(extents=[c - a, e - b, hb])
        bx.apply_translation([(a + c) / 2, (b + e) / 2, T + hb / 2 - 0.3]); parts.append(bx)
    try:                                   # fusion propre en un seul solide (manifold3d)
        return trimesh.boolean.union(parts, engine="manifold")
    except Exception:
        return trimesh.util.concatenate(parts)   # les trancheurs acceptent aussi ce cas


def plate_svg(cfg, lay, pts, boxes, path):
    """Apercu vu de dessus (1 unite = 1 mm), pour verifier sans imprimer."""
    W, H, N, r = lay.W, lay.H, cfg.encoche, cfg.diametre_point / 2
    fy = lambda y: H - y
    poly = [(0, 0), (W, 0), (W, H - N), (W - N, H), (0, H)] if N > 0 else \
           [(0, 0), (W, 0), (W, H), (0, H)]
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-5 -5 {W+10:g} {H+10:g}" '
         f'width="{(W+10)*4:g}" height="{(H+10)*4:g}">',
         '<polygon points="' + " ".join(f"{x:g},{fy(y):g}" for x, y in poly) +
         '" fill="#f4efe6" stroke="#555" stroke-width="0.4"/>',
         f'<rect x="{cfg.marge:g}" y="{cfg.marge:g}" width="{W-2*cfg.marge:g}" '
         f'height="{H-2*cfg.marge:g}" fill="none" stroke="#c9b" stroke-width="0.2" '
         'stroke-dasharray="1,1"/>']
    s += [f'<circle cx="{x:.2f}" cy="{fy(y):.2f}" r="{r:g}" fill="#222"/>' for x, y in pts]
    s += [f'<rect x="{a:.2f}" y="{fy(e):.2f}" width="{c-a:.2f}" height="{e-b:.2f}" fill="#226"/>'
          for a, b, c, e in boxes]
    s.append("</svg>")
    Path(path).write_text("\n".join(s), encoding="utf-8")


# ======================================================================
# 7. ESTIMATION ET RECAPITULATIF
# ======================================================================
def plate_volume_mm3(cfg, lay, n_dots=0):
    """Volume de plastique d'une plaque (remplissage 15 %), en mm3."""
    area = lay.W * lay.H - cfg.encoche ** 2 / 2
    shell = min(cfg.epaisseur, 1.6)                     # couches pleines dessus + dessous
    vol = area * (shell + (cfg.epaisseur - shell) * 0.15)   # remplissage 15 %
    return vol + n_dots * math.pi * (cfg.diametre_point / 2) ** 2 * cfg.hauteur_point


def plate_cost(cfg, grams):
    """F13 : cout en FCFA de `grams` grammes de filament."""
    return grams / 1000 * cfg.prix_kg_fcfa


def plate_grams(cfg, lay, n_dots=0):
    """Masse de plastique d'une plaque en grammes (volume x densite du materiau)."""
    return plate_volume_mm3(cfg, lay, n_dots) * MATERIAUX[cfg.materiau][5] / 1000


def minutes_per_plate(cfg, lay, n_dots=0):
    """Ordre de grandeur : volume de plastique / debit de l'imprimante."""
    if cfg.minutes_par_plaque > 0:
        return cfg.minutes_par_plaque
    vol = plate_volume_mm3(cfg, lay, n_dots)
    return vol / cfg.flow / 60 * 1.3 + 5                # +30 % deplacements, +5 min chauffe


def _liste_plaques(nums):
    """[1, 2, 3, 5] -> '1-3, 5'."""
    out, nums = [], sorted(nums)
    k = 0
    while k < len(nums):
        j = k
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1: j += 1
        out.append(str(nums[k]) if j == k else f"{nums[k]}-{nums[j]}")
        k = j + 1
    return ", ".join(out)


def parse_plaques(spec, n):
    """F15 : '1-3', '2,5,7' ou '1-3,5' -> liste triee de numeros ; '' = toutes les plaques."""
    spec = (spec or "").strip()
    if not spec:
        return list(range(1, n + 1))
    nums = set()
    for part in spec.replace(";", ",").split(","):
        part = part.strip()
        m = re.fullmatch(r"(\d+)\s*(?:-\s*(\d+))?", part)
        if not m:
            raise SystemExit(f"Choix de plaques invalide : '{spec}' (exemples : 1-3 ou 2,5,7)")
        a = int(m.group(1)); b = int(m.group(2) or a)
        if a < 1 or b < a:
            raise SystemExit(f"Choix de plaques invalide : '{part}' (exemples : 1-3 ou 2,5,7)")
        nums.update(range(a, b + 1))
    trop = [x for x in sorted(nums) if x > n]
    if trop:
        raise SystemExit(f"La plaque {trop[0]} n'existe pas : ce cours donne {n} plaque(s).")
    return sorted(nums)


def recap_text(cfg, lay, n_chars, n_cells, n_est, n, minutes, selected=None, grams=None):
    name, *_ = cfg.preset()
    bx, by = cfg.bed
    buse, plateau, ventil, _, conseil, _ = MATERIAUX[cfg.materiau]
    est = "mesuree" if cfg.minutes_par_plaque > 0 else "estimation, a verifier dans le trancheur"
    L = [
        "=== RECAPITULATIF ===",
        f"Imprimante : {name} (plateau {bx:g} x {by:g} mm)",
        f"Plaque     : {lay.W:g} x {lay.H:g} mm, epaisseur {cfg.epaisseur:g} mm"
        + (" (a tourner de 90 degres)" if lay.rotate_hint else ""),
        f"Points     : diametre {cfg.diametre_point:g} mm, hauteur {cfg.hauteur_point:g} mm, "
        f"forme {cfg.forme_point}",
        f"Mise en page calculee : {lay.cols} caracteres x {lay.rows} lignes = "
        f"{lay.capacity} cellules par plaque",
        f"Texte : {n_chars} caracteres -> {n_cells} cellules braille",
        f"Plaques estimees : {n_est} | plaques reelles : {n}",
        f"Duree : ~{minutes:.0f} min par plaque ({est}) -> total ~{n*minutes/60:.1f} h",
    ]
    if selected is not None and len(selected) < n:      # F15 : impression partielle
        L.append(f"Plaques generees : {len(selected)} sur {n} ({_liste_plaques(selected)}) "
                 f"-> ~{len(selected)*minutes/60:.1f} h")
    if grams is not None:                               # F13 : filament et cout
        k = n if selected is None else len(selected)
        L.append(f"Filament : ~{grams:.0f} g par plaque, ~{grams*k:.0f} g au total "
                 f"({k} plaque(s)) ; cout ~{plate_cost(cfg, grams):.0f} FCFA par plaque, "
                 f"~{plate_cost(cfg, grams*k):.0f} FCFA au total (prix du kg : "
                 f"{cfg.prix_kg_fcfa:g} FCFA)")
    L += [
        "",
        f"Materiau {cfg.materiau} : buse {buse}, plateau {plateau}, ventilateur {ventil}.",
        f"  {conseil}",
        "Reglages conseilles dans le trancheur (Cura, PrusaSlicer, Bambu Studio...) :",
        "  - poser la plaque a plat, points vers le haut ; aucun support",
        "  - hauteur de couche 0,12 a 0,16 mm (points plus nets)",
        f"  - remplissage 15 a 20 % ; buse {cfg.diametre_buse:g} mm",
        "  - imprimer d'abord UNE plaque test et la faire toucher avant de lancer les autres",
    ]
    if lay.warnings:
        L += ["", "ATTENTION :"] + [f"  - {w}" for w in lay.warnings]
    return "\n".join(L)


# ======================================================================
# 8. PIPELINE
# ======================================================================
def plate_header(cfg, chapter_no, i, n, title_braille):
    """Les 2 lignes braille de l'en-tete d'une plaque."""
    return [to_braille(f"CH {chapter_no} - PLAQUE {i} / {n}", cfg.table_braille), title_braille]


def transcription_text(chapter_no, i, n, title, plate):
    """F10 : texte en clair d'une plaque, pour l'enseignant voyant."""
    L = [f"CH {chapter_no} - PLAQUE {i} / {n}" + (f" - {title}" if title else "")]
    if plate["prev"]:
        L.append("(suite de la plaque precedente)")
    for k, src in enumerate(plate["src"], 1):
        L.append(f"ligne {k} : {src if src else '(suite du mot precedent)'}")
    if plate["next"]:
        L.append("(la phrase continue sur la plaque suivante)")
    return chr(10).join(L) + chr(10)


def _duree(minutes):
    h, m = divmod(int(round(minutes)), 60)
    return f"{h} h {m:02d} min" if h else f"{m} min"


def fiche_text(cfg, lay, chapter_no, chapter_title, cours, recap, rows):
    """F12 : fiche d'impression a cocher (Markdown).
    rows = [(numero, fichier_stl, nb_points, minutes, grammes), ...]"""
    L = [f"# Fiche d'impression - CH {chapter_no}" + (f" : {chapter_title}" if chapter_title else ""),
         "",
         f"- Cours : {Path(cours).name}",
         f"- Chapitre : {chapter_no}" + (f" - {chapter_title}" if chapter_title else ""),
         "",
         "## Reglages",
         "",
         "```"] + recap.splitlines() + ["```", "",
         "## Consigne",
         "",
         "Imprimer d'abord `CALIBRAGE.stl` (commande `python braille_plates.py --calibrage`) ou la "
         "plaque 1, et la faire toucher par un lecteur braille avant de lancer les autres.",
         "",
         "## Plaques",
         "",
         "| Plaque | Fichier | Points | Duree estimee | Filament (g) | Cout (FCFA) | Imprimee [ ] | Lue au toucher [ ] |",
         "|---|---|---|---|---|---|---|---|"]
    for num, nom, pts, mn, g in rows:
        L.append(f"| {num} | {nom} | {pts} | {_duree(mn)} | {g:.0f} | {plate_cost(cfg, g):.0f} "
                 "| [ ] | [ ] |")
    tot_pts = sum(r[2] for r in rows)
    tot_min = sum(r[3] for r in rows)
    tot_g = sum(r[4] for r in rows)
    L += [f"| **Total ({len(rows)} plaque(s))** | | {tot_pts} | {_duree(tot_min)} | {tot_g:.0f} "
          f"| {plate_cost(cfg, tot_g):.0f} | | |",
          "",
          f"Total : {len(rows)} plaque(s), environ {tot_min/60:.1f} h d'impression et {tot_g:.0f} g de "
          f"{cfg.materiau}, cout total ~{plate_cost(cfg, tot_g):.0f} FCFA (prix du kg : "
          f"{cfg.prix_kg_fcfa:g} FCFA) ; estimations, a verifier dans le trancheur.", ""]
    return chr(10).join(L)


def make_zip(zip_path, files):
    """F14 : range les fichiers dans une archive .zip (a plat, sans chemins)."""
    import zipfile
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, Path(f).name)
    return Path(zip_path)


def generate(txt_path, chapter_no, chapter_title, out_dir="out", cfg=None,
             simulation=False, apercu=False, log=print, zip_archive=False):
    cfg = cfg or Config()
    check_inputs(txt_path, chapter_no)              # F08 : erreurs claires avant tout fichier
    if cfg.materiau not in MATERIAUX:
        raise SystemExit(f"Materiau inconnu : {cfg.materiau}. Choix : {', '.join(MATERIAUX)}")
    lay = compute_layout(cfg)
    IGNORED.clear()
    blocks = read_blocks(txt_path)
    if not blocks:
        raise SystemExit("Le fichier ne contient aucun texte.")
    items = build_lines(blocks, lay.cols, cfg.table_braille)
    plates = pack(items, lay.rows)
    n = len(plates)
    chosen = parse_plaques(cfg.plaques, n)          # F15 : erreur claire si > N
    n_chars = sum(len(t) for _, t in blocks)
    n_cells = sum(len(l[0]) for l in items)
    n_est = -(-n_chars // int(lay.capacity * 0.96))
    title_lines = wrap(to_braille(chapter_title or "", cfg.table_braille), 999) or [""]
    feats = []
    for i, p in enumerate(plates, 1):
        head = plate_header(cfg, chapter_no, i, n, title_lines[0])
        feats.append(plate_features(cfg, lay, p, head, i))
    avg_dots = sum(len(f[0]) for f in feats) / max(1, n)
    minutes = minutes_per_plate(cfg, lay, avg_dots)
    if IGNORED:
        lay.warnings.append("Caracteres non traduits (ignores) : " + " ".join(sorted(IGNORED)))
    recap = recap_text(cfg, lay, n_chars, n_cells, n_est, n, minutes, chosen,
                       plate_grams(cfg, lay, avg_dots))
    log(recap)
    if simulation:
        return n
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    written = []
    (out / f"CH{chapter_no}_recapitulatif.txt").write_text(recap, encoding="utf-8")
    written.append(out / f"CH{chapter_no}_recapitulatif.txt")
    rows = []
    for i in chosen:                                # numerotation globale : "PLAQUE i / n"
        pts, boxes = feats[i - 1]
        stl = out / f"CH{chapter_no}_Plaque_{i}.stl"
        plate_mesh(cfg, lay, pts, boxes).export(stl)
        written.append(stl)
        if apercu:
            plate_svg(cfg, lay, pts, boxes, out / f"CH{chapter_no}_Plaque_{i}.svg")
            written.append(out / f"CH{chapter_no}_Plaque_{i}.svg")
        if cfg.transcription:
            txt = out / f"CH{chapter_no}_Plaque_{i}.txt"
            txt.write_text(transcription_text(chapter_no, i, n, chapter_title, plates[i - 1]),
                           encoding="utf-8")
            written.append(txt)
        rows.append((i, stl.name, len(pts), minutes_per_plate(cfg, lay, len(pts)),
                     plate_grams(cfg, lay, len(pts))))
        log(f"  plaque {i}/{n} : {len(pts)} points -> {stl.name}")
    fiche = out / f"CH{chapter_no}_fiche_impression.md"
    fiche.write_text(fiche_text(cfg, lay, chapter_no, chapter_title, txt_path, recap, rows),
                     encoding="utf-8")
    written.append(fiche)
    if zip_archive:                                 # F14
        z = make_zip(out / f"CH{chapter_no}_plaques.zip", written)
        log(f"  archive : {z.name} ({len(written)} fichiers)")
    log(f"Fichiers enregistres dans : {out.resolve()}")
    return n


# ----------------------------------------------------------------------
# Plaque de calibrage (F11) : 3 bandes pour choisir la taille des points
# ----------------------------------------------------------------------
CALIBRAGE_BANDES = [(1.4, 0.6), (1.6, 0.8), (1.8, 0.9)]   # (diametre, hauteur) en mm
CALIBRAGE_W, CALIBRAGE_H, CALIBRAGE_COIN = 90.0, 50.0, 8.0


def calibration_features(cfg):
    """-> (bandes, boites) ; bandes = [(cfg_de_la_bande, points)], boites = chiffres 7 segments."""
    bandes, boites = [], []
    texte = to_braille("abc", cfg.table_braille) + BLANK + "⠿"
    for j, (d, h) in enumerate(CALIBRAGE_BANDES):
        cb = replace(cfg, diametre_point=d, hauteur_point=h, encoche=CALIBRAGE_COIN)
        yc = 38.0 - 13.0 * j                         # milieu de la bande (3 bandes de 10 mm)
        bandes.append((cb, line_dots(cb, texte, 20.0, yc + cfg.ecart_points)))
        boites += digit_boxes(j + 1, 6.0, yc - 5.0, w=5.0, h=10.0, t=1.4)
    return bandes, boites


def calibration_mesh(cfg, bandes, boites):
    import trimesh
    from shapely.geometry import Polygon
    W, H, N, T = CALIBRAGE_W, CALIBRAGE_H, CALIBRAGE_COIN, cfg.epaisseur
    parts = [trimesh.creation.extrude_polygon(Polygon([(0, 0), (W, 0), (W, H - N), (W - N, H), (0, H)]), T)]
    for cb, pts in bandes:
        base = _dot_template(cb)
        for px, py in pts:
            m = base.copy(); m.apply_translation([px, py, T]); parts.append(m)
    for (a, b, c, e) in boites:
        hb = cfg.hauteur_point + 0.3
        bx = trimesh.creation.box(extents=[c - a, e - b, hb])
        bx.apply_translation([(a + c) / 2, (b + e) / 2, T + hb / 2 - 0.3]); parts.append(bx)
    try:
        return trimesh.boolean.union(parts, engine="manifold")
    except Exception:
        return trimesh.util.concatenate(parts)


def calibration_svg(bandes, boites, path):
    W, H, N = CALIBRAGE_W, CALIBRAGE_H, CALIBRAGE_COIN
    fy = lambda y: H - y
    poly = [(0, 0), (W, 0), (W, H - N), (W - N, H), (0, H)]
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-5 -5 {W+10:g} {H+10:g}" '
         f'width="{(W+10)*8:g}" height="{(H+10)*8:g}">',
         '<polygon points="' + " ".join(f"{x:g},{fy(y):g}" for x, y in poly) +
         '" fill="#f4efe6" stroke="#555" stroke-width="0.4"/>']
    for cb, pts in bandes:
        s += [f'<circle cx="{x:.2f}" cy="{fy(y):.2f}" r="{cb.diametre_point / 2:g}" fill="#222"/>'
              for x, y in pts]
    s += [f'<rect x="{a:.2f}" y="{fy(e):.2f}" width="{c-a:.2f}" height="{e-b:.2f}" fill="#226"/>'
          for a, b, c, e in boites]
    s.append("</svg>")
    Path(path).write_text(chr(10).join(s), encoding="utf-8")


def calibration(out_dir="out", cfg=None, apercu=False, log=print):
    """F11 : ecrit CALIBRAGE.stl (90 x 50 mm, 3 bandes de points de tailles differentes)."""
    cfg = cfg or Config()
    bandes, boites = calibration_features(cfg)
    log("=== PLAQUE DE CALIBRAGE ===")
    log(f"Plaque {CALIBRAGE_W:g} x {CALIBRAGE_H:g} mm, epaisseur {cfg.epaisseur:g} mm, "
        f"coin coupe de {CALIBRAGE_COIN:g} mm")
    for j, (d, h) in enumerate(CALIBRAGE_BANDES, 1):
        log(f"  Bande {j} : points de {d:g} mm de diametre, {h:g} mm de haut")
    log("Toucher les 3 bandes ; reporter les valeurs de la bande la plus lisible "
        "dans reglages_plaques.ini (diametre_point et hauteur_point).")
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    calibration_mesh(cfg, bandes, boites).export(out / "CALIBRAGE.stl")
    if apercu:
        calibration_svg(bandes, boites, out / "CALIBRAGE.svg")
    log(f"Fichiers enregistres dans : {out.resolve()}")
    return out / "CALIBRAGE.stl"


# ======================================================================
# 9. INTERFACES : ligne de commande et petite fenetre
# ======================================================================
def list_presets():
    print("IMPRIMANTES (--imprimante) :")
    for k, (name, x, y, _) in IMPRIMANTES.items():
        print(f"  {k:13s} {name}" + (f"  - plateau {x} x {y} mm" if x else ""))
    print("\nMATERIAUX (--materiau) :")
    for k, (b, p, v, _, c, _) in MATERIAUX.items():
        print(f"  {k:5s} buse {b}, plateau {p} - {c}")


def _num(s):
    """Accepte 2.5 et 2,5."""
    return float(str(s).replace(",", "."))


def build_cfg(args):
    cfg = Config()
    if args.config:
        cfg = load_config(args.config, cfg)
    byname = {f.name: f for f in fields(Config)}
    for k in byname:
        v = getattr(args, k, None)
        if v is not None:
            cfg = replace(cfg, **{k: v})
    cfg = replace(cfg, materiau=cfg.materiau.upper())
    return cfg


def main(argv=None):
    ap = argparse.ArgumentParser(description="Cours -> plaques braille 3D (STL)")
    ap.add_argument("fichier", nargs="?", help="cours (.txt, .md, .docx, .pdf)")
    ap.add_argument("chapitre", nargs="?", default="1")
    ap.add_argument("titre", nargs="?", default="")
    ap.add_argument("--sortie", default="out", help="dossier des fichiers STL")
    ap.add_argument("--config", help="fichier de reglages .ini")
    ap.add_argument("--creer-config", metavar="FICHIER", help="ecrit un fichier de reglages commente")
    ap.add_argument("--liste", action="store_true", help="liste imprimantes et materiaux")
    ap.add_argument("--simulation", action="store_true", help="recapitulatif seulement")
    ap.add_argument("--apercu", action="store_true", help="ecrit aussi un apercu SVG par plaque")
    ap.add_argument("--fenetre", action="store_true", help="ouvre la petite fenetre")
    ap.add_argument("--zip", action="store_true",
                    help="range les fichiers dans une archive CHn_plaques.zip")
    ap.add_argument("--calibrage", action="store_true",
                    help="ecrit CALIBRAGE.stl (plaque de 3 bandes pour choisir la taille des points)")
    ap.add_argument("--taille-auto", dest="taille_auto", action="store_const", const=True)
    ap.add_argument("--transcription", dest="transcription", action="store_const", const=True,
                    help=AIDE["transcription"])
    ap.add_argument("--sans-transcription", dest="transcription", action="store_const",
                    const=False, help="ne pas ecrire les fichiers .txt de transcription")
    for f in fields(Config):
        if f.name in ("taille_auto", "transcription"): continue
        ap.add_argument("--" + f.name.replace("_", "-"), dest=f.name,
                        type=_num if f.type in (float, "float") else str,
                        help=AIDE.get(f.name))
    a = ap.parse_args(argv)
    if a.liste:
        return list_presets()
    if a.creer_config:
        write_config(a.creer_config, build_cfg(a))
        return print(f"Fichier de reglages cree : {a.creer_config}")
    if a.calibrage:
        return calibration(a.sortie, build_cfg(a), a.apercu)
    if a.fenetre or not a.fichier:
        return run_gui(build_cfg(a))
    generate(a.fichier, a.chapitre, a.titre, a.sortie, build_cfg(a), a.simulation, a.apercu,
             zip_archive=a.zip)


def run_gui(cfg):
    try:
        import tkinter as tk
        from tkinter import ttk, filedialog, messagebox
    except ImportError:
        raise SystemExit("tkinter n'est pas installe : utilisez la ligne de commande (--help).")
    root = tk.Tk(); root.title("Plaques braille 3D")
    v = {}
    frm = ttk.Frame(root, padding=10); frm.grid()
    row = 0

    def add(label, key, widget):
        nonlocal row
        ttk.Label(frm, text=label).grid(row=row, column=0, sticky="w", pady=2)
        widget.grid(row=row, column=1, sticky="we", pady=2); row += 1

    v["fichier"] = tk.StringVar()
    fb = ttk.Frame(frm)
    ttk.Entry(fb, textvariable=v["fichier"], width=34).pack(side="left")
    ttk.Button(fb, text="...", width=3, command=lambda: v["fichier"].set(filedialog.askopenfilename(
        filetypes=[("Cours", "*.txt *.md *.docx *.pdf"), ("Tous", "*.*")]))).pack(side="left")
    add("Fichier du cours", "fichier", fb)
    v["chapitre"] = tk.StringVar(value="1"); add("Numero de chapitre", "", ttk.Entry(frm, textvariable=v["chapitre"]))
    v["titre"] = tk.StringVar(); add("Titre du chapitre", "", ttk.Entry(frm, textvariable=v["titre"]))
    v["imprimante"] = tk.StringVar(value=cfg.imprimante)
    add("Imprimante", "", ttk.Combobox(frm, textvariable=v["imprimante"], values=list(IMPRIMANTES), state="readonly"))
    v["materiau"] = tk.StringVar(value=cfg.materiau)
    add("Materiau", "", ttk.Combobox(frm, textvariable=v["materiau"], values=list(MATERIAUX), state="readonly"))
    nums = [("plateau_x", "Plateau X (0 = modele)"), ("plateau_y", "Plateau Y (0 = modele)"),
            ("largeur", "Largeur plaque (mm)"), ("hauteur", "Hauteur plaque (mm)"),
            ("epaisseur", "Epaisseur (mm)"), ("marge", "Marge (mm)"),
            ("diametre_point", "Diametre point (mm)"), ("hauteur_point", "Hauteur point (mm)"),
            ("minutes_par_plaque", "Minutes/plaque (0 = auto)"),
            ("prix_kg_fcfa", "Prix du kg de filament (FCFA)")]
    for k, lab in nums:
        v[k] = tk.StringVar(value=f"{getattr(cfg, k):g}")
        add(lab, k, ttk.Entry(frm, textvariable=v[k]))
    v["taille_auto"] = tk.BooleanVar(value=cfg.taille_auto)
    add("", "", ttk.Checkbutton(frm, text="Plaque la plus grande possible", variable=v["taille_auto"]))
    v["plaques"] = tk.StringVar(value=cfg.plaques)
    add("Plaques (ex. 1-3, vide = toutes)", "", ttk.Entry(frm, textvariable=v["plaques"]))
    v["apercu"] = tk.BooleanVar(value=True)
    add("", "", ttk.Checkbutton(frm, text="Creer aussi un apercu (SVG)", variable=v["apercu"]))
    v["transcription"] = tk.BooleanVar(value=cfg.transcription)
    add("", "", ttk.Checkbutton(frm, text="Transcription en clair (.txt)", variable=v["transcription"]))
    v["zip"] = tk.BooleanVar(value=False)
    add("", "", ttk.Checkbutton(frm, text="Archive zip", variable=v["zip"]))
    txt = tk.Text(frm, width=80, height=18); txt.grid(row=row + 1, column=0, columnspan=2)

    def current():
        c = replace(cfg, imprimante=v["imprimante"].get(), materiau=v["materiau"].get(),
                    taille_auto=v["taille_auto"].get(), plaques=v["plaques"].get().strip(),
                    transcription=v["transcription"].get(),
                    **{k: float(v[k].get().replace(",", ".")) for k, _ in nums})
        return c

    def run(sim):
        txt.delete("1.0", "end")
        log = lambda s: (txt.insert("end", s + "\n"), root.update())
        try:
            f = v["fichier"].get()
            if not f: raise SystemExit("Choisissez d'abord un fichier de cours.")
            out = str(Path(f).with_name("plaques_CH" + v["chapitre"].get()))
            generate(f, v["chapitre"].get(), v["titre"].get(), out, current(), sim,
                     v["apercu"].get(), log, zip_archive=v["zip"].get())
        except (SystemExit, Exception) as e:
            messagebox.showerror("Erreur", str(e))
    def run_calibrage():
        txt.delete("1.0", "end")
        log = lambda s: (txt.insert("end", s + chr(10)), root.update())
        try:
            f = v["fichier"].get()
            out =str(Path(f).with_name("plaques_calibrage")) if f else "out"
            calibration(out, current(), v["apercu"].get(), log)
        except (SystemExit, Exception) as e:
            messagebox.showerror("Erreur", str(e))
    bb = ttk.Frame(frm); bb.grid(row=row, column=0, columnspan=2, pady=6)
    ttk.Button(bb, text="Plaque de calibrage", command=run_calibrage).pack(side="left", padx=4)
    ttk.Button(bb, text="Calculer (recapitulatif)", command=lambda: run(True)).pack(side="left", padx=4)
    ttk.Button(bb, text="Generer les STL", command=lambda: run(False)).pack(side="left", padx=4)
    root.mainloop()


if __name__ == "__main__":
    main()
