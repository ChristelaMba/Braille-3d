"""Lanceur de l'application Windows (backend/lanceur.py) : port libre, instance déjà ouverte, navigateur."""
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import lanceur


class Faux(BaseHTTPRequestHandler):
    reponse = b'{"statut":"ok"}'

    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(self.reponse)

    def log_message(self, *a):
        pass


@pytest.fixture
def faux_serveur():
    """Petit serveur HTTP local sur un port libre, qui répond comme /api/sante (ou autre chose)."""
    ouverts = []

    def demarrer(reponse=b'{"statut":"ok"}'):
        handler = type("H", (Faux,), {"reponse": reponse})
        srv = HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        ouverts.append(srv)
        return srv.server_address[1]
    yield demarrer
    for s in ouverts:
        s.shutdown(); s.server_close()


def occuper(port):
    s = socket.socket(); s.bind(("127.0.0.1", port)); s.listen(1)
    return s


def test_port_libre_prend_le_port_demande_s_il_est_libre():
    with socket.socket() as s:                      # trouve un port libre pour l'essai
        s.bind(("127.0.0.1", 0)); libre = s.getsockname()[1]
    assert lanceur.port_libre(libre, essais=1) == libre


def test_port_libre_saute_les_ports_occupes():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); premier = s.getsockname()[1]
    occupe = occuper(premier)
    try:
        port = lanceur.port_libre(premier, essais=5)
        assert port != premier and premier < port <= premier + 4
    finally:
        occupe.close()


def test_port_libre_si_tout_est_occupe_demande_un_port_au_systeme():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); premier = s.getsockname()[1]
    occupe = occuper(premier)
    try:
        port = lanceur.port_libre(premier, essais=1)
        assert port > 0 and port != premier
    finally:
        occupe.close()


def test_braille3d_repond(faux_serveur):
    assert lanceur.braille3d_repond(faux_serveur()) is True
    assert lanceur.braille3d_repond(faux_serveur(b'{"detail":"Not Found"}')) is False   # un autre programme
    assert lanceur.braille3d_repond(faux_serveur(b"pas du json")) is False
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); mort = s.getsockname()[1]
    assert lanceur.braille3d_repond(mort, delai=0.3) is False                           # rien n'écoute


def test_instance_en_cours_trouve_braille3d_sur_un_port_suivant(faux_serveur):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); premier = s.getsockname()[1]
    # Pas de contrôle des ports voisins dans un test : on vérifie le balayage sur une plage de 1 port.
    ok = faux_serveur()
    assert lanceur.instance_en_cours(ok, essais=1) == ok
    assert lanceur.instance_en_cours(premier, essais=1) is None


def test_le_navigateur_s_ouvre_quand_le_serveur_est_pret():
    class Serveur:
        started = False
    ouverts = []
    srv = Serveur()
    t = lanceur.ouvrir_navigateur_quand_pret(srv, 8123, ouvrir=ouverts.append, delai_max=5)
    time.sleep(0.3)
    assert ouverts == []                            # pas avant que le serveur écoute
    srv.started = True
    t.join(timeout=3)
    assert ouverts == ["http://localhost:8123/"]


def test_le_navigateur_ne_s_ouvre_pas_si_le_serveur_ne_demarre_pas():
    class Serveur:
        started = False
    ouverts = []
    lanceur.ouvrir_navigateur_quand_pret(Serveur(), 8123, ouvrir=ouverts.append, delai_max=0.3).join(timeout=3)
    assert ouverts == []


def test_ouvrir_respecte_braille_sans_navigateur(monkeypatch):
    appels = []
    monkeypatch.setattr(lanceur.webbrowser, "open", appels.append)
    monkeypatch.setenv("BRAILLE_SANS_NAVIGATEUR", "1")
    lanceur.ouvrir("http://localhost:8000/")
    assert appels == []
    monkeypatch.delenv("BRAILLE_SANS_NAVIGATEUR")
    lanceur.ouvrir("http://localhost:8000/")
    assert appels == ["http://localhost:8000/"]


def test_main_ouvre_le_navigateur_sur_l_instance_deja_lancee(monkeypatch, faux_serveur):
    port = faux_serveur()
    ouverts = []
    monkeypatch.setattr(lanceur, "PORT_PAR_DEFAUT", port)
    monkeypatch.setattr(lanceur, "NB_PORTS_ESSAYES", 1)
    monkeypatch.setattr(lanceur, "instance_en_cours", lambda: port)
    monkeypatch.setattr(lanceur, "ouvrir", ouverts.append)
    assert lanceur.main() == 0
    assert ouverts == [f"http://localhost:{port}/"]


def test_main_demarre_le_serveur_sur_un_port_libre_et_l_arrete(monkeypatch, tmp_path):
    """Vrai démarrage d'uvicorn dans un thread, /api/sante répond, puis arrêt propre."""
    import urllib.request
    monkeypatch.setenv("BRAILLE_DATA_DIR", str(tmp_path / "donnees"))
    monkeypatch.setenv("BRAILLE_SANS_NAVIGATEUR", "1")
    monkeypatch.setattr(lanceur, "instance_en_cours", lambda: None)
    import uvicorn
    serveurs = []
    vrai = uvicorn.Server

    class Espion(vrai):
        def __init__(self, config):
            super().__init__(config); serveurs.append(self)
    monkeypatch.setattr(uvicorn, "Server", Espion)
    code = []
    t = threading.Thread(target=lambda: code.append(lanceur.main()), daemon=True)
    t.start()
    fin = time.time() + 20
    while time.time() < fin and not (serveurs and serveurs[0].started):
        time.sleep(0.05)
    assert serveurs and serveurs[0].started
    port = serveurs[0].config.port
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/sante", timeout=5) as r:
        assert r.read() == b'{"statut":"ok"}'
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:       # le front est servi
        assert r.status == 200
    serveurs[0].should_exit = True
    t.join(timeout=15)
    assert code == [0] and not t.is_alive()
    assert (tmp_path / "donnees").is_dir()


def test_main_affiche_l_erreur_de_demarrage(monkeypatch, capsys):
    monkeypatch.setattr(lanceur, "instance_en_cours", lambda: None)
    monkeypatch.setattr(lanceur, "port_libre", lambda *a: (_ for _ in ()).throw(OSError("réseau coupé")))
    assert lanceur.main() == 1
    assert "n'a pas pu démarrer" in capsys.readouterr().out
