"""Verify 091 changes only the three incorrect catalog identities.

Used on the disposable restored backup and on read-only production snapshots.
No purchase, delivery receipt, price, name or product identity may change.
"""

from __future__ import annotations

from datetime import datetime
import json


EXPECTED = {
    "lupa": {
        "image_key": "wide-lens",
        "description": "Aumenta la precision de los movimientos un 10%.",
    },
    "baya_ziuela": {
        "image_key": "lum-berry",
        "description": "Cura cualquier problema de estado y confusion.",
    },
    "baya_atania": {
        "image_key": "chesto-berry",
        "description": "Cura sueno.",
    },
}
ALLOWED_COLUMNS = {"image_key", "description", "updated_at"}


def rows(pg):
    return [json.loads(row) for row in pg.lines(
        "select to_jsonb(t)::text from public.shop_items t order by code", "supabase_admin")]


def verify(before, after):
    old = {row["code"]: row for row in before}
    new = {row["code"]: row for row in after}
    problems = []
    if set(old) != set(new):
        problems.append("catalog products added or removed")
    if not set(EXPECTED) <= set(old):
        problems.append("a corrected product is missing from the source catalog")
    changed = []
    for code, previous in old.items():
        if code not in new:
            continue
        current = new[code]
        if code not in EXPECTED:
            if previous != current:
                problems.append(f"unrelated product changed: {code}")
            continue
        expected = {**previous, **EXPECTED[code]}
        if {k: v for k, v in current.items() if k != "updated_at"} != {
                k: v for k, v in expected.items() if k != "updated_at"}:
            problems.append(f"unexpected product fields: {code}")
        if datetime.fromisoformat(current["updated_at"]) < datetime.fromisoformat(previous["updated_at"]):
            problems.append(f"product timestamp moved backwards: {code}")
        if current != previous:
            changed.append(code)
    if set(changed) != set(EXPECTED):
        problems.append("exactly the three corrected products must change")
    return {"products": len(after), "changed_products": sorted(changed), "problems": problems}


def dependent_views(pg):
    return set(pg.lines("""with recursive dep(oid) as (
        select 'public.shop_items'::regclass::oid
        union
        select r.ev_class from pg_depend d join pg_rewrite r on r.oid=d.objid join dep on dep.oid=d.refobjid
        where r.ev_class<>d.refobjid)
      select 'view '||n.nspname||'.'||c.relname from dep join pg_class c on c.oid=dep.oid
        join pg_namespace n on n.oid=c.relnamespace where c.relkind='v' and n.nspname='public' order by 1""",
        "supabase_admin"))
