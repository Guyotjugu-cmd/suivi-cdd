// Ce que l'écran montre (S) et les données chargées (D).
import { aujourdhui } from './outils.js';
export const page0 = () => ({
  page: 'accueil', vc: 'ca', an: null, per: 'an', mc: null, mh: null, tr: 0, mois: aujourdhui().slice(0, 7), vu: null, retour: false,
  cible: null, edit: false, envoi: false, ajout: false, filtre: 'tout', fichiers: [], brouillon: null, err: ''
});
export const S = page0();
// role : 'gestionnaire' ou 'client'. e : l'entreprise affichée. clients et dem : côté gestionnaire.
export const D = { role: null, e: null, clients: [], dem: [] };
// Prénom affiché dans les phrases (« Envoyer à … »), à régler dans config.js.
export const G = window.ROTTA.gestionnaire || 'votre gestionnaire';
export const Gmaj = G[0].toUpperCase() + G.slice(1);
