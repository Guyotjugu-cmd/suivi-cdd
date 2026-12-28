-- Données INVENTÉES pour essayer l'espace client : deux entreprises fictives. À lancer une fois, après base.sql.
-- Ne jamais lancer sur une base qui contient de vrais clients.
begin;
do $$ begin
  if exists (select 1 from public.entreprises) then raise exception 'La base contient déjà des entreprises.'; end if;
end $$;

insert into public.entreprises (id, nom, ouvert, chiffres_au) values
  ('aaaaaaaa-0000-4000-8000-000000000000', 'FERME DES AUBRAIS', true, '2026-12-28'),
  ('bbbbbbbb-0000-4000-8000-000000000000', 'CLOS MARVAUX', true, '2026-12-28');
insert into public.fiches values
  ('aaaaaaaa-0000-4000-8000-000000000000', 'EARL', '000 000 000 00001', 'Claude Aubrais', '01 99 00 12 34',
   'contact@aubrais.example', '4 chemin des Aubrais, 00000 Villeneuve'),
  ('bbbbbbbb-0000-4000-8000-000000000000', 'SARL', '000 000 000 00002', 'Camille Marvaux', '01 99 00 56 78',
   'bureau@marvaux.example', '12 route du Clos, 00000 Marvaux');
insert into public.partages
  select id, c from public.entreprises, unnest(array['chiffres', 'couts', 'bulletin', 'contrat', 'facture']) c
  where not (nom = 'CLOS MARVAUX' and c = 'contrat');

-- salariés, contrat en cours, et nombre de mois travaillés en 2024, 2025 et 2026
create temp table s (e text, nom text, type text, debut date, fin date, poste text, lieu text, mois int[]) on commit drop;
insert into s values
  ('FERME DES AUBRAIS', 'Jade Molinet', 'CDI', '2024-03-01', null, 'Chef de culture', 'Villeneuve', '{10,11,12}'),
  ('FERME DES AUBRAIS', 'Axel Perrigan', 'CDD', '2026-02-02', '2027-01-29', 'Tractoriste', 'Villeneuve', '{9,10,11}'),
  ('FERME DES AUBRAIS', 'Rose Tavernel', 'CDD', '2026-03-02', '2027-02-26', 'Ouvrière agricole', 'Villeneuve', '{8,10,10}'),
  ('FERME DES AUBRAIS', 'Sami Oudart', 'CDD', '2026-04-01', '2027-01-15', 'Ouvrier agricole', 'Villeneuve', '{7,7,9}'),
  ('CLOS MARVAUX', 'Tom Lescure', 'CDI', '2023-09-01', null, 'Caviste', 'Marvaux', '{12,12,12}'),
  ('CLOS MARVAUX', 'Zoé Aubertal', 'CDD', '2026-04-01', '2027-03-31', 'Ouvrière viticole', 'Marvaux', '{8,9,9}'),
  ('CLOS MARVAUX', 'Malo Finestre', 'CDD', '2026-06-01', '2027-01-31', 'Ouvrier viticole', 'Marvaux', '{6,7,7}');
insert into public.salaries (entreprise_id, nom) select e.id, s.nom from s join public.entreprises e on e.nom = s.e;
insert into public.contrats (entreprise_id, salarie_id, type, debut, fin, poste, lieu)
  select p.entreprise_id, p.id, s.type, s.debut, s.fin, s.poste, s.lieu from s join public.salaries p using (nom);
insert into public.heures
  select p.entreprise_id, p.id, make_date(a, m, 1), 20, 7
  from s join public.salaries p using (nom), generate_series(2024, 2026) a, generate_series(1, 12) m
  where m > 12 - s.mois[a - 2023] and not (a = 2026 and m = 12 and s.nom in ('Sami Oudart', 'Malo Finestre'));
insert into public.couts_salaries
  select h.entreprise_id, h.salarie_id, h.mois, round(b * .79), round(b * .21), round(b * .18)
  from public.heures h, lateral (select h.jours * h.heures_jour
    * (array[11.9, 12.2, 12.5])[extract(year from h.mois)::int - 2023] b) x;

create temp table v (e text, a int, ht numeric[], achats numeric) on commit drop;
insert into v values
  ('FERME DES AUBRAIS', 2026, '{8200,9100,11400,14800,17600,21300,24100,22800,27500,18900,13200,10400}', 29800),
  ('FERME DES AUBRAIS', 2025, '{7900,8800,10200,13900,16100,19400,22600,23300,24800,16200,12100,9700}', 27900),
  ('FERME DES AUBRAIS', 2024, '{7100,8300,9600,12800,15200,18100,20900,21400,22700,15600,11300,9200}', 26900),
  ('CLOS MARVAUX', 2026, '{5200,5600,6900,8100,8800,9400,9900,10800,16400,12100,7300,6100}', 21600),
  ('CLOS MARVAUX', 2025, '{5900,6100,7200,8600,9500,10300,10700,11600,17800,12900,7700,6400}', 20900),
  ('CLOS MARVAUX', 2024, '{5500,5900,6800,8200,9100,9800,10200,11100,16900,12300,7400,6200}', 19800);
insert into public.chiffres_mois
  select e.id, make_date(a, m, 1), ht[m], ht[m] * 1.2, round(achats / 12, 2)
  from v join public.entreprises e on e.nom = v.e, generate_series(1, 12) m;
insert into public.ventes_par_client
  select e.id, 2026, c.nom, round((select sum(x) from unnest(v.ht) x) * c.part / 100)
  from v join public.entreprises e on e.nom = v.e and v.a = 2026
  join (values ('FERME DES AUBRAIS', 'Client fictif A', 34), ('FERME DES AUBRAIS', 'Client fictif B', 21),
               ('FERME DES AUBRAIS', 'Client fictif C', 16), ('CLOS MARVAUX', 'Client fictif D', 22),
               ('CLOS MARVAUX', 'Client fictif E', 19), ('CLOS MARVAUX', 'Client fictif F', 15)) c (e, nom, part) on c.e = v.e;
insert into public.factures_a_encaisser
  select e.id, f.* from public.entreprises e join lateral (values
    ('FERME DES AUBRAIS', 'F-118', 'Client fictif A', date '2026-10-15', date '2026-11-15', 3480),
    ('FERME DES AUBRAIS', 'F-124', 'Client fictif C', '2026-11-10', '2026-12-10', 1260),
    ('FERME DES AUBRAIS', 'F-131', 'Client fictif B', '2026-12-15', '2027-01-15', 5940),
    ('FERME DES AUBRAIS', 'F-133', 'Client fictif A', '2026-12-20', '2027-01-20', 4200),
    ('CLOS MARVAUX', 'M-061', 'Client fictif E', '2026-09-30', '2026-10-30', 2190),
    ('CLOS MARVAUX', 'M-070', 'Client fictif D', '2026-12-10', '2027-01-10', 3120)) x (e, f, c, d1, d2, r) on x.e = e.nom
  cross join lateral (values (x.f, x.c, x.d1, x.d2, x.r)) f;
insert into public.devis_en_attente
  select e.id, d.n, d.c, '2026-12-05', d.ht from public.entreprises e join (values
    ('FERME DES AUBRAIS', 'D-41', 'Client fictif B', 6800), ('FERME DES AUBRAIS', 'D-42', 'Client fictif C', 4300),
    ('FERME DES AUBRAIS', 'D-43', 'Client fictif A', 3500), ('CLOS MARVAUX', 'V-12', 'Client fictif F', 2900),
    ('CLOS MARVAUX', 'V-13', 'Client fictif E', 2400)) d (e, n, c, ht) on d.e = e.nom;

-- Des lignes d'exemple sans fichier : l'application le dit quand on les ouvre.
insert into public.documents (entreprise_id, salarie_id, categorie, nom, ajoute_le, chemin)
  select p.entreprise_id, p.id, d.c, d.n, d.le, p.entreprise_id || '/exemple-' || p.id || '-' || d.f
  from public.salaries p, (values
    ('bulletin', 'Bulletin de salaire, novembre 2026', timestamptz '2026-12-05', 'nov.pdf'),
    ('bulletin', 'Bulletin de salaire, octobre 2026', '2026-11-05', 'oct.pdf'),
    ('contrat', 'Contrat de travail', '2026-04-02', 'contrat.pdf'),
    ('contrat', 'DPAE', '2026-04-01', 'dpae.pdf')) d (c, n, le, f);
insert into public.documents (entreprise_id, categorie, nom, ajoute_le, chemin)
  select id, 'facture', 'Fournisseur ' || f, '2026-11-12', id || '/exemple-facture-' || f || '.pdf'
  from public.entreprises, unnest(case nom when 'CLOS MARVAUX' then array['D', 'E'] else array['A', 'B', 'C'] end) f;
commit;
