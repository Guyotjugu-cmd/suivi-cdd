-- ROTTA Client : base de l'espace client (PostgreSQL / Supabase).
--
-- Règle unique : un client ne lit que les lignes de SON entreprise, et n'écrit que des propositions.
-- C'est la base qui l'impose (« row level security »), pas l'application : une erreur dans un écran
-- ne peut donc pas montrer les données d'une autre entreprise.
--
-- Toute lecture demande en plus une connexion en deux étapes (niveau « aal2 » de Supabase).
-- Ne jamais mettre la clé secrète de Supabase dans l'espace client : elle passe outre ces règles.

begin;

create schema prive;  -- non exposé par l'API : à ne pas ajouter dans « Exposed schemas »

-- ------------------------------------------------------------------ tables
create table public.entreprises (
  id uuid primary key default gen_random_uuid(),
  nom text not null unique check (length(nom) between 1 and 120),
  ouvert boolean not null default false,  -- accès client fermé tant que le gestionnaire ne l'ouvre pas
  chiffres_au date  -- date des derniers chiffres envoyés par ROTTA
);

create table public.fiches (
  entreprise_id uuid primary key references public.entreprises on delete cascade,
  forme_juridique text not null default '',
  siret text not null default '',
  dirigeant text not null default '',
  telephone text not null default '',
  email text not null default '',
  adresse text not null default ''
);

-- Un compte client appartient à une seule entreprise (la clé est le compte).
create table public.membres (
  user_id uuid primary key references auth.users on delete cascade,
  entreprise_id uuid not null references public.entreprises on delete cascade
);

-- Le gestionnaire de ROTTA. S'ajoute à la main dans Supabase, jamais depuis l'application.
create table public.gestionnaires (
  user_id uuid primary key references auth.users on delete cascade
);

-- Catégories que le client voit : rien n'est visible sans une ligne ici.
create table public.partages (
  entreprise_id uuid not null references public.entreprises on delete cascade,
  categorie text not null check (categorie in ('chiffres', 'couts', 'bulletin', 'contrat', 'facture')),
  primary key (entreprise_id, categorie)
);

create table public.salaries (
  id uuid primary key default gen_random_uuid(),
  entreprise_id uuid not null references public.entreprises on delete cascade,
  nom text not null check (length(nom) between 1 and 120),
  type text not null default '',
  unique (entreprise_id, id),
  unique (entreprise_id, nom)
);

-- Fiche du salarié : ses contrats. Volontairement ni numéro de sécurité sociale, ni IBAN, ni adresse personnelle.
create table public.contrats (
  id uuid primary key default gen_random_uuid(),
  entreprise_id uuid not null,
  salarie_id uuid not null,
  type text not null check (type in ('CDD', 'CDD saisonnier', 'CDI', 'Apprentissage', 'Autre')),
  debut date not null,
  fin date check (fin >= debut),
  poste text not null default '',
  lieu text not null default '',
  unique (salarie_id, debut),
  foreign key (entreprise_id, salarie_id) references public.salaries (entreprise_id, id) on delete cascade
);

create table public.heures (
  entreprise_id uuid not null,
  salarie_id uuid not null,
  mois date not null check (extract(day from mois) = 1),
  jours numeric(4, 1) not null check (jours between 0 and 31),
  heures_jour numeric(4, 2) not null check (heures_jour between 0 and 24),
  primary key (salarie_id, mois),
  foreign key (entreprise_id, salarie_id) references public.salaries (entreprise_id, id) on delete cascade
);

create table public.documents (
  id uuid primary key default gen_random_uuid(),
  entreprise_id uuid not null references public.entreprises on delete cascade,
  salarie_id uuid,  -- vide pour une facture
  foreign key (entreprise_id, salarie_id) references public.salaries (entreprise_id, id),
  categorie text not null check (categorie in ('bulletin', 'contrat', 'facture')),
  nom text not null,
  ajoute_le timestamptz not null default now(),
  chemin text not null unique,  -- « <id entreprise>/<fichier> » dans l'espace de fichiers « documents »
  check (starts_with(chemin, entreprise_id::text || '/'))
);

-- Chiffre d'affaires, calculé par ROTTA (ventes Isanet, achats) puis envoyés ici.
-- Des totaux seulement, sauf les factures à encaisser. Vide = inconnu, à ne pas afficher comme zéro.
create table public.chiffres_mois (
  entreprise_id uuid not null references public.entreprises on delete cascade,
  mois date not null check (extract(day from mois) = 1),
  ventes_ht numeric(12, 2),
  ventes_ttc numeric(12, 2),
  achats_ht numeric(12, 2),
  primary key (entreprise_id, mois)
);

-- Coût salariat (tableau MSA : Net versé, PO, PP). Partagé à part du chiffre d'affaires : aucun total des salaires
-- n'est donc rangé dans « chiffres_mois ».
create table public.couts_salaries (
  entreprise_id uuid not null,
  salarie_id uuid not null,
  mois date not null check (extract(day from mois) = 1),
  net_verse numeric(10, 2) not null,
  part_ouvriere numeric(10, 2) not null,
  part_patronale numeric(10, 2) not null,
  primary key (salarie_id, mois),
  foreign key (entreprise_id, salarie_id) references public.salaries (entreprise_id, id) on delete cascade
);

create table public.ventes_par_client (
  entreprise_id uuid not null references public.entreprises on delete cascade,
  annee smallint not null,
  client text not null,
  ht numeric(12, 2) not null,
  primary key (entreprise_id, annee, client)
);

create table public.factures_a_encaisser (
  entreprise_id uuid not null references public.entreprises on delete cascade,
  facture text not null,
  client text not null,
  emise_le date,
  echeance date,
  reste_ttc numeric(12, 2) not null,
  primary key (entreprise_id, facture)
);

create table public.devis_en_attente (
  entreprise_id uuid not null references public.entreprises on delete cascade,
  devis text not null,
  client text not null,
  emis_le date,
  ht numeric(12, 2) not null,
  primary key (entreprise_id, devis)
);

-- ------------------------------------------------------------------ qui est connecté ?
create function prive.deux_etapes() returns boolean
language sql stable set search_path = '' as
$$ select coalesce((select auth.jwt()) ->> 'aal', '') = 'aal2' $$;

create function prive.est_gestionnaire() returns boolean
language sql stable security definer set search_path = '' as
$$ select prive.deux_etapes() and exists (select 1 from public.gestionnaires g where g.user_id = auth.uid()) $$;

-- L'entreprise du client connecté ; vide (donc rien de visible) si l'accès est suspendu.
create function prive.mon_entreprise() returns uuid
language sql stable security definer set search_path = '' as
$$ select m.entreprise_id from public.membres m join public.entreprises e on e.id = m.entreprise_id
   where m.user_id = auth.uid() and e.ouvert and prive.deux_etapes() $$;

-- ------------------------------------------------------------------ propositions du client
-- Le client n'écrit que dans cette table. L'entreprise, l'auteur et l'état sont posés par la base.
create table public.propositions (
  id uuid primary key default gen_random_uuid(),
  entreprise_id uuid not null default prive.mon_entreprise() references public.entreprises on delete cascade,
  auteur uuid not null default auth.uid(),
  cree_le timestamptz not null default now(),
  etat text not null default 'attente' check (etat in ('attente', 'validee', 'refusee')),
  decide_le timestamptz,
  genre text not null check (genre in ('coordonnee', 'heures', 'salarie')),
  champ text check (champ in ('dirigeant', 'telephone', 'email', 'adresse')),
  valeur text check (length(valeur) <= 200),
  salarie_id uuid,
  mois date check (extract(day from mois) = 1),
  jours numeric(4, 1) check (jours between 0 and 31),
  heures_jour numeric(4, 2) check (heures_jour between 0 and 24),
  -- le salarié visé est forcément de la même entreprise
  foreign key (entreprise_id, salarie_id) references public.salaries (entreprise_id, id) on delete cascade,
  check (case genre
    when 'coordonnee' then champ is not null and valeur is not null and num_nonnulls(salarie_id, mois, jours, heures_jour) = 0
    when 'heures' then num_nulls(salarie_id, mois, jours, heures_jour) = 0 and num_nonnulls(champ, valeur) = 0
    when 'salarie' then length(trim(coalesce(valeur, ''))) between 1 and 120
      and num_nonnulls(champ, salarie_id, mois, jours, heures_jour) = 0
  end)
);
create unique index une_coordonnee_en_attente on public.propositions (entreprise_id, champ)
  where etat = 'attente' and genre = 'coordonnee';
create unique index des_heures_en_attente on public.propositions (salarie_id, mois)
  where etat = 'attente' and genre = 'heures';

-- ------------------------------------------------------------------ envois du client : documents et contrats à préparer
-- Les fichiers joints vont dans l'espace privé « envois », sous « <id entreprise>/<id envoi>/<fichier> ».
create table public.envois (
  id uuid primary key default gen_random_uuid(),
  entreprise_id uuid not null default prive.mon_entreprise() references public.entreprises on delete cascade,
  auteur uuid not null default auth.uid(),
  cree_le timestamptz not null default now(),
  etat text not null default 'envoye' check (etat in ('envoye', 'traite', 'refuse')),
  genre text not null check (genre in ('contrat', 'facture', 'autre')),
  note text not null default '' check (length(note) <= 500),
  salarie text check (length(trim(salarie)) between 1 and 120),
  type_contrat text check (type_contrat in ('CDD', 'CDD saisonnier', 'CDI', 'Apprentissage', 'Autre')),
  debut date,
  fin date,
  poste text check (length(trim(poste)) between 1 and 120),
  lieu text check (length(trim(lieu)) between 1 and 200),
  fichiers text[] not null default '{}'  -- noms des fichiers joints, dans l'ordre
    check (cardinality(fichiers) <= 10 and length(array_to_string(fichiers, '/', '')) <= 1500),
  check (case when genre = 'contrat'
    then num_nulls(salarie, type_contrat, debut, poste, lieu) = 0
      and case when type_contrat = 'CDI' then fin is null else fin is not null and fin >= debut end
    else num_nonnulls(salarie, type_contrat, debut, fin, poste, lieu) = 0 end)
);

-- ------------------------------------------------------------------ droits : tout fermer, puis rouvrir le strict nécessaire
revoke all on all tables in schema public from public, anon, authenticated;
grant usage on schema prive to authenticated;
revoke all on all functions in schema prive from public, anon;
grant execute on all functions in schema prive to authenticated;

grant select, insert, update, delete on public.entreprises, public.fiches, public.membres, public.partages,
  public.salaries, public.heures, public.documents, public.chiffres_mois, public.ventes_par_client,
  public.factures_a_encaisser, public.devis_en_attente, public.couts_salaries, public.contrats
  to authenticated;  -- limité par les règles ci-dessous
grant select, delete on public.propositions to authenticated;
grant insert (genre, champ, valeur, salarie_id, mois, jours, heures_jour) on public.propositions to authenticated;
grant update (etat, decide_le) on public.propositions to authenticated;
grant select on public.envois to authenticated;
grant insert (genre, note, salarie, type_contrat, debut, fin, poste, lieu, fichiers) on public.envois to authenticated;
grant update (etat) on public.envois to authenticated;

do $$
declare t text;
begin
  foreach t in array array['entreprises', 'fiches', 'membres', 'gestionnaires', 'partages', 'salaries', 'heures',
                           'documents', 'propositions', 'chiffres_mois', 'ventes_par_client', 'factures_a_encaisser',
                           'devis_en_attente', 'couts_salaries', 'envois', 'contrats'] loop
    execute format('alter table public.%I enable row level security', t);
  end loop;
  -- le gestionnaire peut tout, sauf nommer d'autres gestionnaires
  foreach t in array array['entreprises', 'fiches', 'membres', 'partages', 'salaries', 'heures', 'documents',
                           'propositions', 'chiffres_mois', 'ventes_par_client', 'factures_a_encaisser',
                           'devis_en_attente', 'couts_salaries', 'envois', 'contrats'] loop
    execute format('create policy gestionnaire on public.%I to authenticated
                    using ((select prive.est_gestionnaire())) with check ((select prive.est_gestionnaire()))', t);
  end loop;
  -- le client lit son entreprise
  foreach t in array array['fiches', 'partages', 'salaries', 'heures', 'propositions', 'envois', 'contrats'] loop
    execute format('create policy client_lit on public.%I for select to authenticated
                    using (entreprise_id = (select prive.mon_entreprise()))', t);
  end loop;
  -- les chiffres, seulement si le gestionnaire les partage
  foreach t in array array['chiffres_mois', 'ventes_par_client', 'factures_a_encaisser', 'devis_en_attente'] loop
    execute format('create policy client_lit on public.%I for select to authenticated
                    using (entreprise_id = (select prive.mon_entreprise())
                           and exists (select 1 from public.partages p
                                       where p.entreprise_id = %I.entreprise_id and p.categorie = ''chiffres''))', t, t);
  end loop;
end $$;

create policy client_lit on public.couts_salaries for select to authenticated
  using (entreprise_id = (select prive.mon_entreprise())
         and exists (select 1 from public.partages p
                     where p.entreprise_id = couts_salaries.entreprise_id and p.categorie = 'couts'));

create policy client_envoie on public.envois for insert to authenticated
  with check (entreprise_id = (select prive.mon_entreprise()) and auteur = (select auth.uid()) and etat = 'envoye');

create policy client_lit on public.entreprises for select to authenticated
  using (id = (select prive.mon_entreprise()));

create policy client_lit on public.documents for select to authenticated
  using (entreprise_id = (select prive.mon_entreprise())
         and exists (select 1 from public.partages p
                     where p.entreprise_id = documents.entreprise_id and p.categorie = documents.categorie));

create policy client_propose on public.propositions for insert to authenticated
  with check (entreprise_id = (select prive.mon_entreprise()) and auteur = (select auth.uid()) and etat = 'attente');

create policy client_annule on public.propositions for delete to authenticated
  using (entreprise_id = (select prive.mon_entreprise()) and etat = 'attente');

-- Dit à l'application quels écrans montrer. Ne donne aucun droit : ce sont les règles ci-dessus qui protègent.
create function public.qui_suis_je() returns text
language sql stable security invoker set search_path = '' as
$$ select case when prive.est_gestionnaire() then 'gestionnaire'
               when prive.mon_entreprise() is not null then 'client' else 'ferme' end $$;
revoke all on function public.qui_suis_je() from public, anon;
grant execute on function public.qui_suis_je() to authenticated;

-- ------------------------------------------------------------------ décision du gestionnaire
-- S'exécute avec les droits de la personne connectée : un client qui l'appelle ne peut rien changer.
create function public.decider(proposition uuid, accepter boolean) returns void
language plpgsql security invoker set search_path = '' as $$
declare p public.propositions;
begin
  if not prive.est_gestionnaire() then
    raise exception 'Réservé au gestionnaire' using errcode = '42501';
  end if;
  update public.propositions set etat = case when accepter then 'validee' else 'refusee' end, decide_le = now()
    where id = proposition and etat = 'attente' returning * into p;
  if not found then
    raise exception 'Proposition introuvable ou déjà traitée';
  end if;
  if not accepter then
    return;
  end if;
  if p.genre = 'coordonnee' then
    insert into public.fiches (entreprise_id) values (p.entreprise_id) on conflict do nothing;
    execute format('update public.fiches set %I = $1 where entreprise_id = $2', p.champ) using p.valeur, p.entreprise_id;
  elsif p.genre = 'heures' then
    insert into public.heures values (p.entreprise_id, p.salarie_id, p.mois, p.jours, p.heures_jour)
      on conflict (salarie_id, mois) do update set jours = excluded.jours, heures_jour = excluded.heures_jour;
  else
    insert into public.salaries (entreprise_id, nom) values (p.entreprise_id, trim(p.valeur));
  end if;
end $$;
revoke all on function public.decider(uuid, boolean) from public, anon;
grant execute on function public.decider(uuid, boolean) to authenticated;

-- ------------------------------------------------------------------ fichiers (espaces privés « documents » et « envois »)
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
  select b, b, false, 20971520, array['application/pdf', 'image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/heif']
  from unnest(array['documents', 'envois']) b;

create policy rotta_gestionnaire on storage.objects to authenticated
  using (bucket_id in ('documents', 'envois') and (select prive.est_gestionnaire()))
  with check (bucket_id in ('documents', 'envois') and (select prive.est_gestionnaire()));

-- Un fichier s'ouvre seulement si sa ligne dans « documents » est visible par ce client.
create policy rotta_client_lit on storage.objects for select to authenticated
  using (bucket_id = 'documents' and exists (select 1 from public.documents d where d.chemin = objects.name));

-- Le client joint des fichiers à un envoi de son entreprise encore ouvert, et les relit. Ni remplacement ni suppression.
create policy rotta_client_lit_envois on storage.objects for select to authenticated
  using (bucket_id = 'envois' and split_part(name, '/', 1) = (select prive.mon_entreprise())::text);

create policy rotta_client_joint on storage.objects for insert to authenticated
  with check (bucket_id = 'envois' and split_part(name, '/', 1) = (select prive.mon_entreprise())::text
              and split_part(name, '/', 3) <> ''
              and exists (select 1 from public.envois e where e.id::text = split_part(objects.name, '/', 2)
                          and e.entreprise_id = (select prive.mon_entreprise()) and e.etat = 'envoye'));

commit;
