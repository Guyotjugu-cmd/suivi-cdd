# Style de ROTTA

Choisi par le propriétaire le 28 décembre 2026 : l'organisation « Le Cap » (une action à faire d'abord), dans l'esprit
épuré d'un logiciel de facturation, avec les couleurs du logo.

- **Couleurs** : bleu nuit `#172A49` et or `#D6A03E`, pris dans le logo. Fond `#FAF9FB`, cartes blanches, traits `#E6E5E9`.
- **Rôle des couleurs** : bleu nuit pour le bandeau de page, le total du mois et l'onglet actif. L'or est réservé à
  l'action principale et à l'avancement. Le rouge `#B3292E` ne sert qu'aux urgences.
- **Police** : Ubuntu (400, 500, 700), titres compris. Pas de titres en majuscules.
- **Formes** : cartes de 16 px d'arrondi, filet gris, pas d'ombre (sauf le détail posé sur le total du mois).
- **Signature** : la boussole du logo sert de cadran, un trait par salarié, doré quand son BS est finalisé.
- **Doigt d'abord** : zones à toucher de 44 px au moins ; une ligne de liste se touche sur toute sa largeur.
- **Barre d'onglets** : sous 1000 px de large, 52 px restent libres sous les boutons pour les icônes de Streamlit Cloud.

Les réglages sont dans `.streamlit/config.toml` et dans le style en haut de `app.py` ; les animations dans `animations.py`.
