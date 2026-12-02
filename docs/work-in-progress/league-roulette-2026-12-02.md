# Ruleta de la Liga — 2026-12-02

Status: PUBLISHED / VERIFIED (2026-12-02 ~02:15 Madrid). Sources `8d598d3`
(feature) and `c08e6a6` (release pin) on `claude/net-friendship-discord`.
Supersedes the hidden
weekly foundation ([weekly-roulette-foundation.md](weekly-roulette-foundation.md)),
whose calendar-week proposal SQL stays unused in `supabase/v2/proposals/`.

## Owner decisions (2026-12-01 23:46 → 2026-12-02 00:55 Madrid)

- One spin every **72 hours**, accumulated automatically (no need to log in);
  using spins never delays the clock. Implementation: the first spin is
  available as soon as the roulette is active for a participant (activation,
  League start or joining, whichever is later), then one more every 72 hours.
- Every **matchday close** grants one extra spin to every active participant,
  once per matchday (re-closing or correcting it never grants another).
- Tiers **50 % común (gris) / 35 % raro (azul) / 12 % épico (morado) /
  3 % legendario (amarillo)**. Exact table (share of a whole spin):
  - Común: Saco de 2 monedas 35 %, Vale Bayas (any berry) 15 %.
  - Raro: Saco de 4 6,5 %, Vale Gema Elemental 6 %, Hierba Blanca 5 %, Lupa 4 %,
    Periscopio 3 %, Vale Potenciador de Tipo 6,5 %, Botón Escape 2 %, Tarjeta Roja 2 %.
  - Épico: Saco de 6 3,6 %, Banda Focus 1,5 %, Globo Helio 1 %, Toxisfera 0,6 %,
    Llamasfera 0,6 %, Huevo misterioso 1,5 %, Vale Fósil 1 %, Vale de 2 tiradas
    extra 1 %, Captura Extra 1,2 %.
  - Legendario: Saco de 8 0,6 %, Restos 0,4 %, Vidasfera 0,2 %, Cápsula
    Habilidad 0,4 %, Menta 0,3 %, Chapa Plateada 0,2 %, Pañuelo/Gafas/Cinta
    Elegida 0,3 % each. Chapa Dorada and Mineral Evolutivo are excluded.
- «2 tiradas extra»: two bonus spins, used first, that keep the tier odds but
  cannot win another voucher (its weight is shared by the other épico prizes).
- Shop prices unchanged. Visible under **Economía › Ruleta**, below Tienda.

## Design

- **096_accumulating_roulette.sql**: private `roulette_configurations`,
  `roulette_settings` (enabled, activation instant), `roulette_credits` and
  immutable `roulette_draws`. `api_roulette(jsonb)` (service role only) offers
  `state`, `draw`, `recover` and `history`. A draw is ONE transaction: it
  materializes earned credits, picks the next credit (bonus first, then the
  oldest), draws with `gen_random_uuid()` bits (pg_strong_random) and rejection
  sampling, stores the draw and grants the prize. Same `Idempotency-Key` →
  same receipt; nothing a client sends chooses or influences the outcome.
- Prizes reuse audited paths:
  - coins → `coin_transactions` type `roulette_reward` (one per draw);
  - objects → a zero-price `reward` purchase whose metadata names the draw;
    `check_purchase_acquisition` and `roulette_purchase_proven` require the
    immutable draw to name that exact purchase, owner, season and item, so
    metadata alone is never authority. Bag delivery (072), Captura Extra and
    Mint/Bottle Cap training (074) accept proven prizes exactly like paid ones
    (one-test patches, rest of each function unchanged). New reward-only shop
    row `bayas_ruleta` («Vale Bayas», disabled, never sold) chooses among all
    67 Gen 6 berries, including Zanama;
  - egg → a `badge_egg_rewards` row with no milestone (threshold/earning save
    null, constraint trigger requires its draw): same exclusions, native
    generator, Box 6, Ausente, hidden species and provenance as badge eggs.
    `api_reward_egg_operation` is the whole queue (Launcher 0.26.24+,
    `/v1/launcher/seasons/{id}/reward-eggs`, follows the badge-egg switch);
    `api_badge_egg_operation` keeps older Launchers' badge-only view exact.
- Spins work only while the League and the participant are active; history
  stays readable afterwards. Pending prizes follow the paid-purchase rules.
- API: `POKEAPP_ROULETTE_ENABLED` mounts `/v1/seasons/{id}/roulette`
  (state, POST `/draw` with `Idempotency-Key`, `/operations/{key}`, `/history`).
- Web: `/ruleta` page (bank by kind, 72-hour countdown and cycle bar, reel with
  odds-weighted decoys, tier reveal effects with sound, public odds for normal
  and bonus spins, history with honest delivery states). Inventory labels
  «Premio de la ruleta». History/bank refresh when the needle stops.

## Validation (local, before publication)

- `tools/validate_accumulating_roulette_sql.py` on disposable PG17 (001–096):
  catalog identical to Python; 220 interval edges; generator chi-square
  (df 6) 4.32; first spin and 72-hour accrual; one credit per matchday close;
  1,534 real draws (tiers 51/33/13/2.8 %, chi-square 4.01) with every grant
  checked; forgery, immutability, gating and privilege refusals; Lupa and
  Vale Bayas (Baya Zanama) reserve bag delivery; Captura Extra usable; Menta
  and Chapa offered to training; a roulette egg reserved and verify-completed;
  51 parallel requests (46 keys) without double spending. All rolled back.
- Python: full tracked suite 1,810 tests (3 expected counters updated, one
  .NET path issue rerun OK with `POKEAPP_DOTNET`). Web: 550 unit tests; 19
  Playwright scenarios incl. the full page at 1440/390 px. Node: 91 tests.
  Native: 3,032 shop-object checks across 8 games / 160 objects.

## Publicación (owner-authorized: «terminalo y subelo»)

1. Fresh verified backup `pre-release-20261202T010210Z` (SHA256 `8ad9f4a1…`)
   in the owner-only `%LOCALAPPDATA%/PokeApp-backups/roulette-2026-12-02-release/`.
2. Rehearsal on the restored copy: **19/19 PASS** — 136 tables and catalog
   identical to production; 096 applies as non-superuser `postgres`; isolated
   validator PASS (1,540 draws, concurrency); on the real copy the six real
   participants' badge-only egg lists are identical, only «Vale Bayas» is
   added and all six can read and spin (rolled back); 114 tables byte-identical,
   116 API reads identical, no browser privilege change, upgraded copy equals a
   fresh 001–096 build. Release gate pins 096 SHA256 `c08d6f40…`.
3. Migration applied once: `096_accumulating_roulette` = `20261202010534`.
   Production read-back: roulette enabled, activation `2026-12-02 01:05:34Z`,
   stored catalog identical to `DEFAULT_CATALOG`, RLS forced on the four
   tables, commands service-role only, zero credits/draws at verification.
4. API `6585ac04-56af-443b-a3af-019d9feaa3c8` and verifier
   `5f678727-a07c-4559-a16a-3a17bd83cc85` SUCCESS from committed exports of
   `c08e6a6` (previous API `f5d4e4cf`, verifier `458f7cbf` are the rollback
   targets; rolling the API back only hides the roulette, 096 stays harmless).
   Railway variable `POKEAPP_ROULETTE_ENABLED=true`. Public: 162 paths (4
   roulette + 5 `/reward-eggs`), anonymous and bad-bearer requests → 401.
5. Launcher **0.26.24** on the signed stable feed: installer 159,665,171 bytes,
   SHA256 `edaae7b4e98dde3ee2aea3485b9d5b34a8a5a08adf195adf0bbf71d4f51cfb46`;
   public read-back SHA-512 matched before the manifest. Package audit PASS;
   frozen checks PASS: eggs 113 checks/8 games + 48 tests (unified queue),
   shop delivery, robbery recovery (27 tests) and item correction.
6. Web `810031ca-878c-48cc-8ccc-e09be2831a59`: `/ruleta` served, 31 hashed
   assets identical to the local build, roulette chunk present, download card
   and `/launcher/download` serve 0.26.24, prize icons reachable.

What players need: open **Economía › Ruleta** (everyone has one spin now).
Object prizes are collected from the inventory with PokeApp Launcher (vouchers
let them choose); roulette eggs need **Launcher 0.26.24** (auto-update) and
arrive in Box 6 with the game closed, like badge eggs. Not yet observed: a real
player spin, a real roulette egg delivery or a real matchday-close bonus.
