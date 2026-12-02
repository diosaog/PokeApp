"""097 rehearsal checks on the restored production copy.

Before 097 the season administration reads the API runs as service_role fail
with "permission denied for function lifecycle_physical_counts" (094 revoked
it). After 097 every one of them answers for every draft/active season, and
the function, its private predecessor and every browser role keep their ACL.
All calls run inside rolled-back transactions: the restored copy is untouched.
"""

PERMISSION = "permission denied for function lifecycle_physical_counts"


def _admin_calls(pg):
    """(label, sql) for each admin read of each draft/active season, as the
    API's service_role with the first enabled administrator as actor."""
    seasons = pg.lines(
        "select id from public.seasons where status in ('draft','active') order by created_at",
        "supabase_admin",
    )
    admins = pg.lines(
        "select id from public.trainers where is_admin and globally_enabled and auth_user_id is not null"
        " order by created_at limit 1",
        "supabase_admin",
    )
    if not seasons or not admins:
        return []
    actor = admins[0]
    calls = []
    for sid in seasons:
        request = f"jsonb_build_object('season_id','{sid}','actor_trainer_id','{actor}')"
        calls.append((f"setup:{sid}", f"select public.api_admin_get_setup({request})->>'cancellation_mode'"))
        calls.append(
            (f"cancellation_preview:{sid}", f"select public.api_admin_season_cancellation_preview({request})->>'mode'")
        )
    return calls


def _as_service_role(pg, statement):
    script = f"begin;\nset local role service_role;\n{statement};\nrollback;\n"
    run = pg.sql(script, "postgres", ok=False)
    return run.returncode, (run.out.strip() if not run.returncode else run.err.strip()[-300:])


def _acl(pg):
    return pg.lines(
        """select p.proname||' anon='||has_function_privilege('anon',p.oid,'execute')
          ||' authenticated='||has_function_privilege('authenticated',p.oid,'execute')
          ||' service_role='||has_function_privilege('service_role',p.oid,'execute')
          ||' definer='||p.prosecdef
        from pg_proc p join pg_namespace n on n.oid=p.pronamespace
        where n.nspname='public' and p.proname in ('lifecycle_physical_counts','lifecycle_physical_counts_v093')
        order by 1""",
        "supabase_admin",
    )


def restored_before(pg):
    calls = _admin_calls(pg)
    outcomes = {label: _as_service_role(pg, sql) for label, sql in calls}
    return {"calls": calls, "outcomes": outcomes, "acl": _acl(pg)}


def restored_verify(pg, before):
    problems = []
    calls = before["calls"]
    if not calls:
        problems.append("no draft/active season with an enabled administrator to check")
    reproduced = [label for label, (code, text) in before["outcomes"].items() if code and PERMISSION in text]
    after = {label: _as_service_role(pg, sql) for label, sql in calls}
    failing = {label: text for label, (code, text) in after.items() if code}
    if failing:
        problems.append({"still_failing_after_097": failing})
    answers = {label: text for label, (code, text) in after.items() if not code}
    for label, text in answers.items():
        if text not in ("clean", "preserving", "unavailable"):
            problems.append({"unexpected_mode": {label: text}})
    acl = _acl(pg)
    expected = [
        "lifecycle_physical_counts anon=false authenticated=false service_role=true definer=true",
        "lifecycle_physical_counts_v093 anon=false authenticated=false service_role=false definer=true",
    ]
    if acl != expected:
        problems.append({"acl": acl, "expected": expected})
    return {
        "status": "PASS" if not problems else "FAIL",
        "problems": problems,
        "reproduced_before_097": sorted(reproduced),
        "acl_before": before["acl"],
        "acl_after": acl,
        "answers_after": answers,
        "scope": "restored production copy, every call rolled back",
    }
