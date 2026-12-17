"""Animations de l'interface, adaptées à l'iPad (doigt) comme à la souris ou au trackpad.

Reprend les effets « pro » des sites web modernes, sans toucher aux données :
1. Retour visuel au toucher / survol (boutons, cartes, tuiles)
2. Apparition douce des cartes au défilement (scroll reveal)
3. Barre Entreprise / Mois collante et floutée quand on descend (sticky nav)
4. Bouton « remonter en haut » qui apparaît quand on a défilé
5. Défilement fluide
6. Listes déroulantes qui s'ouvrent en glissant
7. Onglet actif de la barre du bas qui « rebondit »
8. Halo lumineux qui suit le doigt ou le curseur sur les bandeaux sombres (spotlight)
9. Légère inclinaison 3D des tuiles sous le curseur (tilt, seulement à la souris / au trackpad)
10. Entrée en fondu des pages
11. Chiffres des cartes qui défilent jusqu'à leur valeur
12. Boutons aimantés : attirés par le curseur (souris ou trackpad), ils reviennent en place quand on s'éloigne

Tout est coupé si l'appareil demande « Réduire les animations » (Réglages › Accessibilité).
"""
from __future__ import annotations

CSS = """
<style>
@media (prefers-reduced-motion: no-preference) {
  /* 5. Défilement fluide */
  [data-testid="stMain"] { scroll-behavior: smooth; }

  /* 10. Entrée en fondu des pages */
  @keyframes rotta-entree { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: none; } }
  .entete, .bandeau { animation: rotta-entree .45s cubic-bezier(.2,.7,.2,1) both; }
  .st-key-contexte { animation: rotta-entree .45s .06s cubic-bezier(.2,.7,.2,1) both; }

  /* 2. Apparition des cartes : en cascade à l'ouverture d'une page, puis au fil du défilement
     (le JavaScript plus bas pose data-rotta="attend" puis "entre") */
  @keyframes rotta-apparait { from { opacity: 0; transform: translateY(38px) scale(.96); }
                              to { opacity: 1; transform: none; } }
  [data-rotta="attend"] { opacity: 0; transform: translateY(38px) scale(.96); }
  [data-rotta="entre"] { animation: rotta-apparait .65s cubic-bezier(.16,.8,.24,1.05) both;
                         animation-delay: var(--rotta-delai, 0s); }

  /* 1. Retour visuel : tout ce qui se touche réagit */
  .stButton button, .stDownloadButton button, .stLinkButton a, [data-testid="stBaseButton-pills"],
  [data-testid="stBaseButton-segmented_control"], [data-testid="stBaseButton-pillsActive"],
  [data-testid="stBaseButton-segmented_controlActive"] {
    transition: transform .18s cubic-bezier(.3,.7,.4,1.4), translate .45s cubic-bezier(.2,.9,.3,1.25),
                box-shadow .2s ease, background-color .2s ease, filter .2s ease;
  }
  .stButton button:active, .stDownloadButton button:active, .stLinkButton a:active,
  [data-testid^="stBaseButton-pills"]:active, [data-testid^="stBaseButton-segmented_control"]:active {
    transform: scale(.93); filter: brightness(.95);
  }
  .carte-info, [data-testid="stMetric"], .affiche, [class*="st-key-tuile_"], [class*="st-key-choix_"] {
    transition: transform .25s cubic-bezier(.2,.7,.2,1), box-shadow .25s ease;
  }
  .carte-info:active, [data-testid="stMetric"]:active, [class*="st-key-tuile_"]:active, [class*="st-key-choix_"]:active { transform: scale(.97); }
  @media (hover: hover) {
    .stButton button:hover, .stDownloadButton button:hover, .stLinkButton a:hover { transform: translateY(-2px);
      box-shadow: 0 8px 18px rgba(23, 42, 73, .14); }
    .st-key-nav button:hover { transform: translateY(-2px); box-shadow: none; }
    .carte-info:hover, [data-testid="stMetric"]:hover, .affiche:hover {
      transform: translateY(-3px); box-shadow: 0 12px 26px rgba(23, 42, 73, .12); }
  }

  /* 7. Onglet actif de la barre du bas : petit rebond quand on change de page */
  @keyframes rotta-rebond { 0% { transform: scale(.86); } 55% { transform: scale(1.06); } 100% { transform: scale(1); } }
  .st-key-nav button[kind="primary"] { animation: rotta-rebond .42s cubic-bezier(.3,.7,.4,1.3); }
  .st-key-nav button[kind="primary"] [data-testid="stIconMaterial"] { animation: rotta-rebond .5s .05s both; }

  /* 6. Listes déroulantes et menus : ouverture en glissant */
  @keyframes rotta-menu { from { opacity: 0; transform: translateY(-6px) scale(.98); } to { opacity: 1; transform: none; } }
  [data-baseweb="popover"] > div { animation: rotta-menu .18s cubic-bezier(.2,.7,.2,1); transform-origin: top center; }
  [data-testid="stExpanderDetails"] { animation: rotta-menu .25s cubic-bezier(.2,.7,.2,1); }

  /* Fenêtres (voir un document, supprimer…) */
  [role="dialog"] { animation: rotta-apparait .3s cubic-bezier(.2,.7,.2,1); }
}

/* 3. Barre Entreprise / Mois : reste en haut, floutée, quand on descend */
[data-testid="stLayoutWrapper"]:has(> .st-key-contexte) { position: sticky; top: 3.4rem; z-index: 99; }
.st-key-contexte { transition: box-shadow .25s ease, background .25s ease; }
.st-key-contexte.colle { background: rgba(255, 255, 255, .82) !important; backdrop-filter: blur(14px) saturate(1.4);
  -webkit-backdrop-filter: blur(14px) saturate(1.4); box-shadow: 0 10px 28px rgba(23, 42, 73, .14) !important; }

/* 8. Halo lumineux sur les bandeaux sombres (suit le doigt ou le curseur) */
.bandeau::before { content: ""; position: absolute; inset: 0; pointer-events: none; opacity: var(--halo, 0);
  background: radial-gradient(260px circle at var(--hx, 50%) var(--hy, 50%), rgba(217, 164, 58, .28), transparent 65%);
  transition: opacity .35s ease; }

/* 4. Bouton « remonter en haut » */
#rotta-haut { position: fixed; right: 22px; bottom: 104px; z-index: 999991; width: 50px; height: 50px;
  border-radius: 50%; border: none; background: var(--nuit, #172A49); color: var(--or, #D9A43A);
  font-size: 1.5rem; line-height: 50px; text-align: center; cursor: pointer;
  box-shadow: 0 10px 24px rgba(23, 42, 73, .28); opacity: 0; transform: translateY(16px) scale(.8);
  pointer-events: none; transition: opacity .25s ease, transform .3s cubic-bezier(.3,.7,.4,1.4); }
#rotta-haut.visible { opacity: 1; transform: none; pointer-events: auto; }
#rotta-haut:active { transform: scale(.9); }
#rotta-haut { transition: opacity .25s ease, transform .3s cubic-bezier(.3,.7,.4,1.4), translate .45s cubic-bezier(.2,.9,.3,1.25); }
.st-key-rotta_anim { display: none !important; }
</style>
"""

JS = r"""
<script>
(function () {
  if (window.__rottaAnim) return;           // une seule installation par onglet du navigateur
  window.__rottaAnim = true;
  const calme = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const zone = () => document.querySelector('[data-testid="stMain"]') || document.scrollingElement;

  // Safari sur iPad n'applique l'effet d'appui (:active) que si la page écoute le toucher
  document.addEventListener('touchstart', () => {}, { passive: true });

  // 2. Apparition des cartes en cascade, puis au défilement + 11. chiffres qui défilent jusqu'à leur valeur
  const CARTES = '.carte-info, [data-testid="stMetric"], .affiche, [class*="st-key-tuile_"], ' +
    '[class*="st-key-choix_"], [class*="st-key-sal_"], [data-testid="stExpander"], [data-testid="stDataFrame"], ' +
    '[data-testid="stPlotlyChart"], [data-testid="stVegaLiteChart"], [data-testid="stArrowVegaLiteChart"]';
  const vues = new WeakSet();
  let cascade = 0, minuteur = null;
  const entrer = (el, delai) => {
    el.style.setProperty('--rotta-delai', delai + 's');
    el.dataset.rotta = 'entre';
    el.addEventListener('animationend', () => { delete el.dataset.rotta; el.style.removeProperty('--rotta-delai'); },
                        { once: true });
    const v = el.querySelector && el.querySelector('[data-testid="stMetricValue"]');
    if (v) setTimeout(() => compter(v), delai * 1000 + 120);
  };
  const io = 'IntersectionObserver' in window ? new IntersectionObserver(entrees => {
    entrees.forEach(e => { if (e.isIntersecting) { io.unobserve(e.target); entrer(e.target, 0); } });
  }, { rootMargin: '0px 0px -8% 0px' }) : null;
  function preparer(el) {
    if (vues.has(el) || el.closest('.st-key-nav')) return;
    vues.add(el);
    const r = el.getBoundingClientRect();
    if (r.top < innerHeight && r.bottom > 0) {                // à l'écran : en cascade
      el.dataset.rotta = 'attend';
      const d = Math.min(cascade++ * 0.06, 0.6);
      requestAnimationFrame(() => entrer(el, d));
      clearTimeout(minuteur); minuteur = setTimeout(() => { cascade = 0; }, 400);
    } else if (io) {                                          // plus bas : quand on y arrive
      el.dataset.rotta = 'attend'; io.observe(el);
      setTimeout(() => { if (el.dataset.rotta === 'attend' && !el.isConnected) io.unobserve(el); }, 30000);
    }
  }
  function compter(v) {                                       // 0 → valeur, puis le texte exact d'origine
    // on modifie le nœud texte existant (sans le remplacer) pour que la page puisse encore le mettre à jour
    const w = document.createTreeWalker(v, NodeFilter.SHOW_TEXT);
    let noeud = null;
    while (w.nextNode()) { if (/\d/.test(w.currentNode.nodeValue)) { noeud = w.currentNode; break; } }
    if (!noeud) return;
    const fin = noeud.nodeValue, m = fin.match(/-?\d[\d\s\u202f\u00a0]*(?:,(\d+))?/);
    if (!m) return;
    const cible = parseFloat(m[0].replace(/[\s\u202f\u00a0]/g, '').replace(',', '.'));
    if (!isFinite(cible) || cible === 0) return;
    const dec = m[1] ? m[1].length : 0, t0 = performance.now(), duree = 900;
    let ecrit = null;
    const fmt = n => n.toLocaleString('fr-FR', { minimumFractionDigits: dec, maximumFractionDigits: dec });
    (function pas(t) {
      if (ecrit !== null && noeud.nodeValue !== ecrit) return;  // la page a changé la valeur : on s'arrête
      const k = Math.min(1, (t - t0) / duree), e = 1 - Math.pow(1 - k, 3);
      ecrit = k < 1 ? fin.replace(m[0], fmt(cible * e)) : fin;
      noeud.nodeValue = ecrit;
      if (k < 1) requestAnimationFrame(pas);
    })(t0);
  }
  if (!calme) {
    const balayer = () => document.querySelectorAll(CARTES).forEach(preparer);
    new MutationObserver(() => requestAnimationFrame(balayer))
      .observe(document.body, { childList: true, subtree: true });
    balayer();
  }

  // 4. Bouton « remonter en haut »
  const haut = document.createElement('button');
  haut.id = 'rotta-haut'; haut.type = 'button'; haut.setAttribute('aria-label', 'Remonter en haut de la page');
  haut.textContent = '↑';
  haut.addEventListener('click', () => zone().scrollTo({ top: 0, behavior: calme ? 'auto' : 'smooth' }));
  document.body.appendChild(haut);

  // 3. Barre collante : ombre et flou seulement une fois qu'on a défilé
  let attente = false;
  function surDefilement() {
    if (attente) return; attente = true;
    requestAnimationFrame(() => {
      attente = false;
      const y = zone().scrollTop || 0;
      haut.classList.toggle('visible', y > 200);
      document.querySelectorAll('.st-key-contexte').forEach(b => b.classList.toggle('colle', y > 120));
    });
  }
  document.addEventListener('scroll', surDefilement, { capture: true, passive: true });

  // 8. Halo qui suit le doigt / le curseur sur les bandeaux sombres
  function halo(e) {
    const b = e.target.closest && e.target.closest('.bandeau');
    if (!b) return;
    const r = b.getBoundingClientRect();
    b.style.setProperty('--hx', (e.clientX - r.left) + 'px');
    b.style.setProperty('--hy', (e.clientY - r.top) + 'px');
    b.style.setProperty('--halo', '1');
    clearTimeout(b.__haloFin);
    if (e.pointerType !== 'mouse') b.__haloFin = setTimeout(() => b.style.setProperty('--halo', '0'), 900);
  }
  if (!calme) {
    document.addEventListener('pointermove', halo, { passive: true });
    document.addEventListener('pointerdown', halo, { passive: true });
    document.addEventListener('pointerout', e => {
      const b = e.target.closest && e.target.closest('.bandeau');
      if (b && !b.contains(e.relatedTarget)) b.style.setProperty('--halo', '0');
    }, { passive: true });
  }

  // 9. Inclinaison 3D des tuiles, seulement avec une souris ou un trackpad (pas au doigt)
  const TUILES = '[class*="st-key-tuile_"], [class*="st-key-choix_"], .affiche';
  if (!calme && window.matchMedia('(any-hover: hover)').matches) {
    document.addEventListener('pointermove', e => {
      if (e.pointerType !== 'mouse') return;
      const t = e.target.closest && e.target.closest(TUILES);
      document.querySelectorAll('.rotta-incline').forEach(x => { if (x !== t) { x.classList.remove('rotta-incline'); x.style.transform = ''; } });
      if (!t) return;
      const r = t.getBoundingClientRect();
      const dx = (e.clientX - r.left) / r.width - .5, dy = (e.clientY - r.top) / r.height - .5;
      t.classList.add('rotta-incline');
      t.style.transform = `perspective(900px) rotateX(${(-dy * 5).toFixed(2)}deg) rotateY(${(dx * 6).toFixed(2)}deg) translateY(-3px)`;
    }, { passive: true });
  }

  // 12. Boutons aimantés : à l'approche du curseur, le bouton glisse vers lui, puis revient en place
  //     (propriété « translate », indépendante des autres effets ; souris / trackpad seulement)
  const AIMANTS = '.stButton button, .stDownloadButton button, .stLinkButton a, #rotta-haut, ' +
    '[data-testid^="stBaseButton-pills"], [data-testid^="stBaseButton-segmented_control"]';
  if (!calme && window.matchMedia('(any-hover: hover)').matches) {
    const attires = new Set();
    let pos = null, prevu = false;
    const relacher = b => { b.style.translate = ''; attires.delete(b); };
    function aimanter() {
      prevu = false;
      if (!pos) { attires.forEach(relacher); return; }
      const proches = new Set();
      document.querySelectorAll(AIMANTS).forEach(b => {
        if (b.disabled) return;
        const r = b.getBoundingClientRect();
        if (!r.width || r.bottom < 0 || r.top > innerHeight) return;
        const marge = 46;                                  // zone d'attraction autour du bouton
        const hors = Math.hypot(Math.max(r.left - pos.x, 0, pos.x - r.right), Math.max(r.top - pos.y, 0, pos.y - r.bottom));
        if (hors > marge) return;
        const force = 1 - hors / marge * .6;
        const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
        const kx = Math.min(.32, 70 / r.width), ky = Math.min(.38, 30 / r.height);
        const lim = b.closest('.st-key-nav') ? 7 : 14;
        const tx = Math.max(-lim, Math.min(lim, (pos.x - cx) * kx * force));
        const ty = Math.max(-lim * .7, Math.min(lim * .7, (pos.y - cy) * ky * force));
        b.style.translate = `${tx.toFixed(1)}px ${ty.toFixed(1)}px`;
        proches.add(b); attires.add(b);
      });
      attires.forEach(b => { if (!proches.has(b)) relacher(b); });
    }
    const planifier = () => { if (!prevu) { prevu = true; requestAnimationFrame(aimanter); } };
    document.addEventListener('pointermove', e => {
      if (e.pointerType !== 'mouse') return;
      pos = { x: e.clientX, y: e.clientY }; planifier();
    }, { passive: true });
    document.addEventListener('pointerleave', () => { pos = null; planifier(); }, { passive: true });
    document.addEventListener('scroll', () => { if (pos) planifier(); }, { capture: true, passive: true });
    document.addEventListener('pointerdown', e => {         // au clic : le bouton revient au centre
      const b = e.target.closest && e.target.closest(AIMANTS); if (b) relacher(b);
    }, { passive: true });
  }
})();
</script>
"""
