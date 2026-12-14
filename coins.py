"""Éditeur de coins tactile : la photo avec 4 poignées à déplacer au doigt (iPad) ou à la souris.

Renvoie les coins en fractions (0..1) de la largeur et de la hauteur de la photo,
dans l'ordre haut-gauche, haut-droit, bas-droit, bas-gauche.
"""
from __future__ import annotations

import base64

import streamlit as st

_CSS = """
.cadre { position: relative; width: fit-content; max-width: 100%; margin: 0 auto; touch-action: none;
         user-select: none; -webkit-user-select: none; border-radius: 14px; overflow: hidden;
         background: #0E1A30; }
.cadre img { display: block; width: auto; height: auto; max-width: 100%; max-height: 58vh;
             pointer-events: none; }
.cadre svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
.zone { fill: rgba(217, 164, 58, 0.18); stroke: #D9A43A; stroke-width: 2.5; vector-effect: non-scaling-stroke; }
.ombre { fill: rgba(14, 26, 48, 0.45); fill-rule: evenodd; }
.poignee { position: absolute; width: 44px; height: 44px; margin: -22px 0 0 -22px; border-radius: 50%;
           touch-action: none; cursor: grab; display: flex; align-items: center; justify-content: center; }
.poignee::after { content: ""; width: 22px; height: 22px; border-radius: 50%; background: #FFFFFF;
                  border: 4px solid #D9A43A; box-shadow: 0 2px 8px rgba(0,0,0,.45); }
.poignee.active::after { background: #D9A43A; border-color: #FFFFFF; transform: scale(1.25); }
.loupe { position: absolute; width: 120px; height: 120px; border-radius: 50%; border: 3px solid #FFFFFF;
         box-shadow: 0 4px 14px rgba(0,0,0,.5); background-repeat: no-repeat; pointer-events: none;
         display: none; }
.loupe::after { content: ""; position: absolute; left: 50%; top: 50%; width: 12px; height: 12px;
                margin: -6px 0 0 -6px; border: 2px solid #D9A43A; border-radius: 50%; }
"""

_JS = """
export default function(component) {
  const { data, parentElement, setStateValue } = component;
  let cadre = parentElement.querySelector('.cadre');
  if (!cadre) {
    cadre = document.createElement('div');
    cadre.className = 'cadre';
    parentElement.appendChild(cadre);
  }
  if (cadre.dataset.cle === data.cle) return;  // même page : on garde l'état affiché
  cadre.dataset.cle = data.cle;
  cadre.innerHTML = '';
  const img = document.createElement('img');
  img.src = data.image;
  cadre.appendChild(img);
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', '0 0 1000 1000');
  svg.setAttribute('preserveAspectRatio', 'none');
  const ombre = document.createElementNS(ns, 'path'); ombre.setAttribute('class', 'ombre');
  const zone = document.createElementNS(ns, 'polygon'); zone.setAttribute('class', 'zone');
  svg.appendChild(ombre); svg.appendChild(zone);
  cadre.appendChild(svg);
  const loupe = document.createElement('div'); loupe.className = 'loupe';
  loupe.style.backgroundImage = 'url(' + data.image + ')';
  cadre.appendChild(loupe);
  const coins = data.coins.map(c => [c[0], c[1]]);
  const poignees = coins.map((c, i) => {
    const p = document.createElement('div');
    p.className = 'poignee';
    cadre.appendChild(p);
    return p;
  });
  function dessiner() {
    const pts = coins.map(c => (c[0] * 1000).toFixed(1) + ',' + (c[1] * 1000).toFixed(1)).join(' ');
    zone.setAttribute('points', pts);
    ombre.setAttribute('d', 'M0,0 H1000 V1000 H0 Z M' + pts.replace(/ /g, ' L') + ' Z');
    coins.forEach((c, i) => {
      poignees[i].style.left = (c[0] * 100) + '%';
      poignees[i].style.top = (c[1] * 100) + '%';
    });
  }
  function envoyer() {
    setStateValue('coins', coins.map(c => [Math.round(c[0] * 10000) / 10000, Math.round(c[1] * 10000) / 10000]));
  }
  poignees.forEach((p, i) => {
    p.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      p.setPointerCapture(e.pointerId);
      p.classList.add('active');
      const r = cadre.getBoundingClientRect();
      const bouger = (ev) => {
        const x = Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width));
        const y = Math.min(1, Math.max(0, (ev.clientY - r.top) / r.height));
        coins[i] = [x, y];
        dessiner();
        // loupe au-dessus du doigt pour placer le coin précisément
        const z = 3;
        loupe.style.display = 'block';
        loupe.style.left = (x * r.width - 60) + 'px';
        loupe.style.top = (y * r.height - 150 < 0 ? y * r.height + 30 : y * r.height - 150) + 'px';
        loupe.style.backgroundSize = (r.width * z) + 'px ' + (r.height * z) + 'px';
        loupe.style.backgroundPosition = (-(x * r.width * z) + 60) + 'px ' + (-(y * r.height * z) + 60) + 'px';
      };
      const fin = () => {
        p.classList.remove('active');
        loupe.style.display = 'none';
        p.removeEventListener('pointermove', bouger);
        p.removeEventListener('pointerup', fin);
        p.removeEventListener('pointercancel', fin);
        envoyer();
      };
      p.addEventListener('pointermove', bouger);
      p.addEventListener('pointerup', fin);
      p.addEventListener('pointercancel', fin);
    });
  });
  dessiner();
}
"""

_editeur = st.components.v2.component("rotta_coins", css=_CSS, js=_JS)


def editeur_coins(image_jpeg: bytes, coins: list[list[float]], cle: str) -> list[list[float]]:
    """Affiche la photo avec 4 poignées ; renvoie les coins (déplacés ou non)."""
    url = "data:image/jpeg;base64," + base64.b64encode(image_jpeg).decode()
    res = _editeur(key=f"coins_{cle}", data={"image": url, "coins": coins, "cle": cle},
                   default={"coins": coins}, on_coins_change=lambda: None)
    valeur = getattr(res, "coins", None) or coins
    try:
        return [[float(x), float(y)] for x, y in valeur][:4] if len(valeur) == 4 else coins
    except (TypeError, ValueError):
        return coins
