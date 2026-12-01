# PokeApp 2.0 Project Checkpoint

Checkpoint reconciled: 2026-10-26. This file is the project index and historical
milestone record; it does not maintain a second live phase-status ledger.

## Current project position

- Revisión de huevos y Team Lock (2026-12-01): PUBLICADO / VERIFICADO,
  Launcher 0.26.22, fuente nativa `6e35090`, web `58cfeab1` y migración 095. Botón bajo el contador de wipes con estados
  de entrega; se elimina el bloqueo competitivo heredado sin tocar el equipo
  fijado. [Diagnóstico y pruebas](work-in-progress/badge-egg-review-2026-12-01.md).

- Huevos automáticos por medallas (2026-12-01): PUBLICADO / VERIFICADO,
  fuente `56a6849`, Launcher 0.26.21, web `e0e38fe1` y migración 094. Entrega silenciosa en Caja 6 tras cierre y
  estabilidad del guardado actual, sorteo uniforme y procedencia hasta eclosión.
  La ruleta se conserva oculta. [Contrato y validación](work-in-progress/automatic-badge-eggs-2026-12-01.md).

- Robos automáticos sin aceptación (2026-12-01): PUBLICADO / VERIFICADO,
  fuente `fdec6e3`, Launcher 0.26.20 y web `bd27daf5`. Reanuda sin recibo en caché,
  retira controles manuales y permite actualizar entregas aún no iniciadas.
  Samu debe actualizar una vez si su 0.26.19 está bloqueado; su retirada física
  sigue pendiente del recibo real. Aaron confirmó arranque de Azahar al cambiar
  OpenGL por Vulkan, sin modificar SAV/fósil. API, verificador y SQL 093 sin
  cambios. [Registro y evidencia](work-in-progress/aaron-azahar-and-robbery-recovery-2026-12-01.md).

- Base de ruleta semanal (2026-12-01): CÓDIGO PREPARADO / VALIDADO, OCULTO Y SIN
  ACTIVAR por instrucción expresa. Cuatro rarezas, cinta, audio original y núcleo
  semanal persistente probados con fixtures; premios/porcentajes pendientes.
  Propuesta SQL sin aplicar, fuera de migraciones; no modifica API/web visibles.
  [Contrato y evidencia](work-in-progress/weekly-roulette-foundation.md).

- Rivales, replays y cap del paste (2026-12-01): PUBLICADO / VERIFICADO.
  Liga incorpora balances e historial por rival; los HTML de Showdown pueden
  adjuntarse y sustituirse hasta terminar la temporada. El paste del equipo
  mostrado usa el cap de la jornada, también si la copia personal es más nueva,
  sin modificar el SAV. SQL 001–093, sin pendientes; API y web verificadas con
  datos reales. [Publicación y evidencia](work-in-progress/rivals-replays-paste-cap.md).

- Hall compacto y objetos correctos (2026-11-30): PUBLICADO / VERIFICADO. Código
  `66cde90` en `claude/net-friendship-discord`, API `76edbc31`, web `08bff8ff`,
  Launcher 0.26.18 y SQL 091 `20261130222409`, sin migraciones pendientes. Lupa,
  Ziuela y Atania entregan el objeto que nombra el catálogo; verificación pública
  real correcta. Seguimiento automático `97d333f`: SQL 092, API `9b8ad621`,
  web `92114175` y Launcher 0.26.19 publicados/verificados (44 checks públicos);
  la copia de Iker en la aplicación ya tiene Lupa. Launcher 0.26.19 aplica la
  sustitución local automáticamente, sin envío de archivos; recibo real pendiente.
  [Registro y límite de la reparación](work-in-progress/hall-and-shop-identity-2026-11-30.md).

- Felicidad máxima en el PC y Batallas › Espectador sin scroll (2026-11-12): **PUBLICADO /
  VERIFICADO**. Launcher 0.26.15 en el canal estable (instalador `9eb3a60b…`, firma válida),
  web `08fb936b` (rollback `5e241403`), código `fb92000`. Antes: Launcher 0.26.14 y API
  `010a6546` (2026-11-11, bucle de actualización y nombres de objetos). Sin SQL, API ni verifier.
  Continuar desde el tip de `origin/claude/net-friendship-discord`.
  [Registro vivo](work-in-progress/felicidad-pc-y-batallas-espectador.md).

- Avisos, detector v2 (2026-11-09): **PUBLICADO / VERIFICADO**. Solo objetos competitivos y
  de crianza, desde una unidad, mochila más equipados. API `a15cfd4f` (rollback `336f3f05`),
  web `681d7e85` (rollback `983449a9`), fuente `f8c9a8b`. Sin SQL ni Launcher. Primer análisis
  v2 con la próxima sincronización. [Registro](work-in-progress/save-audit-notices.md) §7.

- Normativa de la ChampionsLocke (2026-11-09): **PUBLICADA / VERIFICADA**. Solo web:
  `983449a9` (rollback `b4076f0a`), fuente `9f2a1fc`, ruta `/normativa` visible para todos.
  Contenido estático en `web/src/features/normativa-content.ts`. API, SQL, verifier y
  Launcher sin cambios. Revivir y Robar constan como no activados todavía.
  Continuar desde el tip de `origin/claude/net-friendship-discord`.
  [Registro vivo](work-in-progress/normativa.md).

- Administración › Avisos, vigilancia informativa de saves (2026-11-08):
  **PUBLICADO / VERIFICADO**. Continuar desde el tip de `origin/claude/net-friendship-discord`.
  DB 084 `20261108192609` (aditiva; ensayo 17/17 + 25/25 sobre copia fresca), API `336f3f05`
  (rollback `f1d2896a`), web `b4076f0a` (rollback `9a17a56c`), fuente `72adbc4`. Solo informa:
  nunca bloquea, sanciona ni escribe saves. Launcher y verifier sin cambios. Primer análisis real
  con la próxima sincronización. Tests: Python 1526, Vitest 393, node 71, validador SQL 25/25.
  [Registro vivo](work-in-progress/save-audit-notices.md).

- NET con revividos tras wipe, Felicidad máxima y anuncios Team Lock (2026-11-05):
  **PUBLICADO / VERIFICADO**. Continuar desde el tip de `origin/claude/net-friendship-discord`.
  DB 082 `20261104232636` y 083 `20261104232638` aplicadas una vez (ensayo 19/19 sobre
  copia fresca; sin cambios de filas); API `f1d2896a` (rollback `3c6b1d9f`), web `9a17a56c`
  (rollback `43e98b76`), fuente `5627f8c`. NET real: Samu −2,2; resto sin cambios.
  **Launcher 0.26.12 publicado** (feed estable, 2026-11-04 23:42 UTC, fuente `b954ad1`) con
  «Felicidad máxima» habilitada (solo `max_friendship`); manifest firmado e instalador
  verificados. Verifier sin cambios.
  [Registro vivo](work-in-progress/net-friendship-discord.md).

- Automatic observed points (2026-11-04): **PUBLISHED / VERIFIED**. No player
  death-history confirmation. Continue from the tip of
  `origin/codex/automatic-observed-points`, source `add17d3`. DB 081
  `20261104165722`, web `0eef4feb` at 100%; actual reads Samu 0 / Iker -0.3,
  coins/deaths/history unchanged. Fresh backup rehearsal 17/17 + SQL 13 PASS;
  web 66 / API 10 / build and local/hosted browser PASS. API `adfca5c4`,
  verifier and Launcher unchanged. No pending migration; never reapply 081.
  [Prepared change and exact next step](work-in-progress/automatic-observed-points.md).

- Focused Home/points follow-up (2026-11-04): web label/message/cache fixes
  **PUBLISHED / VERIFIED**, `4f46cbcb` at 100%, source `e57fe2c`. Continue from
  the tip of `origin/codex/home-points-followup` (base `3f64ba3`). 50 web / 9 API
  focused tests, build, 1 local + 1 hosted browser test PASS. Samu and Iker
  await own confirmation 0/0/0 and 3/0/3, expected NET 0 / -0.3. Discord
  requires an unapproved migration and remains unchanged (`VALIDATION_PARTIAL`).
  [Diagnosis and release record](work-in-progress/focused-home-points.md).

- Gourgeist/Pumpkaboo sprite fix (2026-11-04): **PUBLISHED / VERIFIED**,
  web-only `babf0ab2` at 100%, source `1ab6cdb`. Continue from the tip of
  `origin/codex/gourgeist-sprite-forms` (base `85d99d4`). 29 targeted tests,
  build, 1 local + 1 hosted browser check and 18 hosted PNGs PASS. Jalowin
  retains form 2; browser verification uses a synthetic team. API `adfca5c4`,
  Launcher and all Pokémon/League data unchanged; no SQL operation.
  [Cause and release record](work-in-progress/gourgeist-sprite.md).

- Incorporación administrativa durante ChampionsLocke (2026-11-04):
  **PUBLICADA; aceptación técnica remota PASS**, comprobaciones autenticadas
  con sesiones legítimas pendientes (`VALIDATION_PARTIAL`). Continuar desde
  el tip de `origin/codex/mid-season-enrollment`, implementación `332a01d`,
  fuente desplegada `6490e3d` (incluye CRLF `c2e8617`). DB 080 aplicada una
  vez (`20261104153603`); API `adfca5c4` SUCCESS, 132 rutas / 55 operaciones
  administrativas; web `82349ea3` al 100%. Launcher 0.26.11 y verifier
  `2853bbc4` sin cambios. Cero NET inicial, crédito solo por cierres oficiales,
  entrada en jornada abierta/siguiente, cruces nuevos y bases auditadas.
  Python 1490, React 378, Node 70 y navegador 9 PASS; ensayo histórico
  19/19; respaldo fresco 079 → 080 17/17, 103 tablas anteriores idénticas,
  sin nuevos ERROR/WARN del Advisor. Cero altas de prueba en producción.
  No reaplicar 080. [Publicación, límites y rollback](work-in-progress/mid-season-enrollment.md).

- Public Pokepast.es format follow-up (2026-11-04): **PUBLISHED** in API
  `adfca5c4` from `6490e3d`, with enrollment above. Separate fix `c2e8617`,
  branch `codex/public-pokepaste-format` from published tip `16708e9` below.
  Corrects the HTTP form's LF → CRLF so Pokepast.es recognizes all six
  sets. No schema, UI, private-export or Team Lock rule change; no new
  external paste was created; existing URLs are preserved. Evidence and limits:
  [format verification](work-in-progress/public-pokepaste-format.md).

- All-vs-all League start, always-available Team Preview, «Fijar Equipo»,
  gender check, «Mi perfil» tabs (2026-11-04): **PUBLISHED 2026-11-04 /
  VERIFIED.** API `ef13a7ce` (source `f2f799c`), DB 079 (`20261104134028`),
  web `a81eb04f`, Launcher 0.26.11 unchanged. **Continuation point: tip of
  `claude/all-vs-all-league-start`.** Branch
  `claude/all-vs-all-league-start` from `e237255`. Migration 079 (participants
  prepare an all-vs-all J1; readiness; own death-history confirmation of
  observed values), API 131 paths, web League/profile/Team Preview. Rehearsal
  on a fresh production backup 17/17 PASS (re-run by the owner with the
  final bytes). Rollback targets API `554bf854`, web `0b061103`. Evidence: [live record](work-in-progress/all-vs-all-league-start.md).

- **Continuation point (2026-11-03): branch `claude/api-session-isolation`, its tip
  on `origin`.** It contains `main`, every `codex/*` branch (075-079 included) and
  the published session fix; `release/27c-api` is superseded (`c39c2fa`). New work
  branches from this tip, never from `codex/trainer-consistency-079` or older.

- UX, Showdown export, public Team Lock pastes, player-managed matchdays
  (2026-11-03/04): **PUBLISHED 2026-11-04 / VERIFIED.** DB 078
  (`20261104002034`), API `554bf854` (source `0c4678c`, pastes flag on), web
  `0b061103`, Launcher 0.26.11 unchanged. **Continuation point: tip of
  `claude/ux-showdown-matchdays`.** Branch from `be7d73c`: exact
  points formatter, «Mi perfil» dialog, wipe stepper under the licence,
  League open below standings / close at the end of each J tab (no authority
  widened), private «Generar Poképaste» (real IVs, EVs 1), public Pokepast.es
  link for confirmed Team Locks (migration 078, flag
  `POKEAPP_PUBLIC_TEAM_PASTES_ENABLED`, off by default). Public paste excludes
  ability/nature/IVs/EVs (owner decision). Release steps, rollback and
  limitations: [live record](work-in-progress/ux-showdown-matchdays-live.md).

- API session fix + Railway cost (2026-11-03): **PUBLISHED; VERIFIER 5s->60s.**
  Owner-approved API-only release `81eb260` (branch `claude/api-session-isolation`):
  server Supabase clients no longer keep or renew trainers' sessions and refuse
  empty tokens. Railway `3cd6aebb` SUCCESS, live 23/23, OpenAPI identical (126);
  Python1418/web302/node70 PASS. The hosted verifier (81% of usage, empty queue)
  now polls every 60 s on the same image, rollback tested: billed usage -89%
  (first full hour). Iker registered his League save 18:40 UTC (8 coins, 3
  deaths); admin baseline 3/0/3 pending. ByVisan02/Samu (0/0/0) and a full live
  token cycle wait for real use. [Live record](work-in-progress/final-corrections-live.md).

- Post-Codex stabilization audit (2026-11-03): **SUPERSEDED (approved, published).**
  Iker/ByVisan02/Samu have no authenticated activity since the League started:
  pending own-Launcher sync, not a server rejection. Confirmed defect: server
  Supabase clients renewed trainers' sessions in the background, revoking them
  (Anto x3, Iker x1). [Live record](work-in-progress/final-corrections-live.md).

- Trainer consistency /077 (2026-11-03): **PUBLISHED; DATA REGISTRATIONS PENDING.**
  After explicit owner approval, false Gible event corrected through audit:
  Aaron4/-0.4/8coins,5original events retained;97 unaffected tables exact.
  DB077/APIa5112677 verified from6edefa1; web053e50cf/Launcher0.26.11 retained.
  Iker/ByVisan02/Samu still need their own authenticated original-save uploads;
  no personal-JSON promotion, manual credits or impersonation allowed. Backup,
  copied-data rehearsal,81backend/21schema/24React and SQL regressions PASS.
  [Live record](work-in-progress/final-corrections-live.md).

- Compact trainer cards /078 task (2026-11-02): **PUBLISHED / VERIFIED.**
  Removed new card/profile paragraphs; visible Puntos/Monedas/Muertos, configured
  box counts0/1/3/0/0 including validated personal previews. Owner-confirmed initial
  Anto0/Aaron1 baselines reconciled through075 once; coins unchanged.78Python /
  47React, backup/rehearsal/readback gates PASS. API1aebe1a7, web053e50cf active100%;
  DB076 and signed Launcher0.26.11 unchanged. [Live record](work-in-progress/final-corrections-live.md).

- Trainer evidence /077 task (2026-11-02): **PUBLISHED / VERIFIED.**
  Personal-vs-League scope and permanent death counts corrected in cards/profile;
  GENERAL drops victories/penalties columns. Existing claims reconcile correctly;
  no new migration or invented data repairs.84Python/20React, SQL, backup123tables,
  packaged9checks PASS. Source3eea9f5; API46969e2a, web975c2dde active100%; stable
  Launcher0.26.11 installer/full digest/Ed25519 feed verified. Iker's own League
  upload and factual historical baselines remain required. [Live record](work-in-progress/final-corrections-live.md).

- Final championship tiebreak /076 (2026-11-02): **PUBLISHED / VERIFIED.**
  Explicit admin popup: actual total deaths (default) or recorded1v1. Pending
  equal-death/multiway cases never invent a champion; authenticated/audited/
  idempotent, existing NET/death/day-reward facts unchanged. 78backend/54React
  and isolated SQL/concurrency/backup-upgrade gates PASS; Launcher0.26.10 retained.
  Source45ef745, Supabase076, API4f1ad76c SUCCESS, webe4243599 active100%.
  [Authoritative live record](work-in-progress/final-corrections-live.md).

- Launcher 0.26.10 / owner inventory correction (2026-11-02): **PUBLISHED / VERIFIED.**
  Build `9faaf3b`, signed feed/full installer readback, package audit and9startup
  checks PASS; native/Python logic unchanged, prior matrices reused. Web
  `e9a8967b` active100%, API9fb35778/DB075 unchanged. Requested old Prueba2 Silver
  cancelled once through the audited incident pipeline; ChampionsLocke0 unchanged.
  [Authoritative live record](work-in-progress/final-corrections-live.md).

- Final League NET / historical deaths (2026-11-02): **PUBLISHED / VERIFIED.**
  Additive075, exact +1/win NET across all days, immutable actual-death segments,
  equal coins and existing first/last rewards; 181 Python /68 React plus actual
  SQL concurrency/history/upgrade gates PASS. Source `440c1d3`, Supabase075,
  Railway`9fb35778`, Cloudflare`552a8512` active100%; Launcher0.26.9 unchanged.
  Exact final NET tie remains an
  explicit owner decision. [Authoritative live record](work-in-progress/final-corrections-live.md).

- Virtual Mints and Bottle Caps (2026-11-01): **0.26.9 PUBLISHED / VERIFIED.**
  Source `6408a41`; Supabase 074 applied once; Railway `657dcd97` SUCCESS;
  Cloudflare `6664ab72` and Launcher stable 0.26.9 verified. Final production
  image, fresh backup/rehearsal/preflight, public installer/full digest,
  Ed25519 feed and web hashes PASS. Prior acceptance evidence reused; no real
  save or purchase writes. No release blockers. Closure and evidence in the
  [authoritative live record](work-in-progress/final-corrections-live.md).

- League/profile/navigation/item fixes (2026-11-01): **PUBLISHED.** Source
  `662c3ea`, Railway `c70f9bd9` SUCCESS, Cloudflare `754550f9` active 100%.
  75 React / 103 Python / 3 browser cases and isolated SQL closes/replays PASS;
  genuine Iker/Aaron/Anto observations checked read-only. Supabase 001–073 and
  Launcher 0.26.8 unchanged. Direct public-web readback / real-session visual
  acceptance is limited by connection timeouts; see the live record.
  [Authoritative current record](work-in-progress/final-corrections-live.md).

- Multi-day League format hotfix (2026-10-30): **PUBLISHED / VERIFIED.** Web
  `f5b68e9`, Cloudflare `02916b5d`: five participants require five positional
  points/coin values; switching 1/2/3/4 days preserves edits and reloads saved
  values. Isolated API/SQL save/read and four closes/replays PASS; 23 React,
  26 API and 6 League tests PASS. Supabase 073, API and Launcher 0.26.8 unchanged.
  [Authoritative current record](work-in-progress/final-corrections-live.md).

- Shop delivery and League rules (2026-10-29): **PUBLISHED / VERIFIED.** Supabase
  072–073 applied once (65 history records); API **120 routes**, Railway
  `3526625a`; Cloudflare `f3c144a0`; signed stable Launcher **0.26.8**.
  Delivery is bound to the authorized save and recovers through its journal.
  Single-day League uses 2 points/win, configured common coins and existing
  prizes; new adjusted-death rate 0.1, historical rules preserved. Backup
  rehearsal 18/18, public acceptance 22/22, package delivery 21/21 and isolated
  installed update 8/8 PASS. Friends' real-PC acceptance remains pending;
  physical robbery/revive is not newly certified. No active season currently:
  owner setup/common coins/Caja 7 remain normal next use.
  [Authoritative current record](work-in-progress/final-corrections-live.md).

- Earlier milestones below are historical and do not override that live record.

- Real-test corrections (2026-10-29): **PUBLISHED / VERIFIED.** Supabase 069
  (61 records), Railway API 114 routes `5e537567`, Cloudflare `166e044c`, Launcher
  0.26.5 on the signed stable feed. Preseason deaths/sanctions shown as provisional
  League figures; Gen6/7 medal coins. Owner real-save acceptance pending.
  [Current live record](work-in-progress/final-corrections-live.md).

- Sprite correction (2026-10-28): **PUBLISHED / VERIFIED**, web `cf68afc`,
  Cloudflare `f12d4c1f-589e-44ae-aa75-2811193c2104`. Shared species/form resolution
  fixes Keldeo/Zygarde/Bagon; 51 React, 6 local browser, 2 hosted browser cases and
  existing packaged Launcher 0.26.4 sprite proof PASS. Owner confirms Y sync works;
  no sync/data/backend/Launcher change. [Current live record](work-in-progress/final-corrections-live.md).

- Current packet (2026-10-28): **Final corrections — PUBLISHED / VERIFIED.**
  Backend c0dd561 deployed successfully on the authorized resume; 067–068 applied
  once after the still-valid backup/rehearsal. Safe preparation cancellation,
  native Gen6 readiness and Discord worker/triggers active. Web and Launcher 0.26.4
  remain published; automatic personal-save transport/retry fixed. No extra Discord
  test or historical replay; owner-Y sync success confirmed in the sprite packet.
  Authoritative continuation: [live record](work-in-progress/final-corrections-live.md).
  Earlier production references below are historical. Database 068/60 records;
  115 previous tables unchanged, only migration history differs, new outbox empty.

- Current packet: **Launcher automatic updates — DONE LOCAL / PASS PACKAGED,
  not active publicly.** One-click updater (popup, progress, «Más tarde»,
  verified install, restart, recovery) certified by a real update between two
  packaged rehearsal versions (0.26.0-test.1 → test.2, 28/28) with the real
  NSIS installers, an isolated app id/profile and a temporary key. Channel
  routes on the Worker implemented, not deployed. Public channel waits for
  the owner's stable key, an Authenticode certificate and an authorized
  deploy/upload; players on 0.25.0 install the bridge build once
  ([report](launcher-updates-report.md), [design](launcher-updates.md)).
  Production unchanged; the earlier «sube todo público» was superseded before
  any upload.

- Earlier: **Phase 28 — Launcher definitivo y administración avanzada:
  DONE LOCAL, not deployed.** One navigation for web and Launcher (no
  «Escritorio» group), native «Saves y Launcher» hub, automatic save choice,
  in-app dialogs with main-issued single-use confirmation tickets, restore with
  «Confirmo», compact infinite items, one sign-in (access token only to the
  web), automatic sync with shared-PC consent, admin console in three areas and
  the incident center (migration 062 + API, local only, flag off). Private
  Launcher 0.26.0-preview.1 built and accepted packaged (28/28), not published.
  Production unchanged (web a7e33476, API 501a399, Launcher 0.25.0, 054–062 not
  applied). Partial: admin cancellation of reversible robberies not built
  ([report](phase28-report.md), [contracts](phase28-launcher-admin.md)).
  No Phase29 started.

- Earlier: **Liga Nocturna + art pass 2 DONE GLOBAL — published on the
  owner's instruction.** Original scene backdrops for every area (stadium
  Home, market, scope, championship, licence, handheld PC…), generated and
  reproducible; web live as Cloudflare `a7e33476` (source `3910926`); public
  Launcher **0.25.0** (unified shell, unsigned, updater off, writes disabled)
  served by `/launcher/download`, 0.20.0 kept for rollback. Production API
  `501a399` and database unchanged; 054–061 still not applied; physical writes
  OFF ([report](artpass2-report.md)). No Phase28 started.

- Earlier: **Artistic Evolution ("Liga Nocturna") DONE LOCAL — not
  deployed, awaiting the owner's visual review.** Stadium Home, one-click
  rival scouting, Pokédex dialogs, themed Shop/League/Hall/PC, 18 type
  colours, one Rubik family for web and Launcher, interface sounds and
  audio-visual preferences (on by default, reduced motion respected), CLS
  0.258 → 0. Mechanics, economy, permissions, PC box navigation and Electron
  security unchanged; production still serves 27C
  ([report](artistic-evolution-report.md),
  [design system](design-system.md#artistic-evolution--liga-nocturna)).
  No Phase28 started.

- Earlier: **Phase27C DONE LOCAL — unified private Launcher0.24.0-rc.2
  packaged acceptance, migration053→061/bootstrap parity and restricted worker
  startup verified. Already-deployed API501a399 and Cloudflare4a8fffed verified
  without redeploy. Public Launcher0.20.0 preserved; physical writes OFF;
  production054–061, hosted verifier, Docker image and external release gates
  remain pending** ([27C report](phase27c-report.md),
  [operational handoff](work-in-progress/phase25-live.md)). No Phase28 started.

- Earlier: **Phase27B DONE LOCAL — PokeApp Arena visual redesign of the
  web (15/15 routes + login/registration, desktop and phone) and the Launcher on
  one design system; private design preview (127.0.0.1, synthetic data,
  production CSP) and private `0.24.0-preview.2` Launcher candidate audited;
  nothing deployed or published; production and public physical writes
  unchanged** ([27B report](phase27b-report.md),
  [design system](design-system.md)). The owner assigned 27B to the redesign;
  hosted acceptance and the other release items stay pending. No 27C/28 started.

- Earlier: **Phase27A DONE LOCAL — server-authoritative robbery without
  victim cooperation (local 061), mandatory sync in the Launcher, restricted
  verifier ready; production and public physical writes unchanged**
  ([27A report](phase27a-report.md)).

- Earlier: **Phase26D DONE LOCAL — save engine leaves nothing but the save
  beside it after verified writes; recovery procedure documented; power-loss and
  Windows 10 PENDING** ([26D report](phase26d-save-engine-report.md)); owner's
  daily backup policy (one point per save and day, 30 days) added. Next: 27A.

- Earlier: **Phase26C PARTIAL (deploy-dependent) — infinite Rare Candy and
  Heart Scale in every inventory; Launcher hosts the full PokeApp web in an
  isolated view; private 0.23.0-rc.2 audited; nothing deployed or published**
  ([26C report](phase26c-launcher-web-report.md)). Queued: 26D, then 27A.

- Earlier: **Phase26B PARTIAL — team robbery implemented and validated
  locally (local 060); server authority without victim cooperation and mandatory
  sync pending; 26A closed with Pokémon Y inventory certified in Lime3DS;
  production unchanged** ([26B report](phase26b-robbery-report.md)).

- Earlier: **Phase26A PARTIAL — real Pokémon Y copies certified outside the
  game (read, backup/restore, Lime3DS blocking, Rare Candy/Heart Scale, recovery);
  owner in-game check pending; robbery rules recorded
  ([robbery-rules.md](robbery-rules.md)); production unchanged**.

- Earlier in 26A: **Phase26A BLOCKED at owner approval — Lime3DS installation and
  the Pokémon Y save located (not opened); private pre-release 0.23.0-rc.1 built
  and audited, not distributed; nothing published; production writes disabled**.
  [Report](phase26a-lime3ds-acceptance-report.md),
  [evidence](phase26a-lime3ds-acceptance-evidence.json),
  [backend procedure](restricted-backend-acceptance-procedure.md).

- Previous packet: **Phase25B DONE LOCAL — Launcher robbery action UI, signed
  update build/signing and real Windows 11 installed update, quick items free and
  unlimited (owner decision) behind a prepared public switch that stays OFF;
  pre-release CONDITIONAL; nothing published; production writes disabled**.
  [Report](phase25b-launcher-report.md), [evidence](phase25b-launcher-evidence.json),
  [Lime3DS procedure](lime3ds-certification-procedure.md).

- Previous packet: **Phase25A PARTIAL (updater activation only) — local Launcher
  integration, Rare Candy/Heart Scale quick items behind the engineering
  capability, signed-manifest updater disabled pending release key/feed/
  Authenticode; no release published; production writes disabled**.
  [Live handoff](work-in-progress/phase25-live.md), [report](phase25a-launcher-report.md),
  [evidence](phase25a-launcher-evidence.json). Lime3DS certification PENDING.

- Previous packet: **Phase24 DONE LOCAL (24A + 24B) — robbery connected locally
  through API, worker, two Launchers and web; nothing deployed; physical writes
  disabled in production**. 24A: native transfer for eight same-title boxed
  pairs, 057/058, atomic owner/two-save/025 finalization exactly once, paired
  cancellation and forward-only recovery. 24B: additive local 059, cohort-gated
  FastAPI routes, private worker step, Launcher runtime commands that fail closed
  without an engineering capability, web inventory states. Party/cross-title,
  Electron action UI, hosted verifier and deployment remain pending. Lime3DS is
  the primary future certification emulator; personal randomized Y untouched.
  [Phase24 live handoff](work-in-progress/phase24-live.md),
  [24A report](phase24a-two-save-report.md), [24B report](phase24b-integration-report.md),
  [24B evidence](phase24b-integration-evidence.json).
  Entry23D gate PASS at published `3f5d1ea`; [23D](phase23d-verifier-transport-report.md)
  remains DONE LOCAL. Phase23 and22 remain PARTIAL/undeployed or uncertified as
  recorded. No phase beyond the requested packets started.

- Previous packet: **Accounts/profile DONE GLOBAL — REGISTRATION ACTIVE**.
  Authorized clean V2 reset completed after exact105-table/4-object restore proof.
  050–053 applied once;45 records. V2-only credentials active, old pepper removed,
  direct signup OFF. Railway9129081 healthy; Cloudflare matching release deployed.
  Real Auth/Storage/API and desktop/mobile registration/profile proofs PASS;
  disposable acceptance fixtures removed. Catalog/settings/Shadow retained.
  Owner created NEW Anto; exact trainer/Auth binding verified and private bootstrap
  executed once. Real /v1/me and Admin API PASS; one account/admin, PIN unchanged.
  Initial token retired; ordinary invitation restored and general registration
  verified with a disposable Auth account, then cleaned by exact UUID. Railway
  configuration rollout b91ecd9f SUCCESS, same application; direct signup OFF.
  New account had no Admin role or season membership. **DONE GLOBAL.**
  [Production report](accounts-profile-report.md),
  [live next action](work-in-progress/accounts-profile-live.md),
  [release evidence](accounts-release-evidence.json).

- Previous packet: **22E private candidate VALIDATED; Phase22 PARTIAL**.
  Owner authorized independent packaging despite the absent3DS title. New private
  rc.3 includes22C, separate installation/profile identity and unchanged production
  write denial. Six focused Python, three installed journeys and isolated
  install/reinstall/uninstall pass;440 owner files/registry preserved. Azahar2126.2
  portable idle startup/close passes; actual gameplay/flush/restart exclusion remain
  uncertified. No clean-OS/power-loss claim, public release or production effects.
  [Live handoff](work-in-progress/phase22-save-writes-live.md),
  [22E report](phase22e-private-candidate-report.md),
  [evidence](phase22e-private-candidate-evidence.json). No Phase23/profiles.

- Historical packet: **22D/22E - PARTIAL / real3DS qualification and private release
  BLOCKED**. Azahar2126.2 located; no executable3DS title available. Owner-approved
  DS-copy checks pass real DeSmuME0.9.13/Blanca2 ROM load/close, Launcher read/backup
  and reopen; these do not certify save flush, 3DS or DS physical writes. Three new
  mapped-view/restore-conflict/identity tests pass; existing74/eight-game evidence
  retained with16 unchanged source hashes. No new package or production effects.
  [Live handoff](work-in-progress/phase22-save-writes-live.md),
  [22D/E report](phase22de-emulator-release-report.md),
  [evidence](phase22de-emulator-release-evidence.json). Cleanup paths retained after
  automatic approval review denial. Next: legal3DS title and real pinned adapter
  qualification, then platform/durability/private release gates. No Phase23.

- Historical packet: **22C + targeted22D - DONE LOCAL ENGINEERING / CONDITIONAL
  RELEASE; Phase22 PARTIAL**. Existing journal integrates independent verified
  backups, no-replace automatic application and safe explicit restore. Spanish
  local backup history and native-dialog Save Copy work without PKHeX/cloud.
  Combined focused74 Python, eight real fixture-copy games and two dev Electron
  journeys pass. Real emulator/restart exclusion, power-loss and release/platform
  gates remain open. No production writes, package/deploy or business effects.
  [Live handoff](work-in-progress/phase22-save-writes-live.md),
  [22C report](phase22c-backup-application-report.md),
  [evidence](phase22c-backup-application-evidence.json). No Phase23/profiles.

- Historical Phase22 foundation entry (2026-10-20):
  Application `62822a6`; native225, focusedPython69, all-eight real fixture-copy
  write/verify/replay/restore and packaged-native gates PASS. Candidate0.22.0-rc.1
  built privately; two isolated packaged Launcher runs PASS, unsigned/unpublished.
  Production registry empty: external Windows pathname replacement lacks atomic
  CAS; arbitrary emulator shutdown and clean-machine install remain uncertified.
  No remote deploy/schema/business/owner-save change; public Launcher0.20.0 retained.
  [Report](phase22-save-writes-report.md), [evidence](phase22-save-writes-evidence.json),
  [live handoff](work-in-progress/phase22-save-writes-live.md).
  Exact package build temporary remains after policy-rejected cleanup; see handoff.
  [Safety follow-up](phase22-safety-resolution.md): isolated new-file export
  recommended; 7 sharing + 3 TxF scenarios, 9 export tests and one native X
  integration PASS. TxF works on this host but is not product-qualified.
  Existing application/candidate/public release unchanged.
  **Next: integrate explicit export journal/UI within Phase22. No Phase23.**

- Previous packet: **21 - Trusted Gen6/7 identity and native progression, DONE**.
  Application `5260eac`, 048/049 applied once; 41 migration records.
  Railway `319be126-91fd-43d7-98c3-dd8556941757` SUCCESS; Cloudflare version
  `5d6ceff7-03f2-4c4d-ac43-c1a63c137007` serves 100%.
  Existing 916 Python / 360 native and focused gates retained. Final 26 public
  checks PASS, 59/59 scoped baseline tables identical, Advisor ERROR/WARN unchanged.
  Gen6/7 rewards remain pending_validation/pending_policy; no owner mutation,
  backfill, new Launcher package or physical save write.
  [Report](phase21-identity-progress-report.md),
  [evidence](phase21-identity-progress-evidence.json),
  [live handoff](work-in-progress/phase21-identity-progress-live.md).
  Phase22 was subsequently explicitly authorized; its current state is above.

- Historical packet: **20 - Ultra Sun/Ultra Moon read/import, DONE**. Native US/UM
  integrity,32 boxes, forms/types and Spanish data; trusted import and privacy.
  Real public gameplay fixtures for both games and eight-game local/packaged
  regressions pass. Source `99b302e`;047 applied once; Railway/Cloudflare and
  Launcher0.20.0 verified. All59 scoped tables unchanged; no hosted positive import.
  Competitive identity/progress remain UNKNOWN; no physical writes.
  Public proof used a reachable DNS-confirmed Cloudflare edge because this machine's
  default edge timed out; original hostname/TLS verified, no DNS/app change.
  [Report](phase20-usum-report.md), [evidence](phase20-usum-evidence.json),
  [live record](work-in-progress/phase20-usum-live.md).
  Phase21 was subsequently authorized and is closed above.

- Historical packet: **19 - Sun/Moon read/import, DONE**. Native SN/MN only,32 boxes,
  signature/checksum integrity, form/types and Spanish data; trusted current-save
  authority and privacy preserved. Real public contributor Sun/Moon fixtures,
  local PostgreSQL replay/concurrency/rollback and packaged offline checks PASS.
  Application `e29cb05`;046 applied once; Railway/Cloudflare and Launcher0.19.0
  verified. All59 scoped tables unchanged; no hosted positive import. No USUM or
  physical writes. [Report](phase19-sun-moon-report.md),
  [evidence](phase19-sun-moon-evidence.json),
  [live record](work-in-progress/phase19-sun-moon-live.md).
  Phase20 was subsequently explicitly authorized and is closed above.

- Historical packet: **18 - ORAS read/import, DONE with public gameplay fixtures**.
  Initial synthetic-only delivery was PARTIAL; the subsequent legitimate public
  fixture search and local acceptance supersede that evidence gap. Source
  `e783344` provides native OR/AS read support, existing
  trusted raw ingestion and form/type/game web presentation. Forward 045 applied
  once; Railway/Cloudflare and Launcher 0.18.0 verified. Synthetic focused gates
  pass; public OR and AS import/offline/privacy checks now pass too. No positive
  hosted import is claimed. No follow-up deployment or product change. Data preserved.
  [Report](phase18-oras-read-report.md), [evidence](phase18-oras-read-evidence.json),
  [current live record](work-in-progress/phase18-oras-live.md).
  The former Sun/Moon evidence gap and wait for Phase19 authorization are
  superseded by the explicit Phase19 instruction and verified closure above.

- Historical packet: **17.2 - public trainer collections and final product
  polish, DONE**. Public current-save party/boxes/dead Box 8 projection uses a
  strict privacy allowlist; own inventory is on the profile; Admin pending and
  disabled states are separated; section art, lazy animations and shop assets
  are delivered. Final source `d7eb78b` pushed. Railway deployment
  `c4ed81bf-da7f-4ea5-9b20-5a8bb4344f36` and Cloudflare deployment
  `a132a525-70a0-4727-b4f4-85f837379cc3` serve 100%. 53 focused Python, 68
  affected React and 51 affected browser cases pass; public read-only proof is
  green. Before/after preservation leaves all public/business tables unchanged;
  only expected owner Auth session activity differs. No migration, V1/Shadow,
  R2, Launcher or physical save write occurred.
  [Report](phase17-2-product-polish-report.md),
  [evidence](phase17-2-product-polish-evidence.json),
  [live record](work-in-progress/phase17-2-product-polish-live.md).
  **Next: ANTONIO VISUAL ACCEPTANCE. STOP.**

- Latest completed phase: **17.1 - Art direction / visual polish, DONE**.
  Eleven section accents, subtle motifs, type-colored inline move details,
  horizontal Pokemon detail with IV bars/no normal EVs, 50 game badge assets,
  centered PC frame and coherent micro-polish. Privacy/business rules unchanged.
  Source `9207bef` pushed; Cloudflare version `681265e6-c1b0-4a37-8357-6a539f01adc1`
  serves 100%. 24 focused React / 22 unique affected Edge cases pass; desktop/mobile
  screenshots reviewed; hosted 67 HTTP checks and 10 unauthenticated browser visits
  pass. No backend/DB/Launcher/R2 object writes. Autonomous art choices recorded.
  [Report](phase17-1-art-direction-report.md), [evidence](phase17-1-art-direction-evidence.json),
  [single live record](work-in-progress/phase17-1-art-direction-live.md).
  Next: **ANTONIO VISUAL REVIEW. STOP.** No next packet started.
- Previous phase: **17 - Full product/UI rework, DONE**.
  Checkpoints 17A–17F complete. Shared green/coral visual system and local assets;
  trainer profiles, bounded PC/modal, compact Team Preview/move popovers, visual
  store and coherent remaining surfaces. Privacy/domain unchanged. Final source
  `20334d1` pushed; Cloudflare version `49eb0430-3443-4555-b60b-53cae0a4538e`
  serves 100%. 104 React / 76 unique Edge cases pass; hosted 23 HTTP checks and
  10 unauthenticated real browser visits pass. No backend/DB/Launcher writes.
  [Report](phase17-product-ui-report.md), [evidence](phase17-product-ui-evidence.json),
  [single live record](work-in-progress/phase17-product-ui-live.md).
  Next: **ANTONIO PRODUCT REVIEW. STOP.** Final Launcher React parity, ORAS/Gen7
  and physical save writes remain deferred/not started.
- Previous packet: **16E - Spanish Pokémon web presentation, DONE**.
  Reproducible PKHeX.Core 24.11.11 names catalog; one shared resolver across current
  PC/profiles/scouting/Team Preview/Shop/inventory surfaces. Privacy/domain unchanged;
  no guessed descriptions or ambiguous item namespace. Source `29aecbc` pushed and
  deployed to Cloudflare only. 40 focused React/catalog, 14 Python privacy and 16
  affected Edge tests pass; hosted assets/health/security pass. Launcher 0.16.2
  unchanged, final desktop parity deferred; physical writes NOT STARTED.
  [Evidence](phase16e-spanish-localization-evidence.json),
  [single live record](work-in-progress/phase16e-spanish-localization-live.md).
- Previous packet: **16D - Launcher to web trusted save sync, DONE**.
  Original bytes are parsed by the server, registered atomically in the existing
  V2 current-save model and verified by Launcher PC readback. Local-first/privacy
  preserved; migration 044 once, compatible API/web and Launcher 0.16.2 delivered.
  Final source `2959287`; hosted checksum and owner-data preservation pass.
  Positive real-save hosted acceptance remains owner-only; temporary 16D directory
  deletion was policy-blocked, with evidence retained and no process running.
  [Report](phase16d-launcher-web-sync-report.md),
  [single live record](work-in-progress/phase16d-launcher-web-sync-live.md).
  Its Spanish localization successor is closed above.
- Previous packet: **16C - Windows Launcher distribution, DONE**.
  Application `46cf271` pushed; per-user Windows 10/11 x64 preview 0.16.1 passes
  hidden install/restart/reinstall/uninstall, bundled parser and data preservation.
  Direct Save download live on existing Cloudflare via one private R2 bucket;
  hosted SHA-256 matches. Railway/DB unchanged; physical writes NOT STARTED.
  Unsigned/no-clean-VM limits; policy-blocked build directory needs owner cleanup.
  [Report](phase16c-launcher-distribution-report.md),
  [single live record](work-in-progress/phase16c-launcher-distribution-live.md).
  Next recommended: clean-Windows acceptance/distribution hardening, NOT STARTED.
- Previous packet: **16B - Pokemon X/Y read support, DONE**.
  Application `86b8668` pushed; compatible API deployed, no migration/Cloudflare.
  101 affected Python tests, 111 native checks and headless X local-first proof pass.
  X/Y private unverified observations; no competitive or physical writes. One
  policy-blocked temporary directory remains for the owner, permitted by packet.
  [Report](phase16b-xy-read-support-report.md),
  [single live record](work-in-progress/phase16b-xy-read-live.md).
  Its next packaging / Windows installer / web download packet is closed above.
- Previous packet: **16A - Launcher/cloud foundation, DONE**.
  Application source `f87a986` is validated, pushed and deployed; migration043
  applied once. Owner data preserved. Owner cleanup verified: eight temporary
  paths absent, no temporary processes/listener; local-first proven, physical
  writes not started. Its next X/Y packet is now closed above.
  [Report](phase16-launcher-cloud-foundation-report.md),
  [single live record](work-in-progress/phase16-launcher-live.md).
- Latest completed phase: **15 - cutover, DONE**. V2 is production authority;
  V1/Shadow remain private references. [Cutover report](phase15-cutover-report.md).
  Phase14 also closed before cutover: [performance report](phase14-performance-report.md).
- Historical milestone: **13 - representative staging, DONE**.
  Six synthetic participants, real HTTP/PostgreSQL and seven desktop/mobile
  browser journeys prove League, Team Lock, economy/revive, title and modern Cup.
  One modern-config close defect fixed and deployed to Railway from `cea57ca`.
  Full Python 802, React 74; dedicated database removed, owner/private reference
  preserved. No migration or cutover.
  [Staging report](phase13-staging-report.md),
  [structured evidence](phase13-staging-evidence.json),
  [single live record](work-in-progress/phase13-live-handoff.md).
  At that historical closure: **Phase 14 READY FOR PERFORMANCE / NOT STARTED**.
  [Phase 14 preparation map](phase14-performance-readiness.md) is complete;
  preparation did not start implementation or benchmarks.
- Previous completed phase: **12 — private Shadow comparison, DONE**.
  All seven surviving domains classified: 92 MATCH, 6 EXPECTED_DIFFERENCE,
  22 UNKNOWN, 8 NOT_APPLICABLE and zero BLOCKER. Three deterministic executions;
  13 focused and 798 full Python tests pass. The 59 original V2 tables and all
  135 private reference rows remain unchanged. No migration replay or cutover.
  [Shadow report](phase12-shadow-report.md),
  [structured evidence](phase12-shadow-evidence.json),
  [single live record](work-in-progress/phase12-live-handoff.md).
  At that closure Phase 13 was READY; it is now closed above.
- Previous completed phase: **11 — real V1 → V2 data migration, DONE**.
  Surviving V1 facts are imported into the approved private relational destination,
  outside the current competitive lifecycle. All owner/manual V2 data and V1 source
  remain intact. Six batches are reconciled; 042 is applied once. No cutover.
  [Completion report](phase11-completion-report.md),
  [closure evidence](phase11-closure-evidence.json).
  At that closure Phase 12 was READY FOR SHADOW; it is now closed above.
  [Closed execution record](work-in-progress/phase11-live-handoff.md),
  [source inventory](phase11-source-inventory.md),
  [historical readiness checkpoint](phase11-readiness-report.md). These retain
  the fixed migration reference; current execution state is in the Phase 13 record.
- Previous completed phase: **10.5 — Functional product alignment and repair, DONE**.
  [Approved contract](phase10-5-functional-alignment.md),
  [closed execution record](work-in-progress/phase10-5-live-handoff.md).
  Owner authorized implementation on 2026-09-29 after the functional knowledge export.
  [Final alignment/closure report](phase10-5-completion-report.md): A–M and all
  seven final areas delivered, source `eb4e402`, forward 041, verified local/public
  evidence and zero owner business-data residue. At that closure Phase 11 was
  **READY FOR REVIEW**; the subsequent owner instruction authorizes its execution.
  M's intermittent hosted 503
  availability candidate remains documented; no root-cause fix is claimed.
  [M performance guard](phase10-5m-completion-report.md) remains delivered.
  [L observed badges and in-game Champion progress](phase10-5l-completion-report.md) remains delivered.
  [K public competitive scouting](phase10-5k-completion-report.md) remains delivered.
  [J Admin humanization](phase10-5j-completion-report.md) remains delivered.
  [I Shop and economy alignment](phase10-5i-completion-report.md) remains delivered.
  [H Team Lock warnings and Team Preview](phase10-5h-completion-report.md) remains delivered.
  [G participant-owned wipe revivals](phase10-5g-completion-report.md) remains delivered.
  [F final championship and frozen Hall](phase10-5f-completion-report.md) remains delivered.
  [E observed progress and initial divisions](phase10-5e-completion-report.md) remains delivered.
  [D daily sporting ranking](phase10-5d-completion-report.md) remains delivered.
  Consult the live record for deployment and the active package.

- Previous closed phase: **10 - React / public Cloudflare + Railway, DONE**.
  [Contract](phase10-react-cloudflare.md), [delivery report](phase10-completion-report.md),
  [public evidence](phase10-public-evidence.json),
  [closed handoff](work-in-progress/phase10-live-handoff.md).
- Backend 8L and parser/Launcher foundation 9 remain closed; no replay or restart.
- Weighted complete-project estimate: **~80%**, from ~79% after verified public
  hosting/auth/integration. This is not final release or V1/V2 cutover.
- V1/Streamlit remains legacy/fallback. V2 public staging is available for inspection.
  Cloud save ingestion/current-state promotion, physical save operations, final
  Launcher distribution, onboarding/roles and release polish remain later work.
- Phase 11 closed after owner-authorized isolated import; its record remains the
  fixed Phase 12 reference. Phases 12/13 are closed; Phase 14 and cutover are not started.
- Preserve **OWNER_TEMP_STAGING_AUTH / OWNER_TEMP_STAGING_ADMIN** for current review.
  **TEMP_STAGING_AUTH_MUST_BE_REMOVED_OR_RESET_BEFORE_RELEASE** includes role review
  and definitive secure onboarding. Do not copy a temporary staging policy to production.

Read [continuity](AI/PokeApp_Multi_AI_Continuity_Protocol.md) and
[master protocol](PokeApp_2.0_Protocolo_Maestro_MultiIA.md) before future work.
The closed handoff records existing hosting resources, owner exception, manual
season guard and resumption checks. Do not recreate infrastructure or reapply SQL.

## Historical delivery milestones — not current execution state

The following counts, PASS results, next-step notes and remote versions belong to
their named milestones. They are retained as evidence, not fresh verification of
the current repository or remote database. Current project position is indexed above.

### 2026-10-05 - Phase 10.5G CLOSED

Participants manage their own live revived-after-wipe count with JWT ownership,
CAS, idempotency and atomic audit. Existing +2 adjusted deaths / -0.4 points each,
unknown save evidence and frozen E/day/F/Hall remain safe. No physical or purchased
revive change. GENERAL has the human personal control. Source `848e7b0`,
038=`20261004222029` once, Railway then Cloudflare. Full 694 Python, 22 React, 34 Edge,
nine-group real-PG G and inherited 026-030/B-F closure PASS; exact 49-table restore,
12,175-line four-build parity. Local environment interruptions and final successful
reruns are recorded separately. Public 37 API requests/22 browser visits PASS;
55 scoped tables preserved, zero business writes and zero added/removed Advisor
ERROR/WARN. [G report](phase10-5g-completion-report.md) has exact sources, delivery,
security and limitations. STOP after G; H requires explicit continuation. Phase 11
NOT READY / NOT STARTED.

### 2026-10-03 - Phase 10.5F CLOSED

Champion derives from exact accumulated official points. Two tied leaders require
audited external BO3; three use frozen authoritative adjusted deaths. Residual/4+
ties remain unresolved. Finalist stays null pending owner decision without blocking
a proven title. Finish freezes title/points/historical Team Lock; separate archive
creates League Hall from that certificate. Existing history and modern Cup remain.
Source `6b46666` pushed before 037=`20261003121543`, Railway then Cloudflare. 680
Python, 14 React, 28 Edge, F and inherited real-PG gates PASS; 12,046-line four-build
schema/grants/ownership parity. Public 29 API requests/22 browser visits PASS;
55-table scoped preservation and zero new Advisor ERROR/WARN. Positive mutations
were local only. Exact source/deployments/security/limitations in the [F report](phase10-5f-completion-report.md).
Stop here; no automatic G and no Phase 11. Phase 11 remains NOT READY.

### 2026-10-03 - Phase 10.5E CLOSED

Observed save progress distinguishes unknown from zero; J1 requires Medal 2 and
authoritative adjusted deaths before server-derived A/B with configured capacities
and boundary-only audited tie resolution. Existing manual seasons/history remain
unchanged. Migration 036 was previously applied once; no replay. Final source
`90a31fc` also recovers one dropped response for explicitly read-only frontend calls.
670 Python PASS; unchanged-source React/browser/parser/real-PG/rebuild gates verified.
Final public 21 API checks, 22 browser visits and 24 concurrent reads PASS; independent
53-table scoped equality, 28 unchanged migration records and zero new Advisor
ERROR/WARN. Full cloud save ingestion remains future work. F is the next authorized
atomic package, unstarted; Phase 11 NOT READY. Exact evidence/deployments are in
the [E report](phase10-5e-completion-report.md) and single live handoff.

### 2026-09-29 - Phase 10 public delivery CLOSED

Existing Railway FastAPI and Cloudflare React verified with actual PIN/JWT/API/
PostgREST. Anto retains his identity/PIN and explicitly authorized staging admin;
backend admin create/read/rename and React administration PASS. Final frontend
`3c83a16` corrects long-name wrapping, with nine browser tests PASS. Public business
and mutation gates are retained from earlier fixture runs; final read-only public
browser PASS covers eleven screens at desktop/mobile. Complementary gates are
explicit: no failed all-in-one run is relabelled PASS. Owner-created active/manual
seasons are preserved. Independent final 52-table comparison, zero fixture prefix
residue, history and Advisor delta PASS. 001-032 unchanged, no 033 or cutover.
Public URLs/IDs, warnings and all failed attempts are in the report/evidence.
Progress ~79% -> ~80%; Phase 11 not started.

### 2026-09-28 - Phase 10 local React/API delivery; phase remains open

Published implementation `512d239`, `c940b33`, `7a827ee`: eleven React screens,
typed frontend reads, explicit CORS, critical mutation integration and Workers
assets delivery. 565 Python, 11 React and eight browser tests PASS with source
provenance in the [report](phase10-completion-report.md) and
[evidence](phase10-validation-evidence.json). Browser APIs use synthetic fixtures;
real V2 checks were read-only. No migrations or staging writes. Public deployment
and real authenticated environment validation remain pending account/API setup.
Progress ~73% -> ~79%; Phase 10 is not DONE. Continue from its live handoff.

### 2026-09-28 — Phase 9 local parser / Launcher foundation DONE

`5474460` establishes the isolated read-only parser; `f2158ed` delivers local sync,
auth/session, queue, backup preparation, CLI and Windows read-error handling.
543 Python tests (511 + 32), 24 .NET assertions, six real binary/Launcher integration
groups and static checks pass on published `f2158ed`. Neutral DTOs reuse typed 023
identity evidence but never invent CaptureOrder or promote competitive state.
No endpoints/migration 033/staging work; 001–032 and backend/V1 unchanged.
Local sync is explicitly observed-state journaling, not a cloud upload. Progress
~70% -> ~73%. [Report](phase9-completion-report.md) and [evidence](phase9-validation-evidence.json).

### 2026-09-28 - 8L DONE; approved Phase 8 backend CLOSED

CLI/linked SQL verified exact V2 project and all 22 original migration records.
Canonical custom layout preserved; recorded Management API applied 031 once as
`20260928110301` and the necessary 032 duplicate-index completion as `20260928111840`.
All original history records and 001-031 source unchanged. **Do not reapply.**

A8L-01 correction `39343ea`; final schema/fixture correction `a87d395`, pushed
before 032 and final real run `phase8l_validation_3e013eb7f78749ccbed2b792a1b5b118` (exit 0). Twenty Cup/integrated groups,
L00-L08/ten races and focused 030 regression PASS. All 52 public/Auth/Storage
counts/full-row hashes restored; catalog/security/history unchanged by fixtures.
Security Advisor 24 ERROR / 4 WARN / 9 INFO; combined 24 ERROR / 4 WARN / 122 INFO;
zero new ERROR/WARN. Intermediate duplicate-index WARN removed by 032.

511 unit tests, 001-032/bootstrap double rebuild, 10,507-line parity, Cup flows,
races/nine rollback boundaries/all-public cleanup PASS. The report preserves the
failed fixture attempt and both successful real runs. [Delivery report](phase8l-completion-report.md)
and [sanitized evidence](phase8l-staging-evidence.json). No public API deployment.
Progress ~68% -> ~70%; Phase 9 remains unstarted.

### 2026-09-24 — 8K.1 DONE local + real V2 staging

Phase 8K.1 implements the approved manual Discord-result contract in additive 030.
Any eligible enabled participant records/corrects; PokeApp has no voting engine or
Discord integration. Typed sanctions, append-only correction and browser judicial
write hardening are in [the contract](phase8k1-trials-sanctions.md); delivery gates
are tracked in [the completion report](phase8k1-completion-report.md).
466 unit tests, 16 exact rollback boundaries, required concurrency, relevant
regressions, schema/grants/ownership parity (9,690 lines) and real staging PASS.
Independent cleanup: all 48 public/Auth/Storage baseline table contents unchanged.
Advisor: 24 ERROR / 4 WARN / 5 INFO; no new ERROR/WARN, one expected counter INFO.
Implementation `9e9ea65` and ACL follow-up `20f0362` pushed before their deployments.
Staging 030 schema=`20260924102756`; narrow 030 ACL completion=`20260924103256`.
Final source 030 contains both. Do not replay 029 or either 030 deployment, or run
reset/bootstrap on staging. Overall progress at that milestone ~66% → ~68%;
Cup implementation had not started at that milestone.

Phase 8J adds explicit finish/archive/logical discard in 029. No V1/runtime change,
automatic 12-coin bonus, Cup winner inference or Phase 9. [Contract](phase8j-season-finalization.md)
and [current gates](phase8j-completion-report.md). Staging 029 is applied as
`20260923232516`; 431 unit tests, migrations/bootstrap parity (8,987 lines),
19 new remote groups, previous regressions and independent zero residue PASS.
Implementation `5f77a48`, validator follow-up `d46d8a7`, both pushed. Do not reapply
029 or run reset/bootstrap on staging. Estimated overall progress ~64% -> ~66%.

Phase 8I adds the participant-status boundary in 028. Three permanent statuses,
scheduled-day reconciliation, typed historical cutoff, robbery cycle adjustment,
admin JWT/CAS/receipts. [Contract](phase8i-participant-status.md) and
[current delivery gates](phase8i-completion-report.md). 001-027 remain unchanged.
8I and 8J gates are closed. Cup Hall delivery subsequently closed in 8L, as
recorded above; 8K.1 implements Juicios/sanctions.

Phase 8H implements approved D4=A/D5=A/D6=A in additive 027: open/results/cancel,
atomic close/rewards/movement/next day and restricted revisioned correction.
[Contract](phase8h-matchday-operations.md) and [delivery gates](phase8h-completion-report.md).
8G.1/8H remain DONE local + staging. D8 remains deferred.
No Streamlit/V1 change, deployment, dual-write or cutover.

Base HEAD before original checkpoint documentation:
`f6d8fc179f8c9e021bdf6b4fa1e2687e2d7e8b2a`

The original commit containing this file was the functional freeze checkpoint.
Later architecture checkpoints are tracked below.

Architecture milestones retained from earlier checkpoints:

- Fase 3 closed: dependency-free domain contracts in `app/domain/`.
- Fase 4 closed: pure domain services in `app/domain/services/`.
- Fase 5 closed: repository protocols, legacy implementations, mappers and
  in-memory fakes in `app/repositories/`.
- Fase 6 closed: Supabase V2 greenfield SQL schema in `supabase/v2/migrations`
  with reset/dev docs and static schema tests.
- Fase 6.1 closed: schema V2 executed against real PostgreSQL 17.11, including
  reset/rebuild and fixture introspection.
- Fase 7 closed: Supabase V2 RLS/security layer with identity helpers, safe
  projections, private storage policies and real PostgreSQL RLS validation.
- Fase 7.1 closed: real Supabase staging validator passed against
  `Pokeapp 2.0`.
- Fase 7.2 closed: `013_storage_policies` is Cloud-safe, idempotent and already
  applied in the real Supabase staging project.
- Fase 8A.1 closed: PIN UX to Supabase Auth identity bridge core.
- Fase 8B closed: isolated FastAPI skeleton for health, PIN login, refresh and
  `/v1/me` bearer identity lookup.
- Fase 8B-H closed: real SDK-compatible auth mapping, UUID/slug lookup and
  globally enabled mutation guard; `/v1/me` remains readable when disabled.
- Fase 8C DONE local + Supabase V2 staging validated: self-service Team Lock
  API, authoritative ParsedSave snapshots and atomic lock/activity RPC in 019.
- Runtime remains Streamlit legacy through wrappers.
- Phase 8D.0 DONE local + staging: 020 explicit same-season pointer, inclusive
  Store Ban windows, five remote check groups and cleanup PASS.
- Phase 8D normal purchase DONE local + staging: 021 atomic purchase/ledger/event,
  idempotency, promotion eligibility and wallet serialization. 29 remote checks
  (5 context + R01-R24) and cleanup PASS.
  Historical blocker resolved; [contract and evidence](phase8d-purchases.md).
- Phase 8E DONE local + staging: 022 atomic promotional purchase, wallet-before-stock
  locking, unique trainer claim and historical idempotent receipt. 27 real checks,
  29 8D regression checks and cleanup PASS. [Report](phase8e-completion-report.md).
  [Contract and validation](phase8e-promotional-purchases.md). The next step at that
  milestone was 8F redemption/effects, subsequently delivered below.
- Historical Phase 8F audit BLOCKED: all four implemented redemption effects require Pokemon
  identity; existing fingerprints collide for distinct individuals and normalized
  DTO IDs can be empty. No safe legacy target-free use flow found. No 023/API or
  staging work. [Evidence and effect map](phase8f-redemption-effects.md).
- Phase 8F.0 adds authoritative entities/observations, read-only PKHeX evidence,
  conservative reconciliation and safe legacy flag links in 023. Local validation
  and staging completion are tracked in [identity contract](phase8f0-pokemon-identity.md).
  No redemption endpoint, runtime connection, dual-write or physical save modification.
  295 tests PASS, PostgreSQL migrations/bootstrap PASS (19 identity checks each),
  schema dumps including grants identical. Staging-only resume from `158fc1b`
  applied exact committed 023 via MCP as `20260923165532`: 19 remote checks PASS,
  including RI01-RI12, both concurrency cases and independently verified cleanup.
  36/36 public tables have RLS; 37 views and all pre-existing functions are unchanged.
  Both new function checksums/grants match the contract. Earlier failed attempts
  and an intermittent Windows HTTP `ReadError / WinError 10035` are recorded in the
  identity report, not hidden; transport reliability was not changed or fixed.
  Implementation `9aef9ac` remains unchanged; local tests/bridge were not repeated.
  Existing Advisor findings are documented, not falsely reported as cleared.

## Historical validation ledger — 8I and earlier

8I DONE: 403 unit tests, compileall/diff-check, migrations/bootstrap,
8,268-line schema parity, 24 shared groups + eight exact rollback injections,
all previous regressions. Implementation `baecb8a` pushed. ONLY committed 028
applied to V2 as `20260923220301`. Real JWT/API/PostgREST: 24 participant groups,
027 matchdays 20, 026 setup 17, Team Lock 13, purchases 29, redemption/robbery 17
PASS. Independent SQL confirms zero DB/Auth residue, 40/40 RLS, 37 views (only
the two intended boundary projections changed), eight function checksums/grants
and unchanged real trainer/catalog/Storage fingerprints. Advisor unchanged:
24 existing ERROR, 4 WARN, 4 backend-only INFO; no global-security-clean claim.
Do not reapply 028 or reset/bootstrap staging. Estimated project progress ~62% -> ~64%.
Exact run ID, commands and evidence: [8I report](phase8i-completion-report.md).

Previous 8H checkpoint: 376 unit tests PASS (343 baseline + 33 focused tests). SQL migrations/bootstrap
PASS, 8,076-line schema parity, 20 groups and 17 exact rollback points. Committed
027 was applied after push `bef5c4d` as `20260923210625`. Real JWT/API/PostgREST:
20 8H groups, 17 setup groups, Team Lock 13, purchases 29, redemption/robbery 17
PASS. Independent SQL verifies zero DB/Auth residue, 40/40 RLS, 37 unchanged views,
restricted function grants/checksums and unchanged real trainer/catalog/Storage.
Advisor existing findings remain; only one expected backend no-policy INFO added.
Do not repeat 027, bootstrap or reset on staging. Global estimate ~59% -> ~62%.

Previous completed checkpoint:

Phase 8G.1 core setup/admin implementation follows the completed
[8G audit](phase8g-season-league-admin-audit.md) at `089b8d6` and approved D1=A,
D2=A, D3=B. It adds migration 026, ten `/v1/admin` routes, durable revisions/
receipts, first-round preparation and readiness-gated activation. DONE: 343 tests
PASS (318 preserved + 25 new); PostgreSQL migrations/bootstrap schema parity;
17 setup groups and nine exact-state rollback points. Staging 026 was applied
as `20260923192300`, after implementation push `178cc41`; validator fix `c6afcde`
distinguishes malformed 422 requests from business conflicts. The completed run
passed 17 setup groups, Team Lock 13 checks, purchase/context 29 checks and
redemption/robbery 17 groups. Independent SQL confirms zero fixture/Auth residue,
39/39 public tables with RLS, 37 views and unchanged real trainer/catalog/Storage
fingerprints. Existing Advisor findings remain documented, not cleared.
Weighted complete-project estimate at that checkpoint: about 57% -> 59%.

Phase 8F.1 adds the approved canonical reward-only voucher and complete atomic
robbery/cycle/gift handling in 025, staged as `20260923180416` after `4cf21bf`.
318 tests PASS; migrations/bootstrap schemas identical; staging robbery 17 groups
and shield/revive regression 19 groups PASS. Independent cleanup zero residue.
Validator transport isolation follow-up `d356bc1` also pushed. Local/staging gates are tracked in the
[full contract](phase8f1-robbery-voucher.md) and [delivery](phase8f-completion-report.md).
Runtime remains legacy Streamlit/V1; no physical save automation or API deployment.

Previous checkpoint (024, retained as evidence): Phase 8F was PARTIAL.
024 + self-service redemption API implement Blindar/Revivir,
authoritative Entity targets, private events, atomic used/internal-applied and
physical pending for revive. No Store Ban/current-day/lifecycle-active requirement.
Robbery AND its shield voucher remain unsupported: no canonical V2 gift ShopItem
code exists; none is invented. No physical operations or runtime changes.
[Current contract and remaining blocker](phase8f-redemption-effects.md).
Implementation `a36b713` pushed before 024 staging version `20260923172957`.
311 tests PASS, PostgreSQL migrations/bootstrap PASS, 19 remote check groups PASS,
independent zero-residue cleanup PASS. RF12/voucher and RF21-RF27/theft not implemented.
36/36 RLS, 37 preserved views, RPC checksum matched. No transport failure this run;
no claim that prior intermittency is fixed. [Delivery](phase8f-completion-report.md).

PokeApp 2.0 has reached functional freeze.

Closed phases recorded at the earlier 8E milestone (not an exhaustive current list):

- Fase 0: base green, initial docs and module inventory.
- Fase 1: visual Streamlit reference mostly closed.
- Fase 2.1: immutable round snapshots and critical permissions.
- Fase 2.2: definitive configurable season for Streamlit A/B.
- Fase 2.3: TrainerStatus/TrainerFlags and Admin centralization.
- Fase 2.4: season lifecycle, SeasonArchive and stable Hall of Fame.
- Fase 2.5: ActivityEvents and NotificationView.
- Fase 2.6: final audit, backlog, checkpoint and functional freeze.
- Fase 3: domain contracts.
- Fase 4: pure domain services.
- Fase 5: repositories.
- Fase 6: Supabase V2 greenfield schema.
- Fase 6.1: real Postgres validation of Supabase V2 SQL.
- Fase 7: RLS and security.
- Fase 7.1: real Supabase staging validation complete; full JWT/PostgREST/
  Storage validator passed with `RESULT ok checks=13`.
- Fase 7.2: Supabase Storage Cloud compatibility fix completed and applied.
- Fase 8A.1: PIN auth bridge core.
- Fase 8B: FastAPI skeleton, JWT verification and PIN-login rate limiting.
- Fase 8B-H: authentication hardening. DONE.
- Fase 8C: Team Lock V2 API mutation. DONE + Supabase V2 staging validated.
- Fase 8D.0: current matchday and Store Ban contract. DONE local + staging.
- Fase 8D: atomic normal purchase. DONE local + staging.
- Fase 8E: atomic promotional purchase. DONE local + staging.

Historical staging validation (Phase 7, not rerun in this task):

- `py -m compileall -q .`
- `py -m unittest discover -s tests`
- `git diff --check`
- `py tools\validate_supabase_v2_rls.py` passed against real staging with
  `RESULT ok checks=13`.

Phase 8E baseline validation: 255 tests passed, zero failed/skipped, using
`.venv-api\Scripts\python.exe tools/run_unit_tests.py`. Compileall and diff-check
passed. PostgreSQL 17.11 local passed both migrations 001-022 and bootstrap,
including Store Ban, purchase receipt, promotions, rollback, roles and concurrency.
Phase 8E adds seven multi-connection stock/wallet/idempotency race scenarios.
The runner uses disposable SQLite data, not V1. See
[Phase 8C report](phase8c-team-lock.md) for exact commands and environment.

Remote 8C: migration 019 applied incrementally to `uwleqeuzsveqlugugzba`
(`Pokeapp 2.0` staging); real Auth/PostgREST + in-process FastAPI validator passed
13 checks. Owner/admin private reads, other/public reads, backend-only writes,
replacement and dedupe passed. All temporary DB/Auth fixtures were removed.
Forced post-write rollback remains locally validated, not injected into staging.

## What Works in the Legacy Runtime

- Trainers log in with a PIN and see their own private data.
- Saves can be uploaded, selected and parsed through the current bridge.
- Entrenadores shows current team, PC/boxes, Pokemon detail, inventory and own
  team lock controls.
- Team Preview uses fixed teams when available and respects private/public data.
- Liga A/B works with configurable players, jornada count, division sizes,
  movement count, points and coins.
- Closed jornadas freeze official standings, points, coins and penalty metadata
  through round snapshots.
- TrainerStatus supports active, retired, abandoned and disqualified states.
- TrainerFlags tracks robbed state separately from competitive status.
- Tienda supports catalog, purchases, redemptions, promotions and stock.
- Team locks are stored per jornada and can be late.
- ActivityEvents feed concise notifications for saves, purchases and team locks.
- Season lifecycle can finish, archive, prepare new active season or discard.
- SeasonArchive freezes final season data and public champion team.
- Hall of Fame prefers archived entries, so final winners do not drift after
  archive.
- Copa works as separate legacy tournament flows.
- Juicios works as separate case/penalty flow.
- `Temporada/Admin` is the central back office for official season/Liga/admin
  state.

## Current Architecture

PokeApp is still a Streamlit app.

Entry:

- `main.py`

Important layers:

- `app/domain/*`: dependency-free contracts.
- `app/domain/services/*`: pure business decisions.
- `app/auth/*`: PIN UX to Supabase Auth identity bridge and provisioning core.
- `app/api/*`: isolated V2 FastAPI transport and Phase 8 routes; not a runtime cutover.
- `app/repositories/*`: protocols, mappers, legacy repositories and in-memory
  fakes.
- `app/application/*`: first small use cases coordinating repositories and
  domain services.
- `supabase/v2/migrations/*`: greenfield SQL-first Supabase V2 schema.
- `supabase/v2/reset_dev.sql`: destructive V2 development reset; never run on the
  pinned staging project during an incremental phase delivery.
- `storage.py`: Supabase/SQLite/settings facade.
- `utils.py`: roster/session/save helpers and static user registry.
- `app/liga/*`: ranking, state, snapshots, rewards, divisions and UI.
- `app/season/*`: config, validation, lifecycle and archives.
- `app/entrenadores/*`: trainer page, boxes, snapshots, flags and inventory.
- `app/tienda/*`: catalog, promotions, purchase/redeem and money.
- `app/copa/*`: cup modes.
- `app/juicios/*`: cases, forms, repo, penalties and rendering.
- `app/interfaz/*`: shell, theme, home, notifications, normativa, admin and Hall.
- `app/activity/events.py`: ActivityEvent legacy store.

Fase 4 wrappers currently delegate selected logic into domain services:

- ranking helpers and points-with-penalties;
- division movements;
- shop promotion selection/pricing/state;
- trainer status and robbed flag mutations.

Fase 5 wrappers currently delegate selected persistence into repositories:

- `app/entrenadores/trainer_flags.py` loads/saves trainer flags through
  `LegacyTrainerRepository`.
- `app/activity/events.py` stores ActivityEvents through
  `LegacyActivityRepository` while preserving legacy dict output.
- `app/tienda/discounts.py` reads/writes promotion scheduling through
  `LegacyShopRepository` and `LegacySettingsStore`.
- `app/interfaz/hall_of_fame.py` loads/saves entries through
  `LegacyHallOfFameRepository`.

Fase 6 adds a future persistence target but does not connect runtime:

- V2 is greenfield and reproducible from SQL.
- V1 is not patched and not deleted.
- `settings` blobs are not carried forward as source of truth.
- Core competitive data is season-scoped.
- `coin_transactions` is the future money source.
- The isolated V2 API has progressed through Phase 8; React/Cloudflare deployment
  and runtime cutover remain future work.

Fase 6.1 validates that target for real:

- PostgreSQL 17.11 portable local validation database:
  `pokeapp_v2_validation`.
- `001_core.sql` through `009_seed.sql` applied successfully.
- `reset_dev.sql` then full rebuild applied successfully.
- Real introspection confirmed 32 public V2 tables, 75 FKs and 92 indexes.
- Fixtures validated current save ownership, uniques, checks, JSONB, ledger,
  archive preservation and delete restrictions.
- `reset_dev.sql` was corrected to drop `trainer_flags` and `pokemon_flags`.

Fase 7 secures that target:

- every V2 public application table has RLS enabled;
- `trainers.auth_user_id` resolves current trainer identity;
- `trainers.is_admin` controls explicit admin permission;
- safe `public_*` and `current_*` views define client read surfaces;
- private save payloads, private team locks, purchases/redemptions and ledger
  details are owner/admin only;
- direct writes for critical flows remain server/API only;
- `raw-saves` storage policies are prepared for Supabase storage paths by
  `trainer_id`.

Fase 7.1 completed real staging validation:

- `tools/validate_supabase_v2_rls.py` validates Supabase Auth JWTs, PostgREST
  RLS and Storage policies against a real staging project.
- `.env.supabase-v2-rls.example` documents required credentials without secrets.
- Real staging project `Pokeapp 2.0` has migrations 010, 011, 012, 013, 014,
  015, 016, 017 and 018 applied through the Supabase connector.
- SQL-level checks confirmed 32 public tables, 32 RLS-enabled public tables, 82
  public policies, 37 safe views, 13 `security_invoker` views and 24 public
  definer projections.
- Storage migration 013 is now policy-only, Cloud-safe and already applied in
  staging.
- Full validator execution passed against the real staging project with
  `RESULT ok checks=13`.

Persistence:

- Supabase is the remote store when configured.
- SQLite/local files are fallback/dev.
- `settings` JSON is still heavily used for official aggregate state.
- Streamlit `session_state` is a runtime mirror, not the target architecture.

## Accepted Debt

- Many official entities still live in generic `settings` JSON.
- Streamlit UI and business rules are still coupled in several modules.
- Runtime Streamlit still uses legacy/V1 persistence; V2 is not connected yet.
- V2 mutation deliveries through 032 are recorded in the phase reports.
  Cup delivery is closed in the 8L report; future remote actions still require
  fresh verification of project, migration history and source.
- Legacy ActivityEvents remain in settings; new V2 lock/purchase transactions
  writes V2 tables only, without dual-write or Discord delivery.
- Legacy Copa and Juicios remain in the runtime. Their V2 contracts now exist:
  [Trials/sanctions](phase8k1-trials-sanctions.md) and [Cup engine](phase8l-cup-engine.md).
  Both deliveries are closed; neither implies a frontend cutover.
- Parser bridge is treated as a black box but not fully isolated.
- Some legacy helper names remain, especially around wipe/revive wording.
- Visual CSS layers are acceptable for the reference app but should not be the
  long-term design system.

## Next Step

Phase 8L and the approved Phase 8 backend inventory are closed. Consult the
[completion report](phase8l-completion-report.md) for final evidence and the
[closed handoff](work-in-progress/phase8l-live-handoff.md#next) for continuity.
No delivery retry or migration replay is pending.

Phase 9 (parser boundary and base Launcher/Companion) is planned next work only;
**do not start it automatically**. Follow its separately authorized scope when
requested. React/visual polish, deployment and V1/V2 cutover remain later work.
D1-D7 remain approved and D8 deferred. The documentation-only Phase 8K audit's
judicial T1-T5 proposals remain superseded by the approved manual Discord-result
contract delivered in 8K.1. No new mechanics or physical save writes are implied.
Do not cut over Streamlit or delete V1 without explicit approval.

## Do Not Do When Resuming

- Do not keep polishing Streamlit without a real bug.
- Do not add new mechanics.
- Do not start React before Fases 3-9.
- Do not migrate the database before the Supabase V2 schema exists.
- Do not add SQL patches ad hoc for new mechanics.
- Do not remove Streamlit until shadow mode and cutover are complete.
- Do not implement N divisions inside the old Streamlit A/B state.
- Do not send Discord announcements for hidden migration work.

## Remaining Planning

- Fase 3: domain contracts. Closed.
- Fase 4: pure domain extraction. Closed.
- Fase 5: repositories. Closed.
- Fase 6: Supabase V2 greenfield schema. Closed.
- Fase 7: RLS and security. Closed.
- Fase 7.1: real Supabase staging validation complete.
- Fase 7.2: Supabase Storage compatibility fix completed and applied.
- Fase 8A.1: PIN auth bridge core. Closed.
- Fase 8B: FastAPI skeleton, JWT verification and PIN-login rate limiting.
  Closed.
- Fase 8B-H: auth hardening. Closed.
- Fase 8C: Team Lock V2 API mutation. DONE local + staging.
- Fase 8D.0 + 8D: current matchday, Store Ban and normal purchase. DONE local + staging.
- Fase 8E: promotional claim. DONE local + staging; 27 checks and 8D regression PASS.
- Fase 8F: all four effects DONE local + staging; physical save execution remains future Companion work.
- Fase 8G: season/league administration contract audit DONE, documentation only.
- Fase 8G.1: core setup/admin DONE local + staging; 026 applied, cleanup PASS.
- Fases 8H, 8I, 8J and 8K.1: matchdays, participant status, lifecycle/League Hall
  and trials/sanctions DONE local + staging; evidence is in their phase reports.
- Fase 8L: DONE local + real V2 staging; approved Phase 8 backend CLOSED.
  In-process FastAPI with real Auth/PostgREST; no public API deployment.
- Fase 9: parser boundary.
- Fase 10: React / Cloudflare frontend.
- Fase 11: data migration.
- Fase 12: shadow mode.
- Fase 13: staging with cloned data.
- Fase 14: performance measurement.
- Fase 15: cutover.

## Technical Handover Summary

PokeApp is a competitive Pokemon league manager for a small private league. It
combines save uploads/parsing, trainer profiles, PC/boxes, team locks, Team
Preview, Liga A/B standings, shop economy, redemptions, Copa, Juicios, Hall of
Fame, Discord-adjacent notifications and an Anto-only admin back office.

The current app is valuable because the product behavior is now defined and
tested enough. The next risk is not product uncertainty; it is architecture.
The app should not be rewritten blindly. It should be migrated by extracting the
domain concepts that already exist and proving equivalence with tests.

The most important official historical protection is the round snapshot system:
once a jornada closes, standings/rewards/penalties are read from the snapshot.
The most important season-level protection is SeasonArchive: once archived, the
Hall of Fame should use archived data and public champion team snapshots instead
of mutable live saves.

The current weakest technical point is the broad use of `settings` JSON. That is
acceptable for Streamlit 2.0, but it must become explicit contracts, repositories
and Supabase V2 tables before React/Cloudflare becomes the main app.

## Phase 14 performance closure (2026-10-12)

Phase 14 is DONE. Entry `eab706e22bf08004d85b5d9e3253e344659f3c04`; final
implementation `d05e28e01639d146976300dbcd7bb16baa92c9d1`, pushed to `main`.
Inventory rival Team Lock identity reads are now bounded and independent of rival
count, with exact ownership/save/identity/ambiguity/privacy checks preserved.
Local populated six-player measurement improved 1.1566 s -> 0.8973 s with
identical responses; hosted owner read improved 1.8671 s -> 1.6028 s in five
read-only samples per side. Full Python closure: 809 PASS. Railway API deployment
`9b75a24f-ca5e-474b-9c3c-555625cceb14` is SUCCESS; Cloudflare unchanged. Final
remote read-only comparison preserves migrations, owner-stable data, security,
Shadow and Storage; business writes are zero. The historical READ 503 remains
UNKNOWN / NOT REPRODUCED. Exact local resources were cleaned up. See
[Phase 14 report](phase14-performance-report.md), [evidence](phase14-performance-evidence.json)
and [live handoff](work-in-progress/phase14-live-handoff.md).

**PHASE 15 READINESS: READY FOR CUTOVER. Do not start Phase 15 automatically.**

## Phase 21 closure (2026-10-20)

Phase 21's source-validation checkpoint is superseded by the verified closure
above: 048/049 are applied once and compatible API/web deployments are live.
Gen6/7 rewards stay gated pending transition and policy evidence. No business
table change, owner mutation, backfill or physical save write occurred.
See [Phase 21 report](phase21-identity-progress-report.md) and
[live handoff](work-in-progress/phase21-identity-progress-live.md).

## Phase 22 export integration (2026-10-21)

The native write foundation now has a verified, capability-gated new-file export
path. **Phase 22 remains PARTIAL / public physical writes blocked.** 58 affected
Python tests, eight disposable real-game journaled exports and two isolated
packaged Launcher runs pass. Candidate `0.22.0-rc.2` is unsigned and
unpublished; source SHA-256
`95b447f7fb787a2c5bb54a3b6110d6c0adbeb15c736b3a6a4f8e7cd41e18969e`,
159253386 bytes. Originals, owner data, economy and production remain unchanged.
Export is `EXPORTED_VERIFIED` with `applied_to_source=false`; no purchase or
competitive entitlement is consumed. Automatic replacement is still blocked by
external-writer/power-loss/clean-machine certification gaps. No Phase 23.
See [export report](phase22-export-integration-report.md) and
[evidence](phase22-export-integration-evidence.json).

## Phase 22A safety result (2026-10-22)

The current HEAD is `58cbe8261da0e9537f2d69e29b71c8a2e488d0be`, origin aligned.
The automatic original-save replacement gate is **BLOCKED**: current Windows
sharing/`ReplaceFileW` semantics do not provide external-writer hash CAS, and
TxF is not a product-qualified dependency. The verified new-file exporter,
backups, journal and recovery remain valid. The focused current-HEAD matrix is
68 PASS in 13.165 seconds. Production writes remain disabled; owner saves,
public Launcher 0.20.0 and remote services are unchanged. Next action is to
qualify a supported OS/filesystem transactional mechanism across target
configurations or obtain an explicit export-only product decision. No Phase 23.
See [Phase 22A report](phase22a-write-safety-report.md) and
[evidence](phase22a-write-safety-evidence.json).

## Interrupted Phase 22B assessment (superseded, 2026-10-22)

Automatic original-save application is **CONDITIONAL**, not generally viable in
Windows user mode. A tools-only cooperative-emulator lifecycle proof passed on a
disposable real X copy: exclusive emulator handle, close handshake, Launcher lock,
rename blocking and independent-writer blocking all behaved as expected. This
covers only supported cooperative emulators; independent replacement, power loss
and privileged actors remain outside the guarantee. No production writes or
Launcher release changed. Product Owner approval is required before defining a
per-emulator adapter packet. See [Phase 22B report](phase22b-architecture-feasibility-report.md)
and [evidence](phase22b-architecture-feasibility-evidence.json).

## Phase 23 item-use authorization foundation (2026-10-25)

Phase 23 is **PARTIAL / DONE LOCAL for its authorization foundation**. The
existing shop purchase and inventory contracts remain unchanged. Forward
migration `054_item_use_authorizations.sql` adds a private service-only journal
for `PREPARED`, `APPLIED_VERIFIED`, `FAILED_RECOVERABLE`,
`RECOVERY_REQUIRED` and `BLOCKED_UNCERTAIN`. Preparation binds the exact
purchase, trainer, target, current parsed save and identity revision without
consuming the entitlement; completion consumes it only after the existing
redemption transaction returns a verified result for the same save hash and
pointer. Scope, replay, RLS and browser-grant checks are fail closed.

The local API/domain/schema gate is green (8 new API/domain checks, 15
schema/bootstrap checks and 5 retained RLS checks). No PostgreSQL executable is
available in this checkout, so real migration/concurrency/restart proof is
still open. The Launcher write engine, physical save writes and web claim UI
remain disabled or unchanged until Phase 22 real-emulator qualification. No
remote migration, deployment, owner mutation, balance change, save change or
Phase 24 work occurred. See [Phase 23 report](phase23-shop-item-use-report.md)
and [live handoff](work-in-progress/phase23-live.md).

## Robar y Revivir para toda la Liga (2026-11-09)

Publicado con autorización del propietario: DB 001-085 (085 = `20261109203241`), API
`909765eb`, verifier `39181f7f`, web `6da892d5`, Launcher 0.26.13 en el canal estable.
Robar sin Team Lock ni jornadas, con rotación global en el servidor, 24 h y blindajes;
Revivir sobre la Caja 7, con prueba independiente antes de consumir el comodín. Muertes y
NET sin cambios. Ningún robo ni revivido real todavía. No hay migraciones pendientes.
Continuar desde la punta de `claude/net-friendship-discord`. Ver
[registro vivo](work-in-progress/robar-revivir.md).

## Incidencia de carga de partida en el Launcher (2026-11-10)

Publicada solo la API: commit `bdff9a8`, Railway `4af3e38a` (rollback `909765eb`). Una copia
pendiente de una temporada descartada bloqueaba la cola de sincronización y la partida de
la Liga nunca se enviaba. Sin SQL, Launcher nuevo ni datos modificados. Falta confirmar con
el entrenador afectado (`ByVisan02` por inferencia; ningún registro se llama Víctor). Ver
[registro](work-in-progress/launcher-discarded-season-sync.md).

## Felicidad máxima en el PC y Batallas › Espectador (2026-11-12)

Launcher 0.26.15: «Felicidad máxima» lista el equipo y todas las cajas del PC (filtro por sitio y
buscador) y sube a 255 la felicidad del Pokémon elegido donde está, con la misma operación
`max_friendship`, copia, journal, relectura y restauración. Web `08fb936b`: en Espectador los dos
equipos completos caben sin scroll a 1650×900, 1920×1080 y 1366×768. Sin SQL ni cambios de API.
Ver [registro](work-in-progress/felicidad-pc-y-batallas-espectador.md).
