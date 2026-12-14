# Vérification avant impression - kit_impression/

Vérification faite le 11/12/2026, sans imprimante, sur les 10 fichiers STL du dossier `kit_impression/` : `CALIBRAGE.stl` et les plaques 1 à 3 de `bande1/`, `bande2/` et `bande3/`.

## Conclusion

**Les 10 fichiers sont prêts à imprimer.** Le maillage est étanche, d'un seul bloc, sans face dégénérée ; les dimensions sont les bonnes ; la plaque est posée à plat, points vers le haut, coin coupé en haut à droite, aucun point à moins de 10 mm du bord. PrusaSlicer les découpe sans avertissement, sans support, sur un plateau de 220 x 220 mm.

Trois points à connaître avant de partir (aucun ne bloque l'impression, voir « Corrections conseillées ») :

1. **La durée réelle sera plus longue que notre estimation** : avec le profil par défaut de PrusaSlicer, qui imprime les couches pleines à 20 mm/s, il annonce de 6 h 24 à 6 h 49 par plaque, contre environ 3 h 15 dans notre récapitulatif. Avec des vitesses plus courantes (couches pleines à 40 mm/s) : 4 h 35 ; à 60 mm/s : 3 h 58. Prévoir **4 à 6 h par plaque**, soit 12 à 20 h pour les 3 plaques d'un dossier, pas 10 h.
2. **Le filament est environ 26 % plus bas que notre estimation** : environ 48 g par plaque contre 66 g (un peu moins de 1 000 FCFA au lieu de 1 300).
3. **Avec des couches de 0,12 mm, la pointe des points peut être rabotée de 0,1 mm** : la bande 3 du calibrage (points de 0,9 mm) sera imprimée presque à la même hauteur que la bande 2 (0,8 mm).

## 1. Contrôle géométrique (trimesh 5.2.4)

Colonnes : « Dimensions » = largeur x profondeur x hauteur totale mesurées, « attendu » = épaisseur 3 mm + hauteur des points. « Corps » = nombre de blocs séparés. « Marge » = distance minimale entre un relief (point ou chiffre) et le bord de la plaque (10 mm exigés ; non applicable au calibrage).

| Fichier | Dimensions (mm) | Hauteur attendue | Étanche | Volume valide | Faces dégénérées | Corps | z min | Coin coupé en haut à droite | Reliefs vers le haut | Marge min (mm) |
|---|---|---|---|---|---|---|---|---|---|---|
| CALIBRAGE.stl | 90 x 50 x 3.9 | 3.9 | oui | oui | 0 | 1 | 0 | oui | oui | - |
| bande1/CH1_Plaque_1.stl | 170 x 170 x 3.6 | 3.6 | oui | oui | 0 | 1 | 0 | oui | oui | 10 |
| bande1/CH1_Plaque_2.stl | 170 x 170 x 3.6 | 3.6 | oui | oui | 0 | 1 | 0 | oui | oui | 10 |
| bande1/CH1_Plaque_3.stl | 170 x 170 x 3.6 | 3.6 | oui | oui | 0 | 1 | 0 | oui | oui | 10 |
| bande2/CH1_Plaque_1.stl | 170 x 170 x 3.8 | 3.8 | oui | oui | 0 | 1 | 0 | oui | oui | 10 |
| bande2/CH1_Plaque_2.stl | 170 x 170 x 3.8 | 3.8 | oui | oui | 0 | 1 | 0 | oui | oui | 10 |
| bande2/CH1_Plaque_3.stl | 170 x 170 x 3.8 | 3.8 | oui | oui | 0 | 1 | 0 | oui | oui | 10 |
| bande3/CH1_Plaque_1.stl | 170 x 170 x 3.9 | 3.9 | oui | oui | 0 | 1 | 0 | oui | oui | 10 |
| bande3/CH1_Plaque_2.stl | 170 x 170 x 3.9 | 3.9 | oui | oui | 0 | 1 | 0 | oui | oui | 10 |
| bande3/CH1_Plaque_3.stl | 170 x 170 x 3.9 | 3.9 | oui | oui | 0 | 1 | 0 | oui | oui | 10 |

Les trois plaques d'un même dossier ont des tailles différentes (75 000 à 116 000 faces) parce qu'elles n'ont pas le même nombre de points. Les noms de dossier `bande1/2/3` donnent : hauteur totale 3,6 / 3,8 / 3,9 mm.

Méthode : `trimesh.load` (sommets fusionnés), `is_watertight`, `is_volume`, aires des faces (dégénérée si < 1e-9 mm²), `split` pour compter les corps, sommets du plan z = 0 pour la pose à plat, sommets au-dessus de 3 mm pour les reliefs, aucun sommet dans le coin coupé (x + y > L + H - encoche) et présence des deux sommets de la coupe.

## 2. Découpage réel (PrusaSlicer 2.9.8, ligne de commande)

Réglages : PLA (densité 1,24 g/cm³, filament 1,75 mm), buse 0,4 mm, couche 0,12 mm (première couche 0,2 mm), remplissage 15 %, jupe 0, bordure 0, sans support, plateau 220 x 220 mm, buse 205 °C / plateau 60 °C. Les vitesses sont celles du profil par défaut de PrusaSlicer (périmètres 60 mm/s, remplissage 80 mm/s), pas celles d'une imprimante précise.

Coût = grammes x 20000 FCFA/kg / 1000. « Nos estimations » = récapitulatif du programme (`minutes_per_plate`, `plate_grams`).

| Fichier | Couches | Hauteur Z max (mm) | Durée PrusaSlicer | Filament (m) | Filament (g) | Coût (FCFA) | Notre durée | Nos grammes | Notre coût (FCFA) | Écart durée | Écart grammes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| CALIBRAGE.stl | 31 | 3.8 | 1h 4m 3s | 2.70 | 8.1 | 161 | 0 h 34 | 10 | 202 | x1.9 | -20 % |
| bande1/CH1_Plaque_1.stl | 29 | 3.56 | 6h 30m 39s | 16.17 | 48.2 | 965 | 3 h 15 | 65 | 1306 | x2.0 | -26 % |
| bande1/CH1_Plaque_2.stl | 29 | 3.56 | 6h 29m 37s | 16.17 | 48.2 | 965 | 3 h 15 | 65 | 1305 | x2.0 | -26 % |
| bande1/CH1_Plaque_3.stl | 29 | 3.56 | 6h 23m 50s | 16.13 | 48.1 | 962 | 3 h 14 | 65 | 1301 | x2.0 | -26 % |
| bande2/CH1_Plaque_1.stl | 31 | 3.8 | 6h 43m 30s | 16.29 | 48.6 | 972 | 3 h 17 | 66 | 1316 | x2.1 | -26 % |
| bande2/CH1_Plaque_2.stl | 31 | 3.8 | 6h 41m 51s | 16.28 | 48.6 | 971 | 3 h 16 | 66 | 1315 | x2.0 | -26 % |
| bande2/CH1_Plaque_3.stl | 31 | 3.8 | 6h 32m 24s | 16.21 | 48.4 | 967 | 3 h 15 | 65 | 1308 | x2.0 | -26 % |
| bande3/CH1_Plaque_1.stl | 32 | 3.92 | 6h 49m 7s | 16.40 | 48.9 | 978 | 3 h 18 | 66 | 1326 | x2.1 | -26 % |
| bande3/CH1_Plaque_2.stl | 32 | 3.92 | 6h 47m 14s | 16.38 | 48.9 | 977 | 3 h 18 | 66 | 1324 | x2.1 | -26 % |
| bande3/CH1_Plaque_3.stl | 32 | 3.92 | 6h 35m 53s | 16.28 | 48.6 | 971 | 3 h 16 | 66 | 1314 | x2.0 | -26 % |

Total par dossier (3 plaques) :

| Dossier | Durée PrusaSlicer | Notre estimation | Filament PrusaSlicer | Notre estimation | Coût PrusaSlicer (FCFA) | Notre coût (FCFA) |
|---|---|---|---|---|---|---|
| bande1 | 19 h 24 (19.4 h) | 9 h 45 (9.7 h) | 145 g | 196 g | 2892 | 3912 |
| bande2 | 19 h 58 (20.0 h) | 9 h 48 (9.8 h) | 146 g | 197 g | 2910 | 3939 |
| bande3 | 20 h 12 (20.2 h) | 9 h 52 (9.9 h) | 146 g | 198 g | 2927 | 3965 |

## 3. Écarts avec nos estimations

- **Durée : environ x2 avec les vitesses par défaut de PrusaSlicer** (x1,9 pour le calibrage, x2,0 pour les plaques). Cause mesurée : ce profil imprime les couches pleines à 20 mm/s (15 mm/s pour le dessus) ; les 6 couches pleines (3 dessous, 3 dessus) d'une plaque de 170 x 170 mm représentent la plus grande partie du temps, même sans remplissage (essai à 0 % : 6 h 02). Changer l'épaisseur de couche n'aide presque pas (plaque 1 de bande2 : 6 h 43 à 0,12 mm, 6 h 21 à 0,16 mm, 6 h 14 à 0,20 mm).
- **Essais de vitesse sur la plaque 1 de bande2** : couches pleines à 20 mm/s (par défaut) : 6 h 43 ; à 40 mm/s (dessus 30) : 4 h 35 ; à 60 mm/s (dessus 40) : 3 h 58. Notre estimation de 3 h 17 correspond donc à une imprimante rapide ; elle est **optimiste** pour une imprimante courante. Les durées de ce document sont des estimations du trancheur : la vraie durée dépend de la vitesse réelle de votre imprimante.
- **Filament : environ -26 %** (-20 % pour le calibrage). Notre formule compte 1,6 mm de coques pleines et 15 % de remplissage sur le reste ; PrusaSlicer utilise 3 couches pleines en haut et en bas (3 x 0,12 mm) plus les périmètres. Notre estimation est donc prudente (trop haute) : un peu plus de plastique prévu que nécessaire.
- La durée réelle dépend de l'imprimante : ces valeurs sont celles d'un profil par défaut. Une imprimante lente (Ender 3 d'origine) peut dépasser ces chiffres ; une rapide (Bambu, K1) peut être bien en dessous.

## 4. Captures pour le rapport (`docs/captures/`)

- `CALIBRAGE_perspective.png` : le calibrage (hauteur exagérée x5) ; on voit les trois bandes, les chiffres 1, 2, 3 à gauche et le coin coupé.
- `bande2_Plaque_1_perspective.png` : la plaque 1 entière (hauteur exagérée x4) ; texte en haut, coin coupé à droite, numéro « 1 » en bas au centre.
- `bande2_Plaque_1_gros_plan.png` : gros plan sur l'en-tête et le début du texte (hauteur exagérée x3).

Les reliefs sont en bleu pour qu'on les distingue. La hauteur est volontairement exagérée : à l'échelle réelle les points (0,8 mm) seraient presque invisibles.

## 5. Corrections conseillées

Aucun défaut du fichier ni du programme n'empêche l'impression ; `braille_plates.py` n'a pas été modifié. Propositions, à décider avec vous :

1. **Prévoir la vraie durée** : 4 à 6 h par plaque (jusqu'à 6 h 50 avec les vitesses lentes par défaut). Le levier est la vitesse d'impression des couches pleines (réglage du trancheur, à 40 mm/s ou plus si l'imprimante le supporte), pas l'épaisseur de couche. Pour que notre récapitulatif soit plus juste, on peut mettre `minutes_par_plaque = 270` (valeur à 40 mm/s) dans `reglages_plaques.ini`, ou baisser le débit par défaut ; je ne l'ai pas fait sans votre accord.
2. **Bande 3 du calibrage** : avec des couches de 0,12 mm, la dernière couche du calibrage est à Z = 3,80 mm alors que les points de la bande 3 montent à 3,90 mm. Les points de la bande 3 sortiront donc à environ 0,8 mm de haut comme ceux de la bande 2 ; seule leur largeur (1,8 mm contre 1,6 mm) les distingue. De même la bande 1 (0,6 mm) donnera environ 0,56 mm. Ce n'est pas un défaut grave pour choisir la bande la plus lisible, mais à savoir si le toucher semble moins différent que prévu. Les plaques `bande3/` montent bien jusqu'à Z = 3,92 mm grâce au numéro de plaque en chiffres plats.
3. **Contrôle à l'imprimante** : première couche bien collée (plaque de 170 x 170 mm sur un plateau de 180 à 220 mm, donc presque sans bordure possible), plateau nivelé, et ne pas ajouter de bordure (brim) qui déborderait.

## 6. Ce qui n'a pas été vérifié

- Aucune impression réelle : la lisibilité au toucher (ligne L10 du cahier des charges) reste à faire avec le calibrage.
- Les durées sont celles du profil par défaut de PrusaSlicer, pas de votre imprimante.
- Les fichiers ont été vérifiés tels qu'ils sont dans `kit_impression/` ; les G-code (dans `out/gcode/`) ne sont pas copiés dans le kit, car ils dépendent de l'imprimante.

## 7. Refaire la vérification

```
"C:\Program Files\Prusa3D\PrusaSlicer\prusa-slicer-console.exe" --export-gcode --nozzle-diameter 0.4 --layer-height 0.12 --first-layer-height 0.2 --fill-density 15% --skirts 0 --brim-width 0 --filament-type PLA --filament-diameter 1.75 --filament-density 1.24 --temperature 205 --first-layer-temperature 210 --bed-temperature 60 --bed-shape 0x0,220x0,220x220,0x220 --center 110,110 --output out\gcode\bande2_Plaque_1.gcode kit_impression\bande2\CH1_Plaque_1.stl
```
## 8. Décisions prises après la vérification (11/12/2026)

| Sujet | Décision | Effet |
|---|---|---|
| Estimation de durée | `minutes_par_plaque = 270` dans `reglages_plaques.ini` (valeur d'une impression à 40 mm/s pour les couches pleines : 4 h 35 mesuré dans PrusaSlicer, 3 h 58 à 60 mm/s) | Récapitulatifs et fiches des 3 dossiers `bandeN` régénérés avec `--config reglages_plaques.ini` : 4 h 30 par plaque, 13 h 30 pour 3 plaques, au lieu de 3 h 17 et 9 h 48. Les STL sont identiques. |
| Couches du calibrage | 0,10 mm, première couche 0,20 mm | Vérifié dans PrusaSlicer : le G-code monte jusqu'à Z = 3,9 mm, donc la bande 3 atteint 0,9 mm (avec 0,12 mm : 3,8 mm). Durée du calibrage : 1 h 08. |
| Couches des plaques | 0,12 mm | Inchangé. |
| Vitesse des couches pleines | 40 à 60 mm/s (dessus 30 à 40 mm/s) au lieu des 20 mm/s du profil par défaut | Environ 4 h par plaque au lieu de 6 h 40. |
| Ordre d'impression | calibrage, plaque 1, photos, puis plaques 2 et 3 | Une erreur de réglage ne coûte qu'une plaque. |
| Outils de vérification | `requirements-dev.txt` (scipy, matplotlib, pytest, pypdf) | Le programme lui-même n'en a pas besoin. |

Points à savoir :

- Le récapitulatif écrit « (mesuree) » à côté de la durée dès que `minutes_par_plaque` est renseigné, même si la valeur est une estimation du trancheur : c'est le libellé du programme (non modifié). Les 270 min viennent d'un essai de découpage, pas d'une impression réelle ; à remplacer par la durée mesurée après la plaque 1.
- Le filament affiché dans les fiches (66 g par plaque) reste plus haut que celui du trancheur (environ 48 g) : estimation prudente, non modifiée.
- `kit_impression/LISEZMOI.txt` reprend ces décisions.
