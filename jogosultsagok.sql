grant select on public.telepulesek to anon, authenticated;
grant select on public.kategoriak to anon, authenticated;
grant select on public.forrasok to anon, authenticated;
grant select on public.anyagok to anon, authenticated;
grant select on public.anyag_telepulesek to anon, authenticated;

grant select, insert, update, delete on public.telepulesek to service_role;
grant select, insert, update, delete on public.kategoriak to service_role;
grant select, insert, update, delete on public.forrasok to service_role;
grant select, insert, update, delete on public.anyagok to service_role;
grant select, insert, update, delete on public.anyag_telepulesek to service_role;
grant select, insert, update, delete on public.futasok to service_role;
grant select, insert, update, delete on public.hirek to service_role;
grant select, insert, update, delete on public.programok to service_role;

grant usage, select on all sequences in schema public to service_role;
