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
