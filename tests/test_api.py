"""Tests du serveur FastAPI (backend/main.py)."""
from fastapi.testclient import TestClient

from main import app


def test_api_sante():
    r = TestClient(app).get("/api/sante")
    assert r.status_code == 200
    assert r.json() == {"statut": "ok"}
