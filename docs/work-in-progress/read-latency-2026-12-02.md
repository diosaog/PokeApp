# Faster screen reads — 2026-12-02

Owner request (2026-12-02): after the roulette, review and improve whatever
can be improved, including speed. Status: PUBLISHED (API only) — measured
production effect pending real traffic (see «Publicación»).

## Evidence before the change

Production HTTP logs of the API (`railway logs <deployment> --http`), main
browser reads, p50 over the available traffic:

| Read | p50 | Round trips (sequential) |
|---|---:|---:|
| `GET /v1/read/seasons/{id}/overview` (Inicio, Liga) | **1.8–2.2 s** | 13 |
| `GET /v1/read/seasons/{id}/league` (Liga › General) | 0.93 s | 3 + per-unlinked |
| `GET /v1/read/seasons/{id}/shop` (Tienda) | 0.67–0.76 s | 5 |
| `GET /v1/read/seasons/{id}/inventory` (perfil, Launcher) | — (no sample) | ~15 |

Each round trip from Railway to Supabase costs roughly 80–150 ms; these reads
were the sum of their independent queries.

## Change

`app/application/frontend_reads.py` gains `concurrently(*calls)`: independent
read-only calls run at once on a short-lived thread pool over the existing
process-wide HTTP/1.1 pool (built for concurrent use), and results are consumed
in the original order so the first failing call of that order raises — an
unknown season is still a 404 before any other error.

- `overview`: its 13 reads in one round.
- `shop`: season, League game, catalogue and wallet together; offers after.
- `inventory`: three rounds (request-only reads; day locks + catalogue;
  everything that needed them). Conditional reads happen exactly when they did
  before (no catalogue without purchases, no locks without a current day...).
- `league_general`: aggregate, participants and robbery round together; the
  aggregate raises its own 404 first.

No SQL, schema, response or authorization change. Tests: the 405–488 tests
covering these reads plus `tests/test_frontend_read_concurrency.py` (overlap,
order, 404 precedence, identical conditional reads).

## Publicación

Source `8bae337`; full tracked Python suite 1,818 tests OK. API deployment
`76c5fd16-3c01-41a7-ba7b-36a7c84f66bb` SUCCESS at 2026-12-02 09:01 Madrid from
the committed export (rollback: `6585ac04`, the roulette release). Health OK,
same 162 paths, anonymous/bad-bearer → 401. No SQL, web, verifier or Launcher
change.

To measure: `railway logs 76c5fd16-… --http --json` and compare the p50 of
`/overview`, `/shop`, `/league` and `/inventory` with the table above once
players have opened those screens (none had at publication time).

## Segunda ronda (2026-12-02, revisión general)

Owner request (2026-12-02): «revisa más cosas que puedas mejorar… ajustes para
que sea más rápida la web, optimización, optimización de Railway».

Evidence (same HTTP logs): `GET /v1/me` p50 0.21 s and `GET /v1/read/seasons`
p50 0.35 s although each reads one row — every authenticated request first
pays three sequential round trips (Supabase Auth `get_user`, trainer lookup,
`account_session_allowed`). `GET …/team-preview` (Batallas) p50 **1.09 s**:
season, names, roster, day, locks, flag sources, entities, flags, private
lock and, without locks, two provisional party chains, all one by one.

Changes (no SQL, schema, response or authorization change):

- `app/api/security.py`: once Supabase has verified the token, the trainer
  lookup and the session guard run together (one round trip less on **every**
  authenticated request). Outcomes keep their order: lookup outage → 503,
  unknown trainer → 401, then revoked → 401 / guard outage → 503. An unverified
  token still reaches neither (`tests/test_principal_concurrency.py`).
- `app/application/team_preview.py`: season + names + roster in one round;
  day + public locks + flag sources + the owner's private lock in one round
  (the private SELECT keeps its exact condition: battle mode and the
  authenticated viewer selected); the two provisional party chains together.
  New tests compare each answer and the multiset of reads with the sequential
  order (`tests/test_api_team_preview.py`).
- `app/application/frontend_reads.py`: `pc` (Inicio › Tu equipo) runs the
  season check with the save chain; `trainer_collection` (Entrenadores ›
  perfil, Team Preview) reads season + participant, then counter + save chain.
  Errors keep their order (season, participant, counter, collection).

Checked and left as is: Railway's edge already gzips API responses
(`openapi.json` 311 KB → 32 KB on the wire); usage stays under the Hobby
plan's included $5 (about $0.60 used by 2026-12-02); the web shell's hashed
assets are immutable-cached and every screen is a lazy chunk.

### Publicación (segunda ronda)

Source `564ae63`; full tracked Python suite 1,826 tests OK. API deployment
`8b7e4911-0aa2-443b-980e-5ee9440b9ec4` SUCCESS at 2026-12-02 09:42 Madrid from
the committed export (rollback: `76c5fd16`). Health OK, same 162 paths,
anonymous/bad-bearer → 401. Measure as above, adding `/team-preview`, `/pc`,
`/collection` and `/v1/me` to the comparison.

The same session published web `f68306fe` (source `4e23eb7`, rollback
`810031ca`): CSS and the Home tile only; all served assets byte-identical to
the local build, `/launcher/download` still 0.26.24.
