"""Téléchargements quand ROTTA est ouverte depuis l'écran d'accueil d'un iPhone ou d'un iPad.

Dans ce mode, iOS ouvre le fichier téléchargé en plein écran sans aucun bouton pour revenir : l'application reste
bloquée dessus (défaut connu de Safari : https://bugs.webkit.org/show_bug.cgi?id=236943).
On retient donc le téléchargement et on affiche une petite fenêtre avec « Enregistrer ou envoyer », qui ouvre le
menu de partage d'iOS (Fichiers, Mail…), et « Fermer ».
Ailleurs (Safari, ordinateur), le téléchargement normal n'est pas modifié.
"""
from __future__ import annotations

CSS = """
<style>
#rotta-fichier { margin: auto; width: min(420px, calc(100vw - 32px)); box-sizing: border-box; padding: 24px;
  border: none; border-radius: 16px; background: #FFFFFF; color: #3A3A44; font-family: inherit; }
#rotta-fichier::backdrop { background: rgba(23, 42, 73, .55); }
#rotta-fichier h2 { margin: 0 0 6px; padding: 0; font-size: 1.3rem; font-weight: 700; color: #172A49; }
#rotta-fichier p { margin: 0 0 18px; line-height: 1.45; overflow-wrap: anywhere; }
#rotta-fichier button { display: block; width: 100%; min-height: 50px; margin-top: 10px; border-radius: 10px;
  font: inherit; font-weight: 500; cursor: pointer; border: 1px solid #DAD9DE; background: #FFFFFF; color: #172A49; }
#rotta-fichier button.principal { border-color: #D6A03E; background: #D6A03E; font-weight: 700; }
#rotta-fichier button:active { filter: brightness(.94); }
#rotta-fichier button:focus-visible { outline: 3px solid #172A49; outline-offset: 2px; }
#rotta-fichier button[hidden] { display: none; }
</style>
"""

JS = r"""
<script>
(function () {
  if (window.__rottaFichier || navigator.standalone !== true) return;   // écran d'accueil iPhone / iPad seulement
  window.__rottaFichier = true;

  const fen = document.createElement('dialog');
  fen.id = 'rotta-fichier';
  fen.setAttribute('aria-labelledby', 'rotta-fichier-titre');
  // pas de balises HTML écrites dans ce script : Streamlit supprimerait le script entier
  const ajouter = (balise, texte) => {
    const el = document.createElement(balise); el.textContent = texte || ''; fen.appendChild(el); return el;
  };
  const titre = ajouter('h2'), texte = ajouter('p'), action = ajouter('button'), fermer = ajouter('button', 'Fermer');
  titre.id = 'rotta-fichier-titre';
  texte.setAttribute('aria-live', 'polite');
  action.type = fermer.type = 'button';
  action.className = 'principal';
  document.body.appendChild(fen);
  let demande = 0;                                    // un fichier fermé avant la fin ne doit plus rien afficher

  function montrer(t, p, bouton, faire) {
    titre.textContent = t; texte.textContent = p;
    action.hidden = !bouton; action.textContent = bouton || ''; action.onclick = faire || null;
  }
  fermer.onclick = () => fen.close();
  fen.addEventListener('close', () => { demande++; action.onclick = null; });
  // Une fenêtre de Streamlit ouverte derrière se ferme dès qu'on touche hors d'elle, et avale ce toucher. On prend
  // donc les événements de cette fenêtre avant elle (window, phase de capture) et on lance le bouton nous-mêmes.
  ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'touchstart', 'touchend', 'click', 'focusin'].forEach(n =>
    window.addEventListener(n, e => {
      if (!fen.open || !fen.contains(e.target)) return;
      e.stopImmediatePropagation();
      const bouton = n === 'click' && e.target.closest('button');
      if (bouton && bouton.onclick) bouton.onclick();
    }, { capture: true, passive: true }));
  // la touche Échap ferme cette fenêtre-ci, pas celle de derrière
  window.addEventListener('keydown', e => {
    if (!fen.open) return;
    e.stopImmediatePropagation();
    if (e.key === 'Escape') { e.preventDefault(); fen.close(); }
  }, { capture: true });

  // le lien de Streamlit n'a souvent pas de nom : il est dans la réponse du serveur
  function nomServeur(rep) {
    const d = rep.headers.get('Content-Disposition') || '';
    const utf8 = d.match(/filename\*=UTF-8''([^;]+)/i), simple = d.match(/filename="?([^";]+)"?/i);
    try { return utf8 ? decodeURIComponent(utf8[1]) : simple ? simple[1] : ''; } catch (e) { return ''; }
  }

  async function preparer(url, nom) {
    const moi = ++demande;
    // une page ouverte à part garde, elle, le bouton « OK » d'iOS pour revenir
    const autrePage = () => { window.open(url, '_blank'); fen.close(); };
    montrer('Préparation du fichier', nom || 'Un instant…');
    if (!fen.open) fen.showModal();
    // une fenêtre Streamlit déjà ouverte neutralise tout ce qui est hors d'elle, donc aussi celle-ci
    fen.removeAttribute('inert'); fen.removeAttribute('aria-hidden');
    let fichier;
    try {
      const rep = await fetch(url);
      if (!rep.ok) throw new Error(rep.status);
      const contenu = await rep.blob();
      nom = nom || nomServeur(rep) || 'document';
      fichier = new File([contenu], nom, { type: contenu.type || 'application/octet-stream' });
    } catch (e) {
      if (moi === demande) montrer('Fichier non récupéré', 'Vérifiez la connexion, puis réessayez.',
                                   'Réessayer', () => preparer(url, nom));
      return;
    }
    if (moi !== demande) return;
    if (!(navigator.canShare && navigator.canShare({ files: [fichier] }))) {
      montrer('Fichier prêt', nom, 'Ouvrir dans une autre page', autrePage);
      return;
    }
    // le menu de partage d'iOS exige un toucher : il s'ouvre donc depuis ce bouton, pas tout seul
    montrer('Fichier prêt', nom, 'Enregistrer ou envoyer', async () => {
      try {
        await navigator.share({ files: [fichier] });
        if (moi === demande) fen.close();
      } catch (e) {
        if (e.name !== 'AbortError' && moi === demande)     // AbortError : menu refermé sans rien choisir
          montrer('Partage impossible', nom, 'Ouvrir dans une autre page', autrePage);
      }
    });
  }

  // Streamlit télécharge en « cliquant » sur un lien créé pour l'occasion
  const clicOrigine = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () {
    if (this.hasAttribute('download') && this.href) preparer(this.href, this.download);
    else clicOrigine.call(this);
  };
})();
</script>
"""
