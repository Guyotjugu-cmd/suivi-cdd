// Les écrans : chaque fonction rend du HTML à partir de S et D. Tout texte de la base passe par h().
import { h, ic, NM, som, eur, eur2, heu, signe, pct, nb, pl, aujourdhui, ecart, jour, moisDe, derniersMois, finDe } from './outils.js';
import { S, D, G, Gmaj } from './etat.js';
import { CHAMPS } from './donnees.js';

export const CATS = { bulletin: ['Bulletins', 'payments'], contrat: ['Contrats et DPAE', 'badge'], facture: ['Factures', 'receipt_long'] };
export const QUOI = { contrat: 'Contrat de travail à préparer', facture: 'Facture ou ticket', autre: 'Autre document' };
const CTYPE = ['CDD', 'CDD saisonnier', 'CDI', 'Apprentissage', 'Autre'];
const DUREES = [1, 2, 3, 4, 5, 6, 9, 12];
const FIXES = { forme_juridique: 'Forme juridique', siret: 'SIRET' };
const PARTS = ['Net versé', 'Part salariale', 'Part patronale'];
const annee = () => +aujourdhui().slice(0, 4);

// ---- briques
export const tete = (t, b) => `<div class="tete"><img src="embleme.png" alt=""><b>${h(t)}</b>${b}</div>`;
const entete = (t, s) => `<div class="entete"><h1>${h(t)}</h1><span>${h(s)}</span></div>`;
const carteVide = t => `<section class="carte"><p class="vide">${t}</p></section>`;
const barre = (t, v, max, p, fin) => `<div class="ba ${fin || ''}"><p><span>${t}</span><b>${v}</b></p><div><i class="${p || ''}" style="width:${Math.min(100, Math.max(0, max || 0))}%"></i></div></div>`;
const tri = (l, max) => `<div class="tri">${l.map((x, i) => `<i class="c${i + 1}" style="width:${max ? x / max * 100 : 0}%"></i>`).join('')}</div>`;
const legende = l => `<div class="leg">${l.map((n, i) => `<span><i class="c${i + 1}"></i>${n}</span>`).join('')}</div>`;
const alerte = (i, x) => `<div class="av">${ic(i)}<p>${x}</p></div>`;
const erreur = () => S.err ? `<p role="alert" class="err">${h(S.err)}</p>` : '';
const cellules = (cols, l) => l.map((x, i) => i ? `<td data-l="${cols[i]}">${x}</td>` : `<td>${x}</td>`).join('');
const tableau = (cols, lignes, pied) => `<table class="tb"><thead><tr>${cols.map(x => `<th>${x}</th>`).join('')}</tr></thead><tbody>${lignes.map(l => `<tr>${cellules(cols, l)}</tr>`).join('')}</tbody><tfoot><tr>${cellules(cols, pied)}</tr></tfoot></table>`;
const graduations = (top, f) => [1, .5].map(x => `<span style="bottom:${x * 100}%"><em>${f(top * x)}</em></span>`).join('');
const plafond = (max, pas) => Math.max(pas, Math.ceil(max / pas) * pas);
const pasDe = max => 10 ** Math.floor(Math.log10(Math.max(max, 10))) / 2;

// ---- calculs
const visibles = e => e.docs.filter(d => e.voit[d.cat]);
const recent = d => ecart(aujourdhui(), d.le.slice(0, 10)) <= 30;
const enAttente = e => e.dem.filter(d => d.etat === 'attente');
const attH = (e, s, m) => enAttente(e).find(d => d.genre === 'heures' && d.salarie_id === s.id && d.m === m);
/** Le contrat en cours, sinon le prochain, sinon le dernier. */
export const contratDe = s => { const a = aujourdhui(); return s.ct.filter(c => c.debut <= a && (!c.fin || c.fin >= a)).at(-1) || s.ct.find(c => c.debut > a) || s.ct.at(-1); };
const resteJours = c => c?.fin ? ecart(c.fin, aujourdhui()) : null;
const finProche = s => { const j = resteJours(contratDe(s)); return j !== null && j >= 0 && j <= 45 ? j : null; };
const cle = (a, m) => `${a}-${String(m + 1).padStart(2, '0')}`;
const heuresDe = (s, a) => NM.map((_, m) => { const x = s.h[cle(a, m)]; return x ? x[0] * x[1] : 0; });
const temps = x => x ? `${nb(x[0])} jours à ${nb(x[1])} h, soit ${nb(Math.round(x[0] * x[1] * 100) / 100)} h` : 'Pas encore de jours';
const ansCA = e => Object.keys(e.ca).map(Number).filter(a => e.ca[a].ht.some(x => x !== null)).sort();
const ansCO = e => [...new Set(e.sal.flatMap(s => Object.keys(s.co).map(Number)))].sort();
/** Par salarié : { s, p: [net, part ouvrière, part patronale], h: heures } pour une année ou un mois (0 à 11). */
const couts = (e, a, per) => e.sal.map(s => {
  const garde = (_, m) => per === 'an' || m === per, l = (s.co[a] || []).filter(garde);
  return { s, p: [0, 1, 2].map(i => som(l.map(x => x?.[i]))), h: som(heuresDe(s, a).filter(garde)) };
});
const totalCout = l => som(l.flatMap(x => x.p));
const coutAn = (e, a) => ansCO(e).includes(a) ? totalCout(couts(e, a, 'an')) : null;
const achatsAn = (e, a) => e.ca[a].ach.some(x => x !== null) ? som(e.ca[a].ach) : null;
/** Une année en cours ne se compare pas à une année entière. */
const finieCA = (e, a) => e.ca[a].ht.every(x => x !== null);
const finieCO = (e, a) => a < annee() || e.sal.some(s => s.co[a]?.[11]);
/** Total des mêmes mois l'année d'avant. */
const memesMois = (v, av) => som(av.filter((_, m) => v[m] !== null));
const moyenne = l => signe(Math.round((Math.pow(l.at(-1) / l[0], 1 / (l.length - 1)) - 1) * 100));
const sens = l => l.length < 2 ? 0 : l.every((x, i) => !i || x > l[i - 1]) ? 1 : l.every((x, i) => !i || x < l[i - 1]) ? -1 : 0;
const icone = n => n > 0 ? 'trending_up' : n < 0 ? 'trending_down' : 'trending_flat';
const couleur = (i, n) => 'c' + Math.min(3, n - i);

// ---- connexion
const cadre = x => `<section class="cx"><img src="embleme.png" alt=""><h1>ROTTA</h1><div class="t"></div>${x}</section>`;
export const connexion = v => {
  const code = `<label class="f">Code à 6 chiffres<input id="code" name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="7" required></label>${erreur()}<button class="bt or">Valider le code</button></form><button class="bt lien" style="margin-top:6px" data-a="sortir">Retour</button>`;
  if (v.etape === 'ferme') return cadre(`<h2>Accès fermé</h2><p style="margin-top:8px">Cet accès n'est pas ouvert pour le moment. Contactez ${h(G)}.</p><button class="bt" data-a="sortir">Se déconnecter</button>`);
  if (v.etape === 'attente') return cadre('<p role="status">Un instant…</p>');
  if (v.etape === 'panne') return cadre(`<h2>Pas de connexion</h2><p style="margin-top:8px">La base ne répond pas. Vérifiez votre réseau.</p><button class="bt or" data-a="reprendre">Réessayer</button><button class="bt lien" style="margin-top:6px" data-a="sortir">Se déconnecter</button>`);
  if (v.etape === 'code') return cadre(`<p>Ouvrez votre app de codes (Mots de passe sur iPhone) et recopiez le code de ROTTA.</p><form data-f="code">${code}`);
  if (v.etape === 'inscrire') return cadre(`<h2>Protéger votre accès</h2><p style="margin-top:8px">À faire une seule fois. Un code à 6 chiffres sera demandé en plus du mot de passe.</p>
  <div class="etape"><b>1. Ajoutez ROTTA dans l'app Mots de passe</b><a class="bt" href="${h(v.uri)}" target="_blank" rel="noopener">${ic('key')}Ouvrir l'app</a>
  <details style="margin-top:8px"><summary>Le bouton ne marche pas ?</summary><p>Dans l'app Mots de passe, touchez Codes, puis +, et collez cette clé :</p><p class="cle-secrete" style="margin-top:8px">${h(v.secret)}</p><button type="button" class="bt" data-a="copier">${ic('content_copy')}Copier la clé</button><p style="margin-top:14px">Ou scannez ce code avec un autre appareil :</p><img class="qr" src="${h(v.qr)}" alt="Code à scanner"></details></div>
  <form class="etape" data-f="inscrire"><b>2. Recopiez le code affiché</b>${code}`);
  return cadre(`<p>Votre espace client</p><form data-f="login"><label class="f">Adresse e-mail<input id="mail" name="mail" type="email" autocomplete="username" autocapitalize="none" value="${h(v.mail || '')}" required></label>
  <label class="f">Mot de passe<input id="secret" name="secret" type="password" autocomplete="current-password" required></label>${erreur()}<button class="bt or">Se connecter</button></form>
  <p class="sur" style="margin-top:14px">Mot de passe oublié ? Contactez ${h(G)}.</p>`);
};

// ---- documents
const rangDoc = (d, titre = d.qui || d.nom, sous = d.qui ? d.nom : `Ajouté le ${jour(d.le)}`) => `<li><button class="rang" data-a="doc" data-v="${d.id}">${ic(CATS[d.cat][1])}<span><b>${h(titre)}</b><small>${h(sous)}</small></span>${recent(d) ? '<span class="neuf">Nouveau</span>' : ic('chevron_right')}</button></li>`;
const periode = d => d.fin ? `du ${jour(d.debut)} au ${jour(d.fin)}` : `à partir du ${jour(d.debut)}`;
export const nomFichier = f => f.replace(/^\d+-/, '');
const joints = d => d.fichiers.length ? `<div class="jt" style="margin-top:10px">${d.fichiers.map((f, i) => `<button class="bt" data-a="joint" data-v="${d.id} ${i}">${ic('attach_file')}<span style="overflow-wrap:anywhere">${h(nomFichier(f))}</span></button>`).join('')}</div>` : '';
const ETAT = { attente: ['Envoyé', ''], ok: ['Traité', 'v'], refus: ['Refusé', 'r'] };
const envoyes = e => {
  const l = e.dem.filter(d => d.genre === 'envoi').reverse();
  return l.length ? `<section class="carte"><h2>Envoyés à ${h(G)}</h2><ul class="liste">${l.map(d => `<li><div class="rang">${ic(d.quoi === 'contrat' ? 'contract' : 'upload_file')}<span><b>${h(d.quoi === 'contrat' ? d.salarie : d.fichiers.map(nomFichier).join(', '))}</b><small>${d.quoi === 'contrat' ? `${h(d.ctype)}, ${h(d.poste)}, ${periode(d)}` : QUOI[d.quoi]}</small></span><span class="neuf ${ETAT[d.etat][1]}">${ETAT[d.etat][0]}</span></div></li>`).join('')}</ul></section>` : '';
};
const options = (l, v) => l.map(([a, n]) => `<option value="${h(a)}" ${String(a) === String(v) ? 'selected' : ''}>${h(n)}</option>`).join('');
const champFichier = (texte, plusieurs) => `<label class="fic">${ic('attach_file')}<span>${S.fichiers.length ? h(S.fichiers.map(f => f.name).join(', ')) : texte}</span><input type="file" id="fichier" ${plusieurs ? 'multiple' : ''} accept=".pdf,image/*" aria-label="Joindre un document"></label>`;
const formEnvoi = (e, haut) => {
  const b = S.brouillon || {}, q = b.quoi || 'contrat', t = b.ctype || 'CDD', du = b.duree || '1', cdi = t === 'CDI', fin = cdi ? '' : du === 'date' ? b.fin || '' : finDe(b.debut || '', +du);
  const ch = (id, n, plus = '', max = 120) => `<label class="f">${n}<input id="${id}" name="${id}" maxlength="${max}" value="${h(b[id])}" ${plus}></label>`;
  return haut + entete(`Envoyer à ${G}`, '') + `<form class="carte" data-f="envoi"><label class="f" style="margin-top:0">Que voulez-vous envoyer ?<select id="quoi" name="quoi">${options(Object.entries(QUOI), q)}</select></label>
  ${q === 'contrat' ? `${ch('salarie', 'Prénom et nom du salarié', 'list="noms" autocomplete="off"')}<datalist id="noms">${e.sal.map(x => `<option value="${h(x.nom)}">`).join('')}</datalist>
  <label class="f">Type de contrat<select id="ctype" name="ctype">${options(CTYPE.map(x => [x, x]), t)}</select></label>
  ${ch('debut', 'Date de début', 'type="date"')}
  ${cdi ? '' : `<label class="f">Période<select id="duree" name="duree">${options([...DUREES.map(n => [n, n + ' mois']), ['date', 'Autre : choisir la date de fin']], du)}</select></label>${du === 'date' ? ch('fin', 'Date de fin', 'type="date"') : ''}<p id="jusque" style="margin-top:8px" ${fin ? '' : 'hidden'}>${fin ? `Jusqu'au ${jour(fin)}.` : ''}</p>`}
  ${ch('poste', 'Nom du poste de travail', 'placeholder="Ouvrier agricole"')}${ch('lieu', 'Lieu de travail', 'placeholder="Adresse ou commune"', 200)}` : ''}
  <label class="f">Message pour ${h(G)} (facultatif)<textarea id="note2" name="note2" rows="2" maxlength="500">${h(b.note2)}</textarea></label>
  ${champFichier(q === 'contrat' ? 'Joindre un document (facultatif)' : 'Choisir une photo ou un PDF', true)}
  ${erreur()}<div class="bts"><button class="bt or">Envoyer à ${h(G)}</button><button type="button" class="bt" data-a="envoi" data-v="">Annuler</button></div></form>`;
};

// ---- salariés
const fiche = (e, s, haut) => {
  const c = contratDe(s), j = finProche(s), a = [annee(), annee() - 1].find(x => som(heuresDe(s, x))) || annee(), hm = heuresDe(s, a), m = S.mh ?? Math.max(0, hm.findLastIndex(x => x)), top = Math.max(200, ...hm);
  const ac = Object.keys(s.co).map(Number).sort().at(-1), co = ac ? [0, 1, 2].map(i => som(s.co[ac].map(x => x?.[i]))) : [], d = attH(e, s, S.mois), docs = visibles(e).filter(x => x.qui === s.nom);
  return haut + `<div>${S.retour ? `<button class="bt lien" data-a="page" data-v="chif">${ic('arrow_back')}Coût salariat</button>` : `<button class="bt lien" data-a="vu" data-v="">${ic('arrow_back')}Tous les salariés</button>`}</div>` + entete(s.nom, c?.poste || '')
  + `<div class="duo"><section class="carte"><h2>Contrat</h2>${c ? `${j !== null ? alerte('event', `<b>${j ? `Fin dans ${pl(j, 'jour')}.` : "Fin aujourd'hui."}</b> Prolongation ou départ : prévenez ${h(G)}.`) : ''}<dl class="champs" style="display:block;margin-top:6px">${[['Type', c.type], ['Début', jour(c.debut)], ['Fin', c.fin ? jour(c.fin) : 'Sans date de fin'], ['Poste', c.poste || '–'], ['Lieu de travail', c.lieu || '–']].map(([x, y]) => `<div><dt>${x}</dt><dd>${h(y)}</dd></div>`).join('')}</dl>` : '<p class="vide">Le contrat n\'est pas encore renseigné.</p>'}<div class="bts"><button class="bt" data-a="contrat" data-v="${s.id}">${c?.fin ? 'Demander une prolongation' : 'Demander un contrat'}</button></div></section>
  <section class="carte"><h2>Heures en ${a}</h2><p class="eu">${heu(som(hm))}</p><p class="lu" aria-live="polite" style="min-height:0"><b>${NM[m]} : ${hm[m] ? heu(hm[m]) : "pas d'heures"}</b></p>
  <div class="gr" style="height:150px">${graduations(top, x => `${Math.round(x)} h`)}${hm.map((x, i) => `<button data-a="mh" data-v="${i}" aria-pressed="${i === m}" aria-label="${NM[i]} : ${heu(x)}"><i style="height:${x / top * 100}%"></i><small aria-hidden="true">${NM[i][0]}</small></button>`).join('')}</div>
  <div style="margin-top:42px"><p>${moisDe(S.mois)} : ${temps(s.h[S.mois]).replace('Pas', 'pas')}</p>${d ? `<p class="att">En attente de ${h(G)} : ${temps(d.apres)}</p>` : ''}</div><div class="bts"><button class="bt or" data-a="cible" data-v="${s.id}">${ic('edit')}Modifier ses heures</button></div></section></div>
  ${som(co) && e.voit.couts ? `<section class="carte"><h2>Coût en ${ac}</h2><p class="eu">${eur(som(co))}</p><div class="ba">${tri(co, som(co))}</div><div class="cle" style="margin-top:14px">${PARTS.map((t, i) => `<div><p><i class="c${i + 1}" style="display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px"></i>${t}</p><b>${eur(co[i])}</b></div>`).join('')}</div></section>` : ''}
  <section class="carte"><h2>Ses documents</h2>${docs.length ? `<ul class="liste">${docs.map(x => rangDoc(x, x.nom, CATS[x.cat][0])).join('')}</ul>` : '<p class="vide">Aucun document partagé pour ce salarié.</p>'}</section>`;
};
const salaries = (e, haut) => {
  if (S.cible === '+') return haut + entete('Ajouter un salarié', '') + `<form class="carte" data-f="ajout"><p>${h(Gmaj)} vérifie avant de l'ajouter.</p><label class="f">Prénom et nom<input id="nom" name="nom" maxlength="120" value="${h(S.brouillon?.nom)}"></label>${erreur()}<div class="bts"><button class="bt or">Envoyer à ${h(G)}</button><button type="button" class="bt" data-a="cible" data-v="">Annuler</button></div></form>`;
  const c = e.sal.find(x => x.id === S.cible), vu = e.sal.find(x => x.id === S.vu);
  if (c) {
    const v = attH(e, c, S.mois)?.apres || c.h[S.mois] || ['', ''];
    return haut + entete(c.nom, moisDe(S.mois)) + `<form class="carte" data-f="heures"><p>${h(Gmaj)} vérifie avant d'enregistrer.</p><label class="f">Jours travaillés<input id="jours" name="jours" inputmode="decimal" value="${h(S.brouillon?.jours ?? nb(v[0]))}"></label><label class="f">Heures par jour<input id="hj" name="hj" inputmode="decimal" value="${h(S.brouillon?.hj ?? nb(v[1]))}"></label>${erreur()}<div class="bts"><button class="bt or">Envoyer à ${h(G)}</button><button type="button" class="bt" data-a="cible" data-v="">Annuler</button></div></form>`;
  }
  if (vu) return fiche(e, vu, haut);
  const ligne = s => {
    const d = attH(e, s, S.mois), j = finProche(s);
    return `<li><button class="rang" data-a="vu" data-v="${s.id}">${ic('person')}<span><b>${h(s.nom)}</b><small>${temps(s.h[S.mois])}</small>${j !== null ? `<small style="display:block">Contrat jusqu'au ${jour(contratDe(s).fin)}</small>` : ''}${d ? `<span class="att">En attente de ${h(G)} : ${temps(d.apres)}</span>` : ''}</span>${ic('chevron_right')}</button></li>`;
  };
  const nouveaux = enAttente(e).filter(d => d.genre === 'salarie').map(d => `<li><div class="rang">${ic('person_add')}<span><b>${h(d.apres)}</b><span class="att">Ajout en attente de ${h(G)}</span></span></div></li>`).join('');
  return haut + entete('Salariés', moisDe(S.mois)) + `<section class="carte"><div class="filtres">${derniersMois().map(m => `<button data-a="mois" data-v="${m}" aria-pressed="${S.mois === m}">${moisDe(m)}</button>`).join('')}</div><ul class="liste">${e.sal.map(ligne).join('')}${nouveaux}</ul>${e.sal.length || nouveaux ? '' : '<p class="vide">Aucun salarié pour le moment.</p>'}<div class="bts"><button class="bt or" data-a="cible" data-v="+">${ic('person_add')}Ajouter un salarié</button></div></section>`;
};

// ---- chiffres
const deux = e => e.voit.chiffres && e.voit.couts ? `<div class="deux" role="group" aria-label="Page des chiffres">${[['ca', "Chiffre d'affaires"], ['co', 'Coût salariat']].map(([v, t]) => `<button data-a="vc" data-v="${v}" aria-pressed="${S.vc === v}">${t}</button>`).join('')}</div>` : '';
const choixAnnee = (l, a) => `<div class="filtres" style="margin:0">${[...(l.length > 1 ? ['tout'] : []), ...l.toReversed()].map(x => `<button data-a="an" data-v="${x}" aria-pressed="${x === a}">${x === 'tout' ? 'Toutes' : x}</button>`).join('')}</div>`;
const lienAn = a => `<button data-a="an" data-v="${a}">${a}</button>`;
const bilan = (l, enCours) => `<section class="carte"><h2>L'évolution en bref</h2>${l.filter(Boolean).map(([n, x]) => alerte(icone(n), x).replace('class="i"', 'class="i" style="color:var(--nuit)"')).join('')}${enCours ? `<p class="sur" style="margin-top:12px">${enCours} n'est pas terminée : elle ne compte pas dans l'évolution.</p>` : ''}</section>`;
const evolution = (l, finies) => l.map((x, i) => i && finies[i] && finies[i - 1] ? pct(x, l[i - 1]) : i && !finies[i] ? 'en cours' : '–');
const tendance = (e, ANS) => `Toutes les années, ${ANS[0]} à ${ANS.at(-1)}`;

const toutCA = (e, ANS, haut) => {
  const v = ANS.map(a => som(e.ca[a].ht)), ach = ANS.map(a => achatsAn(e, a)), avecCout = e.voit.couts, sal = ANS.map(a => coutAn(e, a));
  const reste = v.map((x, i) => ach[i] === null || sal[i] === null ? null : x - ach[i] - sal[i]), part = reste.map((x, i) => x === null || !v[i] ? null : Math.round(x / v[i] * 100));
  const finies = ANS.map(a => finieCA(e, a)), evo = evolution(v, finies), f = ANS.map((_, i) => i).filter(i => finies[i]), vf = f.map(i => v[i]), n = sens(vf), A = i => ANS[f.at(i)];
  const r = f.filter(i => reste[i] !== null && part[i] !== null), cumul = l => l.some(x => x === null) ? null : som(l);
  const TR = ['janvier à mars', 'avril à juin', 'juillet à septembre', 'octobre à décembre'], QA = ANS.slice(-3), q = QA.map(a => [0, 1, 2, 3].map(t => som(e.ca[a].ht.slice(t * 3, t * 3 + 3))));
  const tous = f.map(i => [0, 1, 2, 3].map(t => som(e.ca[ANS[i]].ht.slice(t * 3, t * 3 + 3)))), fort = [0, 1, 2, 3].map(t => som(tous.map(x => x[t]))), k = fort.indexOf(Math.max(...fort)), max = Math.max(...q.flat()), top = plafond(max, pasDe(max)), t = S.tr;
  return haut + entete("Chiffre d'affaires", tendance(e, ANS)) + deux(e) + choixAnnee(ANS, 'tout') + `<div class="duo"><section class="carte"><p class="sur">Ventes cumulées, hors taxes</p><p class="eu">${eur(som(v))}</p>${f.length > 1 && vf[0] > 0 ? `<p><b style="color:var(--nuit)">${pct(vf.at(-1), vf[0])}</b> entre ${A(0)} et ${A(-1)}, soit ${moyenne(vf)} par an en moyenne.</p>` : ''}</section>
  <section class="carte"><h2>Ventes par année</h2>${ANS.map((a, i) => barre(a + (i ? ` <small style="display:inline">(${evo[i]})</small>` : ''), eur(v[i]), v[i] / Math.max(...v) * 100, couleur(i, ANS.length))).join('')}</section></div>
  ${f.length > 1 ? bilan([[n, n > 0 ? '<b>Vos ventes montent chaque année.</b>' : n < 0 ? '<b>Vos ventes baissent chaque année.</b>' : `<b>Vos ventes varient d'une année à l'autre.</b> En ${A(-1)} : ${evo[f.at(-1)]}.`], [0, `<b>Meilleure année : ${ANS[f[vf.indexOf(Math.max(...vf))]]}</b>, avec ${eur(Math.max(...vf))}.`],
    avecCout && r.length > 1 && [sens(r.map(i => reste[i])), `<b>Reste estimé : ${eur(reste[r[0]])} en ${ANS[r[0]]}, ${eur(reste[r.at(-1)])} en ${ANS[r.at(-1)]}.</b> Sur 100 € de ventes, il en reste ${part[r.at(-1)]}, contre ${part[r[0]]} en ${ANS[r[0]]}.`],
    [0, `<b>Votre période forte : ${TR[k]}</b>, avec ${Math.round(fort[k] / som(vf) * 100)} % des ventes.`]], finies.at(-1) ? null : ANS.at(-1)) : ''}
  <section class="carte"><h2>Comparaison par trimestre</h2><p class="lu" aria-live="polite"><b>${TR[t][0].toUpperCase() + TR[t].slice(1)}</b><br>${QA.map((a, i) => `${a} : ${eur(q[i][t])}`).join(', ')}</p><div class="leg">${QA.map((a, i) => `<span><i class="${couleur(i, QA.length)}"></i>${a}</span>`).join('')}</div>
  <div class="gr">${graduations(top, eur)}${TR.map((x, j) => `<button data-a="tr" data-v="${j}" aria-pressed="${j === t}" aria-label="${x} : ${QA.map((a, i) => a + ' ' + eur(q[i][j])).join(', ')}">${QA.map((_, i) => `<i class="${couleur(i, QA.length)}" style="width:20%;max-width:34px;height:${Math.max(0, q[i][j] / top * 100)}%"></i>`).join('')}<small aria-hidden="true">${['Janv.-mars', 'Avr.-juin', 'Juil.-sept.', 'Oct.-déc.'][j]}</small></button>`).join('')}</div><div style="height:30px"></div></section>
  <section class="carte"><h2>Tableau comparatif</h2><p class="sur" style="margin-top:4px">Touchez une année pour voir son détail.</p>${tableau(['Année', 'Ventes HT', 'Évolution', 'Achats HT', ...(avecCout ? ['Coût des salariés', 'Reste estimé', 'Reste pour 100 €'] : [])],
    ANS.map((a, i) => [lienAn(a), eur(v[i]), evo[i], eur(ach[i]), ...(avecCout ? [eur(sal[i]), eur(reste[i]), part[i] === null ? '–' : part[i] + '\u00a0€'] : [])]).reverse(),
    ['Total', eur(som(v)), '', eur(cumul(ach)), ...(avecCout ? [eur(cumul(sal)), eur(cumul(reste)), cumul(reste) === null || !som(v) ? '–' : Math.round(cumul(reste) / som(v) * 100) + '\u00a0€'] : [])])}${avecCout ? '<p class="sur" style="margin-top:8px">« Reste estimé » : avant impôts, emprunts et charges non connues de ROTTA.</p>' : ''}</section>`;
};

const toutCO = (e, ANS, haut) => {
  const l = ANS.map(a => couts(e, a, 'an')), d = l.map(x => [0, 1, 2].map(i => som(x.map(y => y.p[i])))), hs = l.map(x => som(x.map(y => y.h))), t = d.map(som), ph = t.map((x, i) => hs[i] ? x / hs[i] : null), max = Math.max(...t);
  const finies = ANS.map(a => finieCO(e, a)), evo = evolution(t, finies), f = ANS.map((_, i) => i).filter(i => finies[i]), A = i => ANS[f.at(i)], n = sens(f.map(i => t[i]));
  const g = f.filter(i => ph[i] !== null), p = f.filter(i => e.voit.chiffres && e.ca[ANS[i]] && finieCA(e, ANS[i]) && som(e.ca[ANS[i]].ht)).map(i => ({ a: ANS[i], x: Math.round(t[i] / som(e.ca[ANS[i]].ht) * 100) }));
  const gens = e.sal.map((s, j) => ({ s, x: l.map(y => som(y[j].p)) })).sort((a, b) => som(b.x) - som(a.x));
  return haut + entete('Coût salariat', tendance(e, ANS)) + deux(e) + choixAnnee(ANS, 'tout') + `<div class="duo"><section class="carte"><p class="sur">Coût cumulé de vos salariés</p><p class="eu">${eur(som(t))}</p>${f.length > 1 && t[f[0]] ? `<p><b style="color:var(--nuit)">${pct(t[f.at(-1)], t[f[0]])}</b> entre ${A(0)} et ${A(-1)}, soit ${moyenne(f.map(i => t[i]))} par an en moyenne.</p>` : ''}</section>
  <section class="carte"><h2>Coût par année</h2><div style="margin-top:8px">${legende(PARTS)}</div>${ANS.map((a, i) => `<div class="ba"><p><span>${a}${i ? ` (${evo[i]})` : ''}</span><b>${eur(t[i])}</b></p>${tri(d[i], max)}</div>`).join('')}</section></div>
  ${f.length > 1 ? bilan([[n, n > 0 ? '<b>Le coût de vos salariés monte chaque année.</b>' : n < 0 ? '<b>Le coût de vos salariés baisse chaque année.</b>' : "<b>Le coût de vos salariés varie d'une année à l'autre.</b>"],
    [sens(f.map(i => hs[i])), `<b>Heures : ${heu(hs[f[0]])} en ${A(0)}, ${heu(hs[f.at(-1)])} en ${A(-1)}</b> (${pct(hs[f.at(-1)], hs[f[0]])}).`],
    g.length > 1 && [sens(g.map(i => ph[i])), `<b>Une heure coûte ${eur2(ph[g.at(-1)])}</b>, contre ${eur2(ph[g[0]])} en ${ANS[g[0]]} (${pct(ph[g.at(-1)], ph[g[0]])}).`],
    p.length > 1 && [Math.sign(p.at(-1).x - p[0].x), `<b>Les salariés pèsent ${p.at(-1).x} % des ventes</b>${p.at(-1).x === p[0].x ? ', comme' : `, contre ${p[0].x} %`} en ${p[0].a}.`]], finies.at(-1) ? null : ANS.at(-1)) : ''}
  <section class="carte"><h2>Tableau comparatif</h2><p class="sur" style="margin-top:4px">Touchez une année pour voir son détail.</p>${tableau(['Année', 'Coût total', 'Évolution', 'Net versé', 'Cotisations', 'Heures', "Coût d'une heure"], ANS.map((a, i) => [lienAn(a), eur(t[i]), evo[i], eur(d[i][0]), eur(d[i][1] + d[i][2]), heu(hs[i]), ph[i] === null ? '–' : eur2(ph[i])]).reverse(),
    ['Total', eur(som(t)), '', eur(som(d.map(x => x[0]))), eur(som(d.map(x => x[1] + x[2]))), heu(som(hs)), som(hs) ? eur2(som(t) / som(hs)) : '–'])}</section>
  <section class="carte"><h2>Coût de chaque salarié</h2><p class="sur" style="margin-top:4px">Touchez un nom pour ouvrir sa fiche.</p>${tableau(['Salarié', ...ANS, 'Total'], gens.map(({ s, x }) => [`<button data-a="ouvre" data-v="${s.id}">${h(s.nom)}</button>`, ...x.map(y => y ? eur(y) : '–'), eur(som(x))]), [`Total, ${pl(gens.length, 'salarié')}`, ...t.map(eur), eur(som(t))])}</section>`;
};

/** Le mois dont les heures devraient déjà être là : celui en cours à partir du 25, sinon le précédent. */
const moisAttendu = () => { const [m, avant] = derniersMois(); return +aujourdhui().slice(8) >= 25 ? m : avant; };
const salariat = (e, haut) => {
  const ANS = ansCO(e);
  if (!ANS.length) return haut + entete('Coût salariat', '') + deux(e) + carteVide('Le coût de vos salariés n\'est pas encore renseigné.');
  if (S.an === 'tout' && ANS.length > 1) return toutCO(e, ANS, haut);
  const a = ANS.includes(S.an) ? S.an : ANS.at(-1), per = S.per, l = couts(e, a, per).filter(x => x.h || som(x.p)).sort((x, y) => som(y.p) - som(x.p)), c = [0, 1, 2].map(i => som(l.map(x => x.p[i]))), hs = som(l.map(x => x.h)), t = som(c);
  const parMois = NM.map((_, m) => { const x = couts(e, a, m); return [0, 1, 2].map(i => som(x.map(y => y.p[i]))); }), max = Math.max(...parMois.map(som)), top = plafond(max, pasDe(max));
  const ht = e.ca[a]?.ht, ventes = !ht ? 0 : per === 'an' ? som(ht.filter((_, m) => som(parMois[m]))) : ht[per], nom = per === 'an' ? `en ${a}` : `en ${NM[per].toLowerCase()} ${a}`;
  const avant = per === 'an' && ANS.includes(a - 1) ? som(NM.map((_, m) => som(parMois[m]) || finieCO(e, a) ? totalCout(couts(e, a - 1, m)) : 0)) : 0, parH = (x, n) => n ? eur2(x / n) : '–', ma = moisAttendu();
  const pts = a !== ANS.at(-1) ? [] : e.sal.flatMap(s => {
    const j = finProche(s), k = contratDe(s), actif = k && k.debut.slice(0, 7) <= ma && (!k.fin || k.fin.slice(0, 7) >= ma);
    return [...(j !== null ? [['event', `<b>${h(s.nom)}</b> : contrat terminé ${j ? `dans ${pl(j, 'jour')}` : "aujourd'hui"}, le ${jour(k.fin)}.`]] : []), ...(actif && !s.h[ma] ? [['schedule', `<b>${h(s.nom)}</b> : les heures de ${moisDe(ma).toLowerCase()} manquent.`]] : [])];
  });
  const cols = ['Salarié', 'Heures', ...PARTS, 'Coût total', "Coût d'une heure"];
  return haut + entete('Coût salariat', e.au ? `Au ${jour(e.au)}` : '') + deux(e) + choixAnnee(ANS, a) + `<div class="duo"><section class="carte"><p class="sur">Coût total de vos salariés ${nom}</p><p class="eu">${eur(t)}</p><p>${e.voit.chiffres && ventes ? `<b style="color:var(--nuit)">${Math.round(t / ventes * 100)} %</b> de vos ventes hors taxes.` : ''}${avant ? ` En ${a - 1}${finieCO(e, a) ? '' : ', sur les mêmes mois'} : ${eur(avant)}.` : ''}</p></section>
  <section class="carte cle">${[['Net versé', eur(c[0])], ['Cotisations', eur(c[1] + c[2])], ['Heures travaillées', heu(hs)], ["Coût d'une heure", parH(t, hs)]].map(([n, x]) => `<div><p>${n}</p><b>${x}</b></div>`).join('')}</section></div>
  ${pts.length ? `<section class="carte"><h2>À surveiller</h2>${pts.map(([i, x]) => alerte(i, x)).join('')}</section>` : ''}
  <section class="carte"><h2>Coût mois par mois</h2><p class="sur" style="margin:4px 0 12px">${per === 'an' ? 'Touchez un mois : toute la page affiche ce mois.' : `La page affiche ${NM[per].toLowerCase()} ${a}.`}</p>${per === 'an' ? '' : `<button class="bt" style="margin-bottom:14px" data-a="per" data-v="an">Revoir toute l'année</button>`}
  ${legende(PARTS)}<div class="gr">${graduations(top, eur)}${parMois.map((x, i) => `<button data-a="per" data-v="${i}" aria-pressed="${per === i}" aria-label="${NM[i]} : ${eur(som(x))}"><span class="pile">${[2, 1, 0].map(j => x[j] ? `<i class="c${j + 1}" style="height:${x[j] / top * 100}%"></i>` : '').join('')}</span><small aria-hidden="true">${NM[i][0]}</small></button>`).join('')}</div><div style="height:30px"></div></section>
  <section class="carte"><h2>Tableau des salariés ${nom}</h2><p class="sur" style="margin-top:4px">Touchez un nom pour ouvrir sa fiche.</p>${tableau(cols, l.map(({ s, p, h: n }) => {
    const k = contratDe(s);
    return [`<button data-a="ouvre" data-v="${s.id}">${h(s.nom)}<small>${k ? h(`${k.type}${k.poste ? ', ' + k.poste.toLowerCase() : ''}${k.fin && a === ANS.at(-1) ? `, jusqu'au ${jour(k.fin)}` : ''}`) : 'Contrat pas encore renseigné'}</small></button>`, heu(n), ...p.map(eur), eur(som(p)), parH(som(p), n)];
  }), [`Total, ${pl(l.length, 'salarié')}`, heu(hs), ...c.map(eur), eur(t), parH(t, hs)])}</section>`;
};

const chiffres = (e, haut) => {
  const ANS = ansCA(e);
  if (!ANS.length) return haut + entete("Chiffre d'affaires", '') + deux(e) + carteVide('Vos ventes ne sont pas encore renseignées.');
  if (S.an === 'tout' && ANS.length > 1) return toutCA(e, ANS, haut);
  const a = ANS.includes(S.an) ? S.an : ANS.at(-1), derniere = a === ANS.at(-1), v = e.ca[a].ht, av = ANS.includes(a - 1) ? e.ca[a - 1].ht : null, finie = finieCA(e, a), t = som(v), ta = av ? memesMois(v, av) : 0;
  const ach = achatsAn(e, a), sal = coutAn(e, a), reste = ach === null || sal === null ? null : t - ach - sal, du = derniere ? e.du.map(x => ({ ...x, j: x.e ? ecart(aujourdhui(), x.e) : 0 })).sort((x, y) => y.j - x.j) : [];
  const late = du.filter(x => x.j > 0), aenc = som(du.map(x => x.m)), ttc = e.ca[a].ttc.some(x => x !== null) ? som(e.ca[a].ttc) - som(e.du.filter(x => x.d?.startsWith(String(a))).map(x => x.m)) : null;
  const m = S.mc ?? v.findLastIndex(x => x !== null), max = Math.max(...v, ...(av || [])), top = plafond(max, pasDe(max)), mm = finie ? '' : ', sur les mêmes mois', H = x => Math.max(0, (x || 0) / top * 100);
  const cl = (e.cl[a] || []).toSorted((x, y) => y[1] - x[1]), autres = t - som(cl.map(x => x[1])), gros = cl[0] && t ? Math.round(cl[0][1] / t * 100) : 0;
  const pts = [late.length && ['schedule', `<b>${pl(late.length, 'facture')} en retard de paiement</b>, pour ${eur(som(late.map(x => x.m)))}.`],
    derniere && gros >= 25 && ['group', `<b>${h(cl[0][0])} pèse ${gros} % de vos ventes.</b> S'il part, l'entreprise est fragilisée.`],
    ta && t < ta && ['trending_down', `<b>Vos ventes baissent</b> par rapport à ${a - 1}${mm} (${pct(t, ta)}).`]].filter(Boolean);
  return haut + entete("Chiffre d'affaires", e.au ? `Au ${jour(e.au)}` : '') + deux(e) + choixAnnee(ANS, a) + `
  <div class="duo"><section class="carte"><p class="sur">Ventes facturées en ${a}, hors taxes</p><p class="eu">${eur(t)}</p><p>${ta ? `<b style="color:var(--nuit)">${pct(t, ta)}</b> par rapport à ${a - 1}${mm} (${eur(ta)}).` : 'Première année suivie dans ROTTA.'}</p></section>
  <section class="carte cle"><div><p>Déjà encaissé TTC</p><b>${eur(ttc)}</b></div>${derniere ? `<div><p>À encaisser TTC</p><b>${eur(aenc)}</b></div><div><p>En retard TTC</p><b ${late.length ? 'style="color:var(--alerte)"' : ''}>${eur(som(late.map(x => x.m)))}</b></div><div><p>${e.dev.length} devis en attente HT</p><b>${eur(som(e.dev))}</b></div>` : ''}</section></div>
  ${pts.length ? `<section class="carte"><h2>À surveiller</h2>${pts.map(([i, x]) => alerte(i, x)).join('')}</section>` : ''}
  <section class="carte"><h2>Ventes mois par mois, hors taxes</h2><p class="lu" aria-live="polite"><b>${NM[m]} : ${v[m] === null ? 'pas encore connu' : eur(v[m])}</b>${av && v[m] !== null && av[m] ? `<br>${pct(v[m], av[m])} par rapport à ${NM[m].toLowerCase()} ${a - 1} (${eur(av[m])})` : ''}</p>
  <div class="leg">${av ? `<span><i class="p"></i>${a - 1}</span>` : ''}<span><i></i>${a}</span></div>
  <div class="gr">${graduations(top, eur)}${v.map((x, i) => `<button data-a="mc" data-v="${i}" aria-pressed="${i === m}" aria-label="${NM[i]} ${a} : ${eur(x)}${av ? `, ${a - 1} : ${eur(av[i])}` : ''}">${av ? `<i class="p" style="height:${H(av[i])}%"></i>` : ''}<i style="height:${H(x)}%"></i><small aria-hidden="true">${NM[i][0]}</small></button>`).join('')}</div>
  <details><summary>Voir en tableau</summary><table><thead><tr><th>Mois</th>${av ? `<th>${a - 1}</th>` : ''}<th>${a}</th></tr></thead><tbody>${v.map((x, i) => `<tr><td>${NM[i]}</td>${av ? `<td>${eur(av[i])}</td>` : ''}<td>${eur(x)}</td></tr>`).join('')}</tbody></table></details></section>
  <div class="duo">${e.voit.couts && reste !== null && t > 0 ? `<section class="carte"><h2>Ce qu'il reste en ${a}</h2>${barre('Ventes HT', eur(t), 100)}${barre('Achats HT', '− ' + eur(ach), ach / t * 100, 'p')}${barre('Coût des salariés', '− ' + eur(sal), sal / t * 100, 'p')}${barre('Reste estimé', eur(reste), reste / t * 100, '', 'fin')}<p class="sur" style="margin-top:12px">Estimation avant impôts, emprunts et charges non connues de ROTTA. Le résultat officiel vient de votre comptable.</p></section>` : ''}
  ${cl.length && t > 0 ? `<section class="carte"><h2>Vos principaux clients</h2>${[...cl.slice(0, 5).map(([n, x]) => [h(n), x, '']), ...(autres + som(cl.slice(5).map(x => x[1])) > 0 ? [['Autres clients', autres + som(cl.slice(5).map(x => x[1])), 'p']] : [])].map(([n, x, p]) => barre(n, `${Math.round(x / t * 100)} %`, x / t * 100, p)).join('')}</section>` : ''}</div>
  ${du.length ? `<section class="carte"><h2>Factures à encaisser</h2><ul class="liste">${du.map(x => `<li><div class="rang">${ic('receipt_long')}<span><b>${h(x.c)}</b><small>${h(x.f)}${x.e ? `, à payer avant le ${jour(x.e)}` : ''}</small>${x.j > 0 ? `<small style="display:block;color:var(--alerte)">${pl(x.j, 'jour')} de retard</small>` : ''}</span><b style="font-weight:700;white-space:nowrap">${eur(x.m)}</b></div></li>`).join('')}</ul></section>` : ''}`;
};

// ---- espace d'une entreprise (le client, ou l'aperçu du gestionnaire)
const entreprise = (e, haut) => {
  const a = enAttente(e), f = e.fiche;
  if (S.edit) return haut + entete('Modifier mes informations', '') + `<form class="carte" data-f="fiche"><p>${h(Gmaj)} vérifie vos changements avant de les enregistrer.</p>${Object.entries(CHAMPS).map(([c, n]) => `<label class="f">${n}<input id="${c}" name="${c}" maxlength="200" value="${h(S.brouillon?.[c] ?? a.find(d => d.champ === c)?.apres ?? f[c])}"></label>`).join('')}<div class="bts"><button class="bt or">Envoyer à ${h(G)}</button><button type="button" class="bt" data-a="edit" data-v="">Annuler</button></div></form>`;
  return haut + entete('Mon entreprise', e.nom) + `<section class="carte"><dl class="champs">${Object.entries({ ...FIXES, ...CHAMPS }).map(([c, n]) => {
    const d = e.dem.findLast(x => x.champ === c);
    return `<div><dt>${n}</dt><dd>${h(f[c]) || '–'}${d?.etat === 'attente' ? `<span class="att">En attente de ${h(G)} : ${h(d.apres) || '(vide)'}</span>` : d?.etat === 'refus' ? '<span class="att">Dernier changement refusé</span>' : ''}</dd></div>`;
  }).join('')}</dl><div class="bts"><button class="bt or" data-a="edit" data-v="1">${ic('edit')}Modifier</button></div><p class="sur" style="margin-top:12px">Pour la forme juridique ou le SIRET, contactez ${h(G)}.</p></section>`;
};
export const client = () => {
  const e = D.e, v = visibles(e), n = v.filter(recent), a = enAttente(e), apercu = D.role === 'gestionnaire';
  const haut = tete(e.nom, apercu ? `<button class="bt lien" data-a="clients">${ic('arrow_back')}Mes clients</button>` : `<button class="bt lien" data-a="sortir">${ic('logout')}Quitter</button>`) + (apercu ? `<p class="info">Aperçu : voici l'espace de ce client${e.actif ? '' : ", dont l'accès est suspendu"}. Vous ne pouvez rien envoyer à sa place.</p>` : '');
  if (S.page === 'docs' && S.envoi) return formEnvoi(e, haut);
  if (S.page === 'docs') {
    const l = v.filter(d => S.filtre === 'tout' || d.cat === S.filtre);
    return haut + entete('Documents', pl(v.length, 'document')) + `<div><button class="bt or" data-a="envoi" data-v="1">${ic('upload')}Envoyer un document ou un contrat</button></div>${envoyes(e)}<section class="carte"><div class="filtres">${[['tout', 'Tous'], ...Object.entries(CATS).filter(([c]) => e.voit[c]).map(([c, x]) => [c, x[0]])].map(([c, t]) => `<button data-a="filtre" data-v="${c}" aria-pressed="${S.filtre === c}">${t}</button>`).join('')}</div>${l.length ? `<ul class="liste">${l.map(d => rangDoc(d)).join('')}</ul>` : '<p class="vide">Aucun document ici pour le moment.</p>'}</section>`;
  }
  if (S.page === 'chif' && (e.voit.chiffres || e.voit.couts)) return e.voit.couts && (S.vc === 'co' || !e.voit.chiffres) ? salariat(e, haut) : chiffres(e, haut);
  if (S.page === 'sal') return salaries(e, haut);
  if (S.page === 'fiche') return entreprise(e, haut);
  const y = ansCA(e).at(-1), ht = y && e.ca[y].ht, av = y && e.ca[y - 1]?.ht, ta = av ? memesMois(ht, av) : 0, auj = new Intl.DateTimeFormat('fr-FR', { timeZone: 'Europe/Paris', weekday: 'long', day: 'numeric', month: 'long' }).format(new Date());
  return haut + entete('Accueil', auj[0].toUpperCase() + auj.slice(1)) + `<div class="duo"><section class="carte"><p class="sur">Ces 30 derniers jours</p><h2 class="grand">${n.length ? `${n.length} ${n.length > 1 ? 'nouveaux documents' : 'nouveau document'}` : 'Rien de nouveau'}</h2><p>${n.length ? 'Ils portent la mention « Nouveau » dans la liste.' : 'Vos prochains documents apparaîtront ici.'}</p><div class="bts"><button class="bt or" data-a="page" data-v="docs">Voir mes documents</button></div></section>
  ${e.voit.chiffres && y ? `<section class="carte"><p class="sur">Ventes facturées en ${y}, hors taxes</p><p class="eu">${eur(som(ht))}</p><p>${ta ? `${pct(som(ht), ta)} par rapport à ${y - 1}${finieCA(e, y) ? '' : ', sur les mêmes mois'}. ` : ''}${eur(som(e.du.map(x => x.m)))} restent à encaisser.</p><div class="bts"><button class="bt" data-a="page" data-v="chif">Voir mes chiffres</button></div></section>` : ''}
  <section class="carte"><h2>Mes demandes</h2><p style="margin-top:8px">${a.length ? `${pl(a.length, 'demande')} en attente.` : 'Vos heures, un nouveau salarié, une nouvelle adresse : proposez le changement, ' + h(G) + ' le valide.'}</p><div class="bts"><button class="bt" data-a="page" data-v="sal">Voir mes salariés</button></div></section></div>
  <section class="carte"><h2>Derniers documents</h2>${v.length ? `<ul class="liste">${v.slice(0, 5).map(d => rangDoc(d)).join('')}</ul>` : '<p class="vide">Aucun document partagé pour le moment.</p>'}</section>`;
};
export const menu = () => { const v = D.e.voit; return `<ul>${[['accueil', 'Accueil', 'home'], ...(v.chiffres || v.couts ? [['chif', 'Chiffres', 'monitoring']] : []), ['docs', 'Documents', 'description'], ['sal', 'Salariés', 'group'], ['fiche', 'Entreprise', 'domain']].map(([p, t, i]) => `<li><button data-a="page" data-v="${p}" ${S.page === p ? 'aria-current="page"' : ''}>${ic(i)}${t}</button></li>`).join('')}</ul>`; };

// ---- côté gestionnaire
const lignesEnvoi = d => [...(d.quoi === 'contrat' ? [['Salarié', d.salarie], ['Contrat', d.ctype], ['Période', periode(d)], ['Poste', d.poste], ['Lieu', d.lieu]] : []), ...(d.note ? [['Message', d.note]] : [])];
const demande = d => {
  const c = D.clients.find(x => x.id === d.e), s = c?.sal.find(x => x.id === d.salarie_id), val = x => d.genre === 'heures' ? temps(x) : h(x) || '(vide)';
  const quoi = d.genre === 'envoi' ? QUOI[d.quoi] : d.genre === 'heures' ? `${h(s?.nom)}, ${moisDe(d.m).toLowerCase()}` : d.genre === 'salarie' ? 'Nouveau salarié' : CHAMPS[d.champ];
  const avant = d.genre === 'heures' ? d.avant : c?.fiche[d.champ];
  return `<div class="dem"><b style="color:var(--nuit)">${h(c?.nom)}</b><p>${quoi}</p><dl class="avant">${d.genre === 'envoi' ? lignesEnvoi(d).map(([x, y]) => `<dt>${x}</dt><dd style="font-weight:500;color:var(--nuit)">${h(y)}</dd>`).join('') : `${d.genre === 'salarie' ? '' : `<dt>Avant</dt><dd>${val(avant)}</dd>`}<dt>${d.genre === 'salarie' ? 'Nom' : 'Après'}</dt><dd>${val(d.apres)}</dd>`}</dl>${d.genre === 'envoi' ? joints(d) : ''}<div class="bts"><button class="bt or" data-a="ok" data-v="${d.id}">${d.genre === 'envoi' ? "C'est traité" : 'Valider'}</button><button class="bt" data-a="non" data-v="${d.id}">Refuser</button></div></div>`;
};
const formDocument = haut => {
  const b = S.brouillon || {}, c = D.clients.find(x => x.id === b.e), q = b.categorie || 'bulletin';
  return haut + entete('Ajouter un document', '') + `<form class="carte" data-f="document"><p>Le client le voit tout de suite s'il a accès à cette catégorie.</p><label class="f">Client<select id="e" name="e">${options([['', 'Choisir'], ...D.clients.map(x => [x.id, x.nom])], b.e || '')}</select></label>
  <label class="f">Catégorie<select id="categorie" name="categorie">${options(Object.entries(CATS).map(([k, x]) => [k, x[0]]), q)}</select></label>${c && !c.voit[q] ? '<p class="att">Ce client ne voit pas cette catégorie pour le moment.</p>' : ''}
  ${q === 'facture' || !c ? '' : `<label class="f">Salarié<select id="salarie_id" name="salarie_id">${options([['', 'Choisir'], ...(c?.sal || []).map(x => [x.id, x.nom])], b.salarie_id || '')}</select></label>`}
  <label class="f">Nom du document<input id="titre" name="titre" maxlength="120" placeholder="${q === 'facture' ? 'Fournisseur' : q === 'contrat' ? 'Contrat de travail' : 'Bulletin de salaire, décembre 2026'}" value="${h(b.titre)}"></label>
  ${champFichier('Choisir un PDF ou une photo', false)}${erreur()}<div class="bts"><button class="bt or">Ajouter</button><button type="button" class="bt" data-a="ajout" data-v="">Annuler</button></div></form>`;
};
export const gestion = () => {
  const l = D.dem, haut = tete('ROTTA', `<button class="bt lien" data-a="sortir">${ic('logout')}Quitter</button>`);
  if (S.ajout) return formDocument(haut);
  return haut + entete('Accès clients', pl(D.clients.filter(e => e.actif).length, 'accès ouvert')) + `<section class="carte"><h2>${l.length ? `À traiter : ${pl(l.length, 'demande')}` : 'Rien à traiter'}</h2>${l.map(demande).join('') || '<p style="margin-top:6px">Les documents et les changements envoyés par vos clients arriveront ici.</p>'}</section>
  <div>${D.clients.length ? `<button class="bt" data-a="ajout" data-v="1">${ic('upload')}Ajouter un document à un client</button>` : ''}</div>
  <div class="duo">${D.clients.map(e => `<section class="carte"><div style="display:flex;gap:10px;align-items:center;justify-content:space-between"><h2>${h(e.nom)}</h2><span class="neuf ${e.actif ? 'v' : 'r'}">${e.actif ? 'Ouvert' : 'Suspendu'}</span></div><p class="sur" style="margin:4px 0 12px">${h(e.fiche.dirigeant)}</p><h3 style="font-size:16px">Ce client voit</h3>${[['chiffres', ["Chiffre d'affaires"]], ['couts', ['Coût salariat']], ...Object.entries(CATS)].map(([c, x]) => `<button class="sw" role="switch" aria-checked="${!!e.voit[c]}" data-a="voit" data-v="${e.id} ${c}"><span>${x[0]}</span><i></i></button>`).join('')}<div class="bts"><button class="bt" data-a="apercu" data-v="${e.id}">${ic('visibility')}Voir son espace</button><button class="bt" data-a="actif" data-v="${e.id}">${e.actif ? "Suspendre l'accès" : "Rouvrir l'accès"}</button></div></section>`).join('')}</div>`;
};
