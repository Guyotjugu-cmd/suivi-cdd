// Point d'entrée : connexion en deux étapes, gestes de la personne, envois à la base.
import { $, h, ic, lire, finDe, jour, lendemain, pl } from './outils.js';
import { S, D, G, page0 } from './etat.js';
import { sb, ok, chargerEntreprise, chargerClients, envoyer, ajouterDocument, refusFichier, lien, CHAMPS } from './donnees.js';
import { connexion, client, gestion, menu, contratDe, CATS, nomFichier } from './ecrans.js';

let cx = { etape: 'attente' };  // écran de connexion ; null une fois entré
let facteur = null;             // l'app de codes de la personne
let occupe = false;             // une écriture est en cours : on ignore les gestes suivants
let minuteur;

const dire = t => { $('dit').textContent = t; $('dit').className = 'on'; clearTimeout(minuteur); minuteur = setTimeout(() => { $('dit').className = ''; }, 4000); };

function rendre(haut) {
  document.body.className = cx ? 'log' : '';
  $('app').innerHTML = cx ? connexion(cx) : D.e ? client() : gestion();
  $('nav').hidden = !!cx || !D.e;
  $('nav').innerHTML = $('nav').hidden ? '' : menu();
  if (haut) scrollTo(0, 0);
}
const vers = p => { S.err = ''; Object.assign(S, p); rendre(true); };
const echec = (t, champ) => { S.err = t; rendre(); $(champ)?.focus(); };

// ---- connexion
const etape = (e, plus = {}) => { cx = { etape: e, ...plus }; S.err = ''; rendre(true); ($('mail') || $('code'))?.focus({ preventScroll: true }); };

async function charger() {
  if (D.role === 'gestionnaire') {
    Object.assign(D, await chargerClients());
    if (D.e) D.e = await chargerEntreprise(D.e.id);
  } else {
    const [m] = await ok(sb.from('entreprises').select('id'));  // la base n'en montre qu'une : la sienne
    D.e = m ? await chargerEntreprise(m.id) : null;
    if (!D.e) return etape('ferme');
  }
}
async function entrer() {
  D.role = await ok(sb.rpc('qui_suis_je'));
  if (D.role === 'ferme') return etape('ferme');
  D.e = null;
  await charger();
  if (cx?.etape === 'ferme') return;
  cx = null;
  Object.assign(S, page0());
  rendre(true);
}
/** Choisit l'étape selon la session : mot de passe, code, première installation du code, ou entrée. */
async function reprendre() {
  try {
    const { data: { session } } = await sb.auth.getSession();
    if (!session) return etape('login');
    if (!cx || cx.etape !== 'attente') etape('attente');
    const niveau = await ok(sb.auth.mfa.getAuthenticatorAssuranceLevel());
    if (niveau.currentLevel === 'aal2') return await entrer();
    const { all, totp } = await ok(sb.auth.mfa.listFactors());
    facteur = totp[0]?.id;
    if (facteur) return etape('code');
    for (const f of all) if (f.status !== 'verified') await ok(sb.auth.mfa.unenroll({ factorId: f.id }));
    const n = await ok(sb.auth.mfa.enroll({ factorType: 'totp', issuer: 'ROTTA', friendlyName: 'ROTTA' }));
    facteur = n.id;
    etape('inscrire', { uri: n.totp.uri.startsWith('otpauth://') ? n.totp.uri : '', secret: n.totp.secret, qr: n.totp.qr_code });
  } catch (err) {
    console.error(err);
    etape(err?.status === 401 || err?.status === 403 ? 'login' : 'panne');
  }
}
async function sortir() {
  await sb.auth.signOut({ scope: 'local' }).catch(() => {});
  sessionStorage.clear();
  $('doc').close();
  Object.assign(D, { role: null, e: null, clients: [], dem: [] });
  Object.assign(S, page0());
  etape('login');
}
// Trente minutes sans geste : on ferme, au cas où l'appareil reste ouvert sur une table.
let geste = Date.now();
for (const e of ['pointerdown', 'keydown']) document.addEventListener(e, () => { geste = Date.now(); }, { passive: true });
const veille = () => { if (!cx && Date.now() - geste > 18e5) sortir().then(() => dire('Déconnecté après 30 minutes sans activité.')); };
setInterval(veille, 3e4);
document.addEventListener('visibilitychange', veille);

/** Fait une écriture, recharge, puis annonce le résultat. Rend false si elle a échoué. */
async function faire(action, message, apres) {
  if (occupe) return false;
  occupe = true;
  for (const b of document.querySelectorAll('main .bt, main .sw')) b.disabled = true;
  try {
    const dit = await action();
    if (apres) Object.assign(S, { err: '', ...apres });
    await charger();
    rendre(!!apres);
    dire(dit || message);
    return true;
  } catch (err) {
    console.error(err);
    if ((await sb.auth.getSession()).data.session) { rendre(); dire('Rien n\'a été enregistré. Vérifiez votre réseau et réessayez.'); } else etape('login');
    return false;
  } finally { occupe = false; }
}

// ---- fichiers
async function ouvrir(espace, chemin, titre, sous) {
  const d = $('doc'), pied = x => `<h2 id="doct" style="font-size:19px;overflow-wrap:anywhere">${h(titre)}</h2><p class="sur">${h(sous)}</p>${x}`, fermer = '<button class="bt" data-a="fermer">Fermer</button>';
  d.innerHTML = pied(`<p role="status" style="margin-top:14px">Préparation du fichier…</p><div class="bts">${fermer}</div>`);
  if (!d.open) d.showModal();
  let corps;
  try {
    const u = new URL(await lien(espace, chemin));
    if (!/^https?:$/.test(u.protocol)) throw new Error('lien inattendu');
    corps = `<p style="margin-top:14px">Le lien fonctionne pendant une minute.</p><div class="bts"><a class="bt or" href="${h(u.href)}" target="_blank" rel="noopener noreferrer">${ic('open_in_new')}Ouvrir le fichier</a>${fermer}</div>`;
  } catch { corps = `<p style="margin-top:14px">Le fichier n'est pas disponible.</p><div class="bts">${fermer}</div>`; }
  d.innerHTML = pied(corps);
}

// ---- gestes (attribut data-a)
const trouver = v => D.dem.find(d => d.id === v);
const decider = (v, oui) => {
  const d = trouver(v);
  return faire(() => d.genre === 'envoi'
    ? ok(sb.from('envois').update({ etat: oui ? 'traite' : 'refuse' }).eq('id', d.id))
    : ok(sb.rpc('decider', { proposition: d.id, accepter: oui })),
  !oui ? 'Refusé : le client en est informé.' : d.genre === 'envoi' ? 'Traité : le client le voit dans ses envois.' : 'Changement validé et enregistré.');
};
const A = {
  sortir, reprendre: () => { etape('attente'); return reprendre(); },
  copier: async () => { try { await navigator.clipboard.writeText(cx.secret); dire('Clé copiée.'); } catch { dire('Appuyez longuement sur la clé pour la copier.'); } },
  page: v => vers({ ...page0(), page: v, an: S.an, vc: S.vc, mois: S.mois }),
  vc: v => vers({ vc: v, per: 'an' }),
  per: v => { S.per = v === 'an' || S.per === +v ? 'an' : +v; rendre(); },
  an: v => { S.an = v === 'tout' ? v : +v; S.per = 'an'; S.mc = null; rendre(); },
  tr: v => { S.tr = +v; rendre(); }, mc: v => { S.mc = +v; rendre(); }, mh: v => { S.mh = +v; rendre(); },
  mois: v => { S.mois = v; rendre(); }, filtre: v => { S.filtre = v; rendre(); },
  ouvre: v => vers({ page: 'sal', vu: v, retour: true, mh: null }),
  vu: v => vers({ vu: v || null, retour: false, mh: null }),
  cible: v => vers({ cible: v || null, brouillon: null }),
  edit: v => vers({ edit: !!v, brouillon: null }),
  envoi: v => vers({ envoi: !!v, brouillon: null, fichiers: [] }),
  ajout: v => vers({ ajout: !!v, brouillon: null, fichiers: [] }),
  contrat: v => {
    const s = D.e.sal.find(x => x.id === v), c = contratDe(s), b = { quoi: 'contrat', salarie: s.nom };
    if (c) Object.assign(b, { poste: c.poste, lieu: c.lieu }, c.fin ? { debut: lendemain(c.fin), note2: 'Prolongation du contrat en cours.' } : {});
    vers({ page: 'docs', envoi: true, fichiers: [], vu: null, brouillon: b });
  },
  doc: v => { const d = D.e.docs.find(x => x.id === v); return ouvrir('documents', d.chemin, d.qui || d.nom, d.qui ? d.nom : CATS[d.cat][0]); },
  joint: v => { const [id, i] = v.split(' '), d = trouver(id), f = d.fichiers[i]; return ouvrir('envois', `${d.e}/${d.id}/${f}`, nomFichier(f), 'Envoyé par le client'); },
  fermer: () => $('doc').close(),
  ok: v => decider(v, true), non: v => decider(v, false),
  voit: v => {
    const [e, categorie] = v.split(' '), c = D.clients.find(x => x.id === e), t = sb.from('partages');
    return faire(() => ok(c.voit[categorie] ? t.delete().eq('entreprise_id', e).eq('categorie', categorie) : t.insert({ entreprise_id: e, categorie })), c.voit[categorie] ? 'Caché pour ce client.' : 'Visible pour ce client.');
  },
  actif: v => { const c = D.clients.find(x => x.id === v); return faire(() => ok(sb.from('entreprises').update({ ouvert: !c.actif }).eq('id', v)), c.actif ? 'Accès suspendu : le client ne voit plus rien.' : 'Accès rouvert.'); },
  apercu: async v => { try { D.e = await chargerEntreprise(v); vers(page0()); } catch (err) { console.error(err); dire('La base ne répond pas. Réessayez.'); } },
  clients: () => { D.e = null; vers(page0()); }
};
document.addEventListener('click', async ev => {
  const b = ev.target.closest('[data-a]');
  if (!b || b.disabled || occupe) return;
  const { a, v } = b.dataset;
  await A[a](v);
  if (a !== 'doc' && a !== 'joint') [...document.querySelectorAll(`[data-a="${a}"]`)].find(x => x.dataset.v === v)?.focus({ preventScroll: true });
});
document.addEventListener('input', ev => {
  const c = ev.target;
  if (cx || !c.form?.dataset.f) return;
  if (c.type === 'file') {
    S.fichiers = [...c.files].slice(0, 10);
    c.previousElementSibling.textContent = S.fichiers.map(f => f.name).join(', ') || 'Joindre un document';
    if (c.files.length > 10) dire('Dix fichiers au plus par envoi : les autres ne partiront pas.');
    return;
  }
  const b = S.brouillon ??= {};
  b[c.name] = c.value;
  if (c.id === 'e') b.salarie_id = '';
  if (c.tagName === 'SELECT') { S.err = ''; rendre(); $(c.id)?.focus({ preventScroll: true }); } else if (c.id === 'debut' || c.id === 'fin') {
    const f = (b.duree || '1') === 'date' ? b.fin : finDe(b.debut || '', +(b.duree || 1)), p = $('jusque');
    if (p) { p.hidden = !f; p.textContent = f ? `Jusqu'au ${jour(f)}.` : ''; }
  }
});

// ---- formulaires (attribut data-f)
const connecter = (essai, bouton) => async f => {
  if (occupe) return;
  occupe = true;
  bouton.disabled = true;
  try { await essai(f); } finally { occupe = false; }
};
async function valider(f) {
  const code = f.elements.code.value.replace(/\s/g, '');
  if (!/^\d{6}$/.test(code)) return echec('Le code a 6 chiffres.', 'code');
  const { error } = await sb.auth.mfa.challengeAndVerify({ factorId: facteur, code });
  if (!error) return reprendre();
  if (error.status === 401 || error.status === 403) return etape('login');
  echec(error.status === 429 ? 'Trop d\'essais. Attendez quelques minutes.' : error.status >= 400 && error.status < 500 ? 'Ce code n\'est pas le bon, ou il a expiré. Essayez le suivant.' : 'La base ne répond pas. Réessayez.', 'code');
}
const F = {
  login: async f => {
    cx.mail = f.elements.mail.value.trim();
    const { error } = await sb.auth.signInWithPassword({ email: cx.mail, password: f.elements.secret.value });
    if (!error) return reprendre();
    echec(error.status === 429 ? 'Trop d\'essais. Attendez quelques minutes.' : error.status === 400 ? 'Adresse ou mot de passe incorrect.' : 'La base ne répond pas. Réessayez.', 'secret');
  },
  code: valider, inscrire: valider,
  envoi: () => {
    const b = S.brouillon || {}, q = b.quoi || 'contrat', v = x => (b[x] || '').trim(), t = b.ctype || 'CDD', du = b.duree || '1', cdi = t === 'CDI';
    if (q === 'contrat') {
      for (const [id, m] of [['salarie', 'Indiquez le nom du salarié.'], ['debut', 'Indiquez la date de début.'], ['poste', 'Indiquez le poste de travail.'], ['lieu', 'Indiquez le lieu de travail.']]) if (!v(id)) return echec(m, id);
    } else if (!S.fichiers.length) return echec('Choisissez le document à envoyer.', 'fichier');
    const fin = cdi ? null : du === 'date' ? v('fin') : finDe(v('debut'), +du), mauvais = S.fichiers.map(refusFichier).find(Boolean);
    if (q === 'contrat' && !cdi && (!fin || fin < v('debut'))) return echec('La date de fin doit venir après la date de début.', 'fin');
    if (mauvais) return echec(mauvais, 'fichier');
    const ligne = { genre: q, note: v('note2'), ...(q === 'contrat' ? { salarie: v('salarie'), type_contrat: t, debut: v('debut'), fin, poste: v('poste'), lieu: v('lieu') } : {}) };
    return faire(async () => {
      const rates = await envoyer(ligne, S.fichiers);
      return rates.length ? `Envoyé, mais ${pl(rates.length, 'fichier')} n'a pas pu partir : ${rates.join(', ')}. Renvoyez-le.` : '';
    }, `Envoyé à ${G}.`, { envoi: false, fichiers: [], brouillon: null });
  },
  ajout: f => {
    const nom = f.elements.nom.value.trim().replace(/\s+/g, ' '), pris = [...D.e.sal.map(x => x.nom), ...D.e.dem.filter(d => d.genre === 'salarie' && d.etat === 'attente').map(d => d.apres)];
    if (!nom) return echec('Indiquez le prénom et le nom.', 'nom');
    if (pris.some(x => x.toLowerCase() === nom.toLowerCase())) return echec('Ce salarié est déjà dans la liste.', 'nom');
    return faire(() => ok(sb.from('propositions').insert({ genre: 'salarie', valeur: nom })), 'Envoyé pour validation.', { cible: null, brouillon: null });
  },
  heures: f => {
    const j = lire(f.elements.jours.value, 31), t = lire(f.elements.hj.value, 24), s = D.e.sal.find(x => x.id === S.cible), m = S.mois, avant = s.h[m];
    if (j === null || Math.round(j * 10) !== j * 10) return echec('Les jours doivent être un nombre entre 0 et 31, par exemple 12 ou 12,5.', 'jours');
    if (t === null) return echec('Les heures par jour doivent être un nombre entre 0 et 24.', 'hj');
    const ancienne = D.e.dem.find(d => d.genre === 'heures' && d.etat === 'attente' && d.salarie_id === s.id && d.m === m), pareil = avant && avant[0] === j && avant[1] === t;
    if (pareil && !ancienne) { vers({ cible: null, brouillon: null }); return dire('Aucun changement à envoyer.'); }
    return faire(async () => {
      if (ancienne) await ok(sb.from('propositions').delete().eq('id', ancienne.id));
      if (!pareil) await ok(sb.from('propositions').insert({ genre: 'heures', salarie_id: s.id, mois: m + '-01', jours: j, heures_jour: t }));
    }, pareil ? 'Proposition annulée.' : 'Envoyé pour validation.', { cible: null, brouillon: null });
  },
  fiche: f => {
    const change = [];
    for (const c of Object.keys(CHAMPS)) {
      const val = f.elements[c].value.trim(), deja = D.e.dem.find(d => d.champ === c && d.etat === 'attente');
      if (val !== (deja ? deja.apres : D.e.fiche[c])) change.push({ c, val, deja });
    }
    if (!change.length) { vers({ edit: false, brouillon: null }); return dire('Aucun changement à envoyer.'); }
    return faire(async () => {
      for (const { c, val, deja } of change) {
        if (deja) await ok(sb.from('propositions').delete().eq('id', deja.id));
        if (val !== D.e.fiche[c]) await ok(sb.from('propositions').insert({ genre: 'coordonnee', champ: c, valeur: val }));
      }
    }, 'Envoyé pour validation.', { edit: false, brouillon: null });
  },
  document: () => {
    const b = S.brouillon || {}, categorie = b.categorie || 'bulletin', nom = (b.titre || '').trim(), f = S.fichiers[0];
    if (!b.e) return echec('Choisissez le client.', 'e');
    if (categorie !== 'facture' && !b.salarie_id) return echec('Choisissez le salarié.', 'salarie_id');
    if (!nom) return echec('Donnez un nom au document.', 'titre');
    if (!f) return echec('Choisissez le fichier.', 'fichier');
    if (refusFichier(f)) return echec(refusFichier(f), 'fichier');
    return faire(() => ajouterDocument({ e: b.e, categorie, salarie_id: categorie === 'facture' ? null : b.salarie_id, nom }, f), 'Document ajouté.', { ajout: false, fichiers: [], brouillon: null });
  }
};
document.addEventListener('submit', async ev => {
  ev.preventDefault();
  const f = ev.target, genre = f.dataset.f;
  if (!F[genre]) return;
  if (cx) return connecter(F[genre], f.querySelector('.bt.or'))(f);
  if (D.e && D.role === 'gestionnaire') return dire('Aperçu : seul le client peut envoyer depuis son espace.');
  return F[genre](f);
});

rendre();
reprendre();
