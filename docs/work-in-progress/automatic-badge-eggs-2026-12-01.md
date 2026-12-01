# Automatic badge eggs — 2026-12-01

Status: PUBLISHED / VERIFIED. Launcher 0.26.21, source `56a6849`.
Owner instruction: automatic delivery without prompts or routine notifications,
only with the emulator closed and the current save proven stable. Keep the
weekly roulette foundation hidden and intact; do not activate or delete it.

## Reward contract

One egg at each of 2, 4, 6 and 8 observed gym badges, once per trainer per season.
Already attained thresholds qualify once on activation. Gen7 island stamps do
not invent gym-badge rewards. Box 6 only, first empty slot; full or designated
as the dead box means wait, never replace an occupant or use another box.

Eggs are level 1, normal form, recipient OT/TID/SID/language, Ausente/Truant
(ability 54, slot 1), with hatch counter 0. This minimizes walking but does not
promise an exact step count. The ROM controls ordinary hatching and evolution.

The server draws uniformly from unique eligible base species, including babies
and single-stage species. Legendary, sublegendary and mythical species are
excluded. Every canonical evolutionary family ever owned in the current season
is excluded, including living/dead, received or lost through robbery and prior
reserved/delivered eggs. Branched evolutions create no extra pool entries.
Ditto and Unown are intentional custom eggs; normal daycare restrictions are
not used as reward restrictions. Pinned catalog: PKHeX 24.11.11.

Python secrets supplies the server's cryptographic species selection and seed.
The persisted draw never changes on retry, release, restart or rollback. The
native individual is deterministically derived from that immutable seed and
reward/recipient identity. If legitimate intervening gameplay makes its family
ineligible, that grant waits rather than rerolling or duplicating the family.

## Save and delivery boundary

Unattended delivery requires the selected discovered emulator SDMC save, exact
game/trainer identity, no competing newer or tied save, complete Windows process
enumeration with no supported emulator, and five seconds of unchanged path,
file identity, length, nanosecond mtime and SHA256. Every check rereads bytes.

The ordinary trusted upload must first accept those exact local bytes as the
official current source. A fresh server listing and claim compare that SHA and
identity revision again. No downloaded/cloud save is installed over a local
file. Selection changes, late writes, replacement, emulator reopening, stop,
offline state, full box or competing operations defer delivery.

The existing no-replace Windows engine retains immutable verified backups,
rechecks source/emulator, holds handles denying external writes and uses a
no-overwrite handoff. A file created in the handoff gap is preserved. Unstarted
grants can abandon only their journal; they never restore over a newer save.
Physical uncertainty retains recovery material and pauses sync until resolved.
This boundary does not promise control of a hostile same-user process, hardware
failure or external tools deliberately ignoring the protocol.

A durable API nonce is separate from the native deterministic operation ID.
Lost replies reconcile the same attempt. Completion regenerates and verifies
the exact output against the retained canonical source before atomically
registering the save, egg provenance and completed grant. A natural hatch keeps
its entity ID; first hatch met facts are frozen, while clones, PID/EC collisions
and unproven eggs remain ambiguous. Existing audited training/transfer authority
continues to govern later changes.

## Validation and release

Native disposable matrix: 1,143 assertions across X/Y/OR/AS/SN/MN/US/UM,
including whole-file byte fences, every other Pokémon preserved, full Box 6,
identity mismatch, collisions, deterministic retries and pinned hatch conversion.
Actual randomized-ROM emulator play remains an explicit smoke-test limitation.

New focused tests cover the domain pool, strict native receipts, Windows journal
abandonment, coordinator closing/resaving/restarting/network races, API scope and
SQL claim/provenance/ingestion concurrency. Migration 094 was applied after the
verified snapshot rehearsal. Bundled bytecode, native checks, signed installer/feed
readback and deployed API are verified.

The API activation flag defaults off: `POKEAPP_BADGE_EGGS_ENABLED`. The roulette
proposal remains outside numbered migrations and its routes remain unmounted.
API and verifier must be deployed together: both build trusted registration
plans and must carry the same egg/hatch provenance into other native operations.

Fresh production snapshot: 133 tables restored with identical counts/hashes,
owners, grants and catalog. The 094 rehearsal preserved all 111 existing
public/shadow/storage tables and all 116 API reads; no browser privilege changed.
Upgraded and fresh 001–094 schemas matched. SQL/native pipeline also verified
audited IV training of a hatched gift without losing its immutable provenance.

## Published release evidence

- Migration `094_badge_egg_rewards`: applied once as `20261201203848`, SHA256
  `0776fe0fde23d274ee59872988670019e13cb59d9f8ba7fd47e11633042d7b06`.
  No pending migrations. The pre-existing pending Samu transfer was retained
  exactly; its identifier was named in the backup-aware release preflight.
- API `635f4522-9e9d-49a0-9636-e51c3e4169ae` and verifier
  `458f7cbf-ba9a-4295-9e2b-1038b4145121`: SUCCESS from committed API/worker
  exports. API activation flag enabled. Worker completed normal idle cycles.
- Web `e0e38fe1-8f73-4b85-b1fa-1df80f356d86`: published version card 0.26.21.
  Installer: 159,586,256 bytes, SHA256
  `fbfb42e630bae32130b702e73f0b458b7f9e0dfe7aeb47dd0f48c3378f21e237`.
  Full public HTTPS download matched SHA512 before publishing the signed feed.
- Frozen package: 111 egg checks across eight games and 28 regression tests PASS;
  27 robbery, 21 shop delivery and 17 item-correction checks PASS. Ten critical
  frozen modules match source. Isolated Electron startup/IPC/core restart: nine
  checks PASS. No real profile, account or player save was used by package tests.
- Source: 49 focused new tests PASS; full suite ran 1,759 tests with no errors or
  skips. Its one obsolete allowed-mutations assertion was updated (including the
  previously enabled item correction); that entire 15-test module then passed.
  Product code did not change for that test correction (`77417ad`).
- Public readback: 146 checks, 36 GET/HEAD requests, 26 web artifacts match local
  build, 153 API paths, own/private routes deny unauthenticated access, roulette
  remains 404. First edge-propagation failure retained separately; final PASS.
- Existing owner's authenticated GET verified `/v1/me` and badge reward listing
  with pending 2/4 thresholds, without refreshing credentials, claiming a reward
  or submitting any physical write. Production entitlement settlement works;
  no drawn/completed grants existed at that verification instant.

Private evidence: `data/validation/badge-eggs-2026-12-01/` and external build
`%LOCALAPPDATA%/PokeApp-builds/0.26.21-public/`. The isolated browser harness's
first DOM-navigation tracking timeout is retained; final navigation still
required actual visible login DOM and real IPC/restart checks. Actual ROM play
was not simulated or claimed as a successful user delivery.
