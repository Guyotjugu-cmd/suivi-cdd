/**
 * ROTTA – réception des documents comptables dans votre Google Drive.
 *
 * À coller dans un projet Apps Script (script.google.com) créé avec VOTRE compte Google.
 * Les fichiers sont enregistrés dans VOTRE Drive, dossier « ROTTA – Comptabilité ».
 * L'accès est protégé par un jeton secret (créé par la fonction initialiser()).
 */
const DOSSIER_RACINE = 'ROTTA – Comptabilité';
const TAILLE_MAX = 20 * 1024 * 1024; // 20 Mo

function doPost(e) {
  let req;
  try {
    req = JSON.parse(e.postData.contents);
  } catch (err) {
    return reponse({ ok: false, erreur: 'requête invalide' });
  }
  const jeton = PropertiesService.getScriptProperties().getProperty('JETON');
  if (!jeton || typeof req.jeton !== 'string' || !egal(req.jeton, jeton)) {
    Utilities.sleep(1000);
    return reponse({ ok: false, erreur: 'non autorisé' });
  }
  try {
    if (req.action === 'deposer') return reponse(deposer(req));
    if (req.action === 'lister') return reponse({ ok: true, fichiers: lister(Math.min(req.max || 15, 50)) });
    if (req.action === 'test') return reponse({ ok: true, dossier: racine().getUrl() });
    return reponse({ ok: false, erreur: 'action inconnue' });
  } catch (err) {
    return reponse({ ok: false, erreur: String(err).slice(0, 200) });
  }
}

function doGet() {
  return reponse({ ok: false, erreur: 'non autorisé' });
}

function deposer(req) {
  const octets = Utilities.base64Decode(req.donnees);
  if (octets.length > TAILLE_MAX) return { ok: false, erreur: 'fichier trop volumineux' };
  const nom = String(req.nom || 'document').replace(/[\\/:*?"<>|\u0000-\u001f]/g, '_').slice(0, 150);
  const dossier = sousDossier((req.chemin || []).map(n => String(n).replace(/[\\/]/g, '_').slice(0, 60)));
  const fichier = dossier.createFile(Utilities.newBlob(octets, req.type || 'application/octet-stream', nom));
  if (req.description) fichier.setDescription(String(req.description).slice(0, 500));
  return { ok: true, id: fichier.getId(), url: fichier.getUrl(), nom: fichier.getName() };
}

function racine() {
  const it = DriveApp.getRootFolder().getFoldersByName(DOSSIER_RACINE);
  return it.hasNext() ? it.next() : DriveApp.getRootFolder().createFolder(DOSSIER_RACINE);
}

function sousDossier(chemin) {
  let d = racine();
  chemin.forEach(n => {
    const it = d.getFoldersByName(n);
    d = it.hasNext() ? it.next() : d.createFolder(n);
  });
  return d;
}

function lister(max) {
  const tous = [];
  (function parcourir(dossier, chemin, profondeur) {
    const fichiers = dossier.getFiles();
    while (fichiers.hasNext()) {
      const f = fichiers.next();
      tous.push({ nom: f.getName(), url: f.getUrl(), date: f.getDateCreated().toISOString(), dossier: chemin });
    }
    if (profondeur > 4) return;
    const sous = dossier.getFolders();
    while (sous.hasNext()) {
      const s = sous.next();
      parcourir(s, chemin ? chemin + ' / ' + s.getName() : s.getName(), profondeur + 1);
    }
  })(racine(), '', 0);
  tous.sort((a, b) => (a.date < b.date ? 1 : -1));
  return tous.slice(0, max);
}

function egal(a, b) {
  if (a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}

function reponse(objet) {
  return ContentService.createTextOutput(JSON.stringify(objet)).setMimeType(ContentService.MimeType.JSON);
}

/** À lancer UNE fois (bouton ▶ Exécuter) : crée le dossier et le jeton secret, affiché dans le journal. */
function initialiser() {
  const jeton = Utilities.getUuid().replace(/-/g, '') + Utilities.getUuid().replace(/-/g, '');
  PropertiesService.getScriptProperties().setProperty('JETON', jeton);
  racine();
  Logger.log('Jeton à copier dans les Secrets Streamlit (DRIVE_JETON) : ' + jeton);
}
