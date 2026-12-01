# Automatic badge eggs — 2026-12-01

Status: IMPLEMENTED, validation and release in progress. Target Launcher 0.26.21.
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
SQL claim/provenance/ingestion concurrency. Migration 094 is prepared; production
activation requires a fresh verified backup/rehearsal, the bundled-bytecode/native
checks, signed installer/feed readback and deployed API verification.

The API activation flag defaults off: `POKEAPP_BADGE_EGGS_ENABLED`. The roulette
proposal remains outside numbered migrations and its routes remain unmounted.
API and verifier must be deployed together: both build trusted registration
plans and must carry the same egg/hatch provenance into other native operations.

Fresh production snapshot: 133 tables restored with identical counts/hashes,
owners, grants and catalog. The 094 rehearsal preserved all 111 existing
public/shadow/storage tables and all 116 API reads; no browser privilege changed.
Upgraded and fresh 001–094 schemas matched. SQL/native pipeline also verified
audited IV training of a hatched gift without losing its immutable provenance.
