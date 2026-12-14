"""Couverture de l'API par les tests : contrat (docs/Contrat_API.md) contre serveur contre tests.

    .venv/Scripts/python.exe tests/outils/couverture_api.py

Lance toute la suite pytest avec trace_plugin.py (qui note chaque requête envoyée par chaque test), puis affiche :
1. les routes du contrat absentes du serveur, et inversement ;
2. pour chaque route : combien de tests l'appellent et quels statuts HTTP ils ont vus ;
3. pour chaque code d'erreur du § 6 : présent dans le serveur ? vu dans un test ? même statut HTTP que le contrat ?
4. pour chaque section du § 4 : les codes cités mais jamais vus dans un test.
Code de sortie 1 s'il manque une route, un code ou un test d'erreur cité.
"""
import collections, json, os, re, subprocess, sys, tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
RACINE = Path(__file__).resolve().parents[2]
OUTILS = Path(__file__).resolve().parent
norm = lambda p: re.sub(r"\{[^}]+\}", "{}", p)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        trace = Path(tmp) / "trace.json"
        env = {**os.environ, "TRACE_OUT": str(trace), "PYTHONPATH": os.pathsep.join([str(OUTILS), str(RACINE / "backend")])}
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider",
                            "-p", "trace_plugin"], cwd=RACINE, env=env, capture_output=True, text=True, encoding="utf-8")
        print(r.stdout.strip().splitlines()[-1])
        if r.returncode or not trace.is_file():
            sys.exit("Les tests échouent : corrigez-les d'abord.\n" + r.stdout[-1500:])
        calls = json.loads(trace.read_text(encoding="utf-8"))
    contrat = (RACINE / "docs" / "Contrat_API.md").read_text(encoding="utf-8")
    main_py = (RACINE / "backend" / "main.py").read_text(encoding="utf-8")
    manque = 0

    routes_contrat = re.findall(r"^\| \d+ \| (\w+) \| `([^`]+)` \|", contrat, re.M)
    routes_serveur = [(m.upper(), p) for m, p in re.findall(r'^@app\.(get|post|put|patch|delete)\("([^"]+)"', main_py, re.M)]
    rc, rs = {(m, norm(p)) for m, p in routes_contrat}, {(m, norm(p)) for m, p in routes_serveur}
    print("\n1. Dans le contrat, absent du serveur :", sorted(rc - rs) or "rien")
    print("   Dans le serveur, absent du contrat :", sorted(rs - rc) or "rien")
    manque += len(rc - rs)

    par, http, codes = collections.defaultdict(set), collections.defaultdict(set), collections.defaultdict(set)
    vus = collections.defaultdict(set)
    for test, m, route, statut, code in calls:
        k = (m, norm(route))
        par[k].add(test); http[k].add(statut)
        if code: codes[code].add(test); vus[k].add(code)
    print("\n2. Tests qui appellent chaque route | statuts HTTP vus")
    for m, p in routes_contrat:
        k = (m, norm(p))
        print(f"   {m:6} {p:42} {len(par[k]):4}   {sorted(http[k])}")
        manque += not par[k]

    sec6 = contrat.split("## 6.")[1].split("## 7.")[0]
    codes6 = dict(re.findall(r"^\| `([A-Z_]+)` \| ([^|]+) \|", sec6, re.M))
    print("\n3. Codes d'erreur du § 6 : serveur | vu en test | HTTP contrat -> serveur")
    for code, h in codes6.items():
        http_serveur = sorted(set(re.findall(r'erreur\((\d+), "%s"' % code, main_py)))
        hors_http = "pas en HTTP" in h                       # GENERATION_ECHOUEE : dans le champ `erreur`
        vu = bool(codes[code]) or hors_http or code in ("PLAQUE_HORS_PLATEAU", "PLAQUE_TROP_PETITE")
        dans_serveur = code in main_py
        attendu = re.match(r"\d{3}", h.strip())
        diff = bool(attendu and http_serveur and set(http_serveur) != {attendu[0]})
        print(f"   {code:28} {'oui' if dans_serveur else 'NON':4} {'oui' if codes[code] else ('(champ erreur)' if vu else 'NON'):15} {h.strip()[:12]:12} -> {http_serveur or '-'}{'  DIFFÈRE' if diff and code != 'FORMAT_NON_PRIS_EN_CHARGE' else ''}")
        manque += (not dans_serveur) + (not vu)
    inconnus = set(re.findall(r'erreur\(\d+, "([A-Z_]+)"', main_py)) - set(codes6)
    print("   Codes du serveur absents du § 6 :", sorted(inconnus) or "rien")
    manque += len(inconnus)

    print("\n4. Codes cités dans chaque section du § 4 mais jamais vus dans un test")
    parts = re.split(r"^### 4\.(\d+) ", contrat.split("## 4. Détail")[1].split("## 5.")[0], flags=re.M)
    table = {n: (m, p) for n, m, p in re.findall(r"^\| (\d+) \| (\w+) \| `([^`]+)` \|", contrat, re.M)}
    for num, corps in zip(parts[1::2], parts[2::2]):
        corps = re.sub(r"\(sans [^)]*\)", "", corps)          # « (sans SELECTION_INVALIDE…) » : codes exclus
        cites = {c for c in re.findall(r"`(?:\d{3} )?([A-Z][A-Z_]{5,})`", corps) if c in codes6}
        m, p = table[num]
        absents = sorted(cites - vus[(m, norm(p))] - {"GENERATION_ECHOUEE"})
        if absents:
            print(f"   4.{num} {m} {p}: {absents}"); manque += len(absents)
    print("   (fin)")
    print(f"\nÉléments manquants : {manque}")
    return 1 if manque else 0


if __name__ == "__main__":
    sys.exit(main())
