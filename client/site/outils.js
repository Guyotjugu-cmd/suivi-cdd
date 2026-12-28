// Petites fonctions communes : texte sûr, nombres, dates.
export const $ = i => document.getElementById(i);
export const ic = n => `<span class="i" aria-hidden="true">${n}</span>`;
/** Tout texte venu de la base passe par ici avant d'entrer dans la page. */
export const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const NM = ['Janvier', 'Février', 'Mars', 'Avril', 'Mai', 'Juin', 'Juillet', 'Août', 'Septembre', 'Octobre', 'Novembre', 'Décembre'];
export const som = l => l.reduce((a, b) => a + (b || 0), 0);
export const eur = x => x === null || x === undefined ? '–' : Math.round(x).toLocaleString('fr-FR') + '\u00a0€';
export const eur2 = x => x.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + '\u00a0€';
export const heu = x => x.toLocaleString('fr-FR') + '\u00a0h';
export const signe = x => `${x > 0 ? '+' : x < 0 ? '−' : ''}${Math.abs(x)}\u00a0%`;
export const pct = (a, b) => b ? signe(Math.round((a - b) / b * 100)) : '–';
export const nb = x => String(x).replace('.', ',');
export const pl = (n, m) => `${n} ${m}${n > 1 ? 's' : ''}`;
export const lire = (t, max) => { const x = t.trim().replace(',', '.'); return /^\d+(\.\d{1,2})?$/.test(x) && +x <= max ? +x : null; };

/** Aujourd'hui à Paris, « 2026-12-28 ». */
export const aujourdhui = () => new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Paris' }).format(new Date());
export const ecart = (a, b) => Math.round((Date.parse(a) - Date.parse(b)) / 864e5);
export const jour = e => { const [a, m, j] = e.slice(0, 10).split('-'); return `${+j === 1 ? '1er' : +j} ${NM[m - 1].toLowerCase()} ${a}`; };
export const moisDe = m => `${NM[+m.slice(5, 7) - 1]} ${m.slice(0, 4)}`;
const iso = (y, m, j) => `${y}-${String(m).padStart(2, '0')}-${String(j).padStart(2, '0')}`;
export const lendemain = d => new Date(Date.parse(d) + 864e5).toISOString().slice(0, 10);
/** Le mois en cours et les deux précédents, du plus récent au plus ancien. */
export const derniersMois = () => {
  const [y, m] = aujourdhui().split('-').map(Number);
  return [0, 1, 2].map(i => new Date(Date.UTC(y, m - 1 - i, 1)).toISOString().slice(0, 7));
};
/** Fin d'un contrat de n mois : la veille du même jour, n mois plus tard (le 1er janvier + 1 mois finit le 31 janvier). */
export const finDe = (d, n) => {
  if (!/^\d{4}-\d\d-\d\d$/.test(d)) return '';
  const [y, m, j] = d.split('-').map(Number), der = new Date(Date.UTC(y, m + n, 0)).getUTCDate();
  const f = new Date(Date.UTC(y, m - 1 + n, j > der ? der : j - 1));
  return iso(f.getUTCFullYear(), f.getUTCMonth() + 1, f.getUTCDate());
};
