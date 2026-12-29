/**
 * ROTTA – envoi de mails depuis VOTRE boîte Google.
 *
 * À coller dans un NOUVEAU projet Apps Script (script.google.com), à part de celui du Drive, avec le compte Google
 * dont l'adresse doit apparaître comme expéditeur.
 * Ce script peut seulement ENVOYER : il ne lit pas votre boîte. L'accès est protégé par un jeton secret.
 */
const TAILLE_MAX = 18 * 1024 * 1024;

function doPost(e) {
  let req;
  try {
    req = JSON.parse(e.postData.contents);
  } catch (err) {
    return reponse({ ok: false, erreur: 'requête invalide' });
  }
  const jeton = PropertiesService.getScriptProperties().getProperty('JETON');
  if (!jeton || !req || typeof req.jeton !== 'string' || !egal(req.jeton, jeton)) {
    Utilities.sleep(1000);
    return reponse({ ok: false, erreur: 'jeton refusé (vérifiez MAIL_JETON)' });
  }
  if (req.action !== 'envoyer') return reponse({ ok: false, erreur: 'action inconnue' });
  const verrou = LockService.getScriptLock();
  try {
    verrou.waitLock(30000);
    return reponse(envoyer(req));
  } catch (err) {
    return reponse({ ok: false, erreur: String(err).slice(0, 200) });
  } finally {
    verrou.releaseLock();
  }
}

function doGet() {
  return reponse({ ok: false, erreur: 'non autorisé' });
}

function envoyer(req) {
  const a = String(req.a || '');
  if (!/^[A-Za-z0-9._%+'\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$/.test(a)) return { ok: false, erreur: 'adresse invalide' };
  const ref = String(req.ref || '');
  if (!/^[a-f0-9]{8,40}$/.test(ref)) return { ok: false, erreur: 'référence invalide' };
  const cache = CacheService.getScriptCache();
  if (cache.get(ref)) return { ok: true, deja: true }; // nouvel essai après une réponse perdue : un seul mail

  let total = 0;
  const pieces = (req.pieces || []).map(p => {
    const octets = Utilities.base64Decode(p.donnees);
    total += octets.length;
    const nom = String(p.nom || 'document').replace(/[\\/:*?"<>|\u0000-\u001f]/g, ' ').slice(0, 150);
    return Utilities.newBlob(octets, p.type || 'application/octet-stream', nom);
  });
  if (!pieces.length) return { ok: false, erreur: 'aucun document' };
  if (total > TAILLE_MAX) return { ok: false, erreur: 'documents trop volumineux' };
  if (MailApp.getRemainingDailyQuota() < 1) return { ok: false, erreur: 'limite Google du jour atteinte, réessayez demain' };

  MailApp.sendEmail({
    to: a,
    subject: String(req.objet || '').replace(/[\r\n]+/g, ' ').slice(0, 200),
    body: String(req.message || '').slice(0, 20000),
    attachments: pieces
  });
  cache.put(ref, '1', 21600);
  return { ok: true };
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

/** À lancer UNE fois (bouton ▶ Exécuter) : crée le jeton secret, affiché dans le journal. N'envoie aucun mail. */
function initialiser() {
  const jeton = Utilities.getUuid().replace(/-/g, '') + Utilities.getUuid().replace(/-/g, '');
  PropertiesService.getScriptProperties().setProperty('JETON', jeton);
  MailApp.getRemainingDailyQuota(); // fait demander l'autorisation d'envoyer dès maintenant
  Logger.log('Jeton à copier dans les Secrets Streamlit (MAIL_JETON) : ' + jeton);
}
