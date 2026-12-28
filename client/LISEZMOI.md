# ROTTA Client (en préparation)

Espace où un client voit uniquement son entreprise et propose des changements que le gestionnaire valide.
Séparé de ROTTA : il n'a ni ses clés Google, ni accès au Google Sheet ou au Drive. **Rien n'est en ligne.**

- `base.sql` : les tables et les règles d'accès, pour un projet Supabase neuf qui ne sert qu'à cela.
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

Reste à faire : les écrans reliés à cette base, l'envoi des documents et des chiffres depuis ROTTA, un essai sur un vrai projet
Supabase, puis un contrôle de sécurité par un professionnel avant le premier client.
