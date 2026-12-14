"""Point d'entrée de l'application Windows (Braille3D.exe) : démarre le serveur et ouvre le navigateur.

    python backend/lanceur.py        (en développement, comme l'exe)

- Port : 8000 s'il est libre, sinon le suivant (8001, 8002…), sinon un port choisi par Windows.
- Si Braille 3D tourne déjà (sur 8000 ou l'un des ports suivants), on ouvre seulement le navigateur dessus
  (un seul serveur à la fois, sinon deux serveurs se partageraient atelier.json).
- BRAILLE_SANS_NAVIGATEUR=1 : ne pas ouvrir le navigateur (essais automatiques).
- La fenêtre noire est le serveur : la fermer (ou Ctrl+C) l'arrête.
- Les données (atelier.json, reglages_plaques.ini, cours/, plaques_CHn/) sont à côté de l'exe (§ 7 du contrat).
"""
import json
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

PORT_PAR_DEFAUT = 8000
NB_PORTS_ESSAYES = 20
HOTE = "127.0.0.1"


def port_libre(prefere=PORT_PAR_DEFAUT, essais=NB_PORTS_ESSAYES) -> int:
    """Premier port libre à partir de `prefere` ; si aucun, un port choisi par le système."""
    for port in range(prefere, prefere + essais):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((HOTE, port))                          # pas de SO_REUSEADDR : un port occupé reste occupé
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((HOTE, 0))
        return s.getsockname()[1]


def braille3d_repond(port, delai=1.0) -> bool:
    """Vrai si http://localhost:port/api/sante répond {"statut": "ok"} (c'est notre serveur)."""
    try:
        with urllib.request.urlopen(f"http://{HOTE}:{port}/api/sante", timeout=delai) as r:
            return json.loads(r.read().decode("utf-8")) == {"statut": "ok"}
    except (OSError, ValueError):
        return False


def instance_en_cours(prefere=PORT_PAR_DEFAUT, essais=NB_PORTS_ESSAYES):
    """Port où Braille 3D tourne déjà, ou None. (Un autre programme sur ce port n'est pas Braille 3D.)"""
    for port in range(prefere, prefere + essais):
        if braille3d_repond(port, delai=0.5):
            return port
    return None


def ouvrir(url):
    if not os.environ.get("BRAILLE_SANS_NAVIGATEUR"):
        webbrowser.open(url)


def ouvrir_navigateur_quand_pret(serveur, port, ouvrir=ouvrir, delai_max=30):
    """Attend que le serveur écoute, puis ouvre la page d'accueil (dans un thread à part)."""
    def attendre():
        fin = time.time() + delai_max
        while time.time() < fin and not serveur.started:
            time.sleep(0.1)
        if serveur.started:
            ouvrir(f"http://localhost:{port}/")
    t = threading.Thread(target=attendre, daemon=True)
    t.start()
    return t


def attendre_touche():
    """Dans l'exe, garde la fenêtre ouverte pour qu'on puisse lire un message d'erreur."""
    if getattr(sys, "frozen", False) and sys.stdin and sys.stdin.isatty():
        try:
            input("\nAppuyez sur Entrée pour fermer cette fenêtre.")
        except EOFError:
            pass


def main() -> int:
    if sys.stdout is None:                                   # exe sans console : uvicorn a besoin d'un flux
        sys.stdout = sys.stderr = open(os.devnull, "w")
    deja = instance_en_cours()
    if deja:
        print(f"Braille 3D est déjà ouvert sur http://localhost:{deja}/ : ouverture du navigateur.")
        ouvrir(f"http://localhost:{deja}/")
        return 0
    try:
        import uvicorn
        import main as serveur                               # backend/main.py : l'application FastAPI
        port = port_libre()
        dossier = serveur.dossier_donnees()
        print("=" * 62)
        print(f"  Braille 3D  -  http://localhost:{port}/")
        print(f"  Données : {dossier}")
        print("  Fermez cette fenêtre pour arrêter Braille 3D.")
        print("=" * 62, flush=True)
        config = uvicorn.Config(serveur.app, host=HOTE, port=port, log_level="warning")
        serveur_http = uvicorn.Server(config)
        ouvrir_navigateur_quand_pret(serveur_http, port)
        serveur_http.run()
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as e:                                   # pas de trace brute devant l'utilisatrice
        print(f"\nBraille 3D n'a pas pu démarrer : {type(e).__name__} : {e}")
        attendre_touche()
        return 1


if __name__ == "__main__":
    sys.exit(main())
