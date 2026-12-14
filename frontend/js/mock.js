/* ======================================================================
 * mock.js — Braille 3D : client de l'API + fausses réponses
 * ----------------------------------------------------------------------
 * Contrat : docs/Contrat_API.md (version 1.0 du 14/12/2026)
 *
 * Utilisation dans chaque page :
 *     <script src="/mock.js"></script>
 *     const reglages = await API.getReglages();
 *
 * Tant que le backend n'est pas prêt : USE_MOCK = true (réponses inventées,
 * mêmes formats que le vrai serveur). Quand le backend tourne :
 * USE_MOCK = false, et rien d'autre ne change dans les pages.
 *
 * Toutes les fonctions sont async. En cas d'erreur elles lèvent une
 * ApiError { status, code, message, champ } (voir § 1.4 du contrat).
 * ====================================================================== */
(function () {
  "use strict";

  const USE_MOCK = true;           // <-- passer à false quand le backend est prêt
  const BASE = "";                 // même serveur (http://localhost:8000)
  const LATENCE_MS = 300;          // délai simulé, pour voir les états « Chargement »

  /* -------------------------------------------------------------------- */
  /* Erreur commune                                                        */
  /* -------------------------------------------------------------------- */
  class ApiError extends Error {
    constructor(status, code, message, champ) {
      super(message);
      this.status = status; this.code = code; this.champ = champ || null;
    }
  }

  /* -------------------------------------------------------------------- */
  /* Appels réels (fetch)                                                  */
  /* -------------------------------------------------------------------- */
  async function http(method, url, body) {
    const opts = { method, headers: {} };
    if (body instanceof FormData) opts.body = body;
    else if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(BASE + url, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const d = data.detail || {};
      if (typeof d === "string") throw new ApiError(res.status, "ERREUR", d);
      throw new ApiError(res.status, d.code || "ERREUR", d.message || "Erreur inconnue", d.champ);
    }
    return data;
  }

  const REEL = {
    etat: () => http("GET", "/api/etat"),
    options: () => http("GET", "/api/options"),
    getReglages: () => http("GET", "/api/reglages"),
    saveReglages: (r) => http("PUT", "/api/reglages", r),
    reinitialiserReglages: () => http("POST", "/api/reglages/reinitialiser"),
    verifierReglages: (r) => http("POST", "/api/reglages/verifier", r),
    importerIni: (fichierIni) => { const f = new FormData(); f.append("fichier", fichierIni); return http("POST", "/api/reglages/ini", f); },
    importer: (fichier, chapitre, titre) => {
      const f = new FormData();
      f.append("fichier", fichier); f.append("chapitre", chapitre); f.append("titre", titre || "");
      return http("POST", "/api/import", f);
    },
    simulation: (chapitre, reglages, selection) => http("POST", "/api/simulation", { chapitre, reglages, selection }),
    apercu: (chapitre, reglages) => http("POST", "/api/apercu", { chapitre, reglages }),
    generer: (chapitre, reglages, selection, options) => http("POST", "/api/generer", { chapitre, reglages, selection, options }),
    suiviGeneration: (tacheId) => http("GET", `/api/generer/${tacheId}`),
    annulerGeneration: (tacheId) => http("POST", `/api/generer/${tacheId}/annuler`),
    chapitres: (recherche, statut) => http("GET", `/api/chapitres?recherche=${encodeURIComponent(recherche || "")}&statut=${encodeURIComponent(statut || "")}`),
    chapitre: (n) => http("GET", `/api/chapitres/${n}`),
    supprimerChapitre: (n) => http("DELETE", `/api/chapitres/${n}`),
    ouvrirDossier: (n) => http("POST", `/api/chapitres/${n}/ouvrir-dossier`),
    majSuivi: (n, numero, champs) => http("PATCH", `/api/chapitres/${n}/suivi/${numero}`, champs),
    calibrage: (epaisseur, kit) => http("POST", "/api/calibrage", { epaisseur, kit }),
    appliquerCalibrage: (bande) => http("POST", "/api/calibrage/appliquer", { bande }),
    testerImprimante: (type, url, cle_api) => http("POST", "/api/imprimante/test", { type, url, cle_api }),
    envoyerImprimante: (chapitre, fichiers, type, url, cle_api, demarrer) =>
      http("POST", "/api/imprimante/envoyer", { chapitre, fichiers, type, url, cle_api, demarrer }),
  };

  /* Liens de téléchargement (identiques en mock et en réel : en mock, ils
   * renvoient une 404, c'est normal). À mettre dans des <a href>. */
  const URLS = {
    fichier: (n, nom) => `${BASE}/api/fichiers/${n}/${encodeURIComponent(nom)}`,
    zip: (n) => `${BASE}/api/chapitres/${n}/zip`,
    fiche: (n) => `${BASE}/api/chapitres/${n}/fiche`,
    exportIni: () => `${BASE}/api/reglages/ini`,
    notice: () => `${BASE}/notice.pdf`,
  };

  /* -------------------------------------------------------------------- */
  /* Données du moteur (copie de braille_plates.py)                         */
  /* -------------------------------------------------------------------- */
  const IMPRIMANTES = [
    ["inconnue", "Imprimante inconnue (petit plateau courant 180 x 180 mm)", 180, 180],
    ["ender3", "Creality Ender 3 / Ender 3 V2 / Ender 3 Pro", 220, 220],
    ["ender3v3", "Creality Ender 3 V3 / V3 SE / V3 KE", 220, 220],
    ["k1", "Creality K1 / K1C", 220, 220],
    ["prusa_mk4", "Prusa MK4 / MK4S / MK3S+", 250, 210],
    ["prusa_mini", "Prusa MINI+", 180, 180],
    ["bambu_a1", "Bambu Lab A1", 256, 256],
    ["bambu_a1mini", "Bambu Lab A1 mini", 180, 180],
    ["bambu_p1s", "Bambu Lab P1S / P1P / X1C", 256, 256],
    ["kobra2", "Anycubic Kobra 2 / Kobra 2 Neo", 220, 220],
    ["neptune4", "Elegoo Neptune 4 / 4 Pro", 225, 225],
    ["perso", "Imprimante personnalisée (saisir le plateau)", null, null],
  ].map(([id, nom, plateau_x, plateau_y]) => ({ id, nom, plateau_x, plateau_y }));

  const MATERIAUX = [
    ["PLA", "190–215 °C", "55–60 °C", "100 %", 1.24, true, "Recommandé : facile à imprimer et rigide."],
    ["PETG", "230–245 °C", "70–85 °C", "30–50 %", 1.27, false, "Plus solide ; des fils sont possibles entre les points."],
    ["ABS", "240–255 °C", "95–110 °C", "0–20 %", 1.04, false, "Imprimante fermée conseillée ; odeurs et risque de déformation."],
    ["ASA", "240–260 °C", "90–105 °C", "0–30 %", 1.07, false, "Semblable à l’ABS, résiste au soleil."],
    ["TPU", "220–235 °C", "40–60 °C", "50 %", 1.21, false, "Déconseillé : trop souple, les points s’écrasent."],
  ].map(([id, temp_buse, temp_plateau, ventilateur, densite, recommande, conseil]) =>
    ({ id, temp_buse, temp_plateau, ventilateur, densite, recommande, conseil }));

  const NORMES = {
    diametre_point: [1.2, 1.9], hauteur_point: [0.4, 1.0], ecart_points: [2.2, 2.7],
    pas_cellule: [5.5, 7.6], pas_ligne: [9.5, 11.5],
  };

  const REGLAGES_ORIGINE = {
    imprimante: "inconnue", plateau_x: 0, plateau_y: 0, diametre_buse: 0.4, debit: 0,
    largeur: 170, hauteur: 170, epaisseur: 3.0, taille_auto: false, marge: 10, marge_plateau: 0,
    entete: 20, pied: 15, encoche: 15, trous_reliure: 0, rayon_coins: 0,
    diametre_point: 1.6, hauteur_point: 0.8, ecart_points: 2.5, pas_cellule: 6.0, pas_ligne: 10.0,
    forme_point: "dome", table_braille: "fr-bfu-comp6.utb",
    materiau: "PLA", minutes_par_plaque: 0, prix_kg_fcfa: 20000, transcription: true,
    application: { nom_imprimante: "", dossier_sortie: "" },
  };

  /* -------------------------------------------------------------------- */
  /* Petits calculs (portage simplifié du moteur, pour un mock réaliste)    */
  /* -------------------------------------------------------------------- */
  const clone = (o) => JSON.parse(JSON.stringify(o));
  const attendre = (ms = LATENCE_MS) => new Promise((r) => setTimeout(r, ms));

  const FB = {};
  "abcdefghijklmnopqrstuvwxyz".split("").forEach((c, i) => (FB[c] = "⠁⠃⠉⠙⠑⠋⠛⠓⠊⠚⠅⠇⠍⠝⠕⠏⠟⠗⠎⠞⠥⠧⠺⠭⠽⠵"[i]));
  Object.assign(FB, { "é": "⠿", "à": "⠷", "è": "⠮", "ù": "⠾", "â": "⠡", "ê": "⠣", "î": "⠩", "ô": "⠹",
    "û": "⠱", "ç": "⠯", "ë": "⠫", "ï": "⠻", "ü": "⠳", "œ": "⠪", ".": "⠲", ",": "⠂", ";": "⠆",
    ":": "⠒", "?": "⠢", "!": "⠖", "'": "⠄", "’": "⠄", "-": "⠤", "(": "⠦", ")": "⠴", "«": "⠶", "»": "⠶", "\"": "⠶", "/": "⠌" });
  const DIG = { 1: "⠡", 2: "⠣", 3: "⠩", 4: "⠹", 5: "⠱", 6: "⠫", 7: "⠻", 8: "⠳", 9: "⠪", 0: "⠼" };

  function versBraille(texte, ignores) {
    return texte.split(/(\s+)/).map((mot) => {
      if (!mot) return "";
      if (/^\s+$/.test(mot)) return "⠀";
      let out = "", num = false;
      for (const ch of mot) {
        if (/[0-9]/.test(ch)) { out += (num ? "" : "⠠") + DIG[ch]; num = true; continue; }
        num = false;
        const b = FB[ch.toLowerCase()];
        if (b) out += (ch !== ch.toLowerCase() ? "⠨" : "") + b;
        else if (ignores) ignores.add(ch);
      }
      return out;
    }).join("");
  }

  function plateau(r) {
    const p = IMPRIMANTES.find((i) => i.id === r.imprimante);
    if (!p) throw new ApiError(400, "IMPRIMANTE_INCONNUE", `Imprimante inconnue : ${r.imprimante}`, "imprimante");
    const x = r.plateau_x || p.plateau_x, y = r.plateau_y || p.plateau_y;
    if (!x || !y) throw new ApiError(400, "PLATEAU_MANQUANT", "Indiquez la largeur et la profondeur du plateau.", "plateau_x");
    return [x, y];
  }

  function cellulesSurLigne(r, W, H, yTop) {
    const rr = r.diametre_point / 2;
    for (let n = 0; ; n++) {
      const x = r.marge + rr + n * r.pas_cellule + r.ecart_points;
      const encocheOk = r.encoche <= 0 || (x + rr) + (yTop + rr) <= W + H - r.encoche - Math.SQRT2;
      if (x + rr > W - r.marge || !encocheOk) return n;
    }
  }

  /* Équivalent de compute_layout : renvoie l'objet « mise_en_page » du contrat. */
  function miseEnPage(r) {
    const [bx, by] = plateau(r);
    const fx = bx - 2 * r.marge_plateau, fy = by - 2 * r.marge_plateau;
    let W = r.largeur, H = r.hauteur;
    if (r.taille_auto) { const m = Math.max(5, r.marge_plateau); W = bx - 2 * m; H = by - 2 * m; }
    const av = [];
    let tourner = false, tient = true, erreur = null;
    if (!(W <= fx && H <= fy)) {
      if (H <= fx && W <= fy) { tourner = true; av.push("La plaque ne tient que tournée de 90° : tournez-la dans le logiciel de découpe."); }
      else {
        tient = false;
        erreur = { code: "PLAQUE_HORS_PLATEAU", champ: "largeur",
          message: `La plaque ${W} × ${H} mm ne tient pas sur le plateau ${bx} × ${by} mm. Réduisez la taille ou cochez « Plus grande plaquette possible ».` };
      }
    }
    const cellH = 2 * r.ecart_points + r.diametre_point;
    const zone = H - 2 * r.marge - r.entete - r.pied;
    const lignes = zone >= cellH ? Math.floor((zone - cellH) / r.pas_ligne) + 1 : 0;
    const bodyTop = H - r.marge - r.entete - r.diametre_point / 2;
    const caracteres = cellulesSurLigne(r, W, H, bodyTop);
    if (tient && (lignes < 1 || caracteres < 1)) {
      erreur = { code: "PLAQUE_TROP_PETITE", champ: "largeur",
        message: `Plaque trop petite : ${caracteres} cellule × ${lignes} ligne. Agrandissez la plaque ou réduisez les marges.` };
    }
    if (caracteres > 0 && caracteres < 15) av.push(`Seulement ${caracteres} caractères par ligne : beaucoup de mots seront coupés.`);
    for (const [k, [lo, hi]] of Object.entries(NORMES)) {
      if (r[k] < lo || r[k] > hi) av.push(`${k} = ${r[k]} mm est hors de la plage usuelle (${lo} à ${hi} mm) : lecture au doigt difficile.`);
    }
    if (r.epaisseur < 1.5) av.push("Épaisseur inférieure à 1,5 mm : la plaque risque de casser.");
    if (r.materiau === "TPU") av.push("Déconseillé : trop souple, les points s’écrasent.");
    return {
      plateau: { x: bx, y: by }, plaque: { largeur: W, hauteur: H, epaisseur: r.epaisseur },
      caracteres_par_ligne: caracteres, lignes_par_plaque: lignes, cellules_par_plaque: caracteres * lignes,
      tient_sur_plateau: tient && !erreur, tourner_90: tourner,
      // marge réelle de chaque côté, plaquette centrée : (plateau − plaque) / 2 (plaque tournée si besoin)
      espace_libre_mm: tient ? Math.max(0, tourner ? Math.min(bx - H, by - W) / 2 : Math.min(bx - W, by - H) / 2) : 0,
      avertissements: av, erreur,
    };
  }

  function grammesParPlaque(r, mep, nPoints) {
    const W = mep.plaque.largeur, H = mep.plaque.hauteur;
    const shell = Math.min(r.epaisseur, 1.6);
    let vol = (W * H - r.encoche ** 2 / 2) * (shell + (r.epaisseur - shell) * 0.15);
    vol += nPoints * Math.PI * (r.diametre_point / 2) ** 2 * r.hauteur_point;
    const dens = (MATERIAUX.find((m) => m.id === r.materiau) || MATERIAUX[0]).densite;
    return { vol, g: vol * dens / 1000 };
  }

  function minutesParPlaque(r, vol) {
    if (r.minutes_par_plaque > 0) return r.minutes_par_plaque;
    const debit = 8 * (r.materiau === "TPU" ? 0.3 : 1);
    return Math.round(vol / debit / 60 * 1.3 + 5);
  }

  /* Sélection « toutes » / « 1-3 » / « 2,5,7 » -> liste de numéros */
  function lireSelection(sel, total) {
    if (sel == null || (typeof sel === "string" && ["", "toutes"].includes(sel.trim().toLowerCase())))
      return Array.from({ length: total }, (_, i) => i + 1);
    const invalide = () => new ApiError(400, "SELECTION_INVALIDE", "Écrivez une plage (1-3) ou une liste (2, 5, 7).", "selection");
    if (typeof sel !== "string") throw invalide();
    const nums = new Set();
    let horsLimites = false;
    for (const part of sel.replace(/;/g, ",").split(",")) {
      const m = part.trim().match(/^(\d+)(?:\s*-\s*(\d+))?$/);
      if (!m) throw invalide();
      const a = +m[1], b = m[2] ? +m[2] : a;
      if (b < a) throw invalide();                       // « 3-1 » n'est pas une plage
      if (a < 1 || a > total || b > total) horsLimites = true;   // « 0 », « 999 » ou « 2-99 » : hors limites
      if (a >= 1) for (let i = a; i <= Math.min(b, total + 1); i++) nums.add(i);
    }
    const liste = [...nums].sort((a, b) => a - b);
    if (horsLimites || liste.some((n) => n > total))
      throw new ApiError(400, "SELECTION_HORS_LIMITES", total > 1
        ? `Le chapitre ne compte que ${total} plaquettes. Saisissez des numéros entre 1 et ${total}.`
        : "Le chapitre ne compte qu’une plaquette. Saisissez le numéro 1.", "selection");
    return liste;
  }

  /* Découpe les blocs en plaques (simplifié : coupe aux mots, sans césure) */
  function decouper(blocs, cols, rows) {
    const lignes = [];
    for (const b of blocs) {
      let cur = [];
      let len = 0;
      for (const mot of b.texte.split(/\s+/).filter(Boolean)) {
        const br = versBraille(mot);
        if (len && len + 1 + br.length > cols) { lignes.push(cur.join(" ")); cur = []; len = 0; }
        cur.push(mot); len += (len ? 1 : 0) + br.length;
      }
      if (cur.length) lignes.push(cur.join(" "));
    }
    const plaques = [];
    for (let i = 0; i < lignes.length; i += rows) plaques.push(lignes.slice(i, i + rows));
    return plaques.length ? plaques : [[]];
  }

  /* Aperçu SVG simplifié : contour, encoche, barre d'orientation, points */
  function svgPlaque(r, mep, lignesBraille) {
    const W = mep.plaque.largeur, H = mep.plaque.hauteur, e = r.encoche, rr = r.diametre_point / 2;
    const s = [`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="100%">`,
      `<polygon points="0,0 ${W - e},0 ${W},${e} ${W},${H} 0,${H}" fill="#f4f1ea" stroke="#333" stroke-width="0.5"/>`,
      `<rect x="${r.marge}" y="4" width="25" height="2" fill="#e8742c"/>`];
    lignesBraille.forEach((ligne, li) => {
      const yTop = r.marge + r.entete + rr + li * r.pas_ligne;
      [...ligne].forEach((ch, ci) => {
        const b = ch.codePointAt(0) - 0x2800;
        for (let bit = 0; bit < 6; bit++) if ((b >> bit) & 1) {
          const x = r.marge + rr + ci * r.pas_cellule + (bit < 3 ? 0 : r.ecart_points);
          const y = yTop + (bit % 3) * r.ecart_points;
          s.push(`<circle cx="${x.toFixed(2)}" cy="${y.toFixed(2)}" r="${rr}" fill="#223"/>`);
        }
      });
    });
    s.push("</svg>");
    return s.join("");
  }

  /* -------------------------------------------------------------------- */
  /* État du faux serveur (en mémoire, perdu au rechargement de la page)    */
  /* -------------------------------------------------------------------- */
  const TEXTE_DEMO = [
    { type: "titre", texte: "Introduction aux sciences" },
    { type: "paragraphe", texte: "La science aide à observer le monde. Elle pose des questions et cherche des réponses par l’expérience." },
    { type: "paragraphe", texte: "Un scientifique observe, propose une hypothèse, puis la vérifie. Le résultat doit pouvoir être refait par d’autres ※." },
    { type: "titre", texte: "Les grandeurs" },
    { type: "paragraphe", texte: "On mesure une longueur en mètres, une masse en kilogrammes et une durée en secondes. En 2026, ces unités sont les mêmes dans le monde entier." },
    { type: "paragraphe", texte: "Pour comparer deux mesures, il faut utiliser la même unité. 1 kilomètre vaut 1000 mètres." },
  ];

  const M = {
    reglages: Object.assign(clone(REGLAGES_ORIGINE), {
      imprimante: "perso", plateau_x: 200, plateau_y: 200, minutes_par_plaque: 270,
      application: { nom_imprimante: "Imprimante de l’école", dossier_sortie: "" },
    }),
    chapitres: {
      "1": { chapitre: "1", titre: "Introduction aux sciences", fichier_source: "exemple_document.pdf", date: "2026-12-11", nb_plaques: 3, blocs: TEXTE_DEMO,
        suivi: [{ imprimee: true, lue: true, duree_reelle_min: 264, remarque: "Points lisibles" }, {}, {}] },
      "2": { chapitre: "2", titre: "Les états de la matière", fichier_source: "etats_matiere.docx", date: "2026-12-08", nb_plaques: 2, blocs: TEXTE_DEMO.slice(0, 3), suivi: [{}, {}] },
      "3": { chapitre: "3", titre: "Le cycle de l’eau", fichier_source: "cycle_eau.pdf", date: "2026-12-02", nb_plaques: 4, blocs: TEXTE_DEMO,
        suivi: [1, 2, 3, 4].map(() => ({ imprimee: true, lue: true, duree_reelle_min: 270, remarque: "" })) },
    },
    taches: {},
  };

  function statut(ch) {
    if (!ch.nb_plaques_generees && ch.nb_plaques_generees !== undefined) return "importe";
    const imp = ch.suivi.filter((s) => s.imprimee).length;
    if (imp === 0) return "genere";
    return imp === ch.suivi.length ? "imprime" : "en_impression";
  }

  function chiffres(ch, r) {
    const mep = miseEnPage(r);
    const { vol, g } = grammesParPlaque(r, mep, 600);
    const min = minutesParPlaque(r, vol), gr = Math.round(g);
    return { mep, min, g: gr, cout: Math.round(gr * r.prix_kg_fcfa / 1000) };
  }

  function resumeChapitre(ch) {
    const c = chiffres(ch, M.reglages);
    return {
      chapitre: ch.chapitre, titre: ch.titre, fichier_source: ch.fichier_source, date: ch.date,
      nb_plaques: ch.nb_plaques, duree_totale_min: c.min * ch.nb_plaques,
      cout_total_fcfa: c.cout * ch.nb_plaques, statut: statut(ch),
      plaques_imprimees: ch.suivi.filter((s) => s.imprimee).length, dossier: `plaques_CH${ch.chapitre}`,
    };
  }

  function fichiersChapitre(ch, numeros, options) {
    const out = [];
    for (const i of numeros) {
      const base = `CH${ch.chapitre}_Plaque_${i}`;
      out.push({ nom: `${base}.stl`, type: "stl", plaque: i, taille_octets: 5800000, url: URLS.fichier(ch.chapitre, `${base}.stl`) });
      if (!options || options.apercu_svg !== false) out.push({ nom: `${base}.svg`, type: "svg", plaque: i, taille_octets: 40000, url: URLS.fichier(ch.chapitre, `${base}.svg`) });
      if (!options || options.transcription !== false) out.push({ nom: `${base}.txt`, type: "txt", plaque: i, taille_octets: 900, url: URLS.fichier(ch.chapitre, `${base}.txt`) });
    }
    for (const [nom, type] of [[`CH${ch.chapitre}_recapitulatif.txt`, "recapitulatif"], [`CH${ch.chapitre}_fiche_impression.md`, "fiche"]])
      out.push({ nom, type, plaque: null, taille_octets: 1500, url: URLS.fichier(ch.chapitre, nom) });
    if (!options || options.zip !== false)
      out.push({ nom: `CH${ch.chapitre}_plaques.zip`, type: "zip", plaque: null, taille_octets: 9000000, url: URLS.zip(ch.chapitre) });
    return out;
  }

  function getChapitre(n) {
    const ch = M.chapitres[String(n)];
    if (!ch) throw new ApiError(404, "CHAPITRE_INTROUVABLE", `Chapitre ${n} introuvable. Importez d’abord le cours.`, "chapitre");
    return ch;
  }

  function verifOuErreur(r) {
    const mep = miseEnPage(r);
    if (mep.erreur) throw new ApiError(422, mep.erreur.code, mep.erreur.message, mep.erreur.champ);
    return mep;
  }

  /* -------------------------------------------------------------------- */
  /* Fausses réponses : mêmes signatures que REEL                          */
  /* -------------------------------------------------------------------- */
  const MOCK = {
    async etat() {
      await attendre();
      const r = M.reglages, [x, y] = plateau(r);
      return {
        version: "1.0", liblouis: true, table_braille: r.table_braille, mode: "Français intégral (CBFU)",
        premier_lancement: Object.keys(M.chapitres).length === 0,
        configuration_active: {
          nom_imprimante: r.application.nom_imprimante || IMPRIMANTES.find((i) => i.id === r.imprimante).nom,
          plateau_x: x, plateau_y: y, materiau: r.materiau,
        },
        dernier_dossier: "plaques_CH1",
      };
    },

    async options() {
      await attendre();
      return { imprimantes: IMPRIMANTES, materiaux: MATERIAUX, normes: NORMES,
        tables_braille: [{ id: "fr-bfu-comp6.utb", nom: "Braille français intégral (CBFU)" }],
        formes_point: ["dome", "cylindre"], formats_acceptes: [".pdf", ".docx", ".txt", ".md"] };
    },

    async getReglages() { await attendre(); return clone(M.reglages); },

    async saveReglages(r) {
      await attendre();
      verifOuErreur(r);
      M.reglages = clone(r);
      return clone(M.reglages);
    },

    async reinitialiserReglages() { await attendre(); M.reglages = clone(REGLAGES_ORIGINE); return clone(M.reglages); },

    async verifierReglages(r) { await attendre(150); return miseEnPage(r); },

    async importerIni(fichierIni) {
      await attendre();
      if (!/\.ini$/i.test(fichierIni.name)) throw new ApiError(400, "FORMAT_NON_PRIS_EN_CHARGE", "Choisissez un fichier de réglages .ini.", "fichier");
      return clone(M.reglages);
    },

    async importer(fichier, chapitre, titre) {
      await attendre(700);
      if (!/^[0-9A-Za-z_-]{1,10}$/.test(chapitre || ""))
        throw new ApiError(400, "CHAPITRE_INVALIDE", "Le numéro de chapitre ne peut contenir que des lettres, des chiffres et des tirets (10 au plus).", "chapitre");
      if (!fichier) throw new ApiError(400, "FICHIER_MANQUANT", "Ajoutez un document à transcrire.", "fichier");
      const ext = (fichier.name.match(/\.[^.]+$/) || [""])[0].toLowerCase();
      if (![".pdf", ".docx", ".txt", ".md"].includes(ext))
        throw new ApiError(415, "FORMAT_NON_PRIS_EN_CHARGE", `Format non pris en charge : ${ext || "(aucun)"} (formats acceptés : .txt, .md, .docx, .pdf)`, "fichier");
      if (/scan/i.test(fichier.name))   // pour tester l'écran E3-x : nommez un fichier « scan.pdf »
        throw new ApiError(422, "PDF_SANS_TEXTE", "Le PDF ne contient pas de texte (document scanné ?)", "fichier");

      let blocs = TEXTE_DEMO;
      if ([".txt", ".md"].includes(ext) && fichier.text) {   // vrai texte pour .txt / .md
        const brut = await fichier.text();
        blocs = brut.split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean).map((p) =>
          p.startsWith("#") ? { type: "titre", texte: p.replace(/^#+\s*/, "") } : { type: "paragraphe", texte: p.replace(/\s+/g, " ") });
        if (!blocs.length) throw new ApiError(422, "FICHIER_VIDE", "Le fichier ne contient aucun texte.", "fichier");
      }
      const ignores = new Set();
      const blocsOut = blocs.map((b) => ({ type: b.type, texte: b.texte, braille: versBraille(b.texte, ignores) }));
      const ch = { chapitre, titre: titre || blocs[0].texte, fichier_source: fichier.name,
        date: new Date().toISOString().slice(0, 10), nb_plaques: 0, nb_plaques_generees: 0, blocs, suivi: [] };
      M.chapitres[chapitre] = ch;
      const nbCar = blocs.reduce((s, b) => s + b.texte.length, 0);
      return {
        chapitre, titre: ch.titre,
        fichier: { nom: fichier.name, format: ext.slice(1), taille_octets: fichier.size || 0, pages: ext === ".pdf" ? 2 : null },
        statistiques: {
          titres: blocs.filter((b) => b.type === "titre").length,
          paragraphes: blocs.filter((b) => b.type === "paragraphe").length,
          caracteres: nbCar, caracteres_utiles: blocs.reduce((s, b) => s + b.texte.replace(/\s/g, "").length, 0),
        },
        blocs: blocsOut,
        caracteres_ignores: [...ignores],
        avertissements: [
          ...(ignores.size ? [`Caractères non traduits (ignorés) : ${[...ignores].join(" ")}`] : []),
          ...(ext === ".pdf" ? ["Les en-têtes, pieds de page et numéros de page répétés ont été retirés."] : []),
        ],
      };
    },

    async simulation(chapitre, reglages, selection) {
      await attendre(500);
      const ch = getChapitre(chapitre);
      const mep = verifOuErreur(reglages);
      const plaques = decouper(ch.blocs, mep.caracteres_par_ligne, mep.lignes_par_plaque);
      const total = plaques.length;
      const nums = lireSelection(selection, total);
      const nbCar = ch.blocs.reduce((s, b) => s + b.texte.length, 0);
      const { vol, g } = grammesParPlaque(reglages, mep, 600);
      const min = minutesParPlaque(reglages, vol);
      const gr = Math.round(g), n = nums.length;
      const ignores = new Set(); ch.blocs.forEach((b) => versBraille(b.texte, ignores));
      return {
        chapitre, titre: ch.titre,
        plaques_total: total, plaques_estimees: Math.max(1, Math.ceil(nbCar / Math.floor(mep.cellules_par_plaque * 0.96))),
        plaques_selectionnees: nums,
        duree_par_plaque_min: min, duree_totale_min: min * n, duree_mesuree: reglages.minutes_par_plaque > 0,
        filament_par_plaque_g: gr, filament_total_g: gr * n,
        cout_par_plaque_fcfa: Math.round(gr * reglages.prix_kg_fcfa / 1000),
        cout_total_fcfa: Math.round(gr * n * reglages.prix_kg_fcfa / 1000),
        prix_kg_fcfa: reglages.prix_kg_fcfa, materiau: reglages.materiau,
        mise_en_page: mep,
        caracteres_ignores: [...ignores].sort(),
        avertissements: [...mep.avertissements, ...(ignores.size
          ? [`${ignores.size} caractère${ignores.size > 1 ? "s" : ""} non traduit${ignores.size > 1 ? "s" : ""} : ${[...ignores].sort().join(" ")}`] : [])],
      };
    },

    async apercu(chapitre, reglages) {
      await attendre(600);
      const ch = getChapitre(chapitre);
      const mep = verifOuErreur(reglages);
      const plaques = decouper(ch.blocs, mep.caracteres_par_ligne, mep.lignes_par_plaque);
      const n = plaques.length;
      return {
        chapitre, titre: ch.titre, plaques_total: n, mise_en_page: mep,
        plaques: plaques.map((lignes, i) => {
          const lb = lignes.map((t) => versBraille(t));
          return {
            numero: i + 1,
            entete: { texte: `CH ${chapitre} - PLAQUE ${i + 1} / ${n}`, braille: versBraille(`CH ${chapitre} - PLAQUE ${i + 1} / ${n}`), titre: ch.titre, titre_braille: versBraille(ch.titre) },
            lignes: lignes.map((t, k) => ({ texte: t, braille: lb[k] })),
            suite_precedente: i > 0,
            suite_suivante: i < n - 1,
            nb_points: lb.join("").split("").reduce((s, c) => s + ((c.codePointAt(0) - 0x2800).toString(2).split("1").length - 1), 0),
            svg: svgPlaque(reglages, mep, lb),
          };
        }),
      };
    },

    async generer(chapitre, reglages, selection, options) {
      await attendre();
      if (Object.values(M.taches).some((t) => !t.annule && t.pas < t.nums.length))
        throw new ApiError(409, "GENERATION_EN_COURS", "Une génération est déjà en cours. Attendez la fin ou annulez-la.", null);
      const ch = getChapitre(chapitre);
      const mep = verifOuErreur(reglages);
      const total = decouper(ch.blocs, mep.caracteres_par_ligne, mep.lignes_par_plaque).length;
      const nums = lireSelection(selection, total);
      const id = "t" + Math.random().toString(36).slice(2, 8);
      M.taches[id] = { id, chapitre, nums, total, pas: 0, annule: false, options: options || {} };
      return { tache_id: id, plaques_a_generer: nums.length, dossier: `plaques_CH${chapitre}` };
    },

    async suiviGeneration(tacheId) {
      await attendre(150);
      const t = M.taches[tacheId];
      if (!t) throw new ApiError(404, "TACHE_INTROUVABLE", "Génération introuvable.", null);
      const ch = getChapitre(t.chapitre);
      if (!t.annule && t.pas < t.nums.length) t.pas += 1;   // une plaque de plus à chaque appel
      const fini = t.pas >= t.nums.length;
      const rep = {
        tache_id: t.id, chapitre: t.chapitre,
        etat: t.annule ? "annule" : fini ? "termine" : "en_cours",
        plaque_courante: Math.min(t.pas + 1, t.nums.length), plaques_a_generer: t.nums.length,
        progression: Math.round(100 * t.pas / t.nums.length),
        plaques: t.nums.map((num, i) => ({
          numero: num, fichier: `CH${t.chapitre}_Plaque_${num}.stl`,
          etat: i < t.pas ? "termine" : i === t.pas && !t.annule ? "en_cours" : "en_attente",
          nb_points: i < t.pas ? 284 + 17 * i : null,
        })),
        dossier: `plaques_CH${t.chapitre}`, fichiers: [], erreur: null,
      };
      if (fini && !t.annule) {
        rep.fichiers = fichiersChapitre(ch, t.nums, t.options);
        ch.nb_plaques = t.total; ch.nb_plaques_generees = t.nums.length;
        if (ch.suivi.length !== t.total) ch.suivi = Array.from({ length: t.total }, () => ({}));
      }
      return rep;
    },

    async annulerGeneration(tacheId) {
      await attendre();
      const t = M.taches[tacheId];
      if (!t) throw new ApiError(404, "TACHE_INTROUVABLE", "Génération introuvable.", null);
      if (t.annule) return { tache_id: tacheId, etat: "annule", message: "Génération annulée. Aucun fichier partiel n’a été conservé." };
      if (t.pas >= t.nums.length)
        return { tache_id: tacheId, etat: "termine", message: "La génération est déjà terminée : rien n’a été annulé." };
      t.annule = true;
      return { tache_id: tacheId, etat: "annule", message: "Génération annulée. Aucun fichier partiel n’a été conservé." };
    },

    async chapitres(recherche, statutFiltre) {
      await attendre();
      const q = (recherche || "").toLowerCase();
      const liste = Object.values(M.chapitres).filter((c) => c.nb_plaques > 0).map(resumeChapitre)
        .filter((c) => !q || c.titre.toLowerCase().includes(q) || c.chapitre.toLowerCase().includes(q))
        .filter((c) => !statutFiltre || c.statut === statutFiltre)
        .sort((a, b) => b.date.localeCompare(a.date));
      return { total: liste.length, chapitres: liste };
    },

    async chapitre(n) {
      await attendre();
      const ch = getChapitre(n);
      const c = chiffres(ch, M.reglages);
      const r = M.reglages;
      const mat = MATERIAUX.find((m) => m.id === r.materiau);
      return {
        ...resumeChapitre(ch),
        reglages: clone(r),
        impression: { nom_imprimante: r.application.nom_imprimante, plateau_x: c.mep.plateau.x, plateau_y: c.mep.plateau.y,
          materiau: r.materiau, temp_buse: mat.temp_buse, temp_plateau: mat.temp_plateau,
          hauteur_couche: "0,12 mm (calibrage : 0,10 mm)", remplissage: "15–20 %",
          filament_total_g: c.g * ch.nb_plaques },
        plaques: ch.suivi.map((s, i) => ({
          numero: i + 1, fichier: `CH${ch.chapitre}_Plaque_${i + 1}.stl`, url: URLS.fichier(ch.chapitre, `CH${ch.chapitre}_Plaque_${i + 1}.stl`),
          duree_estimee_min: c.min, filament_g: c.g, cout_fcfa: c.cout,
          imprimee: !!s.imprimee, lue: !!s.lue, duree_reelle_min: s.duree_reelle_min || null, remarque: s.remarque || "",
        })),
        fichiers: fichiersChapitre(ch, ch.suivi.map((_, i) => i + 1)),
      };
    },

    async supprimerChapitre(n) {
      await attendre(); getChapitre(n);
      if (Object.values(M.taches).some((t) => t.chapitre === String(n) && !t.annule && t.pas < t.nums.length))
        throw new ApiError(409, "GENERATION_EN_COURS", "Une génération est déjà en cours. Attendez la fin ou annulez-la.", null);
      delete M.chapitres[String(n)];
      return { ok: true, message: `Chapitre ${n} et ses fichiers supprimés.` };
    },

    async ouvrirDossier(n) { await attendre(); getChapitre(n); return { ok: true, dossier: `plaques_CH${n}` }; },

    async majSuivi(n, numero, champs) {
      await attendre(150);
      const ch = getChapitre(n);
      const s = ch.suivi[numero - 1];
      if (!s) throw new ApiError(404, "PLAQUE_INTROUVABLE", `La plaque ${numero} n’existe pas.`, "numero");
      Object.assign(s, champs);
      return (await MOCK.chapitre(n)).plaques[numero - 1];
    },

    async calibrage(epaisseur, kit) {
      await attendre(800);
      const f = (nom) => ({ nom, type: "stl", url: `${BASE}/api/fichiers/calibrage/${nom}` });
      return {
        dimensions: { largeur: 90, hauteur: 50, epaisseur: epaisseur || 3 },
        duree_estimee_min: 61, hauteur_couche: "0,10 mm", premiere_couche: "0,20 mm",
        bandes: [
          { bande: 1, nom: "Points fins", diametre_point: 1.4, hauteur_point: 0.6 },
          { bande: 2, nom: "Standard", diametre_point: 1.6, hauteur_point: 0.8 },
          { bande: 3, nom: "Points larges", diametre_point: 1.8, hauteur_point: 0.9 },
        ],
        fichiers: [f("CALIBRAGE.stl"), { nom: "CALIBRAGE.svg", type: "svg", url: `${BASE}/api/fichiers/calibrage/CALIBRAGE.svg` },
          ],                                               // « kit » : sans effet pour l'instant (voir contrat § 4.23)
        consigne: "Touchez les 3 bandes et choisissez la plus lisible.",
      };
    },

    async appliquerCalibrage(bande) {
      await attendre();
      const v = { 1: [1.4, 0.6], 2: [1.6, 0.8], 3: [1.8, 0.9] }[bande];
      if (!v) throw new ApiError(400, "BANDE_INVALIDE", "Choisissez la bande 1, 2 ou 3.", "bande");
      M.reglages.diametre_point = v[0]; M.reglages.hauteur_point = v[1];
      return clone(M.reglages);
    },

    async testerImprimante(type, url) {
      await attendre(900);
      if (!/^https?:\/\/.+/.test(url || ""))
        throw new ApiError(400, "ADRESSE_INVALIDE", "Indiquez une adresse comme http://192.168.1.50 ou http://octopi.local", "url");
      if (/cle/.test(url))   // pour tester la clé refusée : mettez « cle » dans l'adresse
        throw new ApiError(502, "CLE_API_REFUSEE", "La clé API est refusée par l’imprimante. Vérifiez-la dans les réglages d’OctoPrint.", "cle_api");
      if (/erreur|0\.0\.0\.0/.test(url))   // pour tester l'état d'erreur : mettez « erreur » dans l'adresse
        throw new ApiError(502, "IMPRIMANTE_INACCESSIBLE", `Imprimante inaccessible sur ${url}. Vérifiez qu’elle est allumée et sur le même réseau.`, "url");
      return { statut: "en_ligne", type: type || "octoprint", version: "1.10.2", message: "Connexion réussie. L’imprimante répond sur le réseau local." };
    },

    async envoyerImprimante(chapitre, fichiers, type, url, cle_api, demarrer) {
      await attendre(1200);
      getChapitre(chapitre);
      if (!fichiers || !fichiers.length) throw new ApiError(400, "AUCUN_FICHIER", "Choisissez au moins une plaquette à envoyer.", "fichiers");
      if (!/^https?:\/\/.+/.test(url || ""))
        throw new ApiError(400, "ADRESSE_INVALIDE", "Indiquez une adresse comme http://192.168.1.50 ou http://octopi.local", "url");
      if (/cle/.test(url))
        throw new ApiError(502, "CLE_API_REFUSEE", "La clé API est refusée par l’imprimante. Vérifiez-la dans les réglages d’OctoPrint.", "cle_api");
      if (/occupee/.test(url))   // pour tester « déjà en train d'imprimer » : mettez « occupee » dans l'adresse
        throw new ApiError(409, "IMPRIMANTE_OCCUPEE", "L’imprimante est déjà en train d’imprimer.", null);
      if (/erreur|0\.0\.0\.0/.test(url))
        throw new ApiError(502, "IMPRIMANTE_INACCESSIBLE", `Imprimante inaccessible sur ${url}. Vérifiez qu’elle est allumée et sur le même réseau.`, "url");
      return {
        statut: "envoye",
        envois: fichiers.map((nom) => ({ fichier: nom, gcode: nom.replace(/\.stl$/, ".gcode"), etat: "envoye" })),
        message: `${fichiers.length} fichier(s) envoyé(s) sur ${url}` +
          (demarrer ? (fichiers.length > 1 ? ", impression de la première plaquette démarrée." : ", impression démarrée.") : " (file d’attente)."),
      };
    },
  };

  /* -------------------------------------------------------------------- */
  /* Aides d'affichage communes                                            */
  /* -------------------------------------------------------------------- */
  const FORMAT = {
    duree(min) {            // 810 -> « 13 h 30 » ; 61 -> « 1 h 01 » ; 45 -> « 45 min »
      if (min == null) return "—";
      const h = Math.floor(min / 60), m = Math.round(min % 60);
      return h ? `${h} h ${String(m).padStart(2, "0")}` : `${m} min`;
    },
    fcfa(n) { return `${Math.round(n).toLocaleString("fr-FR").replace(/ | /g, " ")} FCFA`; },
    date(iso) { return new Date(iso + "T12:00:00").toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" }); },
    statut(s) { return { importe: "Importé", genere: "Généré", en_impression: "En impression", imprime: "Imprimé" }[s] || s; },
    taille(o) { return o > 1e6 ? `${(o / 1e6).toFixed(1).replace(".", ",")} Mo` : `${Math.round(o / 1e3)} Ko`; },
  };

  window.ApiError = ApiError;
  window.API = Object.assign({}, USE_MOCK ? MOCK : REEL, { urls: URLS, format: FORMAT, mock: USE_MOCK });
})();
