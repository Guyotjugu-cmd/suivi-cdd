// Lecture et écriture dans la base. C'est la base qui décide de ce que chacun voit (voir ../base.sql) ;
// les filtres d'ici ne servent qu'à ranger.
const { url, cle } = window.ROTTA;
// La session reste dans l'onglet : le fermer déconnecte.
export const sb = window.supabase.createClient(url, cle, {
  auth: { storage: window.sessionStorage, persistSession: true, autoRefreshToken: true, detectSessionInUrl: false }
});

/** Rend les données, ou lève l'erreur : jamais d'échec silencieux. */
export async function ok(requete) {
  const { data, error } = await requete;
  if (error) throw error;
  return data;
}

/** Toutes les lignes d'une table : l'API n'en donne que 1000 à la fois. */
async function lignes(table, ordre, filtre = q => q) {
  const res = [];
  for (;;) {
    let q = filtre(sb.from(table).select('*'));
    for (const c of ordre.split(',')) q = q.order(c);
    const page = await ok(q.range(res.length, res.length + 999));
    res.push(...page);
    if (page.length < 1000) return res;
  }
}

export const CHAMPS = { dirigeant: 'Dirigeant', telephone: 'Téléphone', email: 'E-mail', adresse: 'Adresse' };
const vide = () => ({ siret: '', forme_juridique: '', dirigeant: '', telephone: '', email: '', adresse: '' });
const ETATS = { attente: 'attente', validee: 'ok', refusee: 'refus', envoye: 'attente', traite: 'ok', refuse: 'refus' };
const douze = () => Array(12).fill(null);
const place = m => [+m.slice(0, 4), +m.slice(5, 7) - 1];

const proposition = p => ({
  id: p.id, e: p.entreprise_id, etat: ETATS[p.etat], le: p.cree_le, champ: p.champ, salarie_id: p.salarie_id,
  genre: { coordonnee: 'fiche', heures: 'heures', salarie: 'salarie' }[p.genre],
  m: p.mois?.slice(0, 7), apres: p.genre === 'heures' ? [+p.jours, +p.heures_jour] : p.valeur
});
const envoi = v => ({
  id: v.id, e: v.entreprise_id, etat: ETATS[v.etat], le: v.cree_le, genre: 'envoi', quoi: v.genre, note: v.note,
  salarie: v.salarie, ctype: v.type_contrat, debut: v.debut, fin: v.fin, poste: v.poste, lieu: v.lieu, fichiers: v.fichiers
});

/** Tout ce qu'il faut pour afficher une entreprise. */
export async function chargerEntreprise(id) {
  const de = q => q.eq('entreprise_id', id);
  const [[ent], [fiche], partages, salaries, contrats, heures, couts, documents, mois, clients, factures, devis, props, envois] = await Promise.all([
    lignes('entreprises', 'id', q => q.eq('id', id)), lignes('fiches', 'entreprise_id', de), lignes('partages', 'categorie', de),
    lignes('salaries', 'nom,id', de), lignes('contrats', 'debut,id', de), lignes('heures', 'salarie_id,mois', de),
    lignes('couts_salaries', 'salarie_id,mois', de), lignes('documents', 'ajoute_le,id', de), lignes('chiffres_mois', 'mois', de),
    lignes('ventes_par_client', 'annee,client', de), lignes('factures_a_encaisser', 'facture', de), lignes('devis_en_attente', 'devis', de),
    lignes('propositions', 'cree_le,id', de), lignes('envois', 'cree_le,id', de)]);
  if (!ent) return null;
  const parId = Object.fromEntries(salaries.map(s => [s.id, { id: s.id, nom: s.nom, h: {}, co: {}, ct: [] }]));
  for (const x of contrats) parId[x.salarie_id]?.ct.push(x);
  for (const x of heures) if (parId[x.salarie_id]) parId[x.salarie_id].h[x.mois.slice(0, 7)] = [+x.jours, +x.heures_jour];
  for (const x of couts) {
    const s = parId[x.salarie_id], [a, m] = place(x.mois);
    if (s) (s.co[a] ??= douze())[m] = [+x.net_verse, +x.part_ouvriere, +x.part_patronale];
  }
  const ca = {};
  for (const x of mois) {
    const [a, m] = place(x.mois), c = ca[a] ??= { ht: douze(), ttc: douze(), ach: douze() };
    for (const [ici, la] of [['ht', 'ventes_ht'], ['ttc', 'ventes_ttc'], ['ach', 'achats_ht']]) c[ici][m] = x[la] === null ? null : +x[la];
  }
  const cl = {};
  for (const x of clients) (cl[x.annee] ??= []).push([x.client, +x.ht]);
  return {
    id, nom: ent.nom, actif: ent.ouvert, au: ent.chiffres_au, fiche: { ...vide(), ...fiche },
    voit: Object.fromEntries(partages.map(p => [p.categorie, true])), sal: Object.values(parId), ca, cl,
    du: factures.map(f => ({ f: f.facture, c: f.client, d: f.emise_le, e: f.echeance, m: +f.reste_ttc })),
    dev: devis.map(d => +d.ht),
    docs: documents.reverse().map(d => ({ id: d.id, cat: d.categorie, nom: d.nom, qui: parId[d.salarie_id]?.nom, le: d.ajoute_le, chemin: d.chemin })),
    dem: [...props.map(proposition), ...envois.map(envoi)]
  };
}

/** Pour le gestionnaire : ses clients et ce qu'ils attendent de lui. */
export async function chargerClients() {
  const [ents, fiches, partages, salaries, props, envois] = await Promise.all([
    lignes('entreprises', 'nom,id'), lignes('fiches', 'entreprise_id'), lignes('partages', 'entreprise_id,categorie'),
    lignes('salaries', 'nom,id'), lignes('propositions', 'cree_le,id', q => q.eq('etat', 'attente')),
    lignes('envois', 'cree_le,id', q => q.eq('etat', 'envoye'))]);
  const clients = ents.map(e => ({
    id: e.id, nom: e.nom, actif: e.ouvert, fiche: { ...vide(), ...fiches.find(f => f.entreprise_id === e.id) },
    voit: Object.fromEntries(partages.filter(p => p.entreprise_id === e.id).map(p => [p.categorie, true])),
    sal: salaries.filter(s => s.entreprise_id === e.id).map(s => ({ id: s.id, nom: s.nom }))
  }));
  const dem = [...props.map(proposition), ...envois.map(envoi)].sort((a, b) => a.le < b.le ? -1 : 1);
  await Promise.all(dem.filter(d => d.genre === 'heures').map(async d => {
    const [x] = await ok(sb.from('heures').select('jours,heures_jour').eq('salarie_id', d.salarie_id).eq('mois', d.m + '-01'));
    d.avant = x ? [+x.jours, +x.heures_jour] : null;
  }));
  return { clients, dem };
}

// ---- fichiers
const TYPES = { pdf: 'application/pdf', jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp', heic: 'image/heic', heif: 'image/heif' };
const typeDe = f => TYPES[f.name.split('.').pop().toLowerCase()];
/** Nom accepté par l'espace de fichiers : lettres simples, chiffres, point et tirets. */
const nomSur = f => f.name.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^\w.-]+/g, '_').slice(-90);
export const refusFichier = f => !typeDe(f) ? `« ${f.name} » n'est ni un PDF ni une photo.` : f.size > 20971520 ? `« ${f.name} » dépasse 20 Mo.` : !f.size ? `« ${f.name} » est vide.` : '';
export const nomsJoints = l => l.map((f, i) => `${i + 1}-${nomSur(f)}`);

const deposer = async (espace, chemin, f) => ok(sb.storage.from(espace).upload(chemin, new Blob([f], { type: typeDe(f) }), { contentType: typeDe(f) }));

/** Envoie la demande puis ses fichiers. Rend les noms des fichiers qui n'ont pas pu partir. */
export async function envoyer(ligne, fichiers) {
  const noms = nomsJoints(fichiers);
  const v = await ok(sb.from('envois').insert({ ...ligne, fichiers: noms }).select('id,entreprise_id').single());
  const rates = [];
  for (const [i, f] of fichiers.entries()) {
    try { await deposer('envois', `${v.entreprise_id}/${v.id}/${noms[i]}`, f); } catch { rates.push(f.name); }
  }
  return rates;
}

/** Le gestionnaire range un document chez un client : le fichier d'abord, pour ne jamais montrer un document sans fichier. */
export async function ajouterDocument({ e, categorie, salarie_id, nom }, f) {
  const chemin = `${e}/${crypto.randomUUID()}-${nomSur(f)}`;
  await deposer('documents', chemin, f);
  try {
    await ok(sb.from('documents').insert({ entreprise_id: e, categorie, salarie_id, nom, chemin }));
  } catch (err) {
    await sb.storage.from('documents').remove([chemin]);
    throw err;
  }
}

/** Lien valable une minute : un lien copié ne sert à rien plus tard. */
export const lien = async (espace, chemin) => (await ok(sb.storage.from(espace).createSignedUrl(chemin, 60))).signedUrl;
