"""Tests automatiques de braille_plates.py (F09). Voir RAPPORT_TESTS.md."""
import importlib.util
import zipfile

import pytest


# ---------------------------------------------------------------- outils
def ecrire(tmp_path, texte, nom="cours.txt"):
    f = tmp_path / nom
    f.write_text(texte, encoding="utf-8")
    return f


def decouper(bp, texte, cfg=None, tmp_path=None):
    """texte -> (layout, lignes, plaques), sans passer par un fichier."""
    cfg = cfg or bp.Config()
    lay = bp.compute_layout(cfg)
    blocks = []
    for morceau in texte.split("\n\n"):
        t = " ".join(morceau.split())
        if t.startswith("#"):
            blocks.append(("h", t.lstrip("#").strip()))
        elif t:
            blocks.append(("p", t))
    items = bp.build_lines(blocks, lay.cols, cfg.table_braille)
    return lay, items, bp.pack(items, lay.rows)


# ---------------------------------------------------------------- T1
@pytest.mark.parametrize("contenu", ["", "   \n\n  \t "])
def test_T1_texte_vide(bp, tmp_path, contenu):
    f = ecrire(tmp_path, contenu)
    sortie = tmp_path / "sortie"
    with pytest.raises(SystemExit, match="aucun texte"):
        bp.generate(f, "1", "Titre", sortie)
    assert not sortie.exists() or not list(sortie.iterdir())


# ---------------------------------------------------------------- T2
def test_T2_petit_texte(bp):
    cfg = bp.Config()
    lay, items, plates = decouper(
        bp, "Le chat dort. Le chien court. Tout va bien.", cfg)
    assert len(plates) == 1
    assert plates[0]["prev"] is False and plates[0]["next"] is False
    titre = bp.wrap(bp.to_braille("Titre", cfg.table_braille), 999)[0]
    entete = bp.plate_header(cfg, "1", 1, 1, titre)
    assert entete[0] == bp.to_braille("CH 1 - PLAQUE 1 / 1")


# ---------------------------------------------------------------- T3
def test_T3_paragraphe_plus_grand_que_la_capacite(bp):
    # 6 phrases de 120 caracteres, chacune finissant en bout de ligne
    mot = "a" * 23
    phrase = " ".join([mot] * 4 + [mot + "."])
    assert len(phrase) == 120
    lay, items, plates = decouper(bp, " ".join([phrase] * 6))
    assert len(plates) >= 3
    for p in plates[:-1]:
        assert p["next"] is False
        assert p["src"][-1].endswith(".")
    assert sum(len(p["lines"]) for p in plates) == len(items)


# ---------------------------------------------------------------- T4
def test_T4_phrase_plus_longue_qu_une_plaque(bp):
    lay = bp.compute_layout(bp.Config())
    nb_mots = (2 * lay.capacity) // 5 + 5
    texte = " ".join(["lire"] * nb_mots)        # aucun point final
    _, _, plates = decouper(bp, texte)
    assert len(plates) >= 3
    for i, p in enumerate(plates[:-1]):
        assert p["next"] is True
        assert plates[i + 1]["prev"] is True
        assert len(p["lines"]) == lay.rows       # coupure en fin de ligne
    assert plates[0]["prev"] is False and plates[-1]["next"] is False


# ---------------------------------------------------------------- T5
def test_T5_titre_orphelin(bp):
    lay = bp.compute_layout(bp.Config())
    lignes = lay.rows - 2
    mots = ["a" * lay.cols] * (lignes - 1) + ["a" * (lay.cols - 1) + "."]
    texte = " ".join(mots) + "\n\n# Titre\n\nSuite du texte."
    _, _, plates = decouper(bp, texte)
    assert len(plates[0]["lines"]) == lignes
    assert plates[1]["src"][0] == "Titre"


# ---------------------------------------------------------------- T6
@pytest.mark.parametrize("imprimante,largeur,hauteur,cols", [("inconnue", 170, 170, 25),
                                                           ("ender3", 220, 180, 33)])
def test_T6_mot_tres_long(bp, imprimante, largeur, hauteur, cols):
    cfg = bp.Config(imprimante=imprimante, largeur=largeur, hauteur=hauteur)
    url = "https://exemple.org/" + "a" * 60
    assert len(url) == 80
    lay, items, plates = decouper(bp, f"Voir {url} pour la suite.", cfg)
    assert lay.cols == cols
    assert all(len(l[0]) <= lay.cols for l in items)
    assert all(len(l) <= lay.cols for p in plates for l in p["lines"])


# ---------------------------------------------------------------- T7
def test_T7_signes_braille(bp):
    tb = bp.to_braille
    assert tb("Élève").startswith("⠨")
    assert tb("12,5") == "⠠⠡⠣⠂⠱"
    assert tb("12,5 %") == "⠠⠡⠣⠂⠱" + bp.BLANK + "⠐⠬"
    assert tb("2026") == "⠠⠣⠼⠣⠫"
    assert tb("CPU").startswith("⠨⠨")
    assert tb("l'ordinateur").startswith("⠇⠄")
    assert not bp.IGNORED


def test_T7_caractere_inconnu_signale(bp):
    bp.to_braille("日")
    assert "日" in bp.IGNORED


# ---------------------------------------------------------------- T8
TEXTE_CHAPITRE = (
    "Un ordinateur est une machine qui traite des informations. "
    "Il reçoit des données, les mémorise, les calcule puis les affiche à l'écran. "
    "Le processeur exécute les instructions une par une et très vite. "
    "La mémoire vive garde les données utilisées en ce moment. "
    "Le disque dur conserve les fichiers même quand l'appareil est éteint. "
)


def texte_de(n_caracteres):
    t = ""
    while len(t) < n_caracteres:
        t += TEXTE_CHAPITRE
    return t[:n_caracteres].rsplit(" ", 1)[0] + "."


def test_T8_chapitre_de_4500_caracteres(bp, tmp_path, faux_stl):
    cfg = bp.Config(imprimante="ender3", largeur=220, hauteur=180)
    f = ecrire(tmp_path, texte_de(4500))
    sortie = tmp_path / "out"
    n = bp.generate(f, "1", "Chapitre long", sortie, cfg, log=lambda *_: None)
    assert 12 <= n <= 15
    for i in range(1, n + 1):
        assert (sortie / f"CH1_Plaque_{i}.stl").exists()
        assert (sortie / f"CH1_Plaque_{i}.txt").exists()
    assert not (sortie / f"CH1_Plaque_{n + 1}.stl").exists()


# ---------------------------------------------------------------- T9
def test_T9_mise_en_page(bp):
    lay = bp.compute_layout(bp.Config())
    assert (lay.cols, lay.rows) == (25, 11)
    lay = bp.compute_layout(bp.Config(imprimante="ender3", largeur=220, hauteur=180))
    assert (lay.cols, lay.rows) == (33, 12)
    lay = bp.compute_layout(bp.Config(imprimante="bambu_a1", largeur=246, hauteur=246))
    assert (lay.cols, lay.rows) == (37, 19)


# ---------------------------------------------------------------- T10
def test_T10_plaque_hors_plateau(bp):
    with pytest.raises(SystemExit, match=r"180 x 180"):
        bp.compute_layout(bp.Config(imprimante="inconnue", largeur=300, hauteur=300))


# ---------------------------------------------------------------- T11
@pytest.mark.slow
@pytest.mark.parametrize("imprimante,largeur,hauteur", [("inconnue", 170, 170), ("ender3", 220, 180)])
def test_T11_stl(bp, exemple, imprimante, largeur, hauteur):
    pytest.importorskip("trimesh")
    pytest.importorskip("manifold3d")
    cfg = bp.Config(imprimante=imprimante, largeur=largeur, hauteur=hauteur)
    lay = bp.compute_layout(cfg)
    items = bp.build_lines(bp.read_blocks(exemple), lay.cols, cfg.table_braille)
    plates = bp.pack(items, lay.rows)
    titre = bp.wrap(bp.to_braille("L'ordinateur"), 999)[0]
    pts, boxes = bp.plate_features(cfg, lay, plates[0],
                                   bp.plate_header(cfg, "1", 1, len(plates), titre), 1)
    r = cfg.diametre_point / 2
    for x, y in pts:                                    # marge et encoche
        assert cfg.marge <= x - r and x + r <= lay.W - cfg.marge
        assert cfg.marge <= y - r and y + r <= lay.H - cfg.marge
        assert (x + r) + (y + r) <= lay.W + lay.H - cfg.encoche
    mesh = bp.plate_mesh(cfg, lay, pts, boxes)
    (xmin, ymin, zmin), (xmax, ymax, zmax) = mesh.bounds
    assert xmin == pytest.approx(0, abs=0.01) and xmax == pytest.approx(largeur, abs=0.01)
    assert ymin == pytest.approx(0, abs=0.01) and ymax == pytest.approx(hauteur, abs=0.01)
    assert zmax == pytest.approx(cfg.epaisseur + cfg.hauteur_point, abs=0.05)


# ---------------------------------------------------------------- T12
def test_T12_non_regression_exemple(bp, exemple, tmp_path):
    journal = []
    n = bp.generate(exemple, "1", "L'ordinateur", tmp_path / "x", simulation=True,
                    log=journal.append)
    assert n == 3
    recap = "\n".join(journal)
    assert "25 caracteres x 11 lignes = 275 cellules par plaque" in recap
    assert "Plaques estimees : 2 | plaques reelles : 3" in recap
    assert not (tmp_path / "x").exists()                 # simulation : rien d'ecrit


def test_T12_identique_a_la_v2(bp, exemple, tmp_path):
    """Le braille et le decoupage en plaques sont identiques a ceux de la v2 archivee."""
    chemin = bp.Path(__file__).resolve().parent.parent / "archives" / "braille_plates_v2.py"
    spec = importlib.util.spec_from_file_location("braille_plates_v2", chemin)
    v2 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(v2)
    v2._LOUIS = False
    cfg = bp.Config()
    lay = bp.compute_layout(cfg)
    ancien = v2.build_lines(v2.read_blocks(exemple), lay.cols, cfg.table_braille)
    nouveau = bp.build_lines(bp.read_blocks(exemple), lay.cols, cfg.table_braille)
    assert [l[:3] for l in nouveau] == ancien
    # le decoupage en plaques n'est volontairement plus identique : la v2 coupait parfois
    # au milieu d'une phrase (voir test_coupure_en_fin_de_phrase)
    texte_v3 = " ".join(" ".join(p["src"]) for p in bp.pack(nouveau, lay.rows)).split()
    assert texte_v3 == " ".join(t for _, t in bp.read_blocks(exemple)).split()


def test_coupure_en_fin_de_phrase_milieu_de_ligne(bp, exemple):
    """Les phrases finissent en milieu de ligne : la plaque se coupe quand meme a une fin de phrase."""
    lay, items, plates = decouper(bp, texte_de(3000))
    assert len(plates) >= 3
    for p in plates[:-1]:
        assert p["next"] is False
        assert p["src"][-1].rstrip().endswith((".", "!", "?"))
        assert len(p["lines"]) <= lay.rows
    assert all(len(l) <= lay.cols for p in plates for l in p["lines"])
    # couper dans la ligne gaspille moins de place que reculer jusqu'a une ligne finissant une phrase
    sans = bp.pack([l[:4] for l in items], lay.rows)       # sans l'information de coupe (ancien)
    assert len(plates) < len(sans)
    # aucun mot perdu ni repete
    mots = " ".join(" ".join(p["src"]) for p in plates).split()
    assert mots == texte_de(3000).split()


def test_coupure_exemple_cours_a_une_fin_de_phrase(bp, exemple):
    cfg = bp.Config()
    lay = bp.compute_layout(cfg)
    plates = bp.pack(bp.build_lines(bp.read_blocks(exemple), lay.cols, cfg.table_braille), lay.rows)
    assert len(plates) == 3                       # avant la correction : 3 plaques aussi
    assert [p["next"] for p in plates] == [False, False, False]


# ================================================================ F08
def test_F08_fichier_absent(bp, tmp_path):
    with pytest.raises(SystemExit, match="Fichier introuvable : .*cours.docx"):
        bp.generate(tmp_path / "cours.docx", "1", "T", tmp_path / "o")
    assert not (tmp_path / "o").exists()


def test_F08_extension_non_geree(bp, tmp_path):
    f = ecrire(tmp_path, "texte", "cours.odt")
    with pytest.raises(SystemExit, match=r"Format non pris en charge : \.odt .*\.txt, \.md, \.docx, \.pdf"):
        bp.generate(f, "1", "T", tmp_path / "o")


@pytest.mark.parametrize("chap", ["a/b", "", "12345678901", "../x", "ch 1"])
def test_F08_chapitre_invalide(bp, tmp_path, chap):
    f = ecrire(tmp_path, "Un texte.")
    with pytest.raises(SystemExit, match="chapitre invalide"):
        bp.generate(f, chap, "T", tmp_path / "o")
    assert not (tmp_path / "o").exists()


def test_F08_chapitre_valide(bp, tmp_path):
    f = ecrire(tmp_path, "Un texte.")
    assert bp.generate(f, "A-1_b", "T", tmp_path / "o", simulation=True, log=lambda *_: None) == 1


def test_F08_encodage_cp1252(bp, tmp_path):
    f = tmp_path / "vieux.txt"
    f.write_bytes("L'élève écoute à l'école.".encode("cp1252"))
    assert bp.read_blocks(f) == [("p", "L'élève écoute à l'école.")]


def test_F08_pdf_sans_texte(bp, tmp_path, monkeypatch):
    pypdf = pytest.importorskip("pypdf")
    f = tmp_path / "scan.pdf"
    w = pypdf.PdfWriter()
    w.add_blank_page(100, 100)
    with open(f, "wb") as fh:
        w.write(fh)
    with pytest.raises(SystemExit, match="ne contient pas de texte"):
        bp.generate(f, "1", "T", tmp_path / "o")


# ================================================================ F10
def test_F10_transcription_concatenee(bp, exemple):
    """Mot a mot = phrase entiere ; et les textes source redonnent le cours."""
    cfg = bp.Config()
    lay = bp.compute_layout(cfg)
    blocks = bp.read_blocks(exemple)
    items = bp.build_lines(blocks, lay.cols, cfg.table_braille)
    plates = bp.pack(items, lay.rows)
    source = " ".join(" ".join(p["src"]) for p in plates).split()
    attendu = " ".join(t for _, t in blocks).split()
    assert source == attendu
    for kind, texte in blocks:
        mots = [bp.to_braille(m).strip(bp.BLANK) for m in texte.split()]
        entier = bp.to_braille(texte).strip(bp.BLANK).split(bp.BLANK)
        assert [m for m in mots if m] == [m for m in entier if m]


def test_F10_fichiers_txt(bp, exemple, tmp_path, faux_stl):
    sortie = tmp_path / "o"
    n = bp.generate(exemple, "1", "L'ordinateur", sortie, log=lambda *_: None)
    cfg = bp.Config()
    lay = bp.compute_layout(cfg)
    plates = bp.pack(bp.build_lines(bp.read_blocks(exemple), lay.cols, cfg.table_braille), lay.rows)
    assert n == len(plates) == 3
    for i, p in enumerate(plates, 1):
        lignes = (sortie / f"CH1_Plaque_{i}.txt").read_text(encoding="utf-8").splitlines()
        assert lignes[0] == f"CH 1 - PLAQUE {i} / {n} - L'ordinateur"
        assert len([l for l in lignes if l.startswith("ligne ")]) == len(p["lines"])
        assert ("(suite de la plaque precedente)" in lignes) == p["prev"]
        assert ("(la phrase continue sur la plaque suivante)" in lignes) == p["next"]


def test_F10_sans_transcription(bp, exemple, tmp_path, faux_stl):
    sortie = tmp_path / "o"
    bp.generate(exemple, "1", "T", sortie, bp.Config(transcription=False), log=lambda *_: None)
    assert (sortie / "CH1_Plaque_1.stl").exists()
    assert not list(sortie.glob("*.txt")) or \
        [f.name for f in sortie.glob("*.txt")] == ["CH1_recapitulatif.txt"]


def test_F10_option_ligne_de_commande(bp):
    ap_args = bp.build_cfg
    import argparse
    # --sans-transcription coupe l'option ; par defaut elle est active
    for argv, attendu in ((["x.txt"], True), (["x.txt", "--sans-transcription"], False)):
        ns = argparse.Namespace(config=None, **{f.name: None for f in bp.fields(bp.Config)})
        if "--sans-transcription" in argv:
            ns.transcription = False
        assert ap_args(ns).transcription is attendu


# ================================================================ F15
@pytest.mark.parametrize("spec,n,attendu", [
    ("", 5, [1, 2, 3, 4, 5]), ("1-3", 5, [1, 2, 3]), ("2,5,7", 8, [2, 5, 7]),
    ("1-2, 4", 5, [1, 2, 4]), (" 3 ", 3, [3]),
])
def test_F15_choix_des_plaques(bp, spec, n, attendu):
    assert bp.parse_plaques(spec, n) == attendu


@pytest.mark.parametrize("spec", ["abc", "3-1", "0", "1-", "1;x"])
def test_F15_choix_invalide(bp, spec):
    with pytest.raises(SystemExit, match="invalide"):
        bp.parse_plaques(spec, 5)


def test_F15_numero_trop_grand(bp):
    with pytest.raises(SystemExit, match="La plaque 7 n'existe pas"):
        bp.parse_plaques("1-3,7", 3)


def test_F15_generation_partielle(bp, exemple, tmp_path, faux_stl):
    sortie, journal = tmp_path / "o", []
    n = bp.generate(exemple, "1", "T", sortie, bp.Config(plaques="2-3"), log=journal.append)
    assert n == 3                                         # le decoupage complet est calcule
    assert not (sortie / "CH1_Plaque_1.stl").exists()
    assert (sortie / "CH1_Plaque_2.stl").exists() and (sortie / "CH1_Plaque_3.stl").exists()
    assert "Plaques generees : 2 sur 3 (2-3)" in "\n".join(journal)
    # la numerotation reste globale
    assert (sortie / "CH1_Plaque_2.txt").read_text(encoding="utf-8").startswith("CH 1 - PLAQUE 2 / 3")


def test_F15_erreur_avant_ecriture(bp, exemple, tmp_path, faux_stl):
    sortie = tmp_path / "o"
    with pytest.raises(SystemExit, match="n'existe pas"):
        bp.generate(exemple, "1", "T", sortie, bp.Config(plaques="9"), log=lambda *_: None)
    assert not sortie.exists()


def test_F15_toutes_les_plaques_pas_de_ligne_en_plus(bp, exemple, tmp_path):
    journal = []
    bp.generate(exemple, "1", "T", tmp_path / "o", simulation=True, log=journal.append)
    assert "Plaques generees" not in "\n".join(journal)


# ================================================================ F12
def test_F12_fiche_impression(bp, exemple, tmp_path, faux_stl):
    sortie = tmp_path / "o"
    bp.generate(exemple, "1", "L'ordinateur", sortie, log=lambda *_: None)
    fiche = (sortie / "CH1_fiche_impression.md").read_text(encoding="utf-8")
    assert "# Fiche d'impression - CH 1 : L'ordinateur" in fiche
    assert "RECAPITULATIF" in fiche and "CALIBRAGE.stl" in fiche
    assert "| Plaque | Fichier | Points | Duree estimee | Filament (g) | Cout (FCFA) | Imprimee [ ] | Lue au toucher [ ] |" in fiche
    lignes = [l for l in fiche.splitlines() if l.startswith("| ") and "Plaque_" in l]
    assert len(lignes) == 3
    assert "CH1_Plaque_1.stl" in lignes[0]
    assert "**Total (3 plaque(s))**" in fiche


def test_F12_fiche_partielle(bp, exemple, tmp_path, faux_stl):
    sortie = tmp_path / "o"
    bp.generate(exemple, "1", "T", sortie, bp.Config(plaques="2"), log=lambda *_: None)
    fiche = (sortie / "CH1_fiche_impression.md").read_text(encoding="utf-8")
    assert len([l for l in fiche.splitlines() if "Plaque_" in l and l.startswith("| ")]) == 1


def test_filament_volume_coherent(bp):
    cfg = bp.Config()
    lay = bp.compute_layout(cfg)
    g = bp.plate_grams(cfg, lay, 1000)
    assert 40 < g < 90                                    # plaque de 170 x 170 x 3 mm en PLA (env. 65 g)


# ================================================================ F14
def test_F14_archive_zip(bp, exemple, tmp_path, faux_stl):
    import zipfile
    sortie = tmp_path / "o"
    bp.generate(exemple, "1", "T", sortie, apercu=True, zip_archive=True, log=lambda *_: None)
    z = sortie / "CH1_plaques.zip"
    assert z.exists()
    noms = set(zipfile.ZipFile(z).namelist())
    attendus = {f"CH1_Plaque_{i}.{e}" for i in (1, 2, 3) for e in ("stl", "svg", "txt")}
    attendus |= {"CH1_recapitulatif.txt", "CH1_fiche_impression.md"}
    assert noms == attendus


def test_F14_pas_de_zip_par_defaut(bp, exemple, tmp_path, faux_stl):
    sortie = tmp_path / "o"
    bp.generate(exemple, "1", "T", sortie, log=lambda *_: None)
    assert not list(sortie.glob("*.zip"))


# ================================================================ F11
def test_F11_calibrage_structure(bp):
    bandes, boites = bp.calibration_features(bp.Config())
    assert [(cb.diametre_point, cb.hauteur_point) for cb, _ in bandes] == [(1.4, 0.6), (1.6, 0.8), (1.8, 0.9)]
    assert len({len(pts) for _, pts in bandes}) == 1       # meme texte sur chaque bande
    # "abc" + cellule pleine : 1+2+2 + 6 points
    assert len(bandes[0][1]) == 1 + 2 + 2 + 6
    for cb, pts in bandes:
        for x, y in pts:
            assert x + 1 < bp.CALIBRAGE_W - bp.CALIBRAGE_COIN and 3 < y < bp.CALIBRAGE_H - 3
    assert boites                                          # chiffres 1, 2, 3


def test_F11_calibrage_fichiers_rapides(bp, tmp_path, faux_stl):
    journal = []
    bp.calibration(tmp_path / "o", bp.Config(), apercu=True, log=journal.append)
    assert (tmp_path / "o" / "CALIBRAGE.stl").exists()
    svg = (tmp_path / "o" / "CALIBRAGE.svg").read_text(encoding="utf-8")
    import re
    assert sorted(set(re.findall(r'r="([0-9.]+)" fill="#222"', svg))) == ["0.7", "0.8", "0.9"]
    assert "Toucher les 3 bandes" in "\n".join(journal)


@pytest.mark.slow
def test_F11_calibrage_stl_90_x_50(bp, tmp_path):
    pytest.importorskip("trimesh"); pytest.importorskip("manifold3d")
    chemin = bp.calibration(tmp_path / "o", bp.Config(), log=lambda *_: None)
    import trimesh
    m = trimesh.load(chemin)
    (x0, y0, _), (x1, y1, z1) = m.bounds
    assert (x1 - x0, y1 - y0) == (pytest.approx(90, abs=0.01), pytest.approx(50, abs=0.01))
    assert z1 == pytest.approx(3 + 0.9, abs=0.05)          # bande 3 : points de 0,9 mm


def test_F11_ligne_de_commande(bp, tmp_path, faux_stl):
    bp.main(["--calibrage", "--sortie", str(tmp_path / "o")])
    assert (tmp_path / "o" / "CALIBRAGE.stl").exists()


# ================================================================ interface
def test_ligne_de_commande_complete(bp, exemple, tmp_path, faux_stl):
    bp.main([str(exemple), "1", "L'ordinateur", "--sortie", str(tmp_path / "o"),
             "--plaques", "1-2", "--zip", "--apercu", "--sans-transcription"])
    noms = {f.name for f in (tmp_path / "o").iterdir()}
    assert "CH1_plaques.zip" in noms and "CH1_Plaque_2.svg" in noms
    assert "CH1_Plaque_3.stl" not in noms and "CH1_Plaque_1.txt" not in noms


def test_fenetre_se_construit(bp, monkeypatch):
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk(); root.destroy()
    except tk.TclError:
        pytest.skip("pas d'ecran disponible")
    monkeypatch.setattr(tk.Tk, "mainloop", lambda self, *a: self.destroy())
    bp.run_gui(bp.Config())


# ================================================================ F13
def test_F13_cout_calcule(bp):
    cfg = bp.Config()
    assert cfg.prix_kg_fcfa == 20000
    assert bp.plate_cost(cfg, 66.0) == pytest.approx(1320)
    assert bp.plate_cost(bp.Config(prix_kg_fcfa=10000), 66.0) == pytest.approx(660)


def test_F13_recapitulatif_et_fiche(bp, exemple, tmp_path, faux_stl):
    journal, sortie = [], tmp_path / "o"
    bp.generate(exemple, "1", "T", sortie, bp.Config(prix_kg_fcfa=10000), log=journal.append)
    recap = "\n".join(journal)
    assert "Filament : ~" in recap and "FCFA par plaque" in recap
    assert "au total (prix du kg : 10000 FCFA)" in recap
    fiche = (sortie / "CH1_fiche_impression.md").read_text(encoding="utf-8")
    lignes = [l for l in fiche.splitlines() if l.startswith("| ") and "Plaque_" in l]
    cout = [float(l.split("|")[6]) for l in lignes]          # colonne Cout (FCFA)
    grammes = [float(l.split("|")[5]) for l in lignes]
    assert all(c == pytest.approx(g * 10, abs=6) for c, g in zip(cout, grammes))
    assert "cout total ~" in fiche and "10000 FCFA" in fiche


def test_F13_fichier_ini_et_ligne_de_commande(bp, tmp_path):
    ini = tmp_path / "r.ini"
    bp.write_config(ini)
    assert "prix_kg_fcfa = 20000" in ini.read_text(encoding="utf-8")
    ini.write_text(ini.read_text(encoding="utf-8").replace("prix_kg_fcfa = 20000", "prix_kg_fcfa = 15000"),
                   encoding="utf-8")
    assert bp.load_config(ini, bp.Config()).prix_kg_fcfa == 15000
    cours = ecrire(tmp_path, "Un texte.")
    journal = []
    bp.generate(cours, "1", "T", tmp_path / "o", bp.Config(prix_kg_fcfa=1),
                simulation=True, log=journal.append)
    assert "prix du kg : 1 FCFA" in chr(10).join(journal)
