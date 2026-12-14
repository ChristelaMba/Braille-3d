# Braille 3D

Transforme un cours en plaquettes braille imprimables en 3D (STL).

## Structure

- `backend/` : serveur FastAPI (`main.py`) et moteur (`braille_plates.py`)
- `frontend/` : pages web (`index.html`, `css/`, `js/`, `pages/`)
- `docs/` : contrat d'API (`Contrat_API.md`)
- `tests/` : tests automatiques

## Installation (Windows, Python 3.12)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r backend\requirements.txt
```

## Lancer

```powershell
python backend\main.py
```

Ouvrir http://localhost:8000. Vérification : http://localhost:8000/api/sante doit afficher `{"statut":"ok"}`.

## Tests

```powershell
python -m pytest tests
```
