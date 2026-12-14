"""Compare frontend/js/mock.js au vrai serveur : mêmes champs, mêmes types, mêmes erreurs ?

    .venv/Scripts/python.exe tests/outils/comparer_mock.py

Rejoue le même scénario sur mock.js (Node) et sur le serveur (faux maillage, faux OctoPrint), puis compare :
- pour chaque réponse réussie : noms de champs et types (récursivement) ;
- pour chaque erreur : statut, code, champ et message (les chiffres sont ignorés : le mock et le moteur
  ne découpent pas le texte en autant de plaques).
Les écarts « de valeurs » (le mock démarre avec trois chapitres déjà générés, par exemple) sont signalés
« NULL » ou « VIDE » : à lire, pas forcément à corriger. Sortie : code 0 si aucun écart de nom ou de type.
"""
import json, re, subprocess, sys, tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
RACINE = Path(__file__).resolve().parents[2]
OUTILS = Path(__file__).resolve().parent


def typ(v):
    if v is None: return "null"
    if isinstance(v, bool): return "bool"
    if isinstance(v, (int, float)): return "number"
    if isinstance(v, str): return "string"
    return "object" if isinstance(v, dict) else "array"


def fusion(liste):
    """Éléments d'une liste -> un seul objet qui réunit les champs de tous (un champ null cède la place)."""
    if all(isinstance(x, dict) for x in liste):
        out = {}
        for x in liste:
            for k, v in x.items():
                if k not in out or out[k] is None:
                    out[k] = v
        return out
    return liste[0]


def parcourir(m, s, chemin, diffs):
    tm, ts = typ(m), typ(s)
    if tm != ts:
        diffs.append(("NULL" if "null" in (tm, ts) else "TYPE", chemin, f"mock={tm} serveur={ts}"))
    elif tm == "object":
        for k in sorted(set(m) | set(s)):
            if k not in s: diffs.append(("MANQUE_SERVEUR", f"{chemin}.{k}", "champ du mock absent du serveur"))
            elif k not in m: diffs.append(("MANQUE_MOCK", f"{chemin}.{k}", "champ du serveur absent du mock"))
            else: parcourir(m[k], s[k], f"{chemin}.{k}", diffs)
    elif tm == "array":
        if m and s: parcourir(fusion(m), fusion(s), chemin + "[]", diffs)
        elif bool(m) != bool(s): diffs.append(("VIDE", chemin, f"mock={'vide' if not m else 'rempli'} serveur={'vide' if not s else 'rempli'}"))


def lancer(commande, **kw):
    r = subprocess.run(commande, cwd=RACINE, capture_output=True, text=True, encoding="utf-8", **kw)
    if r.returncode:
        sys.exit(f"Échec de {' '.join(map(str, commande))}\n{r.stdout}\n{r.stderr[-1500:]}")
    return r.stdout.strip()


def main():
    with tempfile.TemporaryDirectory() as tmp:
        f_mock, f_serv = Path(tmp) / "mock.json", Path(tmp) / "serveur.json"
        print(lancer(["node", str(OUTILS / "scenario_mock.js"), str(f_mock)]))
        print(lancer([sys.executable, str(OUTILS / "scenario_serveur.py"), str(f_serv)]).splitlines()[-1])
        mock, serv = (json.loads(f.read_text(encoding="utf-8")) for f in (f_mock, f_serv))
    graves = autres = 0
    print("\n--- RÉPONSES (noms de champs et types) ---")
    for nom in mock["ok"]:
        diffs = []
        parcourir(mock["ok"][nom], serv["ok"][nom], nom, diffs)
        print(f"[{'OK   ' if not diffs else 'ÉCART'}] {nom}")
        for d in diffs:
            print("        ", *d)
            if d[0] in ("TYPE", "MANQUE_SERVEUR", "MANQUE_MOCK"): graves += 1
            else: autres += 1
    print("\n--- ERREURS (statut, code, champ, message) ---")
    for nom, m in mock["erreurs"].items():
        s = serv["erreurs"].get(nom)
        if not isinstance(m, dict) or not isinstance(s, dict):
            print(f"[ÉCART] {nom}: mock={m} serveur={s}"); graves += 1; continue
        sans_chiffres = lambda v: re.sub(r"\d+", "#", v) if isinstance(v, str) else v
        ecarts = [(c, m.get(c), s.get(c)) for c in ("status", "code", "champ", "message")
                  if sans_chiffres(m.get(c)) != sans_chiffres(s.get(c))]
        print(f"[{'OK   ' if not ecarts else 'ÉCART'}] {nom}")
        for c, a, b in ecarts:
            print(f"         {c}: mock={a!r}  serveur={b!r}"); graves += 1
    print(f"\nURLs identiques : {mock['urls'] == serv['urls']}")
    print(f"Écarts de nom, de type ou d'erreur : {graves} ; écarts de valeur à lire (NULL, VIDE) : {autres}")
    return 1 if graves else 0


if __name__ == "__main__":
    sys.exit(main())
