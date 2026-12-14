# Contrat d'API — Braille 3D (projet combiné)

Version 1.0 · 14/12/2026 · fichier compagnon : `docs/mock.js`

Ce document fixe **ce que le backend renvoie** et **ce que le front envoie**. Tant qu'il n'a pas changé, chacune peut travailler de son côté :

- **Noëlly (backend + .exe)** branche ces URL sur `braille_plates.py` dans un serveur FastAPI (en reprenant le code OctoPrint de `braille-3d-studio/backend/main.py`).
- **Camarade 1 (base du front + étapes 1 à 3)** et **Camarade 2 (étapes 4-5 + écrans annexes)** appellent uniquement les fonctions `API.xxx()` de `mock.js`. Le jour où le backend est prêt, on passe `USE_MOCK = false` en haut de `mock.js` et rien d'autre ne change.

**Règle d'équipe :** on ne renomme pas un champ sans prévenir les deux autres et sans mettre à jour ce fichier **et** `mock.js`.

---

## 1. Règles communes

### 1.1 Serveur

- Adresse : `http://localhost:8000` (le .exe lance le serveur et ouvre le navigateur).
- Le serveur sert aussi le front : `GET /` → `frontend/index.html`, et les fichiers de `frontend/` (CSS, JS, images, `notice.pdf`).
- Toutes les URL d'API commencent par `/api/`.

### 1.2 Format

- JSON en UTF-8, sauf l'envoi de fichiers (`multipart/form-data`) et les téléchargements (fichier brut).
- **Noms de champs en français, en `snake_case`, identiques aux noms de `Config` dans `braille_plates.py`** (`largeur`, `diametre_point`, `materiau`…).
- Accents : on les garde dans les **valeurs** (« Généré »), jamais dans les **noms** de champs.

### 1.3 Unités

| Grandeur | Unité | Exemple |
|---|---|---|
| Dimensions | mm (nombre décimal) | `"largeur": 170` |
| Durées | minutes (nombre) | `"duree_totale_min": 810` → le front affiche « 13 h 30 » avec `API.format.duree()` |
| Masse | grammes (entier) | `"filament_total_g": 108` |
| Argent | FCFA (entier) | `"cout_total_fcfa": 2160` → `API.format.fcfa()` affiche « 2 160 FCFA » |
| Dates | ISO `AAAA-MM-JJ` | `"date": "2026-12-11"` → `API.format.date()` affiche « 11 déc. 2026 » |
| Tailles de fichier | octets | `"taille_octets": 129024` |

Le front fait **tous** les formatages d'affichage (les fonctions `API.format.*` sont dans `mock.js`).

### 1.4 Erreurs

En cas d'erreur, le serveur renvoie un code HTTP ≥ 400 et ce corps (c'est le format de `HTTPException(detail={...})` de FastAPI) :

```json
{
  "detail": {
    "code": "PDF_SANS_TEXTE",
    "message": "Le PDF ne contient pas de texte (document scanné ?)",
    "champ": "fichier"
  }
}
```

- `code` : identifiant fixe (liste au § 6), pour que le front choisisse l'écran d'erreur.
- `message` : phrase en français, **à afficher telle quelle** (les textes viennent des maquettes).
- `champ` : nom du champ concerné, ou `null`. Le front affiche le message **à côté de ce champ** (consigne d'accessibilité des maquettes).

Une adresse `/api/...` qui n'existe pas, ou une méthode qui n'existe pas pour cette adresse, donne `404 ROUTE_INCONNUE` (« Cette adresse de l’API n’existe pas. », `champ` `null`), jamais le texte brut de FastAPI. Les autres adresses (pages du front) gardent la réponse standard du serveur.

Un corps JSON qui n'est pas un objet (liste, texte, JSON cassé) donne `400 REGLAGE_INVALIDE` (« Envoyez la requête au format JSON (un objet). », `champ` `null`) sur tous les endpoints qui lisent un corps JSON, jamais le 422 interne de FastAPI.

Côté front, `mock.js` transforme ça en exception :

```js
try {
  await API.importer(fichier, "1", "Introduction aux sciences");
} catch (e) {          // e est une ApiError
  e.status;  // 422
  e.code;    // "PDF_SANS_TEXTE"
  e.message; // texte à afficher
  e.champ;   // "fichier"
}
```

Codes HTTP utilisés : `400` saisie invalide, `404` introuvable, `409` action impossible pour l’instant (génération déjà en cours, imprimante occupée), `415` format de fichier refusé, `422` contenu ou réglages impossibles, `500` erreur du serveur, `502` imprimante injoignable.

---

## 2. Objets communs

### 2.1 Objet `Reglages`

C'est la `Config` de `braille_plates.py`, plus les champs du cahier de spécifications (F10, F13, F18, F19) et un petit bloc `application`. Le même objet sert pour E5 (réglages d'un chapitre) et E11 (réglages par défaut), et il est envoyé à `/api/simulation`, `/api/apercu` et `/api/generer`.

```json
{
  "imprimante": "perso",
  "plateau_x": 200,
  "plateau_y": 200,
  "diametre_buse": 0.4,
  "debit": 0,
  "largeur": 170,
  "hauteur": 170,
  "epaisseur": 3.0,
  "taille_auto": false,
  "marge": 10,
  "marge_plateau": 0,
  "entete": 20,
  "pied": 15,
  "encoche": 15,
  "trous_reliure": 0,
  "rayon_coins": 0,
  "diametre_point": 1.6,
  "hauteur_point": 0.8,
  "ecart_points": 2.5,
  "pas_cellule": 6.0,
  "pas_ligne": 10.0,
  "forme_point": "dome",
  "table_braille": "fr-bfu-comp6.utb",
  "materiau": "PLA",
  "minutes_par_plaque": 270,
  "prix_kg_fcfa": 20000,
  "transcription": true,
  "application": {
    "nom_imprimante": "Imprimante de l’école",
    "dossier_sortie": ""
  }
}
```

| Champ | Type | Défaut d'origine | Signification | Écran(s) |
|---|---|---|---|---|
| `imprimante` | texte | `"inconnue"` | id d'un préréglage (`GET /api/options`) ; `"perso"` = saisir le plateau | E5, E11 |
| `plateau_x`, `plateau_y` | mm | `0` | taille du plateau ; `0` = valeur du préréglage. **Obligatoire si `perso`** | E5, E11 |
| `diametre_buse` | mm | `0.4` | buse | E5 avancé, E11 |
| `debit` | mm³/s | `0` | `0` = valeur du préréglage (sert à l'estimation de durée) | E5 avancé |
| `largeur`, `hauteur`, `epaisseur` | mm | `170`, `170`, `3` | plaquette | E5, E11 |
| `taille_auto` | booléen | `false` | case « Plus grande plaquette possible » | E5 |
| `marge` | mm | `10` | bord → premier point | E5 avancé |
| `marge_plateau` | mm | `0` | « Espace libre » autour de la plaque | E5 |
| `entete`, `pied` | mm | `20`, `15` | zones réservées | E5 avancé |
| `encoche` | mm | `15` | coin coupé (0 = aucun) | E5 avancé |
| `trous_reliure` | mm | `0` | diamètre des trous de reliure (5 conseillé), F18 | E5 « Finitions » |
| `rayon_coins` | mm | `0` | coins arrondis (3 conseillé), F19 | E5 « Finitions » |
| `diametre_point`, `hauteur_point`, `ecart_points` | mm | `1.6`, `0.8`, `2.5` | relief | E5 avancé, E10, E11 |
| `pas_cellule`, `pas_ligne` | mm | `6.0`, `10.0` | espacement | E5 avancé |
| `forme_point` | `"dome"` \| `"cylindre"` | `"dome"` | forme des points | E5 avancé, E11 |
| `table_braille` | texte | `"fr-bfu-comp6.utb"` | table liblouis | E11 |
| `materiau` | `PLA` \| `PETG` \| `ABS` \| `ASA` \| `TPU` | `"PLA"` | matériau | E5, E11 |
| `minutes_par_plaque` | min | `0` | durée mesurée ; `0` = estimation automatique | E5 avancé, E9, E11 |
| `prix_kg_fcfa` | FCFA | `20000` | prix du filament, F13 | E11 |
| `transcription` | booléen | `true` | écrire `CHn_Plaque_i.txt` (texte en clair), F10 | E5 |
| `application.nom_imprimante` | texte | `""` | nom affiché en haut (« Imprimante de l’école ») | barre du haut, E11 |
| `application.dossier_sortie` | texte | `""` | `""` = « À côté du cours » ; sinon chemin choisi | E8-p, E11 |

> Note backend : `application` n'existe pas dans `Config`. Le serveur le garde à part (section `[application]` du .ini, ignorée par `load_config`). Si un nom de champ diffère dans la version de `braille_plates.py` sur le PC de Noëlly, **le serveur traduit** ; le contrat ne change pas.

### 2.2 Objet `MiseEnPage`

Résultat de `compute_layout`. Renvoyé par `POST /api/reglages/verifier` (le cadre « RÉSULTAT EN DIRECT » de E5) et inclus dans la simulation et l'aperçu.

```json
{
  "plateau": { "x": 200, "y": 200 },
  "plaque": { "largeur": 170, "hauteur": 170, "epaisseur": 3 },
  "caracteres_par_ligne": 25,
  "lignes_par_plaque": 11,
  "cellules_par_plaque": 275,
  "tient_sur_plateau": true,
  "tourner_90": false,
  "espace_libre_mm": 15,
  "avertissements": [],
  "erreur": null
}
```

Quand la plaque ne tient pas (E5-x), `tient_sur_plateau` vaut `false` et `erreur` est rempli (la réponse reste en `200`, puisque c'est une vérification) :

```json
{
  "tient_sur_plateau": false,
  "erreur": {
    "code": "PLAQUE_HORS_PLATEAU",
    "champ": "largeur",
    "message": "La plaque 300 × 300 mm ne tient pas sur le plateau 200 × 200 mm. Réduisez la taille ou cochez « Plus grande plaquette possible »."
  }
}
```

### 2.3 Objet `Fichier`

```json
{ "nom": "CH1_Plaque_1.stl", "type": "stl", "plaque": 1, "taille_octets": 5800000,
  "url": "/api/fichiers/1/CH1_Plaque_1.stl" }
```

`type` ∈ `stl`, `svg`, `txt`, `recapitulatif`, `fiche`, `zip`. `plaque` vaut `null` pour les fichiers du chapitre entier. Le front met `url` dans un `<a href download>`.

### 2.4 Statuts d'un chapitre

| Valeur | Affichage | Règle |
|---|---|---|
| `importe` | Importé | importé, pas encore généré |
| `genere` | Généré | fichiers générés, aucune plaque cochée « Imprimée » |
| `en_impression` | En impression | au moins une plaque imprimée, pas toutes |
| `imprime` | Imprimé | toutes les plaques imprimées |

---

## 3. Résumé des endpoints

| # | Méthode | URL | Fonction `mock.js` | Écrans | Front |
|---|---|---|---|---|---|
| 1 | GET | `/api/etat` | `API.etat()` | barre du haut, pied, E1, E1-v | C1 |
| 2 | GET | `/api/options` | `API.options()` | E5, E11 (listes) | C1 |
| 3 | GET | `/api/reglages` | `API.getReglages()` | E5, E11 | C1, C2 |
| 4 | PUT | `/api/reglages` | `API.saveReglages(r)` | E11 « Enregistrer », E9 « Utiliser 4 h 24… » | C2 |
| 5 | POST | `/api/reglages/reinitialiser` | `API.reinitialiserReglages()` | E5, E11 « Rétablir » | C1, C2 |
| 6 | POST | `/api/reglages/verifier` | `API.verifierReglages(r)` | E5, E5-x (résultat en direct) | C1 |
| 7 | POST | `/api/reglages/ini` | `API.importerIni(f)` | E3 « Charger un .ini », E11 « Importer » | C1, C2 |
| 8 | GET | `/api/reglages/ini` | `API.urls.exportIni()` | E5 « Enregistrer (.ini) », E11 « Exporter » | C1, C2 |
| 9 | POST | `/api/import` | `API.importer(f, n, titre)` | E3, E3-v, E3-x → E4 | C1 |
| 10 | POST | `/api/simulation` | `API.simulation(n, r, sel)` | E6, E6-x | C2 |
| 11 | POST | `/api/apercu` | `API.apercu(n, r)` | E7, E7-g | C2 |
| 12 | POST | `/api/generer` | `API.generer(n, r, sel, opt)` | E6 « Générer » → E8-p | C2 |
| 13 | GET | `/api/generer/{tache_id}` | `API.suiviGeneration(id)` | E8-p, E8, E8-x | C2 |
| 14 | POST | `/api/generer/{tache_id}/annuler` | `API.annulerGeneration(id)` | E8-p « Annuler » | C2 |
| 15 | GET | `/api/chapitres` | `API.chapitres(q, statut)` | E1, E2, E2-v | C2 |
| 16 | GET | `/api/chapitres/{n}` | `API.chapitre(n)` | E2 « Ouvrir », E9, E8 | C2 |
| 17 | DELETE | `/api/chapitres/{n}` | `API.supprimerChapitre(n)` | E2 « Supprimer » | C2 |
| 18 | POST | `/api/chapitres/{n}/ouvrir-dossier` | `API.ouvrirDossier(n)` | E2, E8 « Ouvrir le dossier » | C2 |
| 19 | PATCH | `/api/chapitres/{n}/suivi/{numero}` | `API.majSuivi(n, i, champs)` | E9 (cases, durée, remarque) | C2 |
| 20 | GET | `/api/chapitres/{n}/zip` | `API.urls.zip(n)` | E2, E8 « Télécharger (.ZIP) » | C2 |
| 21 | GET | `/api/chapitres/{n}/fiche` | `API.urls.fiche(n)` | E8 « Ouvrir la fiche », E9 « Exporter la fiche » | C2 |
| 22 | GET | `/api/fichiers/{n}/{nom}` | `API.urls.fichier(n, nom)` | E8, E9 (STL, SVG, TXT) | C2 |
| 23 | POST | `/api/calibrage` | `API.calibrage(ep, kit)` | E10 | C2 |
| 24 | POST | `/api/calibrage/appliquer` | `API.appliquerCalibrage(b)` | E10 « Appliquer par défaut » | C2 |
| 25 | POST | `/api/imprimante/test` | `API.testerImprimante(type, url, cle)` | E8-c, E8-r | C2 |
| 26 | POST | `/api/imprimante/envoyer` | `API.envoyerImprimante(...)` | E8-r « Envoyer » | C2 |

C1 = camarade 1, C2 = camarade 2. E12 (Aide) est une page statique : pas d'API, la notice est `frontend/notice.pdf`.

`{n}` est toujours le **numéro de chapitre** tel que saisi en E3 (texte, `^[0-9A-Za-z_-]{1,10}$`, par ex. `"1"` ou `"3b"`). C'est l'identifiant du chapitre partout.

---

## 4. Détail des endpoints

### 4.1 `GET /api/etat` — état de l'application

Pour la barre du haut (« Imprimante de l’école · 200 × 200 mm »), le pied (« ● liblouis · Français intégral (CBFU) · Dossier de sortie · v1.0 ») et le choix E1 / E1-v.

**Sortie 200**

```json
{
  "version": "1.0",
  "liblouis": true,
  "table_braille": "fr-bfu-comp6.utb",
  "mode": "Français intégral (CBFU)",
  "premier_lancement": false,
  "configuration_active": {
    "nom_imprimante": "Imprimante de l’école",
    "plateau_x": 200,
    "plateau_y": 200,
    "materiau": "PLA"
  },
  "dernier_dossier": "plaques_CH1"
}
```

- `liblouis: false` → le pied affiche le voyant en orange « traduction intégrée ».
- `premier_lancement: true` → afficher E1-v au lieu de E1.

### 4.2 `GET /api/options` — contenu des listes

Valeurs des menus de E5 et E11 (planche « Options et états complémentaires »). Copie de `IMPRIMANTES`, `MATERIAUX` et `NORMES`.

**Sortie 200**

```json
{
  "imprimantes": [
    { "id": "inconnue", "nom": "Imprimante inconnue (petit plateau courant 180 x 180 mm)", "plateau_x": 180, "plateau_y": 180 },
    { "id": "ender3", "nom": "Creality Ender 3 / Ender 3 V2 / Ender 3 Pro", "plateau_x": 220, "plateau_y": 220 },
    { "id": "perso", "nom": "Imprimante personnalisée (saisir le plateau)", "plateau_x": null, "plateau_y": null }
  ],
  "materiaux": [
    { "id": "PLA", "temp_buse": "190–215 °C", "temp_plateau": "55–60 °C", "ventilateur": "100 %",
      "densite": 1.24, "recommande": true, "conseil": "Recommandé : facile à imprimer et rigide." }
  ],
  "normes": { "diametre_point": [1.2, 1.9], "hauteur_point": [0.4, 1.0], "ecart_points": [2.2, 2.7],
              "pas_cellule": [5.5, 7.6], "pas_ligne": [9.5, 11.5] },
  "tables_braille": [{ "id": "fr-bfu-comp6.utb", "nom": "Braille français intégral (CBFU)" }],
  "formes_point": ["dome", "cylindre"],
  "formats_acceptes": [".pdf", ".docx", ".txt", ".md"]
}
```

(Liste raccourcie ici : le vrai serveur et `mock.js` renvoient les 12 imprimantes et les 5 matériaux.)

### 4.3 `GET /api/reglages` — réglages par défaut

**Sortie 200** : un objet `Reglages` (§ 2.1). Au tout premier lancement, ce sont les valeurs d'origine de `Config`.

### 4.4 `PUT /api/reglages` — enregistrer les réglages par défaut

**Entrée** : un objet `Reglages` complet. **Sortie 200** : l'objet enregistré.

Le serveur l'écrit dans `reglages_plaques.ini` (avec `write_config`) à côté du .exe.

**Erreurs** : `422 PLAQUE_HORS_PLATEAU`, `422 PLAQUE_TROP_PETITE`, `400 PLATEAU_MANQUANT`, `400 IMPRIMANTE_INCONNUE`, `400 MATERIAU_INCONNU`, `400 REGLAGE_INVALIDE` (valeur qui n'est pas un nombre, `forme_point` inconnue ou valeur hors des limites de sécurité, voir § 4.6 ; `champ` désigne le réglage fautif).

Les champs absents prennent leur valeur d'origine et les champs inconnus sont ignorés. Rien n'est enregistré si une erreur est renvoyée. Le serveur contrôle d'abord l'imprimante, le matériau et le plateau (400), puis la plaque (422).

E9 « Utiliser 4 h 24 pour les prochaines estimations » = `getReglages()`, puis `minutes_par_plaque = 264`, puis `saveReglages()`.

### 4.5 `POST /api/reglages/reinitialiser`

Pas d'entrée. **Sortie 200** : les `Reglages` d'origine (et le .ini est réécrit). Le front demande d'abord « Rétablir les valeurs d’origine ? ».

### 4.6 `POST /api/reglages/verifier` — résultat en direct (E5)

À appeler à chaque modification d'un champ de E5 (avec un petit délai de 300 ms pour ne pas appeler à chaque touche).

**Entrée** : un objet `Reglages`. **Sortie 200** : un objet `MiseEnPage` (§ 2.2).

Affichage dans E5 :
- `tient_sur_plateau: true` → « 25 caractères × 11 lignes », « ✓ La plaquette tient sur le plateau », « Marge de 15 mm par côté » (`espace_libre_mm`).
- `tient_sur_plateau: false` → E5-x : « Plaquette hors plateau », message `erreur.message` sous les champs, bouton « Simuler l’impression » désactivé.
- `tourner_90: true` → avertissement « tournez-la dans le logiciel de découpe ».
- `avertissements` → liste de messages orange (points hors norme, épaisseur < 1,5 mm, TPU…).

Erreurs HTTP possibles : `400 PLATEAU_MANQUANT` (imprimante `perso` sans plateau), `400 IMPRIMANTE_INCONNUE`, `400 MATERIAU_INCONNU` (matériau absent de `GET /api/options`) et `400 REGLAGE_INVALIDE` (valeur qui n'est pas un nombre, `forme_point` inconnue, ou valeur hors des limites de sécurité : `pas_cellule` et `pas_ligne` entre 1 et 100 mm, `largeur`, `hauteur`, `plateau_x` et `plateau_y` au plus 5000 mm ; `champ` désigne le réglage fautif). Une plaque qui ne convient pas n'est **pas** une erreur HTTP : elle est décrite dans `erreur` (§ 2.2).

`espace_libre_mm` est la marge réelle de chaque côté quand la plaquette est centrée sur le plateau : `(plateau − plaque) / 2` (15 pour une plaque de 170 sur un plateau de 200), sans tenir compte de `marge_plateau`.

### 4.7 `POST /api/reglages/ini` — importer un fichier .ini

**Entrée** : `multipart/form-data`, champ `fichier` (le .ini). **Sortie 200** : l'objet `Reglages` lu. Il n'est **pas** enregistré : le front le met dans le formulaire, puis l'utilisatrice enregistre (E11) ou continue (E5).

Les champs absents du fichier prennent leur valeur d'origine. Le fichier peut être en UTF-8 ou en Windows-1252 (Bloc-notes). Il peut contenir, en plus des sections de `write_config`, les sections `[finitions]` (`trous_reliure`, `rayon_coins`) et `[application]` (`nom_imprimante`, `dossier_sortie`).

**Erreurs**

| HTTP | `code` | `message` | `champ` |
|---|---|---|---|
| 400 | `FICHIER_MANQUANT` | Choisissez un fichier de réglages .ini. | `fichier` |
| 400 | `FORMAT_NON_PRIS_EN_CHARGE` (pas un .ini) | Choisissez un fichier de réglages .ini. | `fichier` |
| 400 | `PARAMETRE_INCONNU` | `reglages.ini : paramètre inconnu 'xxx' (section [plaque])` | `null` |
| 400 | `REGLAGE_INVALIDE` (valeur illisible, ou fichier sans sections) | `reglages.ini : …` | `null` ou `fichier` |

### 4.8 `GET /api/reglages/ini` — exporter

Téléchargement direct de `reglages_plaques.ini` (fichier commenté produit par `write_config`, suivi des sections `[finitions]` et `[application]`). Lien : `API.urls.exportIni()`.

**Sortie 200** : texte UTF-8 (`text/plain`), avec `Content-Disposition: attachment; filename="reglages_plaques.ini"`. Si aucun réglage n'a encore été enregistré (ou si le fichier enregistré est illisible), le serveur renvoie le fichier des valeurs d'origine ; l'export n'écrit jamais rien sur le disque. **Pas d'erreur** possible. Le fichier exporté peut être réimporté par `POST /api/reglages/ini` ; il ne convient pas à l'option `--config` de la ligne de commande du moteur, qui refuse les sections `[finitions]` et `[application]`.

Pour exporter les réglages **en cours d'édition** dans E5 (pas encore enregistrés), le front peut faire `PUT /api/reglages` puis ouvrir ce lien.

### 4.9 `POST /api/import` — importer le cours (E3 → E4)

**Entrée** : `multipart/form-data`

| Champ | Obligatoire | Exemple |
|---|---|---|
| `fichier` | oui | le .pdf, .docx, .txt ou .md |
| `chapitre` | oui | `1` (lettres, chiffres, tirets ; 10 max) |
| `titre` | non | `Introduction aux sciences` (vide = premier titre du document) |

Le serveur enregistre le fichier, lit les blocs (`read_blocks`), les traduit (`to_braille`) et crée le chapitre en statut `importe`. Si un chapitre de ce numéro existe déjà, il est **remplacé** (le front demande confirmation avant si `API.chapitres()` le contient).

**Sortie 200**

```json
{
  "chapitre": "1",
  "titre": "Introduction aux sciences",
  "fichier": { "nom": "exemple_document.pdf", "format": "pdf", "taille_octets": 129024, "pages": 2 },
  "statistiques": { "titres": 2, "paragraphes": 8, "caracteres": 642, "caracteres_utiles": 538 },
  "blocs": [
    { "type": "titre", "texte": "Introduction aux sciences",
      "braille": "⠨⠊⠝⠞⠗⠕⠙⠥⠉⠞⠊⠕⠝⠀⠁⠥⠭⠀⠎⠉⠊⠑⠝⠉⠑⠎" },
    { "type": "paragraphe", "texte": "La science aide à observer le monde.",
      "braille": "⠨⠇⠁⠀⠎⠉⠊⠑⠝⠉⠑⠀⠁⠊⠙⠑⠀⠷⠀⠕⠃⠎⠑⠗⠧⠑⠗⠀⠇⠑⠀⠍⠕⠝⠙⠑⠲" }
  ],
  "caracteres_ignores": ["※"],
  "avertissements": [
    "Caractères non traduits (ignorés) : ※",
    "Les en-têtes, pieds de page et numéros de page répétés ont été retirés."
  ]
}
```

- E3 « FICHIER PRÊT · PDF · 126 Ko · 2 pages » : `fichier`.
- E4 compteurs « 2 titres · 8 paragraphes · 642 caractères utiles » : `statistiques`.
- E4 tableau « Texte extrait | Braille Unicode » : `blocs` (le front affiche les 10 premiers, puis « Voir les blocs suivants »).
- E4 encadré « Avertissement · Caractères non traduits » : `avertissements`.

**Erreurs**

| HTTP | `code` | `message` (affiché tel quel) | Écran |
|---|---|---|---|
| 400 | `CHAPITRE_INVALIDE` | Le numéro de chapitre ne peut contenir que des lettres, des chiffres et des tirets (10 au plus). | E3 (sous le champ) |
| 400 | `FICHIER_MANQUANT` | Ajoutez un document à transcrire. | E3-v |
| 415 | `FORMAT_NON_PRIS_EN_CHARGE` | Format non pris en charge : .odt (formats acceptés : .txt, .md, .docx, .pdf) | E3 |
| 422 | `PDF_SANS_TEXTE` | Le PDF ne contient pas de texte (document scanné ?) | E3-x |
| 422 | `FICHIER_VIDE` | Le fichier ne contient aucun texte. | E3 |
| 422 | `FICHIER_ILLISIBLE` | Impossible de lire le fichier : (détail) | E3 |

Astuce mock : un fichier nommé `scan.pdf` déclenche `PDF_SANS_TEXTE` ; un .txt ou .md est vraiment lu (titres avec `#`, paragraphes séparés par une ligne vide).

### 4.10 `POST /api/simulation` — simuler l'impression (E6)

**Entrée**

```json
{ "chapitre": "1", "reglages": { "...": "objet Reglages" }, "selection": "toutes" }
```

`selection` : `"toutes"`, une plage `"1-3"` ou une liste `"2, 5, 7"` (les trois boutons radio de E6). Le serveur fait le découpage complet (comme `generate(..., simulation=True)`) sans écrire de fichier.

Règles de la sélection (celles de `parse_plaques` du moteur) :
- `"toutes"`, `""` ou champ absent : toutes les plaques ; les majuscules et les espaces n'ont pas d'importance.
- Numéros séparés par une virgule (ou un point-virgule), plages `a-b` avec `a ≤ b`, et mélange (`"1-3, 5"`). Les doublons sont ignorés et la réponse est triée.
- `"3-1"`, `"abc"`, `"1,,2"`, un nombre décimal ou une valeur qui n'est pas du texte : `SELECTION_INVALIDE`.
- `0` ou un numéro supérieur à `plaques_total` : `SELECTION_HORS_LIMITES`.

`reglages` peut être omis : le serveur utilise alors les réglages enregistrés (§ 4.3).

**Sortie 200**

```json
{
  "chapitre": "1",
  "titre": "Introduction aux sciences",
  "plaques_total": 3,
  "plaques_estimees": 2,
  "plaques_selectionnees": [1, 2, 3],
  "duree_par_plaque_min": 270,
  "duree_totale_min": 810,
  "duree_mesuree": true,
  "filament_par_plaque_g": 36,
  "filament_total_g": 108,
  "cout_par_plaque_fcfa": 720,
  "cout_total_fcfa": 2160,
  "prix_kg_fcfa": 20000,
  "materiau": "PLA",
  "mise_en_page": { "...": "objet MiseEnPage", "caracteres_par_ligne": 25, "lignes_par_plaque": 11 },
  "caracteres_ignores": ["※"],
  "avertissements": ["1 caractère non traduit : ※"]
}
```

Correspondance avec E6 :
- « PLAQUETTES 3 sur 3 » : `plaques_selectionnees.length` sur `plaques_total`.
- « DURÉE TOTALE 13 h 30 · selon la durée mesurée » : `duree_totale_min`, et `duree_mesuree` choisit « selon la durée mesurée » ou « estimation ».
- « FILAMENT 108 g » : `filament_total_g` ; « COÛT ESTIMÉ 2 160 FCFA · PLA à 20 000 FCFA / kg » : `cout_total_fcfa`, `materiau`, `prix_kg_fcfa`.
- « Estimation : 2 plaquettes · Découpage réel : 3 plaquettes » : `plaques_estimees`, `plaques_total`.
- Les durées, le filament et le coût portent sur les **plaques sélectionnées**.

Calcul (F13) : grammes = volume (mm³) × densité / 1000 ; coût = grammes / 1000 × `prix_kg_fcfa`. Durée = `minutes_par_plaque` si > 0, sinon `minutes_per_plate`. Le moteur calcule la durée et la masse d'une plaque pour le nombre moyen de points de **toutes** les plaques du chapitre (comme `generate`). Les grammes et les minutes d'une plaque sont arrondis à l'entier **avant** de calculer les totaux et le coût : `filament_total_g = filament_par_plaque_g × n`, `cout_total_fcfa = filament_total_g / 1000 × prix_kg_fcfa`, `duree_totale_min = duree_par_plaque_min × n` (n = nombre de plaques sélectionnées). L'écran affiche donc des totaux qui se recoupent.

> Les valeurs de l'exemple ci-dessus (36 g, 2 160 FCFA) sont illustratives. Avec les réglages par défaut (plaque 170 × 170 mm, épaisseur 3 mm, PLA), le moteur calcule environ **65 g** par plaque (≈ 1 300 FCFA à 20 000 FCFA/kg). La durée de l'exemple (3 × 270 min = 13 h 30) est exacte quand `minutes_par_plaque = 270`.

`avertissements` : ceux de la mise en page (§ 2.2), puis, s'il y en a, « 1 caractère non traduit : ※ » ou « 2 caractères non traduits : ※ ☃ » ; `caracteres_ignores` est trié par code Unicode.

**Erreurs**

| HTTP | `code` | Exemple de `message` | Écran |
|---|---|---|---|
| 400 | `SELECTION_INVALIDE` | Écrivez une plage (1-3) ou une liste (2, 5, 7). | E6 |
| 400 | `SELECTION_HORS_LIMITES` | Le chapitre ne compte que 3 plaquettes. Saisissez des numéros entre 1 et 3. (pour une seule plaquette : « Le chapitre ne compte qu’une plaquette. Saisissez le numéro 1. ») | E6-x |
| 404 | `CHAPITRE_INTROUVABLE` | Chapitre 1 introuvable. Importez d’abord le cours. | E6 |
| 400 | `PLATEAU_MANQUANT` / `IMPRIMANTE_INCONNUE` / `MATERIAU_INCONNU` / `REGLAGE_INVALIDE` | (voir § 4.6) | retour E5 |
| 422 | `PLAQUE_HORS_PLATEAU` / `PLAQUE_TROP_PETITE` | (voir § 2.2) | retour E5 |

Ordre des contrôles : chapitre (404), réglages (400), plaque impossible (422), puis sélection (400).

### 4.11 `POST /api/apercu` — aperçu des plaquettes (E7, E7-g)

**Entrée** : `{ "chapitre": "1", "reglages": { ... } }`

Le serveur découpe le chapitre et produit, pour chaque plaque, le SVG (`plate_svg`) et la transcription en clair (F10). Aucun STL n'est écrit.

**Sortie 200**

```json
{
  "chapitre": "1",
  "titre": "Introduction aux sciences",
  "plaques_total": 3,
  "mise_en_page": { "...": "objet MiseEnPage" },
  "plaques": [
    {
      "numero": 1,
      "entete": {
        "texte": "CH 1 - PLAQUE 1 / 3",
        "braille": "⠨⠨⠉⠓⠀⠠⠡⠀⠤⠀⠨⠨⠏⠇⠁⠟⠥⠑⠀⠠⠡⠀⠌⠀⠠⠩",
        "titre": "Introduction aux sciences",
        "titre_braille": "⠨⠊⠝⠞⠗⠕⠙⠥⠉⠞⠊⠕⠝⠀⠁⠥⠭⠀⠎⠉⠊⠑⠝⠉⠑⠎"
      },
      "lignes": [
        { "texte": "La science aide à observer", "braille": "⠨⠇⠁⠀⠎⠉⠊⠑⠝⠉⠑⠀⠁⠊⠙⠑⠀⠷⠀⠕⠃⠎⠑⠗⠧⠑⠗" }
      ],
      "suite_precedente": false,
      "suite_suivante": true,
      "nb_points": 284,
      "svg": "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 170 170\">...</svg>"
    }
  ]
}
```

- E7 « Vue détaillée » : `svg` (à insérer avec `innerHTML`), les sélecteurs « Texte en clair / Braille / Les deux » utilisent `lignes[].texte` et `lignes[].braille`.
- `svg` est le dessin de `plate_svg` (1 unité = 1 mm, vu de dessus) avec `width="100%"` et sans hauteur : il s'adapte à la largeur de son conteneur (vue détaillée ou vignette), les proportions viennent du `viewBox`. `nb_points` est le nombre de cercles du dessin.
- `lignes[].texte` est vide quand la ligne ne contient que la fin d'un mot coupé (la transcription `.txt` écrit alors « (suite du mot précédent) »).
- `reglages` peut être omis (réglages enregistrés) ; une `selection` éventuelle est ignorée.
- « … La phrase continue sur la plaquette 02 » : `suite_suivante`.
- E7-g « Galerie » : une vignette par élément de `plaques` (le même `svg`, en petit).

**Erreurs** : comme `/api/simulation` (sans la sélection, donc sans `SELECTION_INVALIDE` ni `SELECTION_HORS_LIMITES`).

### 4.12 `POST /api/generer` — lancer la génération (E6 → E8-p)

La génération des STL prend du temps (plusieurs secondes par plaque) : elle tourne **en arrière-plan** et le front interroge l'avancement.

**Entrée**

```json
{
  "chapitre": "1",
  "reglages": { "...": "objet Reglages" },
  "selection": "toutes",
  "options": { "apercu_svg": true, "transcription": true, "zip": true, "couverture": false }
}
```

`options` = les cases « Options de génération » de E5 (Aperçu SVG, Transcription en clair, Archive ZIP, Couverture).

**Sortie 202**

```json
{ "tache_id": "a1b2c3", "plaques_a_generer": 3, "dossier": "plaques_CH1" }
```

Cases absentes de `options` : `apercu_svg`, `zip` = `true` ; `transcription` = la valeur des réglages. `couverture` est acceptée mais le moteur ne la gère pas encore (sans effet).

**Une seule génération à la fois.** Si une génération est déjà `en_cours`, le serveur répond `409 GENERATION_EN_COURS` (« Une génération est déjà en cours. Attendez la fin ou annulez-la. »). Le front doit désactiver « Lancer » pendant E8-p.

**Erreurs** : comme `/api/simulation`, plus `500 DOSSIER_INACCESSIBLE` (« Impossible d’écrire dans le dossier de sortie. Choisissez un autre dossier. ») et `409 GENERATION_EN_COURS`. Ces erreurs sont renvoyées tout de suite, avant qu'une tâche existe.

### 4.13 `GET /api/generer/{tache_id}` — avancement (E8-p, E8, E8-x)

Le front appelle cette URL **toutes les secondes** tant que `etat` vaut `en_cours`.

**Sortie 200 pendant la génération (E8-p)**

```json
{
  "tache_id": "a1b2c3",
  "chapitre": "1",
  "etat": "en_cours",
  "plaque_courante": 2,
  "plaques_a_generer": 3,
  "progression": 33,
  "plaques": [
    { "numero": 1, "fichier": "CH1_Plaque_1.stl", "etat": "termine", "nb_points": 284 },
    { "numero": 2, "fichier": "CH1_Plaque_2.stl", "etat": "en_cours", "nb_points": null },
    { "numero": 3, "fichier": "CH1_Plaque_3.stl", "etat": "en_attente", "nb_points": null }
  ],
  "dossier": "plaques_CH1",
  "fichiers": [],
  "erreur": null
}
```

**Sortie 200 à la fin (E8)** : `etat: "termine"`, `progression: 100`, et `fichiers` contient la liste des objets `Fichier` (§ 2.3) :

```json
"fichiers": [
  { "nom": "CH1_Plaque_1.stl", "type": "stl", "plaque": 1, "taille_octets": 5800000, "url": "/api/fichiers/1/CH1_Plaque_1.stl" },
  { "nom": "CH1_Plaque_1.svg", "type": "svg", "plaque": 1, "taille_octets": 40000, "url": "/api/fichiers/1/CH1_Plaque_1.svg" },
  { "nom": "CH1_Plaque_1.txt", "type": "txt", "plaque": 1, "taille_octets": 900, "url": "/api/fichiers/1/CH1_Plaque_1.txt" },
  { "nom": "CH1_recapitulatif.txt", "type": "recapitulatif", "plaque": null, "taille_octets": 1500, "url": "/api/fichiers/1/CH1_recapitulatif.txt" },
  { "nom": "CH1_fiche_impression.md", "type": "fiche", "plaque": null, "taille_octets": 1500, "url": "/api/fichiers/1/CH1_fiche_impression.md" },
  { "nom": "CH1_plaques.zip", "type": "zip", "plaque": null, "taille_octets": 9000000, "url": "/api/chapitres/1/zip" }
]
```

E8 affiche les `stl` dans la liste principale et le reste sous « ▸ Autres fichiers ».

**Sortie 200 en cas d'échec (E8-x)** : `etat: "erreur"`, `fichiers: []`, et

```json
"erreur": { "code": "GENERATION_ECHOUEE", "champ": null,
            "message": "Impossible de générer les plaquettes. Aucun fichier partiel n’a été conservé. Vérifiez le dossier de sortie et les réglages." }
```

**Après annulation** : `etat: "annule"`.

`etat` ∈ `en_cours`, `termine`, `erreur`, `annule`. **Erreur HTTP** : `404 TACHE_INTROUVABLE` (« Génération introuvable. »).

Précisions : `plaque_courante` est la **position** dans la sélection (1 = première plaque à générer), pas le numéro de la plaque. `progression` reste ≤ 99 tant que l'état est `en_cours` (fiche et archive pas encore écrites) et vaut 100 à `termine`. `fichiers` est vide tant que l'état n'est pas `termine`. Les tâches ne survivent pas à un redémarrage du serveur.

### 4.14 `POST /api/generer/{tache_id}/annuler`

**Sortie 200**

```json
{ "tache_id": "a1b2c3", "etat": "annule", "message": "Génération annulée. Aucun fichier partiel n’a été conservé." }
```

Le serveur arrête après la plaque en cours et supprime les fichiers déjà écrits ; **il ne répond qu'une fois le dossier nettoyé** (cela peut prendre le temps d'une plaque). Une génération précédente du même chapitre n'est pas touchée.

Si la tâche n'est plus `en_cours`, rien n'est annulé : réponse 200 avec son `etat` réel (`termine`, `erreur` ou `annule`) et un `message` qui le dit (par ex. « La génération est déjà terminée : rien n’a été annulé. »). **Erreur** : `404 TACHE_INTROUVABLE`.

### 4.15 `GET /api/chapitres` — liste des chapitres (E1, E2, E2-v)

**Paramètres (facultatifs)** : `recherche` (titre ou numéro), `statut` (une valeur du § 2.4).
Exemple : `/api/chapitres?recherche=cycle&statut=imprime`

**Sortie 200**

```json
{
  "total": 3,
  "chapitres": [
    { "chapitre": "1", "titre": "Introduction aux sciences", "fichier_source": "exemple_document.pdf",
      "date": "2026-12-11", "nb_plaques": 3, "duree_totale_min": 810, "cout_total_fcfa": 2160,
      "statut": "en_impression", "plaques_imprimees": 1, "dossier": "plaques_CH1" },
    { "chapitre": "2", "titre": "Les états de la matière", "fichier_source": "etats_matiere.docx",
      "date": "2026-12-08", "nb_plaques": 2, "duree_totale_min": 540, "cout_total_fcfa": 1440,
      "statut": "genere", "plaques_imprimees": 0, "dossier": "plaques_CH2" }
  ]
}
```

- Triée de la plus récente à la plus ancienne. E1 « Derniers chapitres » affiche les 3 premiers.
- `total: 0` sans filtre → E2-v « Aucun chapitre pour l’instant ». `total: 0` avec filtre → « Aucun chapitre ne correspond à la recherche. »
- Les chapitres seulement importés (jamais générés) n'apparaissent pas, ni ceux dont le dossier `plaques_CHn` a disparu.
- `date` = date de la dernière génération. `nb_plaques` = nombre de plaques **générées** (après une génération partielle, par ex. `selection: "2-3"`, c'est 2). `duree_totale_min` et `cout_total_fcfa` additionnent les plaques générées, avec les réglages du chapitre.
- `recherche` ignore les majuscules ; un `statut` inconnu ou `importe` donne `total: 0`.

### 4.16 `GET /api/chapitres/{n}` — un chapitre (E9, ouverture depuis E2)

**Sortie 200** : les champs de la liste (§ 4.15), plus :

```json
{
  "chapitre": "1",
  "titre": "Introduction aux sciences",
  "statut": "en_impression",
  "nb_plaques": 3,
  "plaques_imprimees": 1,
  "duree_totale_min": 810,
  "cout_total_fcfa": 2160,
  "reglages": { "...": "objet Reglages utilisé pour ce chapitre" },
  "impression": {
    "nom_imprimante": "Imprimante de l’école",
    "plateau_x": 200, "plateau_y": 200,
    "materiau": "PLA", "temp_buse": "190–215 °C", "temp_plateau": "55–60 °C",
    "hauteur_couche": "0,12 mm (calibrage : 0,10 mm)", "remplissage": "15–20 %",
    "filament_total_g": 108
  },
  "plaques": [
    { "numero": 1, "fichier": "CH1_Plaque_1.stl", "url": "/api/fichiers/1/CH1_Plaque_1.stl",
      "duree_estimee_min": 270, "filament_g": 36, "cout_fcfa": 720,
      "imprimee": true, "lue": true, "duree_reelle_min": 264, "remarque": "Points lisibles" },
    { "numero": 2, "fichier": "CH1_Plaque_2.stl", "url": "/api/fichiers/1/CH1_Plaque_2.stl",
      "duree_estimee_min": 270, "filament_g": 36, "cout_fcfa": 720,
      "imprimee": false, "lue": false, "duree_reelle_min": null, "remarque": "" }
  ],
  "fichiers": [ { "...": "objets Fichier" } ]
}
```

- E9 : en-tête avec `impression`, tableau avec `plaques`.
- E2 « Régénérer » : le front ouvre E5 pré-rempli avec `reglages`, puis refait simulation → génération.
- `reglages` est celui **du chapitre** (enregistré à la génération), pas forcément les réglages par défaut.
- `plaques` contient les plaques **générées** (numéros de la sélection). Les chiffres par plaque (durée, grammes, FCFA) tiennent compte de son nombre de points réel.
- `statut` se calcule sur ces plaques (§ 2.4). Régénérer le chapitre remet le suivi à zéro.

**Erreur** : `404 CHAPITRE_INTROUVABLE` (inconnu **ou pas encore généré**).

### 4.17 `DELETE /api/chapitres/{n}`

Supprime le chapitre, **son dossier** `plaques_CHn` et la copie du document importé. Le front demande d'abord « Supprimer le chapitre 1 et ses fichiers ? ». Un chapitre seulement importé peut aussi être supprimé.

**Sortie 200** : `{ "ok": true, "message": "Chapitre 1 et ses fichiers supprimés." }`

**Erreurs** : `404 CHAPITRE_INTROUVABLE` ; `409 GENERATION_EN_COURS` (le chapitre est en cours de génération) ; `500 DOSSIER_INACCESSIBLE` (« Impossible de supprimer le dossier du chapitre. Fermez-le dans l’explorateur puis réessayez. » : dans ce cas rien n'est supprimé du chapitre).

### 4.18 `POST /api/chapitres/{n}/ouvrir-dossier`

Ouvre le dossier `plaques_CHn` dans l'explorateur Windows (`os.startfile`). Ça marche parce que le serveur tourne sur le même PC.

**Sortie 200** : `{ "ok": true, "dossier": "plaques_CH1" }`

**Erreurs** : `404 CHAPITRE_INTROUVABLE` (inconnu ou pas généré) ; `500 DOSSIER_INACCESSIBLE` (« Impossible d’ouvrir le dossier. Vérifiez qu’il existe encore. »).

### 4.19 `PATCH /api/chapitres/{n}/suivi/{numero}` — cocher une plaque (E9)

**Entrée** : seulement les champs qui changent.

```json
{ "imprimee": true, "lue": true, "duree_reelle_min": 264, "remarque": "Points lisibles" }
```

**Sortie 200** : la ligne de plaque mise à jour (même forme qu'un élément de `plaques` au § 4.16). Le statut du chapitre est recalculé (§ 2.4).

**Validation** : `imprimee` et `lue` sont des booléens ; `duree_reelle_min` un nombre de minutes ≥ 0 (arrondi à l'entier) ou `null` ; `remarque` un texte de 500 caractères au plus (`null` l'efface). Autre valeur : `400 REGLAGE_INVALIDE` avec `champ` = le champ fautif, et rien n'est enregistré. Les champs inconnus sont ignorés ; un corps `{}` renvoie la ligne telle quelle.

**Erreurs** : `404 CHAPITRE_INTROUVABLE`, `404 PLAQUE_INTROUVABLE` (« La plaque 7 n’existe pas. », `champ` `numero` : `numero` doit être l'une des plaques générées), `400 REGLAGE_INVALIDE`.

### 4.20 `GET /api/chapitres/{n}/zip`

Téléchargement de `CHn_plaques.zip` (STL, SVG, TXT, fiche, récapitulatif). Si le zip n'existe pas encore, le serveur le crée à la volée.

**Erreur** : `404 CHAPITRE_INTROUVABLE` si le chapitre n'existe pas **ou n'a pas encore été généré**.

### 4.21 `GET /api/chapitres/{n}/fiche` — fiche d'impression

Renvoie la fiche d'impression (F12) en **page HTML imprimable** (`text/html`). Le front l'ouvre dans un nouvel onglet ; « Exporter la fiche (PDF) » = imprimer la page en PDF depuis le navigateur (`window.print()`). Pas besoin de bibliothèque PDF.

**Erreurs** : `404 CHAPITRE_INTROUVABLE` (inconnu ou pas encore généré), `404 FICHIER_INTROUVABLE`.

### 4.22 `GET /api/fichiers/{n}/{nom}`

Téléchargement d'un fichier du dossier `plaques_CHn` (STL, SVG, TXT, MD). Le serveur n'accepte qu'un nom simple (ni `/`, ni `\`, ni `:`, ni `..`) et seulement les extensions `.stl .svg .txt .md .zip`, pour qu'on ne puisse pas lire un autre dossier. Tout refus (chemin détourné, extension, fichier absent, chapitre pas généré) donne la même réponse `404 FICHIER_INTROUVABLE`. Le fichier est servi en pièce jointe (`Content-Disposition: attachment`).

Pour la plaque de calibrage : `{n}` vaut `calibrage` (`/api/fichiers/calibrage/CALIBRAGE.stl`).

**Erreur** : `404 FICHIER_INTROUVABLE`.

### 4.23 `POST /api/calibrage` — plaque de calibrage (E10)

**Entrée** : `{ "epaisseur": 3, "kit": false }`. `epaisseur` : 1 à 10 mm (absente = épaisseur des réglages par défaut). `kit` = case « Kit pour l’atelier » : **acceptée mais sans effet pour l'instant**, car le moteur ne sait pas encore fabriquer les dossiers bande1, bande2, bande3 (le kit d'impression du projet est préparé à la main) ; la réponse ne contient donc que `CALIBRAGE.stl` et `CALIBRAGE.svg`.

**Sortie 200**

```json
{
  "dimensions": { "largeur": 90, "hauteur": 50, "epaisseur": 3 },
  "duree_estimee_min": 61,
  "hauteur_couche": "0,10 mm",
  "premiere_couche": "0,20 mm",
  "bandes": [
    { "bande": 1, "nom": "Points fins", "diametre_point": 1.4, "hauteur_point": 0.6 },
    { "bande": 2, "nom": "Standard", "diametre_point": 1.6, "hauteur_point": 0.8 },
    { "bande": 3, "nom": "Points larges", "diametre_point": 1.8, "hauteur_point": 0.9 }
  ],
  "fichiers": [
    { "nom": "CALIBRAGE.stl", "type": "stl", "url": "/api/fichiers/calibrage/CALIBRAGE.stl" },
    { "nom": "CALIBRAGE.svg", "type": "svg", "url": "/api/fichiers/calibrage/CALIBRAGE.svg" }
  ],
  "consigne": "Touchez les 3 bandes et choisissez la plus lisible."
}
```

Les fichiers sont écrits dans le dossier `calibrage/` du dossier de données (remplacés à chaque appel) et se téléchargent par § 4.22. `duree_estimee_min` utilise la même estimation que les plaques (volume / débit des réglages par défaut). Les deux hauteurs de couche sont des conseils fixes.

**Erreurs** : `400 REGLAGE_INVALIDE` (`champ` = `epaisseur` ou `kit`), `500 DOSSIER_INACCESSIBLE`, `500 CALIBRAGE_ECHOUE` (« Impossible de créer la plaque de calibrage. Réessayez. »).

### 4.24 `POST /api/calibrage/appliquer` — « Appliquer par défaut » (E10)

**Entrée** : `{ "bande": 2 }` (1, 2 ou 3 ; le texte `"2"` est accepté) · **Sortie 200** : les `Reglages` par défaut mis à jour (`diametre_point` et `hauteur_point` de la bande), enregistrés dans `reglages_plaques.ini`. Les chapitres déjà générés gardent leurs réglages.

« Régénérer le chapitre » (E10) : le front enchaîne vers E5 du chapitre choisi.

**Erreur** : `400 BANDE_INVALIDE`.

### 4.25 `POST /api/imprimante/test` — tester la connexion (E8-c, E8-r)

Reprise de `/api/printer/test` de `braille-3d-studio`, en JSON.

**Entrée**

```json
{ "type": "octoprint", "url": "http://192.168.1.50", "cle_api": "" }
```

`type` ∈ `octoprint` (défaut), `moonraker` (Klipper). `url` : adresse `http://` ou `https://` (un `/` final est retiré ; pas de nom d'utilisateur ni de mot de passe dans l'adresse). `cle_api` : facultative (OctoPrint la demande presque toujours).

Le serveur interroge `GET {url}/api/version` (OctoPrint) ou `GET {url}/server/info` (Moonraker) avec l'en-tête `X-Api-Key`, en 6 secondes au plus. `version` est le numéro annoncé par l'imprimante.

**La clé API n'est jamais enregistrée, ni renvoyée dans une réponse, ni écrite dans les journaux du serveur.**

**Sortie 200**

```json
{ "statut": "en_ligne", "type": "octoprint", "version": "1.10.2",
  "message": "Connexion réussie. L’imprimante répond sur le réseau local." }
```

**Erreurs**
- `400 ADRESSE_INVALIDE` (« Indiquez une adresse comme http://192.168.1.50 ou http://octopi.local », `champ` `url`).
- `400 REGLAGE_INVALIDE` : `type` inconnu ou `cle_api` illisible (`champ` = `type` ou `cle_api`).
- `502 IMPRIMANTE_INACCESSIBLE` (« Imprimante inaccessible sur http://… Vérifiez qu’elle est allumée et sur le même réseau. », `champ` `url`) : machine éteinte, délai dépassé, erreur du serveur, ou une autre page web a répondu.
- `502 CLE_API_REFUSEE` (« La clé API est refusée par l’imprimante. Vérifiez-la dans les réglages d’OctoPrint. », `champ` `cle_api`) : l'imprimante répond 401 ou 403.
- `409 IMPRIMANTE_OCCUPEE` (« L’imprimante est déjà en train d’imprimer. », `champ` `null`) : l'imprimante répond 409.

Astuce mock : une adresse qui contient « erreur » déclenche `IMPRIMANTE_INACCESSIBLE`.

### 4.26 `POST /api/imprimante/envoyer` — envoyer à l'imprimante (E8-r)

Reprise de `/api/print-3d` de `braille-3d-studio` : découpe en G-code avec PrusaSlicer (`prusa-slicer --export-gcode --layer-height 0.12`) puis envoi à OctoPrint / Moonraker.

**Entrée**

```json
{
  "chapitre": "1",
  "fichiers": ["CH1_Plaque_1.stl"],
  "type": "octoprint",
  "url": "http://192.168.1.50",
  "cle_api": "",
  "demarrer": true
}
```

**Sortie 200**

```json
{
  "statut": "envoye",
  "envois": [ { "fichier": "CH1_Plaque_1.stl", "gcode": "CH1_Plaque_1.gcode", "etat": "envoye" } ],
  "message": "1 fichier(s) envoyé(s) sur http://192.168.1.50, impression démarrée."
}
```

`fichiers` : noms de STL du dossier `plaques_CHn` (les doublons sont ignorés). `demarrer` vaut `true` si absent. **Avec plusieurs fichiers, seul le premier démarre l'impression** (les autres attendent dans la file d'OctoPrint) ; le `message` devient « 3 fichier(s) envoyé(s) sur http://…, impression de la première plaquette démarrée. » (ou « … (file d’attente). » si `demarrer` vaut `false`). Les G-code sont créés dans un dossier temporaire, supprimé ensuite : ils ne restent pas dans `plaques_CHn`.

Le serveur découpe d'abord chaque STL, puis envoie le G-code (`POST {url}/api/files/local` pour OctoPrint, `POST {url}/server/files/upload` pour Moonraker), un fichier après l'autre, 60 secondes au plus par fichier. Si l'envoi s'interrompt, l'erreur 502 ajoute « N fichier(s) avaient déjà été envoyés. » : les fichiers partis restent sur l'imprimante.

**Erreurs**
- `404 CHAPITRE_INTROUVABLE` (inconnu ou pas encore généré).
- `400 AUCUN_FICHIER` (« Choisissez au moins une plaquette à envoyer. », `champ` `fichiers`).
- `404 FICHIER_INTROUVABLE` : un nom n'est pas un STL de ce chapitre (`champ` `fichiers` ; rien n'est envoyé).
- `400 ADRESSE_INVALIDE`, `400 REGLAGE_INVALIDE` (`type`, `cle_api`, `fichiers`, `demarrer`).
- `500 TRANCHEUR_ABSENT` (« PrusaSlicer n’est pas installé sur cet ordinateur. Téléchargez les STL et ouvrez-les dans votre trancheur. »). Le serveur cherche `prusa-slicer` ou `prusa-slicer-console` dans le PATH, ou le programme indiqué par la variable d'environnement `PRUSA_SLICER`.
- `500 DECOUPE_ECHOUEE` (« La découpe de « CH1_Plaque_1.stl » en G-code a échoué. … »), y compris quand `PRUSA_PROFIL` désigne un fichier qui n'existe pas.

**Variables d'environnement du serveur (découpe)**

| Variable | Rôle |
|---|---|
| `PRUSA_SLICER` | chemin du programme PrusaSlicer en ligne de commande, si `prusa-slicer` n'est pas dans le PATH |
| `PRUSA_PROFIL` | chemin d'un profil `.ini` exporté de PrusaSlicer (*Fichier → Exporter → Exporter la configuration*). Si elle est définie, la commande devient `prusa-slicer --export-gcode --load <profil> --layer-height 0.12 -o … …` : le profil règle la machine et le filament, la hauteur de couche 0,12 mm l'emporte. Absente ou vide : aucun profil n'est chargé (comportement d'origine). Les variables sont lues à chaque envoi (à définir avant de lancer le serveur). |
- `502 IMPRIMANTE_INACCESSIBLE`, `502 CLE_API_REFUSEE` (comme au § 4.25).
- `409 IMPRIMANTE_OCCUPEE` (« L’imprimante est déjà en train d’imprimer. », `champ` `null`) : OctoPrint répond 409 (imprimante en cours d'impression ou fichier verrouillé). Même ajout « N fichier(s) avaient déjà été envoyés. » si l'envoi était commencé. Le front propose d'attendre la fin de l'impression ou de décocher « Démarrer l'impression ».

---

## 5. Parcours : quels appels pour quel écran

| Écran | Au chargement | Sur action |
|---|---|---|
| Toutes les pages | `etat()` (barre du haut + pied) | — |
| E1 / E1-v Accueil | `chapitres()` (3 premiers) | « Transcrire un cours » → E3 |
| E2 / E2-v Mes chapitres | `chapitres(q, statut)` | Ouvrir → E9 ; Régénérer → E5 avec `chapitre(n).reglages` ; `ouvrirDossier(n)` ; lien `urls.zip(n)` ; `supprimerChapitre(n)` |
| E3 / E3-v / E3-x Importer | — | « Charger un .ini » → `importerIni(f)` (garder le résultat pour E5) ; « Vérifier le contenu » → `importer(f, n, titre)` → E4 |
| E4 Contenu | (réponse de `importer` gardée) | « Régler les plaquettes » → E5 |
| E5 / E5-x Réglages | `options()`, `getReglages()` (ou le .ini importé), `verifierReglages(r)` | chaque champ → `verifierReglages(r)` ; « Enregistrer (.ini) » → `saveReglages(r)` + `urls.exportIni()` ; « Rétablir » → `reinitialiserReglages()` ; « Simuler » → E6 |
| E6 / E6-x Simulation | `simulation(n, r, "toutes")` | changement de sélection → `simulation(n, r, sel)` ; « Voir l’aperçu » → E7 ; « Générer » → `generer(...)` → E8-p |
| E7 / E7-g Aperçu | `apercu(n, r)` | « Générer les fichiers » → `generer(...)` → E8-p |
| E8-p Génération | `suiviGeneration(id)` toutes les secondes | « Annuler » → `annulerGeneration(id)` |
| E8 Export (USB) | dernière réponse de `suiviGeneration` | liens `fichiers[].url`, `urls.zip(n)`, `urls.fiche(n)` ; `ouvrirDossier(n)` |
| E8-c / E8-r Réseau | — | « Tester » → `testerImprimante(...)` ; « Envoyer » → `envoyerImprimante(...)` |
| E8-x Erreur | (`etat: "erreur"`) | « Revenir aux réglages » → E5 |
| E9 Suivi | `chapitre(n)` | cases / durée / remarque → `majSuivi(n, i, champs)` ; « Utiliser 4 h 24… » → `saveReglages({...r, minutes_par_plaque: 264})` ; `urls.fiche(n)` |
| E10 Calibrage | — | « Générer » → `calibrage(ep, kit)` ; « Appliquer par défaut » → `appliquerCalibrage(b)` |
| E11 Réglages par défaut | `options()`, `getReglages()` | `saveReglages(r)`, `reinitialiserReglages()`, `importerIni(f)`, `urls.exportIni()` |
| E12 Aide | — | lien `urls.notice()` |

**Transmettre les données d'une étape à l'autre** (E3 → E4 → E5 → E6…) : chaque page garde le numéro de chapitre et les réglages en cours dans `sessionStorage` :

```js
sessionStorage.setItem("chapitre", "1");
sessionStorage.setItem("reglages", JSON.stringify(reglages));
sessionStorage.setItem("import", JSON.stringify(reponseImport));   // pour E4
```

---

## 6. Liste des codes d'erreur

| Code | HTTP | Où |
|---|---|---|
| `CHAPITRE_INVALIDE` | 400 | import |
| `FICHIER_MANQUANT` | 400 | import |
| `FORMAT_NON_PRIS_EN_CHARGE` | 415 (400 pour le .ini) | import, .ini |
| `PDF_SANS_TEXTE` | 422 | import |
| `FICHIER_VIDE` | 422 | import |
| `FICHIER_ILLISIBLE` | 422 | import |
| `PARAMETRE_INCONNU` | 400 | .ini |
| `IMPRIMANTE_INCONNUE` | 400 | réglages |
| `MATERIAU_INCONNU` | 400 | réglages |
| `PLATEAU_MANQUANT` | 400 | réglages (`perso` sans plateau) |
| `REGLAGE_INVALIDE` | 400 | réglages, .ini (valeur illisible ou hors limites, fichier .ini sans sections), options de génération, suivi d’une plaque, calibrage |
| `PLAQUE_HORS_PLATEAU` | 422 | réglages, simulation, aperçu, génération |
| `PLAQUE_TROP_PETITE` | 422 | idem |
| `SELECTION_INVALIDE` | 400 | simulation, génération |
| `SELECTION_HORS_LIMITES` | 400 | simulation, génération |
| `ROUTE_INCONNUE` | 404 | toute adresse `/api/...` inconnue ou méthode non prévue |
| `CHAPITRE_INTROUVABLE` | 404 | tout ce qui prend `{n}` |
| `PLAQUE_INTROUVABLE` | 404 | suivi |
| `FICHIER_INTROUVABLE` | 404 | téléchargements |
| `TACHE_INTROUVABLE` | 404 | génération |
| `DOSSIER_INACCESSIBLE` | 500 | génération |
| `GENERATION_EN_COURS` | 409 | génération (une seule à la fois), suppression d'un chapitre en cours de génération |
| `CALIBRAGE_ECHOUE` | 500 | calibrage |
| `GENERATION_ECHOUEE` | dans `erreur` (pas en HTTP) | avancement de la génération |
| `CLE_API_REFUSEE` | 502 | imprimante |
| `IMPRIMANTE_OCCUPEE` | 409 | imprimante (envoi) |
| `BANDE_INVALIDE` | 400 | calibrage |
| `ADRESSE_INVALIDE` | 400 | imprimante |
| `AUCUN_FICHIER` | 400 | imprimante |
| `TRANCHEUR_ABSENT` | 500 | imprimante |
| `DECOUPE_ECHOUEE` | 500 | imprimante |
| `IMPRIMANTE_INACCESSIBLE` | 502 | imprimante |

---

## 7. Notes pour le backend (Noëlly)

**Fonctions du moteur à appeler**

| Endpoint | Dans `braille_plates.py` |
|---|---|
| `/api/options` | `IMPRIMANTES`, `MATERIAUX`, `NORMES` |
| `/api/reglages/verifier` | `compute_layout(cfg)` (attraper le `SystemExit` → `erreur`) |
| `/api/reglages`, `/ini` | `write_config`, `load_config` |
| `/api/import` | `read_blocks(chemin)`, `to_braille(texte)`, `IGNORED` |
| `/api/simulation` | `generate(..., simulation=True)` ou ses étapes (`build_lines`, `pack`, `minutes_per_plate`, `plate_volume_mm3`) |
| `/api/apercu` | `build_lines`, `pack`, `plate_features`, `plate_svg` |
| `/api/generer` | `generate(..., apercu=..., log=...)` dans un `threading.Thread` ; le paramètre `log` sert à mettre à jour l'avancement |
| `/api/calibrage` | fonction de la F11 (`--calibrage`) |

**Transformer un `Reglages` JSON en `Config`**

```python
from dataclasses import fields, replace
CHAMPS = {f.name for f in fields(Config)}

def vers_config(d: dict) -> Config:
    return replace(Config(), **{k: v for k, v in d.items() if k in CHAMPS})
```

**Transformer les `SystemExit` du moteur en erreurs du contrat**

Le moteur signale ses erreurs par `SystemExit(message)`. Un petit tableau de correspondance suffit :

```python
from fastapi import HTTPException

def erreur(status, code, message, champ=None):
    raise HTTPException(status_code=status, detail={"code": code, "message": message, "champ": champ})

try:
    lay = compute_layout(cfg)
except SystemExit as e:
    msg = str(e)
    if "ne tient pas" in msg:  erreur(422, "PLAQUE_HORS_PLATEAU", msg, "largeur")
    if "trop petite" in msg:   erreur(422, "PLAQUE_TROP_PETITE", msg, "largeur")
    if "plateau_x" in msg:     erreur(400, "PLATEAU_MANQUANT", "Indiquez la largeur et la profondeur du plateau.", "plateau_x")
    erreur(400, "REGLAGE_INVALIDE", msg)
```

(Remettre les accents dans les messages du moteur au passage : le moteur écrit sans accents.)

**Où ranger les données** (à côté du .exe, chemin `Path(sys.executable).parent` quand c'est figé par PyInstaller) :

```
BrailleStudio/
├── BrailleStudio.exe
├── reglages_plaques.ini        # réglages par défaut (+ section [application])
├── atelier.json                # liste des chapitres : titre, fichier source, date, reglages, suivi
├── cours/                      # documents importés
├── plaques_CH1/                # sortie de generate()
└── calibrage/
```

Un simple fichier `atelier.json` suffit comme « base de données ».

**PyInstaller** : le dossier `frontend/` doit être inclus (`--add-data "frontend;frontend"`) et lu via `sys._MEIPASS` ; les données utilisateur, elles, vont à côté du .exe (sinon elles disparaissent à la fermeture).

---

## 8. Ce qui est volontairement simple

- Pas de comptes ni de mot de passe : l'application tourne sur un seul PC.
- Une seule génération à la fois.
- La clé API OctoPrint n'est pas enregistrée (à ressaisir) ; on pourra l'ajouter à `application` plus tard si besoin.
- La fiche PDF passe par l'impression du navigateur.
