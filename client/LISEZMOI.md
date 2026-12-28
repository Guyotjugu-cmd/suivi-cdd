# ROTTA Client (en préparation)

Espace où un client voit uniquement son entreprise et propose des changements que le gestionnaire valide.
Séparé de ROTTA : il n'a ni ses clés Google, ni accès au Google Sheet ou au Drive. **Essai seulement : données inventées, aucun vrai client.**

- `base.sql` : les tables et les règles d'accès, pour un projet Supabase neuf qui ne sert qu'à cela.
- `essai.sql` : deux entreprises inventées, pour l'essai.
- `site/` : l'application, en fichiers simples, sans étape de construction. `config.js` ne contient que l'adresse et la clé
  **publique** de la base. `supabase.js` est la bibliothèque officielle 2.121.0 (licence MIT, à côté) ; les polices sont
  servies par le site lui-même (Ubuntu, Material Symbols), rien n'est chargé depuis Google.
- `app.py` : montre `site/` sur Streamlit Community Cloud, comme ROTTA. Il ne sert que ces fichiers : mots de passe et données vont
  directement du navigateur à la base. **Pour l'essai seulement** : les conditions de Streamlit Community Cloud réservent ce service
  gratuit à un usage personnel et non commercial et excluent les données financières ou sensibles. Pour un vrai client, le même
  dossier `site/` se pose tel quel chez un hébergeur payant (y interdire l'affichage dans un cadre : `frame-ancestors 'none'`).
- `tests/tester.sh` : installe la base dans un PostgreSQL jetable et tente tout ce qui doit être impossible.

Règles tenues par la base elle-même :

- un compte client = une entreprise ; il ne lit que ses lignes et ses fichiers ;
- rien n'est lisible sans la deuxième étape de connexion (code à 6 chiffres d'une app, niveau `aal2` de Supabase) ;
- les chiffres (ventes, achats, coût des salariés, factures à encaisser, devis) et chaque type de document restent cachés tant
  que le gestionnaire ne les partage pas ;
- la fiche d'un salarié montre ses contrats, ses heures, son coût et ses documents, jamais son numéro de sécurité
  sociale ni son IBAN (qui peuvent toutefois figurer dans un bulletin partagé) ;
- le client n'écrit que des propositions (coordonnées, heures, nouveau salarié), validées par le gestionnaire ;
- il envoie des documents (PDF ou photo, 20 Mo au plus) et des contrats à préparer ; un autre client ne les voit pas ;
- un accès suspendu ne voit plus rien. Un lien de téléchargement déjà créé reste valable jusqu'à son expiration :
  l'application devra créer des liens très courts.

Dans l'application : la session s'arrête en fermant l'onglet ou après 30 minutes sans geste ; un lien de fichier vaut une minute.

Ouvrir un compte pendant l'essai, dans Supabase : créer l'utilisateur (« Authentication », « Users », « Add user »), puis en SQL
`insert into gestionnaires select id from auth.users where email = '…'` ou, pour un client,
`insert into membres select u.id, e.id from auth.users u, entreprises e where u.email = '…' and e.nom = '…'`.
Fermer aussi les inscriptions libres (« Allow new users to sign up ») : un inconnu inscrit ne verrait rien, mais n'a rien à y faire.

Reste à faire avant un vrai client : l'envoi des documents et des chiffres depuis ROTTA, la création des comptes et le changement
de mot de passe depuis l'application, un hébergement payant avec sauvegardes, un contrat de sous-traitance RGPD (article 28) avec
chaque client et un contrôle de sécurité par un professionnel.
