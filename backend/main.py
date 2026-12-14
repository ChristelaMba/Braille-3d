"""Serveur Braille 3D : sert le frontend et expose l'API (http://localhost:8000)."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(title="Braille 3D")


@app.get("/api/sante")
def sante():
    return {"statut": "ok"}


# En dernier : "/" sert frontend/index.html, et le reste du dossier (css, js, pages).
# Les routes /api/... déclarées plus haut passent donc en premier.
app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
