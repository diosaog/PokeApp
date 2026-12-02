"""098 rehearsal checks on the restored production copy.

Footprint: unblocked histories whose latest confirmation is newer than their
checkpoint (every Pokémon in that confirmed dead box already has its death).
Before 098 they are not known (death_history_source_changed) and the next
tracking blocks them as an observation gap. After 098 they are known with the
confirmed total and stay known after tracking; nothing else changes. On the
same copy, a source-error blocker confirmed once becomes known at once, and a
refused confirmation leaves no trace. All probes run in rolled-back
transactions.
"""

import json
import uuid

HISTORY_COLUMNS_ALLOWED = {"last_identity_revision_id", "revision", "updated_at"}


def _rows(pg, sql):
    return [json.loads(line) for line in pg.lines(sql, "supabase_admin")]


def _footprint(pg):
    return pg.lines(
        """select h.season_player_id from public.league_death_history h
        join lateral (select identity_revision_id,confirmed_at from public.league_death_resolutions x
          where x.season_player_id=h.season_player_id order by confirmed_at desc,id desc limit 1) x on true
        join public.pokemon_identity_revisions confirmed on confirmed.id=x.identity_revision_id
        join public.pokemon_identity_revisions tracked on tracked.id=h.last_identity_revision_id
        join public.season_players p on p.id=h.season_player_id
        join public.seasons s on s.id=p.season_id
        where tracked.revision_number<confirmed.revision_number and confirmed.season_id=tracked.season_id
          and confirmed.trainer_id=tracked.trainer_id and h.blocking_reason is null and h.confirmed_at>=x.confirmed_at
          and p.status='active' and p.dead_box_number=h.dead_box_number and s.status in ('draft','active')
          and not exists(select 1 from public.pokemon_observations o where o.revision_id=confirmed.id
            and o.source='box' and o.box_number=h.dead_box_number and (o.pokemon_entity_id is null or not exists(
              select 1 from public.league_death_events e where e.season_player_id=h.season_player_id
                and e.pokemon_entity_id=o.pokemon_entity_id)))
        order by 1""",
        "supabase_admin",
    )


def _totals(pg):
    return {
        row["pid"]: row
        for row in _rows(
            pg,
            """select jsonb_build_object('pid',p.id,'known',t->'known','reason',t->'blocking_reason',
                 'actual',t->'actual_deaths','wipe',t->'wipe_counter',
                 'tracked',(select r.revision_number from public.pokemon_identity_revisions r
                   where r.id=h.last_identity_revision_id))::text
               from public.season_players p join public.seasons s on s.id=p.season_id and s.status in ('draft','active')
               join public.league_death_history h on h.season_player_id=p.id
               cross join lateral public.league_death_totals(p.id) t order by p.id""",
        )
    }


def _history(pg):
    return {
        row["season_player_id"]: row
        for row in _rows(pg, "select to_jsonb(h)::text from public.league_death_history h order by season_player_id")
    }


def _league_rows(pg):
    seasons = pg.lines("select id from public.seasons where status in ('draft','active') order by id", "supabase_admin")
    result = {}
    for sid in seasons:
        for line in pg.lines(
            f"select x->>'season_player_id'||' '||md5(x::text) from jsonb_array_elements(public.league_general_read('{sid}')->'rows') x",
            "supabase_admin",
        ):
            pid, digest = line.split(" ", 1)
            result[pid] = digest
    return result


def _acl(pg):
    return pg.lines(
        """select p.proname||' anon='||has_function_privilege('anon',p.oid,'execute')
          ||' authenticated='||has_function_privilege('authenticated',p.oid,'execute')
          ||' service_role='||has_function_privilege('service_role',p.oid,'execute')
        from pg_proc p join pg_namespace n on n.oid=p.pronamespace
        where n.nspname='public' and p.proname in ('api_admin_death_history','api_admin_death_history_v097') order by 1""",
        "supabase_admin",
    )


def restored_before(pg):
    footprint = _footprint(pg)
    totals = _totals(pg)
    # What the next sync or the matchday opening does to each footprint history today.
    tracking = {}
    for pid in footprint:
        run = pg.sql(
            f"begin;\nselect public.league_track_deaths('{pid}');\n"
            f"select public.league_death_totals('{pid}')->>'blocking_reason';\nrollback;\n",
            "postgres",
            ok=False,
        )
        tracking[pid] = run.out.strip().splitlines()[-1] if not run.returncode else "ERROR " + run.err.strip()[-200:]
    return {"footprint": footprint, "totals": totals, "history": _history(pg),
            "league": _league_rows(pg), "tracking_before": tracking}


def _reconcile_probe(pg, pid, before_tracked_rev, counts, refuse):
    """Recreate a source-error blocker at the old checkpoint, then confirm once."""
    actor = pg.lines(
        "select id from public.trainers where is_admin and globally_enabled and auth_user_id is not null"
        " order by created_at limit 1",
        "supabase_admin",
    )[0]
    sid = pg.lines(f"select season_id from public.season_players where id='{pid}'", "supabase_admin")[0]
    old = pg.lines(
        f"select r.id from public.pokemon_identity_revisions r join public.season_players p"
        f" on p.season_id=r.season_id and p.trainer_id=r.trainer_id where p.id='{pid}' and r.revision_number={before_tracked_rev}",
        "supabase_admin",
    )[0]
    actual = counts["actual"] - (1 if refuse else 0)
    body = (f"jsonb_build_object('actual_deaths',{actual},'wipe_deaths',{counts['wipe']},'segment_deaths',{counts['segment']},"
            f"'source_sha256',public.league_death_source('{pid}')->>'source_sha256',"
            f"'expected_revision',(public.league_death_admin_state('{pid}')->>'revision')::bigint,"
            f"'reason','rehearsal','evidence','rehearsal','revived_entity_ids','[]'::jsonb)")
    request = (f"jsonb_build_object('operation','reconcile','request',jsonb_build_object('actor_trainer_id','{actor}',"
               f"'season_id','{sid}','resource_id','{pid}','idempotency_key','{uuid.uuid4()}','body',{body}))")
    outcome = "refused" if refuse else "accepted"
    script = f"""begin;
update public.league_death_history set blocking_reason='death_history_source_unavailable',last_identity_revision_id='{old}'
  where season_player_id='{pid}';
do $probe$ declare answer jsonb; begin
  execute 'set local role service_role';
  begin
    answer=public.api_admin_death_history({request});
    raise notice 'PROBE accepted known=%', answer->>'known';
  exception when others then
    raise notice 'PROBE refused %', sqlerrm;
  end;
  execute 'reset role';
end $probe$;
select '{outcome}'||' '||coalesce(h.blocking_reason,'none')||' '||(select r.revision_number from public.pokemon_identity_revisions r
  where r.id=h.last_identity_revision_id)||' '||(public.league_death_totals('{pid}')->>'known')
  from public.league_death_history h where h.season_player_id='{pid}';
select public.league_track_deaths('{pid}');
select 'tracked '||(public.league_death_totals('{pid}')->>'known');
rollback;
"""
    run = pg.sql(script, "postgres", ok=False)
    notices = [line for line in run.err.splitlines() if "PROBE" in line]
    return {"returncode": run.returncode, "out": run.out.strip().splitlines(), "notices": notices,
            "error": run.err.strip()[-300:] if run.returncode else None}


def restored_verify(pg, before):
    problems = []
    footprint = before["footprint"]
    if not footprint:
        problems.append("no confirmed history left behind its checkpoint on this copy")
    totals = _totals(pg)
    history = _history(pg)
    league = _league_rows(pg)
    for pid, row in totals.items():
        old = before["totals"].get(pid)
        if pid in footprint:
            if row["known"] is not True or row["reason"] is not None or row["actual"] is None:
                problems.append({"footprint_not_known": pid, "after": row})
        elif row != old:
            problems.append({"unrelated_totals_changed": pid, "before": old, "after": row})
    for pid, row in history.items():
        old = before["history"].get(pid)
        changed = {k for k in set(row) | set(old or {}) if (old or {}).get(k) != row.get(k)}
        if pid in footprint:
            if not changed or not changed <= HISTORY_COLUMNS_ALLOWED:
                problems.append({"footprint_history_columns": pid, "changed": sorted(changed)})
        elif changed:
            problems.append({"unrelated_history_changed": pid, "changed": sorted(changed)})
    league_changed = sorted(pid for pid in set(league) | set(before["league"]) if league.get(pid) != before["league"].get(pid))
    if not set(league_changed) <= set(footprint):
        problems.append({"league_rows_changed_outside_footprint": league_changed})
    probes = {}
    for pid in footprint:
        tracked_before = before["totals"][pid]["tracked"]
        segment = pg.lines(f"select public.league_death_admin_state('{pid}')->>'segment_deaths'", "supabase_admin")[0]
        counts = {"actual": totals[pid]["actual"], "wipe": totals[pid]["wipe"], "segment": int(segment)}
        after_track = pg.sql(
            f"begin;\nselect public.league_track_deaths('{pid}');\n"
            f"select public.league_death_totals('{pid}')->>'known';\nrollback;\n", "postgres", ok=False)
        if after_track.returncode or after_track.out.strip().splitlines()[-1] != "true":
            problems.append({"footprint_unknown_after_tracking": pid, "out": after_track.out, "err": after_track.err[-200:]})
        accepted = _reconcile_probe(pg, pid, tracked_before, counts, refuse=False)
        refused = _reconcile_probe(pg, pid, tracked_before, counts, refuse=True)
        probes[pid] = {"counts": counts, "accepted": accepted, "refused": refused}
        if accepted["returncode"] or not any("PROBE accepted known=true" in n for n in accepted["notices"]):
            problems.append({"one_confirmation_not_known": pid, "probe": accepted})
        elif (not accepted["out"] or not accepted["out"][0].startswith("accepted none ")
              or not accepted["out"][0].endswith(" true") or accepted["out"][-1] != "tracked true"):
            problems.append({"confirmed_state": pid, "probe": accepted})
        if refused["returncode"] or not any("PROBE refused death_history_inconsistent" in n for n in refused["notices"]):
            problems.append({"refusal_not_inconsistent": pid, "probe": refused})
        elif not refused["out"] or not refused["out"][0].startswith(f"refused death_history_source_unavailable {tracked_before} "):
            problems.append({"refusal_left_a_trace": pid, "probe": refused})
    acl = _acl(pg)
    expected = [
        "api_admin_death_history anon=false authenticated=false service_role=true",
        "api_admin_death_history_v097 anon=false authenticated=false service_role=true",
    ]
    if acl != expected:
        problems.append({"acl": acl, "expected": expected})
    return {
        "status": "PASS" if not problems else "FAIL",
        "problems": problems,
        "footprint": footprint,
        "tracking_before_098": before["tracking_before"],
        "after": {pid: totals[pid] for pid in footprint},
        "league_rows_changed": league_changed,
        "probes": probes,
        "acl": acl,
        "scope": "restored production copy, every probe rolled back",
    }
