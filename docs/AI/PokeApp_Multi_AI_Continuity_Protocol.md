# PokeApp Multi-AI Continuity Protocol

Canonical path: `docs/AI/PokeApp_Multi_AI_Continuity_Protocol.md`.
Reconciled: 2026-09-26. Keep one copy at this path.

Latest release (2026-12-14, fourth of the day), owner-authorized, verified:
web `4a1a0b9f` (source `060fdb1`, rollback `bfb13b05`). Normativa 7.7 explains
the «Caja 4» button. Nothing else changed.

Before that (2026-12-14, third of the day), owner-authorized, verified:
web `bfb13b05` (source `a0b3f1a`, rollback `85ec4038`). Normativa: rule 2.1 also
names the current matchday's cap and the new 2.6 explains it (7 badges during
matchday 3: still 58, 70 once it closes). Launcher, API, DB, verifier unchanged.

Before that (2026-12-14, second of the day), owner-authorized, verified:
Launcher **0.26.26** (source `fede2c1`, installer 159,681,500 bytes, SHA256
`b82c63fe...2f7e`) and web `85ec4038` (rollback `8c39c1d2`, which lets 0.26.25
answer). «Caja 4» never passes the cap of the League's current matchday: 7
badges during matchday 3 mean 55, and 67 once it closes. The Launcher asks the
existing API on every click. API, DB 099 and verifier unchanged.

Before that (2026-12-14 ~13:40 Madrid), owner-authorized, verified:
Launcher **0.26.25** on the signed stable feed (source `010103d`, installer
159,680,876 bytes, SHA256 `9999ecdb...f830`) and web `8c39c1d2` (rollback
`72a4a138`). «Caja 4»: a button in that box of the own profile raises every
Pokémon of it, and no other, to the next leader's cap minus 3 (X/Y); no
dialog, the result shows under the button. API, DB 099 and verifier unchanged.
Record: `docs/work-in-progress/box4-level-2026-12-14.md`.

Before that (2026-12-10 ~16:10 Madrid), owner-authorized, verified:
web `72a4a138` (source `5c8bc33`, rollback `955331c3`). The Cuadro grows
with the board's width (one `--cell` size, `clamp(54px, 4.7cqi, 74px)`):
~66 px cells on a 2560 px window (were 48), 54 px on a 1440 laptop, phones
unchanged. The view choice was already remembered; an e2e now reopens a
persistent browser profile to prove it. API, DB 099, verifier and Launcher
unchanged.

Before that (2026-12-10 ~15:40 Madrid), owner-authorized, verified:
web `955331c3` (source `8b88dae`, rollback `0a1cc207`). Liga matchday
«Cuadro»: the cards stay the default; a «Cuadro | Tarjetas» switch turns the
matchday into an all-against-all table (cell from its row's side: V / D /
gold dot pending; viewer's row first; V, D, Pend. per row) with the picked
match's usual card beside it (records the winner and replay as before) and
«Pendiente anterior / Siguiente pendiente». The choice is remembered per
browser (`pokeapp.preferences.v1` → `matchView`, local only). API, DB 099,
verifier and Launcher unchanged.

Before that (2026-12-10 ~15:15 Madrid), owner-authorized, verified:
web `0a1cc207` (source `c0428bb`, rollback `ba9b5063`). Liga ›
Enfrentamientos: compact cards with no «Victoria de …» line (winner's
portrait gold ring + crown, loser dimmed; screen readers still hear it), a
state badge and side stripe («Finalizado» / «Pendiente» / «Sin resultado» on
closed days), replay as a corner icon, 3-4 cards per row. Above them,
filters with no typing: Todos / Pendientes / Finalizados with counts, and the
trainers' avatars (one = their matches, two = the match between them).
Pending first, then the viewer's own. Same board in the read-only jornada
view; Rivales keeps «JORNADA N». API, DB 099, verifier and Launcher
unchanged.

Before that (2026-12-10 ~14:45 Madrid), owner-authorized, verified:
Supabase 001-099 (099 = `20261210134213`, read-only `api_roulette_feed`),
API `323ce84a` (source `f145ab9`, rollback `c52b4617`, 163 paths), web
`ba9b5063` (rollback `0dcbde97`). Ruleta: «Tus últimos giros» (smaller, left)
and «Historial» (right, the whole League's newest 300 prizes: name, prize,
rarity, date; own rows «(tú)»), each box scrolls inside; both lists hold still
while the reel spins. Avisos: only «Culpable» (= stored reviewed) and
«Inocente» (= justified; old confirmed reads as Inocente), no stored state
changed. Backup `%LOCALAPPDATA%/PokeApp-backups/roulette-feed-2026-12-10-release/`,
rehearsal 18/18; applied with `--open-matchday-ok 52c25b7b…` (J2 open since
2026-12-02, untouched by 099). Release tools pin DEPLOYED ≤099, nothing
pending. Verifier and Launcher unchanged.

Before that (2026-12-09 ~21:00 Madrid): web `0dcbde97` (source `15e53b5`,
rollback `35b1a0d1`), owner-authorized: Administración › Avisos cleaned —
one-line header, status tabs with counts, compact cards, one-click Revisado /
Justificado / Reabrir with an optional observation («Confirmado» no longer
offered). Owner's use: Revisado = illegal changes, Justificado = collected or
unimportant. DB 084 still requires a note to justify: an empty one is stored
as «Sin observación». Verified that the audit bag read is pouch-independent
in all eight games (`PokeApp.Parser.Checks --audit-pouch-checks`). API, DB,
verifier and Launcher unchanged.

Before that (2026-12-02 ~19:33 Madrid): web `35b1a0d1` (source `095967b`,
rollback `f68306fe`): on an open matchday, touching a League match opens
«¿Quién ganó?» again; the replay has its own button below the card. Since
917cc15 the separate result row was clipped by the card (overflow hidden), so
no result could be recorded. API/DB below unchanged.

Before that (2026-12-02 ~19:18 Madrid): PUBLISHED / VERIFIED. API `c52b4617`
(source `412e256`, rollback `28d14803`): Showdown pastes export a Pokémon holding
its own Mega Stone as the Mega forme without an Ability line (owner fills it);
another species' stone stays a plain item. Supabase 001–098: 098
(`20261202180706`) makes an admin confirmation of an unreadable dead box move
the death-history checkpoint to the confirmed save (STeeLAG known again).

Earlier the same evening (incident fix): PUBLISHED / VERIFIED.
API `28d14803` (source `0619879`): screen reads and the session check run one
query at a time again; the morning's parallel reads overflowed PostgREST's
~10-connection pool under real use (503s, «No se pudo conectar con PokeApp»).
Do not reintroduce per-request parallel reads without a process-wide limit
below that pool. Supabase 001–097: 097 (`20261202174022`) gives service_role
back `lifecycle_physical_counts`, revoked by 094 (Administración › Temporada
503). Release tools now pin DEPLOYED ≤098, nothing pending.
([evidence](../work-in-progress/read-latency-2026-12-02.md)).

Previous release (2026-12-02, general review): PUBLISHED / VERIFIED. API
`8b7e4911` (source `564ae63`, rollback `76c5fd16`): one round trip less per
authenticated request, Team Preview / PC / trainer collection reads in
parallel ([evidence](../work-in-progress/read-latency-2026-12-02.md)). Web
`f68306fe` (source `4e23eb7`): Ruleta on the Home board with its own area
colour, phone standings fit, sidebar «Administrador» uncut. SQL, verifier and
Launcher unchanged (096 / `5f678727` / 0.26.24).

Previous release (2026-12-02): **Ruleta de la Liga** PUBLISHED / VERIFIED.
Sources `8d598d3`/`c08e6a6`; SQL 096 `20261202010534`; API `6585ac04`, verifier
`5f678727` (flag `POKEAPP_ROULETTE_ENABLED=true`); Launcher 0.26.24 (unified
`/reward-eggs` queue, every Gen 6 berry); web `810031ca` (Economía › Ruleta).
72-hour accumulating spins, +1 per matchday close, owner's 50/35/12/3 table;
the database draws and grants atomically through the existing ledgers.
The hidden weekly foundation below is superseded. Release tools pin DEPLOYED
≤096 with nothing pending: the next migration must move them.
[Decisions, design, rehearsal and publication evidence](../work-in-progress/league-roulette-2026-12-02.md).

Previous release (2026-12-01): badge egg review, Launcher 0.26.22, native source
`6e35090`, web `58cfeab1` and SQL 095, PUBLISHED / VERIFIED. Anto and Víctor
both have two verified deliveries; real frozen teams match the backup exactly.
The private egg guard no longer inherits training's Team Lock refusal. The own
profile review button supplements silent automatic grants. Its SPA navigation
preserves the web session; both native modal whitelists include the new door.
[Diagnosis and release evidence](../work-in-progress/badge-egg-review-2026-12-01.md).

Previous release (2026-12-01): automatic badge eggs, source `56a6849`, Launcher
0.26.21 and migration 094, PUBLISHED / VERIFIED. API `635f4522`, verifier
`458f7cbf`, web `e0e38fe1`. Never deploy an older
verifier with the new egg provenance: API and worker share registration logic.
Roulette remains hidden and intact per the latest owner instruction.
[Contract, boundaries and evidence](../work-in-progress/automatic-badge-eggs-2026-12-01.md).

Current preparation (2026-12-01): a weekly case-style roulette foundation is
implemented and tested but MUST remain hidden/unmounted. The owner will decide
rewards/probabilities later. No numbered migration, production data, public route
or frontend bundle changed; SQL stays in `supabase/v2/proposals/weekly_roulette.sql`.
Do not activate it or apply that proposal merely because its tests pass.
[Scope, contracts and private validation](../work-in-progress/weekly-roulette-foundation.md).

Latest publication (2026-12-01): automatic robbery recovery without acceptance,
source `fdec6e3`, Launcher 0.26.20 and web `bd27daf5`, PUBLISHED / VERIFIED.
Fresh control reads/current native identity resume even without a cached receipt;
decided robberies have no acceptance controls. Queued, unclaimed obligations no
longer block updates in the new client. Samu's old client may need one manual
upgrade; his physical removal is STILL PENDING until his actual Launcher supplies
the verified result. Never fabricate completion from a fixture/cloud copy.
Aaron's Azahar black-screen was resolved by OpenGL -> Vulkan, owner confirmed;
his valid save/fossil were not changed. API `58095a84`, verifier `79e5308c` and SQL
001-093 unchanged. [Evidence and remaining local step](../work-in-progress/aaron-azahar-and-robbery-recovery-2026-12-01.md).

Previous publication (2026-12-01): Liga > Rivales, season-long Showdown replays and
matchday-capped private party text are PUBLISHED / VERIFIED. Sources `917cc15`
and `5a0f579`; SQL 001-093, no pending migration. The actual own profile may show
a newer personal copy: its export carries verified League context without
changing the displayed party or any save. Replays are purged only when the
whole season finishes, not at matchday close. Continue from the tip of
`origin/claude/net-friendship-discord`.
[Publication, behavior and real verification](../work-in-progress/rivals-replays-paste-cap.md).

Replay compatibility follow-up (2026-12-01): source `929c000`, API `58095a84`
SUCCESS / VERIFIED. Official empty `player` room-departure updates no longer
invalidate completed downloads. All five real local files pass hosted preview;
no attachments/results changed. Same 148 API paths, web and SQL 001-093.
Details remain in the publication record above; roulette remains hidden.

Previous publication (2026-11-30): Hall artwork reduced to a balanced size and Shop
identities corrected for Lupa, Baya Ziuela and Baya Atania. Source `66cde90` on
`claude/net-friendship-discord`; API `76edbc31`, web `08bff8ff`, Launcher 0.26.18,
SQL 091 `20261130222409`, no pending migration. Production reads and browser
verification PASS. Follow-up authorized an automatic correction: source `97d333f`,
API `9b8ad621`, web `92114175`, SQL 092 `20261130224652`, Launcher 0.26.19, all
published/verified (44 final public checks). Iker's cloud/active save
is corrected (Telescopio 1→0, Lupa 0→1); local replacement is queued for his real
Launcher. Do NOT request an uploaded save or manual replacement. Do not mark the
physical correction complete before his Launcher supplies its native proof.
[Publication and pending Iker repair](../work-in-progress/hall-and-shop-identity-2026-11-30.md).

## Shared memory map

| Question | Maintained source |
|---|---|
| How do AI instances continue the same work? | This protocol |
| What are the project-wide constraints and roadmap? | [Master protocol](../PokeApp_2.0_Protocolo_Maestro_MultiIA.md) |
| Which phase is active and where is its memory? | [Project checkpoint](../project-checkpoint.md) |
| What is the current operational state and next action? | [Administración › Avisos live record](../work-in-progress/save-audit-notices.md) (2026-11-09: detector v2 PUBLISHED / VERIFIED: API `a15cfd4f`, rollback `336f3f05`; web `681d7e85`, rollback `983449a9`; source `f8c9a8b`; first v2 analysis with the next trainer sync. SQL 084 `20261108192609` additive, informative, never blocks or writes a save. Never reapply 084; no pending migration). [Normativa live record](../work-in-progress/normativa.md) (2026-11-09: PUBLISHED / VERIFIED, source `9f2a1fc`). Previous record: [NET/Felicidad/Discord](../work-in-progress/net-friendship-discord.md). **Continue from the tip of `origin/claude/net-friendship-discord`.** |
| What behavior was approved? | [Functional alignment contract](../phase10-5-functional-alignment.md) |
| What was implemented and what evidence exists? | Active phase evidence in its live record until closure; [previous Phase 10 report](../phase10-completion-report.md) retains historical delivery evidence |

Published continuation (2026-11-04): `codex/mid-season-enrollment` descends
from `c2e8617`, preserves the independent Pokepast.es fix and is pushed to
origin. [Enrollment record](../work-in-progress/mid-season-enrollment.md)
contains authorization, fresh 079-to-080 backup rehearsal, exact deployment
IDs, verification limits and rollback. SQL, API and web are published.
[Pokepast.es verification](../work-in-progress/public-pokepaste-format.md)
retains the renderer evidence and the limit on artificial external tests.
That historical release deployed 001-080; the current baseline is 081 as recorded above.

Sprite follow-up (2026-11-04): **PUBLISHED / VERIFIED**. Continue from the tip
of `origin/codex/gourgeist-sprite-forms` (base `85d99d4`), fix `1ab6cdb`.
[Gourgeist/Pumpkaboo record](../work-in-progress/gourgeist-sprite.md): missing
size-form catalog entries and assets; web `babf0ab2` at 100%, 29 specific
tests/build and local + hosted browser verification PASS (synthetic team,
actual published images). API `adfca5c4` unchanged. No SQL/save/League,
Team Lock, Showdown or Pokepast.es change. Previous enrollment authentication
limits remain in its own record; they are not reclassified by this visual fix.

Focused continuation (2026-11-04): continue from the tip of
`origin/codex/home-points-followup`, base `3f64ba3`, deployed fix `e57fe2c`.
[Home/points/Discord record](../work-in-progress/focused-home-points.md): small
web fixes PUBLISHED / VERIFIED, web `4f46cbcb` at 100%, 50 web / 9 API tests,
build and one local + one hosted synthetic browser test PASS. Samu and Iker
both await their own baseline confirmation (0/0/0 and 3/0/3); no data correction.
Discord per-version announcements require a new migration and are stopped
under the owner's explicit no-migration boundary. No worker/API/SQL change.

Robar y Revivir (2026-11-09, PUBLISHED): DB 001-085 (085 = `20261109203241`), API
`909765eb`, verifier `39181f7f` (image rebuilt, same 60 s cycle), web `6da892d5`, Launcher
0.26.13. Open to every valid participant, no Team Lock or matchday; the engineering
allowlist variable is gone. Global robbery round in SQL (`robbery_open_victims`,
`api_robbery_board`): a victim counts from the verifier's adjudication, trainers who cannot
be robbed do not block the round. `revive` is a coordinated production mutation over the
participant's dead box (Caja 7). No real robbery or revive has happened yet. Continue from
the tip of `claude/net-friendship-discord`. Live record:
[Robar y Revivir](../work-in-progress/robar-revivir.md).

Launcher sync incident (2026-11-10, PUBLISHED, API only): `bdff9a8`, API `4af3e38a`
(rollback `909765eb`). A row accepted for a season discarded later wedged the FIFO
`trusted_save_outbox`: receipt 200, readback 404, reported as offline, so newer League and
personal copies never went up. The receipt now answers 404 for a discarded season and
installed Launchers close the row. "Víctor" has no production record; ByVisan02 is an
inference awaiting the owner. Live confirmation pending. Record:
[discarded-season sync](../work-in-progress/launcher-discarded-season-sync.md).

Launcher update loop and item names (2026-11-11, PUBLISHED): `259a9e3`, API `010a6546`
(rollback `4af3e38a`), web `5e241403`, Launcher 0.26.14. Record:
[update loop and item names](../work-in-progress/launcher-update-loop-and-item-names.md).

Felicidad máxima in the PC and Batallas › Espectador (2026-11-12, PUBLISHED): `fb92000`,
Launcher 0.26.15 (installer `9eb3a60b…`, stable feed, signature valid), web `08fb936b`
(rollback `5e241403`); API, SQL and verifier unchanged. `max_friendship` now also targets
a PC box slot in place (`location: "box"` + `box_index`; party intents keep their old shape so
earlier journals still verify); the confirmation is bound to `box:<box>:<slot>:<hash>` or
`party:<slot>:<hash>`. Espectador uses `MatchupRoster` + `web/src/design/matchup.css`;
`web/e2e/spectator-fit.spec.ts` guards the no-scroll fit. Record:
[Felicidad PC y Espectador](../work-in-progress/felicidad-pc-y-batallas-espectador.md).

Normativa (2026-11-09): static rulebook at `/normativa`, content in
`web/src/features/normativa-content.ts`. A rule change is an edit there, its
`rulebookUpdated` date and a web deploy. Revivir and Robar are shown as available
since the 085 release.

Avisos detector v2 (2026-11-09): object notices cover only competitive and breeding
gear (`WATCHED_ITEMS` in `app/domain/save_audit.py`, owner decision), from one unit,
over total possession (bag plus every Pokémon's held item).

Administración › Avisos (2026-11-08): successive-save comparison on its own worker
after each accepted sync; it never writes a save, blocks or sanctions. Release tools
pin DEPLOYED ≤084 with nothing pending. The native reader gained a read-only
`--audit-snapshot` mode (server side; the Launcher does not call it).

NET/Felicidad/Discord (2026-11-05): see the live record above. 082 replaces only
`league_death_totals`; 083 adds an immutable per-confirmation table and outbox row
and drops the 067 edit trigger. Fresh backup rehearsal 19/19, both applied once;
release tools now pin DEPLOYED ≤083 with nothing pending. Trainer data are valid
as recorded (owner instruction): never question or alter them.

Latest owner clarification (2026-11-04): players must not confirm death history
to obtain observable points. Continue from `codex/automatic-observed-points`
(base `87d56b7`). [Automatic points record](../work-in-progress/automatic-observed-points.md)
contains the one-function SQL proposal, tested automatic 0/-0.3 results,
prepared web removal of confirmation controls and SQL authorization boundary.
Owner subsequently authorized SQL + web with si. Release completed: 081
`20261104165722`, web `0eef4feb` at 100%, actual observed NET Samu 0 / Iker -0.3.
Fresh backup/rehearsal 17/17 and focused SQL 13 PASS; 104 data tables unchanged.
No pending migration. Do not repeat any player-confirmation instruction.
Do not repeat the superseded player-confirmation instructions.

The live handoff is the single maintained operational record for an active phase.
Other documents link to it instead of maintaining competing live Git, test or
staging snapshots. Reports retain dated evidence; checkpoints retain explicitly
labelled historical milestones. Documentation never replaces verification.
The 8L contract and delivery report cover the existing technical report material;
do not create a second report containing the same information.

All rules below apply equally to ChatGPT, Codex, Gemini, Antigravity and future
agents. The named sections describe continuity, not different quality standards
or a division of responsibility. The current user instruction controls task scope:
an audit or documentation-only request does not authorize implementation or staging.

## Purpose

This document defines how multiple AI systems (ChatGPT, Codex, Gemini,
Antigravity or future agents) must work on PokeApp.

The objective is not to create a team where one AI abandons unfinished
work for another.

The objective is:

> One developer. Multiple AI instances. Shared memory.

When an AI changes, responsibility does not change. The next AI
continues as the same developer.

------------------------------------------------------------------------

# SECTION A --- CODEX MODE

## Context

PokeApp 2.0 is a long-term project developed with multiple AI systems.

Read the [checkpoint](../project-checkpoint.md) to locate the active phase, then
read its live handoff, contract and delivery evidence. Do not maintain a second
phase-status snapshot in this protocol.

Do not assume previous reports are correct.

Your first responsibility is auditing reality.

------------------------------------------------------------------------

## Codex workflow

Before continuing:

1.  Read project documentation.
2.  Check Git status and commits.
3.  Inspect actual code.
4.  Verify migrations.
5.  Verify relevant test evidence; run checks justified by changes or uncertainty
    within the current task's scope. A documentation-only update needs document
    checks, not a database rebuild.
6.  Compare documentation with reality.

------------------------------------------------------------------------

## Phase audit

Verify:

### Implementation

-   Endpoints.
-   Services.
-   Database contracts.
-   Permissions.
-   Certification logic.
-   Hall logic.

### Tests

-   Real passing tests.
-   No skipped validations.
-   Compile checks.

### Database

-   Migration state.
-   Schema consistency.
-   Security.

### Git

-   Commits.
-   Push state.
-   Uncommitted changes.
-   Protected files.

### Staging

-   Remote migration status.
-   Pending validations.
-   Possible blockers.

------------------------------------------------------------------------

## Codex objective

Do not preserve previous AI mistakes.

Find problems, explain them, and improve the project.

Report: - problem; - impact; - cause; - solution.

------------------------------------------------------------------------

# SECTION B --- GEMINI / ANTIGRAVITY MODE

## Working philosophy

You are the current developer.

You are not preparing work for another AI.

Other AI systems may have worked before you, but you inherit full
responsibility.

Correct workflow:

AI A works.

AI A reaches quota limit.

AI A documents state.

AI B continues.

AI B reviews previous work.

AI B fixes issues.

AI B completes the phase.

------------------------------------------------------------------------

## Never think:

Wrong: "Another AI will finish this."

Wrong: "I only need to prepare the next handoff."

Correct: "I need to understand, validate and finish the current work."

------------------------------------------------------------------------

# Documentation rules

Documentation is memory, not authority.

Choose evidence according to the question; there is no universal ordering that
makes a Git commit proof of a deployment or a passing test proof of product intent:

| Question | Evidence to verify |
|---|---|
| Repository contents and publication | Actual files, working-tree diff, commits and remote refs |
| Implemented behavior | Actual code and reproducible tests tied to that source and environment |
| Applied migrations and deployed behavior | The identified remote project's migration history, schema, grants and real validation |
| Intended behavior and allowed scope | Current user instructions and the approved product contract |

Contemporaneous, directly verified evidence overrides stale reports and chat for
observed facts. A code defect does not supersede an approved product rule. If
evidence conflicts or cannot be checked, record the uncertainty and investigate;
do not silently turn a previous report into a current PASS.

If documentation differs from reality, investigate and correct.

------------------------------------------------------------------------

# Required documentation

For important phases maintain:

## Technical report

Contains: - objective; - implementation; - decisions; - files changed; -
problems; - solutions; - tests; - limitations.

## Live handoff

Contains: - current state; - completed work; - pending work; -
blockers; - next action.

The live handoff is not permission to abandon unfinished work.

## Evidence and resumption rules

- Record the observation date, source commit, relevant uncommitted changes,
  environment, command, result/exit code and evidence location for each validation.
  Mark missing provenance explicitly. Preserve a useful result summary in the
  report even if raw logs are temporary or unavailable in another checkout.
- Distinguish VERIFIED, HISTORICAL/REPORTED and UNKNOWN. An unknown remote state
  is not evidence that a migration is absent. Use `STAGING_UNVERIFIED` until
  preflight establishes one of the master's verified staging states.
- Record active processes/run IDs, fixture prefixes and incomplete operations;
  use UNKNOWN if not inspected. Check their outcomes before retrying work after
  interruption. Never reapply a migration just because a prior reply is missing.
- Discover available tools in the current session. A model name does not imply
  access to Supabase MCP or any other capability. Report actual limitations
  without assigning unfinished work to a named replacement AI.
- Before authorized staging writes, verify the pinned project, migration history,
  committed migration source, fresh baseline and Advisor inventory. Follow the
  master's staging procedure; never infer these checks from an old handoff.
- Use relative repository links. Keep continuity documents versioned when a
  coherent documentation change is committed; until then list them as local and
  uncommitted. Do not assume another checkout has received them. Exclude protected
  files from reading, staging, moving or cleanup.

------------------------------------------------------------------------

# Token limit protocol

When approaching quota limits:

Do not simply stop.

Document:

-   exact current state;
-   completed work;
-   unfinished work;
-   errors;
-   tests;
-   commands;
-   next action.

The next AI continues as the same developer.

------------------------------------------------------------------------

# Phase completion standard

A phase is DONE only when:

-   implementation is complete;
-   tests pass;
-   database is validated;
-   security is checked;
-   documentation is updated;
-   Git is correct;
-   staging is validated when required.

------------------------------------------------------------------------

# PokeApp principles

Prioritize:

-   reliability;
-   explicit contracts;
-   safe migrations;
-   reproducible tests;
-   traceability.

Avoid:

-   inventing requirements;
-   bypassing validation;
-   hiding failures;
-   trusting previous work blindly.

------------------------------------------------------------------------

# Final principle

Different AI models.

Same developer.

Same responsibility.

Same quality standard.

The goal is continuity, not handoff.
