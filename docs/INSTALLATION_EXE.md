# Braille3D.exe : fabriquer, copier, tester

Braille 3D se distribue sous la forme d'un **dossier** `Braille3D` qui contient `Braille3D.exe`. Il n'y a rien à installer sur le PC d'arrivée : ni Python, ni bibliothèque.

## 1. Fabriquer l'exe (sur le PC de développement)

Prérequis : Windows 10 ou 11 (64 bits) et Python 3.12 (`py -3.12 --version`).

Depuis la racine du projet, double-cliquer sur **`build_exe.bat`**, ou dans PowerShell :

```
.\build_exe.bat
```

Le script fait trois choses, et s'arrête au premier échec :

1. il crée le `.venv` s'il n'existe pas, puis installe `backend\requirements-build.txt` (les dépendances du serveur **et** PyInstaller) ;
2. il lance tous les tests (`pytest`) : on ne fabrique pas un exe à partir d'un code qui échoue ;
3. il lance PyInstaller avec `build_exe.spec`.

Résultat : **`dist\Braille3D\Braille3D.exe`** (environ 77 Mo avec tout le dossier, une minute de fabrication). Les dossiers `build\` et `dist\` sont dans `.gitignore` : ils ne sont jamais commités.

Pour fabriquer sans relancer les tests : `.venv\Scripts\python.exe -m PyInstaller build_exe.spec --noconfirm --clean`.

PyInstaller est dans `backend\requirements-build.txt`, pas dans `requirements.txt` : le serveur n'en a pas besoin pour tourner.

### Ce que contient le dossier

| Élément | Rôle |
|---|---|
| `Braille3D.exe` | lanceur (`backend\lanceur.py`) |
| `_internal\` | Python, bibliothèques (trimesh, manifold3d, shapely, numpy, FastAPI…) et `frontend\` (les pages) |
| `atelier.json`, `reglages_plaques.ini`, `cours\`, `plaques_CHn\`, `calibrage\` | **les données**, créées au fur et à mesure à côté de l'exe (§ 7 du contrat) |

Le .exe n'embarque pas liblouis : la traduction braille intégrée est utilisée (la pastille du pied de page affiche « traduction intégrée »).

## 2. Ce que fait l'exe au lancement

- Une fenêtre noire s'ouvre : **c'est le serveur**. La **fermer arrête Braille 3D** (Ctrl+C aussi).
- Il cherche un port libre : 8000, sinon 8001, 8002… (jusqu'à 8019, puis un port choisi par Windows). L'adresse est écrite dans la fenêtre.
- Il ouvre le navigateur par défaut sur la page d'accueil, dès que le serveur répond.
- Si Braille 3D est **déjà ouvert**, un deuxième lancement ouvre seulement le navigateur sur l'instance existante et se ferme (deux serveurs se partageraient les mêmes fichiers).
- Le serveur n'écoute que sur ce PC (`127.0.0.1`) : il n'est pas visible depuis le réseau.
- Si le démarrage échoue, la fenêtre reste ouverte avec le message d'erreur, jusqu'à la touche Entrée.

Pour les essais automatiques : `set BRAILLE_SANS_NAVIGATEUR=1` empêche l'ouverture du navigateur.

## 3. Copier sur un autre PC

1. Fermer Braille 3D sur le PC de départ.
2. Copier **tout le dossier `dist\Braille3D`** (pas seulement le `.exe`) sur une clé USB ou par le réseau. Ou le compresser en `.zip` et le décompresser à l'arrivée.
3. Le placer dans un dossier où l'on a le droit d'écrire, par exemple `C:\Users\<nom>\Documents\Braille3D` ou le Bureau. **Pas dans `C:\Program Files`** : les données sont rangées à côté de l'exe et Windows y interdit l'écriture.
4. Double-cliquer sur `Braille3D.exe`.

**Données** : le dossier copié emporte avec lui les chapitres déjà générés (`atelier.json`, `cours\`, `plaques_CH1\`…) s'ils existent. Pour une installation propre, fabriquer l'exe puis copier `dist\Braille3D` **avant** de l'avoir lancé une première fois, ou supprimer à la main `atelier.json`, `reglages_plaques.ini`, `cours\`, `calibrage\` et les dossiers `plaques_CH*`. Pour **sauvegarder** son travail, copier ces mêmes éléments.

**Mise à jour** : remplacer le contenu de `_internal\` et `Braille3D.exe` par ceux de la nouvelle fabrication, en gardant les fichiers de données.

### Envoi à l'imprimante (facultatif)

L'envoi direct demande **PrusaSlicer** sur le PC (https://www.prusa3d.com), en plus de l'exe. Le serveur le cherche `prusa-slicer` dans le PATH. Sinon, définir avant de lancer l'exe :

```
set PRUSA_SLICER=C:\Program Files\Prusa3D\PrusaSlicer\prusa-slicer-console.exe
set PRUSA_PROFIL=C:\Users\<nom>\Documents\ma_machine.ini
Braille3D\Braille3D.exe
```

`PRUSA_PROFIL` est un profil exporté de PrusaSlicer (*Fichier → Exporter → Exporter la configuration*) ; sans lui, PrusaSlicer découpe avec ses réglages par défaut. Le plus simple : écrire ces lignes dans un petit fichier `lancer.bat` à côté de l'exe. Sans PrusaSlicer, tout le reste fonctionne ; l'envoi répond « PrusaSlicer n’est pas installé sur cet ordinateur » et l'on prend les STL ou le ZIP.

## 4. Ce qu'il faut tester sur l'autre PC

À faire sur un PC **sans Python** installé, idéalement le PC de l'atelier.

| # | Test | Résultat attendu |
|---|---|---|
| 1 | Double-clic sur `Braille3D.exe` | Une fenêtre noire s'ouvre, puis le navigateur affiche l'accueil, en moins de 10 secondes |
| 2 | Lire l'adresse dans la fenêtre noire (`http://localhost:8000/` ou un autre port) | Elle correspond à celle du navigateur |
| 3 | Aller sur `/api/sante` | `{"statut":"ok"}` |
| 4 | Importer un petit cours (.txt), puis un PDF et un .docx | Le contenu et le braille s'affichent |
| 5 | Simuler, regarder l'aperçu, générer une plaque | La génération se termine (quelques secondes), les fichiers sont proposés |
| 6 | Télécharger le STL, le ZIP, ouvrir la fiche | Les fichiers s'ouvrent ; le STL s'ouvre dans PrusaSlicer ou Cura |
| 7 | « Ouvrir le dossier » | L'explorateur s'ouvre sur `plaques_CH1`, à côté de l'exe |
| 8 | Fermer la fenêtre noire | Le navigateur ne répond plus : le serveur est bien arrêté |
| 9 | Relancer l'exe | Le chapitre précédent est toujours dans « Mes chapitres » |
| 10 | Lancer l'exe deux fois de suite | Le second lancement ouvre seulement le navigateur |
| 11 | Plaque de calibrage | `CALIBRAGE.stl` est créé dans le dossier `calibrage` à côté de l'exe |
| 12 | Si l'atelier a PrusaSlicer et une imprimante : « Tester la connexion », puis envoyer une plaque | Voir `RAPPORT_TESTS_API.md` : c'est la partie qui n'a jamais été essayée en vrai |

### Problèmes possibles

| Symptôme | Cause probable | Que faire |
|---|---|---|
| Windows affiche « Windows a protégé votre ordinateur » (SmartScreen) | L'exe n'est pas signé numériquement | *Informations complémentaires → Exécuter quand même*. Une signature de code supprimerait ce message (payante). |
| L'antivirus met l'exe en quarantaine | Les exe PyInstaller non signés déclenchent parfois de faux positifs | Ajouter le dossier `Braille3D` aux exclusions, ou demander à l'informaticien de l'école |
| La fenêtre se ferme tout de suite | Erreur de démarrage | Lancer depuis une invite de commandes (`cd` dans le dossier, puis `Braille3D.exe`) pour lire le message |
| « Impossible d'écrire dans le dossier de sortie » | Dossier en lecture seule (Program Files, clé USB protégée) | Déplacer le dossier `Braille3D` dans Documents |
| Une page blanche | Un autre programme a pris le port | Regarder l'adresse exacte dans la fenêtre noire (le port peut être 8001, 8004…) |

## 5. Ce qui a été vérifié, et ce qui ne l'est pas

Vérifié sur le PC de développement (exe fabriqué à partir du dépôt) : démarrage, choix d'un port libre (8000 était pris par un autre programme, l'exe a pris 8004), `/api/sante`, page d'accueil, import d'un cours, simulation, génération réelle d'une plaque (STL étanche de 170 × 170 × 3,8 mm, SVG, ZIP, fiche), calibrage, adresse d'API inconnue, détection d'une instance déjà lancée, arrêt du serveur à l'arrêt du processus, données écrites à côté de l'exe.

**Pas vérifié** : un PC sans Python et sans les bibliothèques Visual C++ (Windows 10/11 à jour suffit normalement, l'exe embarque les DLL nécessaires), l'ouverture réelle de l'explorateur, l'envoi à une vraie imprimante, PrusaSlicer, Windows 32 bits (non pris en charge), PDF/.docx volumineux.
