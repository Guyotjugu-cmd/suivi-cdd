/**
 * ROTTA – envoi de mails depuis VOTRE boîte Google.
 *
 * À coller dans un NOUVEAU projet Apps Script (script.google.com), à part de celui du Drive, avec le compte Google
 * dont l'adresse doit apparaître comme expéditeur.
 * Ce script peut seulement ENVOYER : il ne lit pas votre boîte. L'accès est protégé par un jeton secret.
 * Il tient aussi la liste des personnes désinscrites des newsletters : il refuse de leur en envoyer.
 */
const TAILLE_MAX = 18 * 1024 * 1024;
const RESERVE = 10; // envois gardés chaque jour pour les factures
const ADRESSE = /^[A-Za-z0-9._%+'\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$/;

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
  const actions = { envoyer: envoyer, envoyerCopie: envoyer, newsletter: newsletter, desinscrits: desinscrits, desinscrire: retirer };
  if (!Object.prototype.hasOwnProperty.call(actions, req.action)) return reponse({ ok: false, erreur: 'action inconnue' });
  const verrou = LockService.getScriptLock();
  try {
    verrou.waitLock(30000);
    return reponse(actions[req.action](req));
  } catch (err) {
    return reponse({ ok: false, erreur: String(err).slice(0, 200) });
  } finally {
    verrou.releaseLock();
  }
}

/** Page ouverte par le lien « Se désinscrire ». Rien n'est enregistré avant l'appui sur le bouton. */
function doGet(e) {
  const cle = String((e && e.parameter && e.parameter.d) || '');
  if (!cle) return reponse({ ok: false, erreur: 'non autorisé' });
  const email = adresseDuLien(cle);
  const style = '<style>body{font:17px/1.5 Arial,sans-serif;color:#172A49;max-width:480px;margin:15vh auto;padding:0 20px;' +
    'text-align:center}button{font:inherit;background:#172A49;color:#fff;border:0;border-radius:10px;padding:14px 22px}</style>';
  const contenu = !email ? '<p>Ce lien n\'est plus valable. Répondez simplement au mail reçu pour vous désinscrire.</p>' :
    '<p id="t">Ne plus recevoir de newsletter à l\'adresse<br><b>' + email.replace(/&/g, '&amp;').replace(/'/g, '&#39;') + '</b> ?</p>' +
    '<button id="b">Me désinscrire</button><script>var b=document.getElementById("b"),t=document.getElementById("t");' +
    'b.onclick=function(){b.disabled=true;google.script.run.withSuccessHandler(function(){b.remove();' +
    't.textContent="C\'est fait, vous ne recevrez plus de newsletter."}).withFailureHandler(function(){b.disabled=false;' +
    't.textContent="La désinscription n\'a pas fonctionné. Réessayez, ou répondez au mail reçu."})' +
    '.desinscrireParLien(' + JSON.stringify(cle).replace(/</g, '\\u003c') + ')}</script>';
  return HtmlService.createHtmlOutput(style + contenu).setTitle('Désinscription')
    .addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

/** Appelée par la page ci-dessus : le lien signé prouve qu'il vient d'un mail reçu. */
function desinscrireParLien(cle) {
  const email = adresseDuLien(String(cle || ''));
  if (!email) throw new Error('lien invalide');
  noterDesinscription(email);
  return true;
}

function signature(email) {
  const jeton = PropertiesService.getScriptProperties().getProperty('JETON');
  return Utilities.base64EncodeWebSafe(Utilities.computeHmacSha256Signature('desinscription|' + email, jeton)).replace(/=+$/, '');
}

function cleDuLien(email) {
  return Utilities.base64EncodeWebSafe(email).replace(/=+$/, '') + '.' + signature(email);
}

function adresseDuLien(cle) {
  const m = /^([A-Za-z0-9_\-]{4,400})\.([A-Za-z0-9_\-]{20,80})$/.exec(cle);
  if (!m) return '';
  try {
    const email = Utilities.newBlob(Utilities.base64DecodeWebSafe(m[1] + '==='.slice((m[1].length + 3) % 4))).getDataAsString();
    return ADRESSE.test(email) && egal(m[2], signature(email)) ? email : '';
  } catch (err) {
    return '';
  }
}

function noterDesinscription(email) {
  PropertiesService.getScriptProperties().setProperty('NON|' + email.toLowerCase(), new Date().toISOString().slice(0, 10));
}

function desinscrits() {
  const cles = Object.keys(PropertiesService.getScriptProperties().getProperties());
  return { ok: true, adresses: cles.filter(k => k.indexOf('NON|') === 0).map(k => k.slice(4)),
    reste: Math.max(0, MailApp.getRemainingDailyQuota() - RESERVE) };
}

/** Désinscription demandée autrement (réponse au mail, téléphone) et notée depuis ROTTA. */
function retirer(req) {
  const a = String(req.a || '');
  if (!ADRESSE.test(a)) return { ok: false, erreur: 'adresse invalide' };
  noterDesinscription(a);
  return { ok: true };
}

/**
 * Une newsletter pour quelques clients : un mail séparé par client, donc personne ne voit les autres adresses.
 * Renvoie l'état de chacun : envoye, desinscrit, limite (à reprendre demain) ou erreur.
 */
function newsletter(req) {
  const lien = String(req.lien || '');
  if (!/^https:\/\/script\.google\.com\/[A-Za-z0-9_\-\/.]+\/exec$/.test(lien)) return { ok: false, erreur: 'adresse du script invalide' };
  const corps = String(req.html || ''), texte = String(req.texte || '');
  const marque = '{{unsubscribe_url}}';
  if (corps.indexOf(marque) < 0) return { ok: false, erreur: 'lien de désinscription absent' };
  const clients = req.clients || [];
  if (!clients.length || clients.length > 20) return { ok: false, erreur: 'liste de clients invalide' };
  const images = {};
  (req.images || []).forEach(i => { images[i.cid] = Utilities.newBlob(Utilities.base64Decode(i.donnees), i.type, i.cid); });
  const cache = CacheService.getScriptCache();
  const props = PropertiesService.getScriptProperties();

  const etats = clients.map(c => {
    const a = String(c.a || ''), ref = String(c.ref || '');
    try {
      if (!ADRESSE.test(a) || !/^[a-f0-9]{8,40}$/.test(ref)) return { ref: ref, etat: 'erreur', detail: 'adresse invalide' };
      if (props.getProperty('NON|' + a.toLowerCase())) return { ref: ref, etat: 'desinscrit' };
      if (cache.get(ref)) return { ref: ref, etat: 'envoye' }; // déjà parti lors d'un essai précédent
      if (MailApp.getRemainingDailyQuota() <= RESERVE) return { ref: ref, etat: 'limite' };
      const url = lien + '?d=' + cleDuLien(a);
      MailApp.sendEmail({
        to: a,
        name: String(req.expediteur || '').replace(/[\r\n<>"]+/g, ' ').slice(0, 80),
        subject: String(req.objet || '').replace(/[\r\n]+/g, ' ').slice(0, 200),
        body: texte.split(marque).join(url),
        htmlBody: corps.split(marque).join(url),
        inlineImages: images
      });
      cache.put(ref, '1', 21600);
      return { ref: ref, etat: 'envoye' };
    } catch (err) {
      return { ref: ref, etat: 'erreur', detail: String(err).slice(0, 150) };
    }
  });
  return { ok: true, etats: etats };
}

function envoyer(req) {
  const a = String(req.a || '');
  if (!ADRESSE.test(a)) return { ok: false, erreur: 'adresse invalide' };
  const cc = String(req.cc || ''); // copie visible à l'entreprise qui émet la facture
  if (cc && !ADRESSE.test(cc)) return { ok: false, erreur: 'adresse en copie invalide' };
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
  if (MailApp.getRemainingDailyQuota() < (cc ? 2 : 1)) return { ok: false, erreur: 'limite Google du jour atteinte, réessayez demain' };

  MailApp.sendEmail({
    ...(cc ? { cc: cc } : {}),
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
