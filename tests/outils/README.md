# Outils de contrôle de l'API

Deux petits programmes pour vérifier, après chaque changement du contrat (`docs/Contrat_API.md`), du serveur (`backend/main.py`) ou de la maquette (`frontend/js/mock.js`), que tout reste d'accord. Ils ne sont **pas** des tests `pytest` (pytest ne les ramasse pas) : on les lance à la main, depuis la racine du projet.

Il faut le `.venv` du projet (`pytest`, `httpx`, `trimesh`… voir `backend/requirements.txt`). Le premier outil demande aussi **Node.js** (`node --version` doit répondre).

## 1. `comparer_mock.py` : `mock.js` fait-il la même chose que le vrai serveur ?

```
.venv\Scripts\python.exe tests\outils\comparer_mock.py
```

Il joue le même scénario (26 appels, 21 erreurs) sur `mock.js` et sur le serveur, avec un faux maillage 3D et un faux OctoPrint (aucun vrai réseau, aucune imprimante). Ça prend une dizaine de secondes.

Comment lire le résultat :

- `[OK   ]` : mêmes noms de champs et mêmes types (ou même erreur : statut, code, champ, message).
- `TYPE`, `MANQUE_SERVEUR`, `MANQUE_MOCK` ou une erreur différente : **vrai écart**, à corriger dans `mock.js` ou dans le serveur. Le programme se termine alors avec le code 1.
- `NULL`, `VIDE` : valeur nulle ou liste vide d'un seul côté. C'est presque toujours dû au scénario (le mock démarre avec trois chapitres déjà générés). À lire, pas forcément à corriger. Trois écarts de ce genre sont connus aujourd'hui : `etat.dernier_dossier`, `importer_pdf.caracteres_ignores` et `suiviGeneration_en_cours.plaques[].nb_points`.

Fichiers : `scenario_mock.js` (le scénario côté mock, exécuté par Node), `scenario_serveur.py` (le même côté serveur). Pour ajouter un appel à comparer, ajoutez la même ligne dans les deux scénarios, avec le même nom.

## 2. `couverture_api.py` : le contrat, le serveur et les tests sont-ils d'accord ?

```
.venv\Scripts\python.exe tests\outils\couverture_api.py
```

Il lance toute la suite `pytest` (environ 30 secondes) en notant chaque requête envoyée par chaque test (`trace_plugin.py`), puis affiche :

1. les routes du contrat absentes du serveur, et inversement (`/api/sante` n'est pas dans le contrat : normal) ;
2. pour chaque route, le nombre de tests qui l'appellent et les statuts HTTP vus ;
3. pour chaque code d'erreur du § 6 : présent dans le serveur ? vu dans un test ? même statut HTTP que le contrat ? (`PLAQUE_HORS_PLATEAU` et `PLAQUE_TROP_PETITE` n'ont pas de statut dans le code : ils viennent de la mise en page ; `GENERATION_ECHOUEE` est dans le champ `erreur` d'une réponse 200) ;
4. les codes cités dans une section du § 4 mais jamais vus dans un test.

À la fin, « Éléments manquants : 0 » veut dire que tout est d'accord ; sinon la liste dit quoi ajouter. Les chiffres du rapport `docs/RAPPORT_TESTS_API.md` viennent de cette sortie.
