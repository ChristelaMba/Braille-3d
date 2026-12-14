# Rapport de tests de l'API Braille 3D

Rapport du 14/12/2026, branche `backend-tests`. Il compare `docs/Contrat_API.md`, `backend/main.py`, `tests/` et `frontend/js/mock.js`.

## 1. En bref

- **453 tests, tous verts** (`pytest`, environ 30 s) : 61 tests du moteur (`tests/test_braille_plates.py`) et 392 tests de l'API (`tests/test_api.py`).
- Les **26 endpoints du contrat** existent dans `backend/main.py`, avec les mêmes méthodes et les mêmes URL. Seul `GET /api/sante` est en plus (voie de contrôle, absente du contrat).
- Les **32 codes d’erreur du § 6** sont tous produits par le serveur avec le bon code HTTP, et tous vus dans au moins un test.
- Chaque test a un délai maximal de 120 s (`pytest-timeout`) : un test bloqué échoue au lieu de tout figer.
- Aucun test n'ouvre de connexion réseau réelle, ne lance PrusaSlicer, ni n'ouvre l'explorateur Windows (voir § 4).

Pour relancer : `.venv\Scripts\python.exe -m pytest` (depuis la racine du projet).

## 2. Tests par endpoint

« Tests qui l'appellent » = nombre de tests qui envoient au moins une requête à cette route (un test paramétré compte pour chaque cas). Les routes `import`, `generer` et `generer/{id}` ont des totaux élevés parce que beaucoup de tests s'en servent pour préparer leur situation de départ.

| # | Méthode | URL | Tests qui l'appellent | Statuts HTTP observés |
|---|---|---|---|---|
| 1 | GET | `/api/etat` | 13 | 200 |
| 2 | GET | `/api/options` | 5 | 200 |
| 3 | GET | `/api/reglages` | 22 | 200 |
| 4 | PUT | `/api/reglages` | 33 | 200, 400, 422 |
| 5 | POST | `/api/reglages/reinitialiser` | 2 | 200 |
| 6 | POST | `/api/reglages/verifier` | 21 | 200, 400 |
| 7 | POST | `/api/reglages/ini` | 12 | 200, 400 |
| 8 | GET | `/api/reglages/ini` | 7 | 200 |
| 9 | POST | `/api/import` | 214 | 200, 400, 415, 422 |
| 10 | POST | `/api/simulation` | 49 | 200, 400, 404, 422 |
| 11 | POST | `/api/apercu` | 18 | 200, 400, 404, 422 |
| 12 | POST | `/api/generer` | 125 | 202, 400, 404, 409, 422, 500 |
| 13 | GET | `/api/generer/{tache_id}` | 119 | 200, 404 |
| 14 | POST | `/api/generer/{tache_id}/annuler` | 10 | 200, 404 |
| 15 | GET | `/api/chapitres` | 12 | 200 |
| 16 | GET | `/api/chapitres/{n}` | 25 | 200, 404 |
| 17 | DELETE | `/api/chapitres/{n}` | 8 | 200, 404, 409, 500 |
| 18 | POST | `/api/chapitres/{n}/ouvrir-dossier` | 3 | 200, 404, 500 |
| 19 | PATCH | `/api/chapitres/{n}/suivi/{numero}` | 22 | 200, 400, 404 |
| 20 | GET | `/api/chapitres/{n}/zip` | 6 | 200, 404 |
| 21 | GET | `/api/chapitres/{n}/fiche` | 5 | 200, 404 |
| 22 | GET | `/api/fichiers/{n}/{nom}` | 29 | 200, 404 |
| 23 | POST | `/api/calibrage` | 21 | 200, 400, 500 |
| 24 | POST | `/api/calibrage/appliquer` | 20 | 200, 400 |
| 25 | POST | `/api/imprimante/test` | 35 | 200, 400, 409, 502 |
| 26 | POST | `/api/imprimante/envoyer` | 36 | 200, 400, 404, 409, 500, 502 |

Le test `test_parcours_complet_d_une_utilisatrice` traverse 18 de ces routes dans l'ordre d'une vraie session (PDF, réglages, simulation, aperçu, génération réelle avec vrais STL, ZIP, fiche, historique, suivi, suppression).

## 3. Codes d'erreur du § 6

« Tests » = nombre de tests dans lesquels le serveur a renvoyé ce code.

| Code | HTTP (contrat) | Tests | Remarque |
|---|---|---|---|
| `CHAPITRE_INVALIDE` | 400 | 8 |  |
| `FICHIER_MANQUANT` | 400 | 3 |  |
| `FORMAT_NON_PRIS_EN_CHARGE` | 415 (400 pour le .ini) | 3 |  |
| `PDF_SANS_TEXTE` | 422 | 2 |  |
| `FICHIER_VIDE` | 422 | 3 |  |
| `FICHIER_ILLISIBLE` | 422 | 2 |  |
| `PARAMETRE_INCONNU` | 400 | 3 |  |
| `IMPRIMANTE_INCONNUE` | 400 | 7 |  |
| `MATERIAU_INCONNU` | 400 | 5 |  |
| `PLATEAU_MANQUANT` | 400 | 5 |  |
| `REGLAGE_INVALIDE` | 400 | 74 |  |
| `PLAQUE_HORS_PLATEAU` | 422 | 5 |  |
| `PLAQUE_TROP_PETITE` | 422 | 4 |  |
| `SELECTION_INVALIDE` | 400 | 10 |  |
| `SELECTION_HORS_LIMITES` | 400 | 8 |  |
| `ROUTE_INCONNUE` | 404 | 6 |  |
| `CHAPITRE_INTROUVABLE` | 404 | 16 |  |
| `PLAQUE_INTROUVABLE` | 404 | 2 |  |
| `FICHIER_INTROUVABLE` | 404 | 37 |  |
| `TACHE_INTROUVABLE` | 404 | 2 |  |
| `DOSSIER_INACCESSIBLE` | 500 | 4 |  |
| `GENERATION_EN_COURS` | 409 | 3 |  |
| `CALIBRAGE_ECHOUE` | 500 | 1 |  |
| `GENERATION_ECHOUEE` | dans `erreur` (pas en HTTP) | 2 | dans le champ `erreur` de `GET /api/generer/{id}` (voir `test_echec_de_generation`) |
| `CLE_API_REFUSEE` | 502 | 4 |  |
| `IMPRIMANTE_OCCUPEE` | 409 | 4 |  |
| `BANDE_INVALIDE` | 400 | 11 |  |
| `ADRESSE_INVALIDE` | 400 | 20 |  |
| `AUCUN_FICHIER` | 400 | 1 |  |
| `TRANCHEUR_ABSENT` | 500 | 2 |  |
| `DECOUPE_ECHOUEE` | 500 | 5 |  |
| `IMPRIMANTE_INACCESSIBLE` | 502 | 10 |  |

Le statut HTTP de chaque code correspond au contrat. Le seul code à deux statuts est `FORMAT_NON_PRIS_EN_CHARGE` (415 à l'import, 400 pour le .ini), comme écrit au § 6. Pour chaque endpoint, tous les codes cités dans sa section du § 4 sont testés.

## 4. Ce qui est couvert, et ce qui ne l'est pas

### Couvert

- **Contrat de chaque endpoint** : formes des réponses, valeurs, messages d'erreur exacts, champ `champ` des erreurs.
- **Génération réelle** : vrais STL (étanches, dimensions exactes, volume positif), avancement plaque par plaque, annulation avec dossier propre, une seule génération à la fois, échec sans fichier partiel.
- **Sécurité des fichiers** : 13 variantes de chemins détournés (`..`, `%2e%2e`, `\`, `:`, chemin absolu) sur `/api/fichiers`, suppression limitée aux dossiers `plaques_CHn`.
- **Imprimante** avec un faux serveur OctoPrint/Moonraker : succès, injoignable, délai dépassé, clé refusée, erreur 500, imprimante occupée, envoi interrompu. La clé API n'apparaît ni dans les réponses, ni dans les journaux, ni dans les fichiers de données.
- **Corps JSON invalide** : 400 au format du contrat sur les 8 routes qui lisent du JSON.
- **Adresse de l'API inconnue** : `404 ROUTE_INCONNUE` au format du contrat (le front, lui, garde la réponse standard).
- **Le front est servi** par le serveur (`/` et `/js/mock.js`).
- **Parcours complet** d'une utilisatrice (import PDF jusqu'à la suppression).

### Non couvert

| Non couvert | Pourquoi | Risque |
|---|---|---|
| **Vraie imprimante** (OctoPrint, Moonraker) | Pas d'imprimante disponible ; le faux serveur imite les réponses documentées | Une différence de version d'OctoPrint (format de `/api/version`, 409 selon l'état) peut passer inaperçue. À essayer une fois sur le réseau de l'école. |
| **Vrai PrusaSlicer** | Non installé pour les tests ; la découpe est remplacée par un faux. Seule la commande est vérifiée (`--export-gcode`, `--load <profil>` si `PRUSA_PROFIL` est défini, `--layer-height 0.12`). | Le G-code obtenu sans profil peut être inadapté : à essayer avec un profil exporté de PrusaSlicer (variable `PRUSA_PROFIL`, voir § 4.26 du contrat). |
| **Explorateur Windows** (`os.startfile`) | Fonction remplacée par un faux pour ne pas ouvrir de fenêtre | Comportement réel non vérifié (sauf l'erreur 500 simulée). |
| **liblouis** | Les tests forcent la traduction intégrée (`_LOUIS = False`) pour être identiques partout | La traduction avec liblouis n'est pas testée via l'API. |
| **Navigateur et pages du front** | Hors périmètre du backend ; seul `mock.js` est comparé (§ 5) | Les pages n'ont pas de test automatique. |
| **Documents réels volumineux** (gros PDF, .docx complexes) | Les tests utilisent de petits fichiers fabriqués | Durée et mémoire sur un cours de 100 pages non mesurées. |
| **Impression réelle des STL** | Pas d'imprimante | La validité mécanique est vérifiée (étanche, dimensions), pas l'impression. Voir `docs/VERIFICATION_IMPRESSION.md`. |
| **Plusieurs utilisateurs / redémarrage du serveur** | Application mono-poste ; les tâches de génération sont en mémoire | Un rechargement de page après redémarrage du serveur donne `TACHE_INTROUVABLE`. |
| **Windows : fichier verrouillé, chemins longs** | Simulé par une exception, pas par un vrai verrou | `DOSSIER_INACCESSIBLE` à la suppression est testé par simulation seulement. |

## 5. Comparaison de `mock.js` et du vrai serveur

Méthode : le même scénario (26 appels réussis, 21 erreurs) est rejoué sur `mock.js` (exécuté dans Node) et sur le serveur réel (faux maillage et faux OctoPrint). Pour chaque réponse, on compare récursivement les noms de champs et leurs types ; pour chaque erreur, le statut, le code, le champ et le message.

**Résultat : les 25 réponses et les 21 erreurs ont les mêmes champs et les mêmes types.** Quatre écarts apparaissent, tous dus au scénario ou à la nature de la maquette, pas à une différence de contrat :

| Écart | Explication | Action |
|---|---|---|
| `etat.dernier_dossier` : texte dans le mock, `null` sur le serveur au départ | Le mock démarre avec trois chapitres déjà générés ; le vrai serveur n'a pas encore de dossier avant la première génération | Aucune (comportement voulu, `null` est prévu par le § 4.1) |
| `importer` d'un PDF : `caracteres_ignores` rempli dans le mock | Le mock renvoie toujours le texte de démonstration (qui contient « ※ ») | Aucune |
| `suiviGeneration` en cours : `nb_points` déjà rempli dans le mock | Le mock avance d'une plaque par appel ; le serveur vient de démarrer | Aucune (même type `nombre ou null`) |
| Message `SELECTION_HORS_LIMITES` : « 8 plaquettes » (mock) contre « 9 » (serveur) | Le mock découpe le texte un peu différemment du moteur | Aucune (le texte du message est identique) |

**Un vrai écart corrigé** : `mock.js` ne signalait pas `SELECTION_HORS_LIMITES` pour un numéro seul bien au-delà du total (par exemple « 999 » pour 8 plaques), alors que le serveur répond 400. C'est corrigé.

Les adresses `/api/...` inconnues répondaient en texte brut (`{"detail": "Not Found"}`) : elles répondent maintenant `404 ROUTE_INCONNUE` au format du § 1.4.

## 6. Outils

Les deux contrôles de ce rapport se relancent avec `tests/outils/comparer_mock.py` (mock contre serveur) et `tests/outils/couverture_api.py` (contrat, serveur et tests). Voir `tests/outils/README.md`.
