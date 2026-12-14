# -*- mode: python ; coding: utf-8 -*-
"""Fabrication de dist\\Braille3D\\Braille3D.exe (dossier, pas fichier unique : démarrage rapide).

    build_exe.bat          (ou : pyinstaller build_exe.spec --noconfirm --clean)

Voir docs/INSTALLATION_EXE.md.
"""
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

RACINE = Path(SPECPATH)

datas = [(str(RACINE / "frontend"), "frontend")]              # pages, css, js : servis par le serveur
datas += collect_data_files("trimesh")                        # ressources internes de trimesh
datas += collect_data_files("docx")                           # modèles de python-docx (lecture des .docx)
datas += collect_data_files("certifi")                        # certificats d'httpx (adresses https de l'imprimante)

binaries = []
for paquet in ("manifold3d", "mapbox_earcut", "shapely"):    # extensions natives du moteur 3D
    binaries += collect_dynamic_libs(paquet)

hiddenimports = []
hiddenimports += collect_submodules("uvicorn")                # protocoles et boucles choisis à l'exécution
hiddenimports += collect_submodules("trimesh")
hiddenimports += collect_submodules("manifold3d")
hiddenimports += ["multipart", "python_multipart", "email.mime.multipart", "main", "braille_plates"]

# Facultatifs ou inutiles pour l'application : on ne les embarque pas (taille, démarrage).
excludes = ["tkinter", "matplotlib", "pytest", "IPython", "notebook", "scipy", "pandas", "PIL.ImageTk",
            "louis"]                                          # liblouis : traduction intégrée à la place

a = Analysis(
    [str(RACINE / "backend" / "lanceur.py")],
    pathex=[str(RACINE / "backend")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,                                    # dossier : les bibliothèques restent à côté
    name="Braille3D",
    console=True,                                             # la fenêtre noire EST le serveur : la fermer l'arrête
    upx=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    upx=False,
    name="Braille3D",
)
