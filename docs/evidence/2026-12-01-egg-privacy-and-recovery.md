# Unhatched egg presentation and pending delivery review

## Behavior

Unhatched Pokémon use one local, pinned Pokémon egg image in the web and
Launcher PC. Cards, details, searches, team previews and selection dialogs do
not reveal species, nickname, form, shiny status or identifying stats. Once
the native save reports `is_egg=false`, ordinary presentation resumes.

Browser read projections conceal the same fields before serialization,
including the owner's private PC. The canonical parsed payload, identity
evidence, random selection and actual SAV remain intact. Missing historical
egg flags remain unknown; names are never used to guess an egg. Newly frozen
teams retain the observed flag, and public announcements describe an egg
generically. Showdown export continues to omit eggs.

Team Lock confirmation receipts use the same egg allowlist without changing
ordinary receipts. Reward status listing and receipt lookup without an
operation nonce return `spec=null` and `intent=null`, so the review button's
network response does not disclose species, seed or native write plan. Native
claim and operation-specific recovery retain the complete required contract.

## Production audit

Read-only production metadata showed the following earned/completed counts:

| Trainer | Earned | Completed |
| --- | ---: | ---: |
| Anto | 2 | 2 |
| ByVisan02 (Víctor) | 2 | 2 |
| Samu | 2 | 2 |
| Aaron | 2 | 0 |
| Iker | 2 | 0 |
| STeeLAG | 2 | 0 |

The three pending trainers each had five native gym badges, accepted Pokémon
Y saves, matching current identity revisions and room in Box 6 (29, 30 and
30 free slots respectively). Their dead box was 7; their eligible species
pools were nonempty. No competing physical operation or egg operation,
including a released attempt, was recorded for those trainers.

This establishes pending delivery, not remote Launcher version, emulator
state or a proven client error. No remote SAV was replaced or grant claimed
by the audit. Delivery still requires the player's exact current local save,
closed emulator, quiet bytes and the normal verified native transaction.

All 54 Pokémon in the nine existing Team Locks were positively observed as
hatched in their frozen native source and identity evidence. No historical
snapshot was changed.

## Conditional local receipt recovery

An isolated reproduction found that an old blocked upload row could retain
the selected file's hash while lacking a locally verified current receipt.
That row is intentionally excluded from uploads, so ordinary retries could
never recover the missing proof even if the server already accepted exactly
those bytes. This was not established as the cause on any remote player's PC.

The Launcher now reads only the existing server receipt and current PC in
that case. It requires the exact trainer, season, SHA256, observation digest,
parser, current receipt and matching accepted save ID. It rechecks the same
principal object, bound season identity, selected emulator path and closed,
unchanged file across both reads. It retains local proof only after all checks
pass, preserving the blocked flag, discarded raw bytes, original upload CAS
and attempt counter. Missing, superseded or mismatched proof remains blocked.
There is no reupload, replacement or rollback. The ordinary five-second quiet
window restarts before any egg claim or physical write.

Sanitized audit and isolated test reports are retained locally under
`data/validation/egg-hidden-and-pending-2026-12-01/`; they contain no hidden
egg species, credentials or save bytes.

## Verification and release

The API read, preview, personal-save, Team Lock and Showdown suites passed.
Frontend and native Launcher tests cover identical egg images for different
species/forms/shininess, generic details, inaccessible species searches and
unchanged hatched Pokémon. The image is bundled locally with attribution.

Launcher **0.26.23** is published through the signed stable feed. The installer
is 159,663,915 bytes, SHA256
`49ecd22347220b2e46a6b4c940650383635edc407f4d47a8111a5a5787b6bea5`.
The publisher downloaded the full public installer and verified SHA512 before
publishing the feed last.

Validation:

- 102 focused frontend tests, TypeScript/production build and two real browser
  cases at 1440 and 390 pixels passed. Both screen sizes show generic Box 6
  eggs and details; hidden species/nickname queries and underlying species
  image requests are absent.
- All 76 native Launcher JavaScript tests passed. Actual packaged Electron
  loaded the ASAR egg image, opened the real generic detail dialog on card
  click, and restored ordinary details for a hatched fixture. The fresh native
  profile remained anonymous with no selected save or physical operation.
  The detail screenshot was visually reviewed; an optional separate party
  screenshot hit the hidden compositor's time limit and was omitted.
- Frozen bytecode matched all 12 critical source modules, including
  `runtime` and `trusted_sync`. The shipped parser passed 113 checks across
  eight derived game fixtures, followed by 47 frozen regression tests with
  no failures, errors or skips. No actual player save was used.
- Team Lock receipt/privacy and reward status projections passed their
  authenticated API tests, including persistence remaining unchanged and
  operation-specific native recovery keeping its plan.
- Public verification passed 149 checks using 37 GET/HEAD requests: 27 hosted
  web artifacts including the egg image, the signed feed and installer size,
  API health, all 153 routes and unauthenticated access guards. Roulette
  remains unmounted and absent from the compiled public UI.

Authenticated production GETs confirmed the public/private egg flag contract
and ready PC/collection reads. The current accepted owner save already had no
unhatched Pokémon, so actual concealment was proved using controlled native
and API fixtures rather than claiming a live unhatched sample.

Final API deployment `f5d4e4cf-923d-4fe3-8a99-cef90998b077` and web deployment
`875a2010-480a-4f5f-a53c-e4b57a7abb19` are successful. Authenticated GETs against
the deployed API confirmed concealed draw plans in listing and ordinary
receipt detail, while an operation-specific recovery read retained its
native plan. Public verification was repeated successfully against this
final API. At 23:10 Madrid the earned/completed counts above remained unchanged.

No database migration, historical grant change, Team Lock modification or
manual remote save replacement was performed. The pending trainers still
need their updated Launcher running against their own stable closed game
save; the explicit medal-reward review uses that same safe automatic flow.
