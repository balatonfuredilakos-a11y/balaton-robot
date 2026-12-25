-- Dátum-takarítás a BalaNews / HÍR8230 adatbázisban
-- Futtatás: Supabase -> SQL Editor -> beillesztés -> Run
-- A végén számokat ad vissza, azokat kell visszaküldeni ellenőrzésre.

-- 1) Lejárt programok archiválása (nem törlés: állapotváltás)
update public.anyagok
set allapot = 'archivalt'
where tipus = 'program'
  and allapot <> 'archivalt'
  and coalesce(esemeny_vege, esemeny_kezdes) is not null
  and coalesce(esemeny_vege, esemeny_kezdes) < now();

-- 2) Régi forrásdátumú, még ellenőrzésre váró hírek archiválása
update public.anyagok
set allapot = 'archivalt'
where tipus <> 'program'
  and allapot = 'ellenorzes'
  and forras_megjelent_at is not null
  and forras_megjelent_at < now() - interval '7 days';

-- 3) Megjelenési nézetek: lejárt program közzétéve sem listázódhat
drop view if exists public.balanews_anyagok;
create view public.balanews_anyagok as
select
  a.*,
  k.nev as kategoria_nev,
  k.azonosito as kategoria_azonosito,
  f.nev as forras_nev,
  f.tipus as forras_tipus,
  coalesce(
    (select jsonb_agg(jsonb_build_object(
       'id', t.id, 'nev', t.nev, 'slug', t.slug, 'hir8230', t.hir8230,
       'elsodleges', at.elsodleges
     ) order by at.elsodleges desc, t.nev)
     from public.anyag_telepulesek at
     join public.telepulesek t on t.id = at.telepules_id
     where at.anyag_id = a.id),
    '[]'::jsonb
  ) as telepulesek
from public.anyagok a
left join public.kategoriak k on k.id = a.kategoria_id
left join public.forrasok f on f.id = a.forras_id
where a.allapot = 'kozzetett'
  and a.kivetel_balanews = false
  and exists (
    select 1 from public.anyag_telepulesek at
    where at.anyag_id = a.id
  )
  and not (
    a.tipus = 'program'
    and coalesce(a.esemeny_vege, a.esemeny_kezdes) is not null
    and coalesce(a.esemeny_vege, a.esemeny_kezdes) < now()
  );

drop view if exists public.hir8230_anyagok;
create view public.hir8230_anyagok as
select
  a.*,
  k.nev as kategoria_nev,
  k.azonosito as kategoria_azonosito,
  f.nev as forras_nev,
  f.tipus as forras_tipus,
  coalesce(
    (select jsonb_agg(jsonb_build_object(
       'id', t.id, 'nev', t.nev, 'slug', t.slug, 'hir8230', t.hir8230,
       'elsodleges', at.elsodleges
     ) order by at.elsodleges desc, t.nev)
     from public.anyag_telepulesek at
     join public.telepulesek t on t.id = at.telepules_id
     where at.anyag_id = a.id),
    '[]'::jsonb
  ) as telepulesek
from public.anyagok a
left join public.kategoriak k on k.id = a.kategoria_id
left join public.forrasok f on f.id = a.forras_id
where a.allapot = 'kozzetett'
  and a.kivetel_hir8230 = false
  and exists (
    select 1
    from public.anyag_telepulesek at
    join public.telepulesek t on t.id = at.telepules_id
    where at.anyag_id = a.id
      and t.hir8230 = true
  )
  and not (
    a.tipus = 'program'
    and coalesce(a.esemeny_vege, a.esemeny_kezdes) is not null
    and coalesce(a.esemeny_vege, a.esemeny_kezdes) < now()
  );

grant select on public.balanews_anyagok to anon, authenticated;
grant select on public.hir8230_anyagok to anon, authenticated;

-- 4) Ellenőrző számok
select
  (select count(*) from public.anyagok) as osszes_anyag,
  (select count(*) from public.anyagok where allapot = 'kozzetett') as kozzetett,
  (select count(*) from public.anyagok where allapot = 'ellenorzes') as ellenorzesre_var,
  (select count(*) from public.anyagok where allapot = 'archivalt') as archivalt,
  (select count(*) from public.anyagok
    where tipus = 'program' and allapot <> 'archivalt'
      and coalesce(esemeny_vege, esemeny_kezdes) < now()) as lejart_program_maradt,
  (select count(*) from public.balanews_anyagok) as balanews_listazott,
  (select count(*) from public.hir8230_anyagok) as hir8230_listazott;
