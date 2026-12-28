-- Deux entreprises inventées, A et B, deux clients et un gestionnaire. Chaque test tente ce qui doit être impossible.
\set ON_ERROR_STOP on
create schema t;
grant usage on schema t to anon, authenticated;

create function t.connecte(qui text, aal text default 'aal2') returns void language sql as $$
  select set_config('request.jwt.claims', json_build_object('sub', '00000000-0000-0000-0000-00000000000' || qui, 'aal', aal)::text, false) $$;
create function t.egal(quoi text, obtenu anyelement, attendu anyelement) returns void language plpgsql as $$
begin
  if obtenu is distinct from attendu then raise exception 'ÉCHEC : % (obtenu %, attendu %)', quoi, obtenu, attendu; end if;
  raise notice 'ok : %', quoi;
end $$;
create function t.refuse(quoi text, requete text) returns void language plpgsql as $$
begin
  begin execute requete;
  exception when insufficient_privilege or foreign_key_violation or check_violation or not_null_violation
              or unique_violation then
    raise notice 'ok : % (%)', quoi, sqlstate; return;
  end;
  raise exception 'ÉCHEC : % a été accepté', quoi;
end $$;
create function t.touche(quoi text, requete text) returns void language plpgsql as $$
declare n int;
begin
  execute requete; get diagnostics n = row_count;
  perform t.egal(quoi, n, 0);
end $$;

-- comptes : 1 = client A, 2 = client B, 3 = gestionnaire, 4 = compte sans entreprise
insert into auth.users select ('00000000-0000-0000-0000-00000000000' || i)::uuid from generate_series(1, 4) i;
insert into public.gestionnaires values ('00000000-0000-0000-0000-000000000003');
insert into public.entreprises values
  ('aaaaaaaa-0000-0000-0000-000000000000', 'FERME DES AUBRAIS', true),
  ('bbbbbbbb-0000-0000-0000-000000000000', 'CLOS MARVAUX', true);
insert into public.fiches (entreprise_id, telephone) select id, '01 99 00 00 00' from public.entreprises;
insert into public.membres values
  ('00000000-0000-0000-0000-000000000001', 'aaaaaaaa-0000-0000-0000-000000000000'),
  ('00000000-0000-0000-0000-000000000002', 'bbbbbbbb-0000-0000-0000-000000000000');
insert into public.salaries (id, entreprise_id, nom) values
  ('aaaaaaaa-0000-0000-0000-000000000001', 'aaaaaaaa-0000-0000-0000-000000000000', 'Jade Molinet'),
  ('bbbbbbbb-0000-0000-0000-000000000001', 'bbbbbbbb-0000-0000-0000-000000000000', 'Tom Lescure');
insert into public.heures select entreprise_id, id, '2026-12-01', 20, 7 from public.salaries;
insert into public.partages select id, c from public.entreprises, unnest(array['bulletin', 'facture']) c;
insert into public.documents (entreprise_id, categorie, nom, chemin)
  select id, c, c, id || '/' || c || '.pdf' from public.entreprises, unnest(array['bulletin', 'contrat', 'facture']) c;
insert into storage.objects (bucket_id, name) select 'documents', chemin from public.documents;

insert into public.partages select id, 'chiffres' from public.entreprises;
insert into public.chiffres_mois select id, '2026-12-01', 1000, 1200, 200 from public.entreprises;
insert into public.ventes_par_client select id, 2026, 'Client fictif', 1000 from public.entreprises;
insert into public.factures_a_encaisser select id, 'F-1', 'Client fictif', '2026-11-01', '2026-12-01', 300 from public.entreprises;
insert into public.devis_en_attente select id, 'D-1', 'Client fictif', '2026-12-01', 400 from public.entreprises;
insert into public.partages select id, 'couts' from public.entreprises;
insert into public.couts_salaries select entreprise_id, id, '2026-12-01', 1380, 370, 315 from public.salaries;
insert into public.contrats (entreprise_id, salarie_id, type, debut) select entreprise_id, id, 'CDI', '2026-01-01' from public.salaries;
-- lignes de chiffres visibles par la personne connectée : (à A, à B)
create function t.chiffres() returns text language sql as $$
  select count(*) filter (where e like 'a%') || ' et ' || count(*) filter (where e like 'b%') from (
    select entreprise_id::text e from public.chiffres_mois union all select entreprise_id::text from public.ventes_par_client
    union all select entreprise_id::text from public.factures_a_encaisser
    union all select entreprise_id::text from public.devis_en_attente
    union all select entreprise_id::text from public.couts_salaries) x $$;

-- 1. sans connexion
set role anon;
select t.refuse('visiteur : lire ' || x, 'select * from public.' || x)
  from unnest(array['entreprises', 'fiches', 'membres', 'gestionnaires', 'partages', 'salaries', 'heures', 'documents', 'propositions',
                    'chiffres_mois', 'ventes_par_client', 'factures_a_encaisser', 'devis_en_attente', 'couts_salaries', 'envois', 'contrats']) x;
select t.egal('visiteur : aucun fichier', (select count(*) from storage.objects), 0::bigint);
select t.refuse('visiteur : demander son rôle', $$ select public.qui_suis_je() $$);
select t.refuse('visiteur : décider', $$ select public.decider(gen_random_uuid(), true) $$);

-- 2. mot de passe seul, sans le code
set role authenticated;
select t.connecte('1', 'aal1');
select t.egal('sans le code : aucun document', (select count(*) from public.documents), 0::bigint);
select t.egal('sans le code : aucun salarié', (select count(*) from public.salaries), 0::bigint);
select t.egal('sans le code : aucun chiffre', t.chiffres(), '0 et 0');
select t.egal('sans le code : aucun rôle', public.qui_suis_je(), 'ferme');
select t.connecte('3', 'aal1');
select t.egal('gestionnaire sans le code : rien', (select count(*) from public.entreprises), 0::bigint);

-- 3. compte sans entreprise
select t.connecte('4');
select t.egal('compte sans entreprise : rien', (select count(*) from public.entreprises) + (select count(*) from public.salaries), 0::bigint);
select t.refuse('compte sans entreprise : proposer', $$ insert into public.propositions (genre, valeur) values ('salarie', 'X') $$);

-- 4. client A : lit A, jamais B
select t.connecte('1');
select t.egal('client A : une seule entreprise', (select string_agg(nom, ',') from public.entreprises), 'FERME DES AUBRAIS');
select t.egal('client A : ses salariés', (select string_agg(nom, ',') from public.salaries), 'Jade Molinet');
select t.egal('client A : ses heures', (select count(*) from public.heures), 1::bigint);
select t.egal('client A : les contrats de A seulement', (select string_agg(left(entreprise_id::text, 1), ',') from public.contrats), 'a');
select t.egal('client A : sa fiche', (select count(*) from public.fiches), 1::bigint);
select t.egal('client A : ses partages', (select count(*) from public.partages), 4::bigint);
select t.egal('client A : documents partagés seulement', (select string_agg(categorie, ',' order by categorie) from public.documents), 'bulletin,facture');
select t.egal('client A : fichiers partagés seulement', (select count(*) from storage.objects), 2::bigint);
select t.egal('client A : aucune donnée de B', (select count(*) from public.documents where entreprise_id::text like 'b%')
  + (select count(*) from public.heures where entreprise_id::text like 'b%')
  + (select count(*) from storage.objects where name like 'b%'), 0::bigint);
select t.egal('client A : ses chiffres, aucun de B', t.chiffres(), '5 et 0');
select t.egal('client A : liste des comptes cachée', (select count(*) from public.membres), 0::bigint);
select t.refuse('client A : liste des gestionnaires', 'select * from public.gestionnaires');

-- 5. client A : ne change rien directement
select t.touche('client A : modifier sa fiche', $$ update public.fiches set telephone = 'x' $$);
select t.touche('client A : modifier des heures', $$ update public.heures set jours = 1 $$);
select t.touche('client A : modifier ses chiffres', $$ update public.chiffres_mois set ventes_ht = 1 $$);
select t.touche('client A : effacer une facture à encaisser', $$ delete from public.factures_a_encaisser $$);
select t.touche('client A : effacer des documents', $$ delete from public.documents $$);
select t.touche('client A : effacer des fichiers', $$ delete from storage.objects $$);
select t.touche('client A : prolonger un contrat lui-même', $$ update public.contrats set fin = '2030-01-01' $$);
select t.touche('client A : renommer un salarié', $$ update public.salaries set nom = 'x' $$);
select t.touche('client A : rouvrir un accès', $$ update public.entreprises set ouvert = true $$);
select t.refuse('client A : ajouter un salarié', $$ insert into public.salaries (entreprise_id, nom) values ('aaaaaaaa-0000-0000-0000-000000000000', 'x') $$);
select t.refuse('client A : se partager les contrats', $$ insert into public.partages values ('aaaaaaaa-0000-0000-0000-000000000000', 'contrat') $$);
select t.refuse('client A : entrer chez B', $$ insert into public.membres values (auth.uid(), 'bbbbbbbb-0000-0000-0000-000000000000') $$);
select t.refuse('client A : devenir gestionnaire', $$ insert into public.gestionnaires values (auth.uid()) $$);
select t.refuse('client A : déposer un fichier', $$ insert into storage.objects (bucket_id, name) values ('documents', 'bbbbbbbb-0000-0000-0000-000000000000/x.pdf') $$);

-- 6. client A : propose, pour son entreprise seulement
insert into public.propositions (genre, champ, valeur) values ('coordonnee', 'telephone', '01 99 00 12 34');
insert into public.propositions (genre, salarie_id, mois, jours, heures_jour) values ('heures', 'aaaaaaaa-0000-0000-0000-000000000001', '2026-12-01', 18, 7.5);
insert into public.propositions (genre, valeur) values ('salarie', 'Nina Corval');
select t.egal('client A : trois propositions chez A', (select count(*) from public.propositions where entreprise_id::text like 'a%' and etat = 'attente'), 3::bigint);
select t.refuse('client A : choisir une autre entreprise', $$ insert into public.propositions (entreprise_id, genre, valeur) values ('bbbbbbbb-0000-0000-0000-000000000000', 'salarie', 'x') $$);
select t.refuse('client A : heures d''un salarié de B', $$ insert into public.propositions (genre, salarie_id, mois, jours, heures_jour) values ('heures', 'bbbbbbbb-0000-0000-0000-000000000001', '2026-12-01', 1, 1) $$);
select t.refuse('client A : proposer un SIRET', $$ insert into public.propositions (genre, champ, valeur) values ('coordonnee', 'siret', '1') $$);
select t.refuse('client A : 40 jours dans le mois', $$ insert into public.propositions (genre, salarie_id, mois, jours, heures_jour) values ('heures', 'aaaaaaaa-0000-0000-0000-000000000001', '2026-11-01', 40, 7) $$);
select t.refuse('client A : proposition déjà validée', $$ insert into public.propositions (genre, valeur, etat) values ('salarie', 'x', 'validee') $$);
select t.touche('client A : valider sa proposition', $$ update public.propositions set etat = 'validee' $$);
select t.refuse('client A : appeler la validation', $$ select public.decider(id, true) from public.propositions $$);

-- 6 bis. client A : envoie un contrat à préparer et un document
insert into public.envois (genre, salarie, type_contrat, debut, fin, poste, lieu)
  values ('contrat', 'Nina Corval', 'CDD', '2027-01-04', '2027-03-03', 'Ouvrière agricole', 'Villeneuve');
insert into public.envois (genre, salarie, type_contrat, debut, poste, lieu)
  values ('contrat', 'Léo Marin', 'CDI', '2027-01-04', 'Tractoriste', 'Villeneuve');
insert into public.envois (genre, fichiers) values ('facture', '{1-facture.pdf}');
select t.refuse('client A : onze fichiers', $$ insert into public.envois (genre, fichiers) values ('facture', array_fill('x'::text, array[11])) $$);
select t.egal('client A : son rôle', public.qui_suis_je(), 'client');
insert into storage.objects (bucket_id, name)
  select 'envois', entreprise_id || '/' || id || '/facture.pdf' from public.envois where genre = 'facture';
select t.egal('client A : trois envois chez A', (select count(*) from public.envois where entreprise_id::text like 'a%' and etat = 'envoye'), 3::bigint);
select t.egal('client A : relit son fichier', (select count(*) from storage.objects where bucket_id = 'envois'), 1::bigint);
select t.refuse('client A : envoyer au nom de B', $$ insert into public.envois (entreprise_id, genre) values ('bbbbbbbb-0000-0000-0000-000000000000', 'facture') $$);
select t.refuse('client A : contrat sans poste', $$ insert into public.envois (genre, salarie, type_contrat, debut, fin, lieu) values ('contrat', 'x', 'CDD', '2027-01-04', '2027-02-03', 'x') $$);
select t.refuse('client A : CDD sans fin', $$ insert into public.envois (genre, salarie, type_contrat, debut, poste, lieu) values ('contrat', 'x', 'CDD', '2027-01-04', 'x', 'x') $$);
select t.refuse('client A : fin avant le début', $$ insert into public.envois (genre, salarie, type_contrat, debut, fin, poste, lieu) values ('contrat', 'x', 'CDD', '2027-01-04', '2026-02-03', 'x', 'x') $$);
select t.touche('client A : marquer son envoi traité', $$ update public.envois set etat = 'traite' $$);
select t.refuse('client A : fichier dans le dossier de B', $$ insert into storage.objects (bucket_id, name) select 'envois', 'bbbbbbbb-0000-0000-0000-000000000000/' || id || '/x.pdf' from public.envois limit 1 $$);
select t.refuse('client A : fichier sans envoi', $$ insert into storage.objects (bucket_id, name) values ('envois', 'aaaaaaaa-0000-0000-0000-000000000000/' || gen_random_uuid() || '/x.pdf') $$);
select t.refuse('client A : fichier dans les documents partagés', $$ insert into storage.objects (bucket_id, name) select 'documents', entreprise_id || '/' || id || '/x.pdf' from public.envois limit 1 $$);
select t.touche('client A : remplacer un fichier envoyé', $$ update storage.objects set name = 'x' where bucket_id = 'envois' $$);

-- 7. client B ne voit ni n'annule les propositions de A
select t.connecte('2');
select t.egal('client B : ses salariés', (select string_agg(nom, ',') from public.salaries), 'Tom Lescure');
select t.egal('client B : ses chiffres, aucun de A', t.chiffres(), '0 et 5');
select t.egal('client B : propositions de A cachées', (select count(*) from public.propositions), 0::bigint);
select t.egal('client B : envois de A cachés', (select count(*) from public.envois), 0::bigint);
select t.egal('client B : fichiers envoyés par A cachés', (select count(*) from storage.objects where bucket_id = 'envois'), 0::bigint);
select t.touche('client B : annuler celles de A', $$ delete from public.propositions $$);

-- 8. gestionnaire : voit tout, valide, refuse
select t.connecte('3');
select t.egal('gestionnaire : son rôle', public.qui_suis_je(), 'gestionnaire');
select t.egal('gestionnaire : deux entreprises', (select count(*) from public.entreprises), 2::bigint);
select t.egal('gestionnaire : tous les chiffres', t.chiffres(), '5 et 5');
select t.egal('gestionnaire : tous les fichiers', (select count(*) from storage.objects), 7::bigint);
update public.envois set etat = 'traite';
select t.egal('gestionnaire : envois traités', (select count(*) from public.envois where etat = 'traite'), 3::bigint);
select public.decider(id, genre <> 'salarie') from public.propositions;
select t.egal('validation : téléphone de A', (select telephone from public.fiches where entreprise_id::text like 'a%'), '01 99 00 12 34');
select t.egal('validation : téléphone de B inchangé', (select telephone from public.fiches where entreprise_id::text like 'b%'), '01 99 00 00 00');
select t.egal('validation : heures de A', (select jours * heures_jour from public.heures where entreprise_id::text like 'a%'), 135::numeric);
select t.egal('refus : salarié non ajouté', (select count(*) from public.salaries), 2::bigint);
select t.refuse('document de A rangé chez un salarié de B', $$ insert into public.documents (entreprise_id, categorie, nom, chemin, salarie_id) values ('aaaaaaaa-0000-0000-0000-000000000000', 'contrat', 'x', 'aaaaaaaa-0000-0000-0000-000000000000/x', 'bbbbbbbb-0000-0000-0000-000000000001') $$);
select t.refuse('gestionnaire : en nommer un autre', $$ insert into public.gestionnaires values ('00000000-0000-0000-0000-000000000001') $$);

-- 9. partage retiré, puis accès suspendu : effet immédiat
delete from public.partages where categorie in ('bulletin', 'couts') and entreprise_id::text like 'a%';
select t.connecte('1');
select t.egal('partage retiré : bulletins cachés', (select string_agg(categorie, ',') from public.documents), 'facture');
select t.egal('partage retiré : coûts des salariés cachés, autres chiffres visibles', t.chiffres(), '4 et 0');
select t.connecte('3');
delete from public.partages where categorie = 'chiffres' and entreprise_id::text like 'a%';
select t.connecte('1');
select t.egal('partage retiré : tous les chiffres cachés', t.chiffres(), '0 et 0');
select t.egal('partage retiré : fichiers cachés', (select count(*) from storage.objects where bucket_id = 'documents'), 1::bigint);
select t.refuse('envoi traité : ajouter un fichier', $$ insert into storage.objects (bucket_id, name) select 'envois', entreprise_id || '/' || id || '/x.pdf' from public.envois limit 1 $$);
select t.connecte('3');
update public.entreprises set ouvert = false where id::text like 'a%';
select t.connecte('1');
select t.egal('accès suspendu : plus rien', (select count(*) from public.entreprises) + (select count(*) from public.salaries)
  + (select count(*) from public.contrats) + (select count(*) from public.documents) + (select count(*) from public.envois) + (select count(*) from public.propositions) + (select count(*) from storage.objects), 0::bigint);
select t.egal('accès suspendu : aucun rôle', public.qui_suis_je(), 'ferme');
select t.refuse('accès suspendu : proposer', $$ insert into public.propositions (genre, valeur) values ('salarie', 'x') $$);
