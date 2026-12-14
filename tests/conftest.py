"""Configuration commune des tests : acces au module et traduction integree."""
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "backend"))   # moteur et serveur (main.py)

import braille_plates  # noqa: E402


@pytest.fixture(autouse=True)
def traduction_integree(monkeypatch):
    """Les tests ne dependent pas de liblouis : on force la traduction integree."""
    monkeypatch.setattr(braille_plates, "_LOUIS", False)
    braille_plates.IGNORED.clear()


@pytest.fixture
def bp():
    return braille_plates


@pytest.fixture
def exemple():
    return Path(__file__).resolve().parent / "exemple_cours.txt"


@pytest.fixture
def faux_stl(monkeypatch):
    """Remplace la creation 3D (lente) par un fichier STL vide : teste les noms de fichiers."""
    class Faux:
        def export(self, path):
            Path(path).write_bytes(b"solid faux\nendsolid faux\n")
    monkeypatch.setattr(braille_plates, "plate_mesh", lambda *a, **k: Faux())
    monkeypatch.setattr(braille_plates, "calibration_mesh", lambda *a, **k: Faux(), raising=False)
