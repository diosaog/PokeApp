# Badge reward review and frozen-team fix — 2026-12-01

Status: IMPLEMENTED / RELEASE IN PROGRESS, target Launcher 0.26.22.
Owner requested a review button directly below “Revividos tras wipe”, because
Anto and Víctor could not see their badge eggs. Keep roulette hidden and intact.

## Diagnosis and change

Anto had earned two grants but received none. His Launcher 0.26.21 discovered
the correct current Y save, found the emulator closed and repeatedly reached
the claim boundary; eleven local attempts were released before any intent or
native operation was issued. The badge guard called the virtual-training guard,
which rejects any current frozen Team Lock. Anto's official J2 team therefore
blocked a gift into empty Box 6 storage. STeeLAG had the same guard condition.
The latest read showed Víctor (ByVisan02) and Samu with both grants completed.

Migration 095 replaces only the private badge availability function. It keeps
every physical-operation exclusion and the dead-Box-6 guard, while allowing an
egg when a competitive team is frozen. It never rewrites that frozen team,
first-fixation record, Pokémon, rewards or history. Virtual IV/nature training
still rejects changes under its existing competitive lock.

The own active-season profile gains “Revisar recompensas de medallas”, with
authoritative states at 2/4/6/8 badges. Browser/older Launcher clients can read
the ledger and get update guidance; 0.26.22 uses a fixed data-free native door
`/escritorio/recompensas-medallas`. Remote web content receives no IPC bridge.
The native frame alone can queue `badge_eggs_review`, with no arguments.
The profile opens that fixed door through React Router's in-page navigation,
preserving the Launcher's memory-only web session. A full-document reload can
lose that session and close the modal; the packaged acceptance check caught
this before publication. Its initial failed attempts remain in private evidence.

An explicit review reads own server receipts, wakes the ordinary current-local
parse/upload and the existing automatic coordinator, and explains stable-save,
emulator, full-box, connection and verification waits. A click cannot choose a
species, provide an intent, override game/identity/hash checks or reroll a grant.
All original five-second stability, closed-process, backup, no-overwrite handoff
and independent proof checks remain. Completed receipts never cause another
delivery. Initial/failed reads never claim a delivery was made.

Review state follows the exact signed-in principal and is cleared across
account changes, including after its 120-second observation window expires.
Only explicit reviews expose these messages; automatic grants remain silent.
The supervisor treats review as a possible physical operation and does not kill
a silent core while it may be completing the safe delivery.

## Verification

- 095 reproduces the previous refusal, then passes 12 SQL checks including
  grant reservation/completion with an unchanged entire frozen team and its
  first fixation, idempotency, every competing physical operation and private
  grants. Fixtures roll back; rehearsal uses a separate disposable cluster.
- Fresh snapshot: 136 tables restored with matching hashes/catalog; migration
  rehearsal preserves all 114 existing public/shadow/storage tables and all
  116 API reads, adds no browser privilege and matches a fresh 001–095 schema.
- Web: 523 unit tests across 55 files, three targeted Playwright cases and
  desktop/mobile visual inspection. No grant API writes or optimistic delivery.
- Native UI: 70 Node checks plus the added supervisor review test; real isolated
  Electron renderer at 1050×800 and 420×820, without overflow or production calls.
- Python: explicit review command/status/session tests and existing automatic
  grant, robbery and item-correction regressions. Final package checks pending.

095 canonical SHA256:
`4d8f4c1a3a03fa14ea76433a9f03a76785a4bd1348648e3951643b0c13a2f425`.
Private evidence: `data/validation/badge-egg-review-2026-12-01/`,
`data/validation/egg-review-native/` and web Playwright test results.
