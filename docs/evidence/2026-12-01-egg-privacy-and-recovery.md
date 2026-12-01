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

Release verification details are added after publication below.
