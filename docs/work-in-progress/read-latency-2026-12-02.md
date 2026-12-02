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

## Incidente de la tarde y reversión (2026-12-02 18:12–18:45 Madrid)

**Síntoma (owner):** «No se pudo conectar con PokeApp» en la web y «no puede
sincronizar» en el Launcher de otro entrenador, con seis entrenadores jugando
tras estrenar la ruleta.

**Causa 1 — el paralelismo de esta mañana (mío).** Con lecturas paralelas, cada
pantalla lanzaba hasta ocho consultas a Supabase a la vez y cada petición
autenticada, dos. Abrir la web dispara unas diez pantallas, así que una carga
ponía decenas de consultas sobre PostgREST, cuyo pool de base de datos tiene
unas diez conexiones (`db_pool` por defecto) y responde error tras esperar
10 s (`db_pool_acquisition_timeout`). Lecturas de 5–16 s y 503 a los 11–16 s
con `frontend_read_failed … cause=APIError`. Evidencia: ese log aparece 8 veces
en `8b7e4911` y **0** en los once despliegues anteriores (desde el 19-nov,
incluidos días de mucho uso). Arreglo `0619879`: `concurrently()` vuelve a
ejecutar en orden y `resolve_principal` es exactamente el de antes de
`564ae63`; las pruebas exigen como máximo una consulta en vuelo por petición.
API `28d14803-1c58-426a-815b-c382573dfa8f` (rollback: `8b7e4911`, que
reintroduce el problema; la versión secuencial anterior es `6585ac04`). Primera
muestra tras el despliegue: lecturas p50 0,7 s, p90 2,2 s, máx 3,2 s.

**Causa 2 — permiso quitado en 094 (de antes).** 094 revocó
`lifecycle_physical_counts(uuid)` a `service_role` sin volver a concederlo; las
funciones invoker que la API llama (`api_admin_get_setup` vía
`lifecycle_physical_open`, la previsualización de cancelación y
`api_admin_season_lifecycle`) fallaban con «permission denied» → Administración
› Temporada respondía 503 cada pocos segundos. Migración **097** (solo ese
`grant`), backup `pre-release-20261202T173531Z` (SHA256 `eda23283…`), ensayo
18/18 sobre la copia real (reproduce el fallo antes y la respuesta después,
ACL exacta), aplicada una vez como `20261202174022`; lectura en producción:
`service_role` ejecuta, `anon`/`authenticated` no, `_v093` sigue privada.

**No era causa:** las subidas de partida (todas `parsed`), el verificador
(inactivo, sin pendientes), las renovaciones de sesión (dos 503 reintentados
con éxito en el mismo segundo) ni los 499 (navegaciones del navegador,
mediana 0,9 s). Las tiradas de ruleta de hoy (las seis primeras reales) se
registraron bien; el vale de STeeLAG ya se entregó (Carbón).

**Lección:** el paralelismo dentro de una petición multiplica la presión sobre
un pool pequeño en cuanto hay varios usuarios. Cualquier vuelta a lecturas
paralelas necesita antes un límite global por proceso por debajo del pool de
PostgREST (o un pool mayor) y una prueba de carga con varias pantallas a la vez.

### STeeLAG: «su partida no permite leer la caja de muertos» (19:00 Madrid)

No era la incidencia de conexión. Entre las 14:07 y las 18:23 sus partidas
traían el Hitmontop con IVs/naturaleza cambiados (aviso de gravedad alta), con
los identificadores nativos de un Pokémon ya conocido: identidad ambigua con
candidatos → la caja de muertos dejó de ser fuente fiable (bloqueo
`death_history_source_unavailable`, checkpoint en la revisión 31). Desde las
18:31 la partida vuelve a ser limpia (caja 7 con los mismos 7 Pokémon), pero la
recuperación automática exige que todo el tramo sea fiable, así que hacía falta
la confirmación de Administración, cuya pantalla estuvo rota de 094 a 097.

El owner confirmó 7/0/3 a las 18:53 (aceptado), pero la confirmación no movía el
checkpoint: el historial seguía «no conocido» y el siguiente seguimiento (una
sincronización o abrir la J2) lo habría bloqueado como `observation_gap`
(reproducido en copias restauradas de las 18:35 y 18:58). **098**
(`20261202180706`, backup `pre-release-20261202T180454Z`, ensayo 18/18): la
confirmación de un bloqueo de fuente pasa por el camino de «intervalo sin
evidencia» y deja el checkpoint en la partida confirmada (una sola confirmación
basta; un rechazo no deja rastro); el historial ya confirmado de STeeLAG pasa a
conocido (7 muertes, checkpoint 40). Solo cambió su fila.
