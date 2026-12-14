"""Plugin pytest d'analyse : note, pour chaque test, les appels (méthode, route du contrat, HTTP, code d'erreur)."""
import json, os, re
import pytest
from starlette.routing import Match

CALLS = []          # (test, methode, route, http, code)
COURANT = [None]


def pytest_runtest_setup(item):
    COURANT[0] = item.nodeid


def pytest_configure(config):
    from fastapi.testclient import TestClient
    from main import app
    original = TestClient.request

    def route_de(methode, chemin):
        scope = {"type": "http", "method": methode, "path": chemin, "root_path": "", "query_string": b"", "headers": []}
        for r in app.router.routes:
            m, _ = r.matches(scope)
            if m == Match.FULL and hasattr(r, "methods"):
                return r.path
        return "(statique)"

    def espion(self, methode, url, *a, **k):
        rep = original(self, methode, url, *a, **k)
        chemin = str(url).split("?")[0]
        code = None
        try:
            d = rep.json().get("detail")
            if isinstance(d, dict):
                code = d.get("code")
        except Exception:
            pass
        CALLS.append((COURANT[0], methode.upper(), route_de(methode.upper(), chemin), rep.status_code, code))
        return rep
    TestClient.request = espion


def pytest_sessionfinish(session):
    out = os.environ.get("TRACE_OUT")
    if out:
        json.dump(CALLS, open(out, "w", encoding="utf-8"))
