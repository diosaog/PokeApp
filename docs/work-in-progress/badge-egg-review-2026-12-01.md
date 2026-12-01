# Badge reward review and frozen-team fix — 2026-12-01

Status: PUBLISHED / VERIFIED. Launcher 0.26.22, final native source `6e35090`.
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

## Applied correction and package

095 applied once as `20261201213023` from committed source `ca41741`; no API or
verifier redeploy was needed. Their existing private RPC now uses the corrected
guard. Anto's real Launcher then completed threshold 2 at 21:30:31Z and threshold
4 at 21:31:26Z. Víctor's two receipts were already completed. All eight real
Team Lock rows still match the exact pre-migration snapshot fingerprint after
those deliveries. No test or administrative script fabricated a receipt or
edited a real save.

First unpublished 0.26.22 candidate: 159,595,521 bytes, SHA256
`8c91032026cc147ded126d7196eba613edd1b67403ca0370639fbc5bff34a8e9`.
Frozen proof: 112 checks across eight games and 38 tests, with eleven critical
modules matching source. Existing packaged robbery (27), shop (21) and item
correction (17) regressions passed. Python affected suites: 94 plus 53 checks
passed. Node: 71 passed. Web full suite: 523 tests across 55 files; focused SPA
fix: 46 unit tests, three E2E cases, TypeScript and build passed. That regression
checks no new document, unchanged in-memory marker/time origin, preserved
authenticated web session and repeated fixed-door review after browser back.

The web-only session-preservation correction is source `41b5d16`. A second
independent modal whitelist in the native preload also needed the new view;
`6e35090` fixes it and adds a full-preload message regression. The first
candidate was never published. Final rebuild and package audit passed at
`%LOCALAPPDATA%/PokeApp-builds/0.26.22-public-final/`, with unchanged save-writing
code. The 112 frozen checks/38 tests, 27 robbery, 21 shop and 17 correction checks
were repeated successfully on that final artifact.

Final installer: 159,595,743 bytes, SHA256
`988776ee1ba19c64baa4706dfbd4e85ef55ecea0b7b2a37ecbf0a9376decbdcc`.
Full public HTTPS GET matched SHA512 before publishing the signed stable feed.
Web deployment: `58cfeab1-9257-428c-8d7c-ba007c346eaf`.

Actual final packaged acceptance: 16 checks passed. A synthetic authenticated
web profile's real button navigated within the same document, the shipped
preload opened the actual modal and the real anonymous core returned
`LOGIN_REQUIRED`, matching the painted message and four milestones. Native
parameters were rejected, the web had no Node/IPC bridge and the core restarted
after an owned idle crash. Native profile/account/save stayed empty throughout;
all web/API traffic used fixtures. Final summary:
`0.26.22-public-final/final-review-startup-summary.json`. The initial failed
harness/product candidates are retained separately.

Final Node suite: 72 passed. The post-SPA full web run had 522/523 pass; the one
unchanged hidden-roulette StrictMode audio-effect timing check then passed with
all 30 tests in its isolated suite. No roulette code or activation changed.

Final public verification: 146 checks, 36 GET/HEAD requests, 26 web artifacts
matching the final build and 153 API paths. Signed feed and both download
routes identify the final installer. Two initial edge-propagation responses
served the SPA fallback for new asset paths; both failed reports are retained,
then the complete final pass verified every byte. No pending SQL migration.
API `635f4522` and verifier `458f7cbf` remain deployed; 095 required no source
change in either service. Final branch commits, proofs and publication are
pushed; protected pre-existing untracked files remain untouched.
