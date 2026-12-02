-- 097: give the backend back its right to count a season's open physical
-- operations.
--
-- 094 replaced public.lifecycle_physical_counts(uuid) (it now also counts
-- reserved badge/roulette egg deliveries) and revoked it from every role,
-- service_role included, without granting it again. 069 and 074 had granted it
-- to service_role on purpose: the invoker functions the API calls as
-- service_role read it —
--   api_admin_get_setup -> lifecycle_physical_open (Administración › Temporada),
--   api_admin_season_cancellation_preview,
--   api_admin_season_lifecycle (cancel/discard a season).
-- Since 094 every one of them failed with "permission denied for function
-- lifecycle_physical_counts" and the API answered 503 (seen in production on
-- 2026-12-02: Administración retried every few seconds).
--
-- Only this grant changes. The function stays SECURITY DEFINER, private to
-- browsers (anon/authenticated) and reads nothing a caller could not already
-- read; its private predecessor lifecycle_physical_counts_v093 stays private.
begin;

grant execute on function public.lifecycle_physical_counts(uuid) to service_role;

notify pgrst, 'reload schema';

commit;
