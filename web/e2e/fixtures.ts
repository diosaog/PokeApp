// Synthetic browser fixtures only. Never bundled into the product or uploaded.
import { expect, type Page } from "@playwright/test";
export const sid = "10000000-0000-4000-8000-000000000001",
  tid = "10000000-0000-4000-8000-000000000002",
  pid = "10000000-0000-4000-8000-000000000003",
  day = "10000000-0000-4000-8000-000000000004",
  cid = "10000000-0000-4000-8000-000000000005",
  side = "10000000-0000-4000-8000-000000000006";
export const pokemon = {
  species: "Lucario",
  nickname: "Aura",
  level: 42,
  types: ["Lucha", "Acero"],
  moves: [
    { name: "Esfera aural", pp: 20 },
    { name: "Pulso umbrío", pp: 15 },
  ],
  item: "Vidasfera",
  ability: "Foco interno",
  nature: "Modesta",
  ivs: { hp: 31, atk: 20, defense: 25, spa: 31, spd: 28, spe: 30 },
  evs: { hp: 4, atk: 0, defense: 0, spa: 252, spd: 0, spe: 252 },
};
export const players = [
  {
    id: pid,
    trainer_id: tid,
    display_name: "Antonio",
    status: "active",
    badges_count: 6,
  },
  {
    id: "rival-player",
    trainer_id: "rival-trainer",
    display_name: "Lucía",
    status: "active",
    badges_count: 7,
  },
  {
    id: "p3",
    trainer_id: "t3",
    display_name: "Marcos",
    status: "active",
    badges_count: 4,
  },
  {
    id: "p4",
    trainer_id: "t4",
    display_name: "Elena",
    status: "active",
    badges_count: 5,
  },
];
export const overview = {
  points: players.map((p, i) => ({
    season_player_id: p.id,
    earned_points: String(30 - i * 4),
    points_reduction: "1.25",
    dead_points_penalty: "0.2",
    sanctioned_points: String(28.55 - i * 4),
    source_matchday_id: "old-day",
  })),
  season: {
    id: sid,
    name: "Liga Horizonte",
    status: "active",
    current_matchday_id: day,
  },
  players,
  days: [
    { id: day, number: 4, status: "open" },
    { id: "old-day", number: 3, status: "closed" },
  ],
  matches: [
    {
      id: "match",
      matchday_id: day,
      division_id: "division",
      player_a_id: pid,
      player_b_id: "rival-player",
      winner_id: null,
      status: "scheduled",
    },
  ],
  divisions: [{ id: "division", code: "A", name: "División A" }],
  memberships: [
    {
      season_player_id: pid,
      division_id: "division",
      effective_from_matchday_number: 1,
      effective_to_matchday_number: null,
      eligibility_ends_before_matchday_number: null,
    },
  ],
  snapshots: [
    {
      matchday_id: "old-day",
      revision: 1,
      closed_at: "2026-09-27T12:00:00Z",
      standings: players.map((p, i) => ({
        season_player_id: p.id,
        division: i < 2 ? "A" : "B",
        position: i + 1,
        division_position: (i % 2) + 1,
        points_awarded: 10 - i * 2,
        score: String(10 - i * 2),
      })),
    },
  ],
  locks: [
    {
      trainer_id: "rival-trainer",
      matchday_id: day,
      locked_at: "2026-09-28T12:00:00Z",
      is_late: false,
      public_team_snapshot: Array.from({ length: 6 }, () => pokemon),
    },
  ],
  balance: "128",
};
export const cup = {
  id: cid,
  season_id: sid,
  name: "Copa Equinoccio",
  format: "doubles",
  status: "active",
  revision: 4,
  rules_version: 1,
  swiss_rounds: 1,
  sides: [
    {
      id: side,
      name: "Dúo Aurora",
      seed: 1,
      status: "active",
      members: [
        { trainer_id: tid, season_player_id: pid, display_name: "Antonio" },
        {
          trainer_id: "rival-trainer",
          season_player_id: "rival-player",
          display_name: "Lucía",
        },
      ],
    },
    {
      id: "other-side",
      name: "Dúo Eclipse",
      seed: 2,
      status: "active",
      members: [
        { trainer_id: "t3", season_player_id: "p3", display_name: "Marcos" },
        { trainer_id: "t4", season_player_id: "p4", display_name: "Elena" },
      ],
    },
  ],
  rounds: [
    {
      number: 1,
      phase: "final",
      status: "open",
      eligible_side_ids: [side, "other-side"],
      matches: [
        {
          id: "cup-match",
          position: 1,
          a: side,
          b: "other-side",
          winner: null,
          status: "scheduled",
          score_a: null,
          score_b: null,
        },
      ],
    },
  ],
  standings: [],
  certificate_id: null,
  champion_side_id: null,
  finalist_side_id: null,
  checksum: null,
};
export async function fixture(
  page: Page,
  longNames = false,
  apiOrigin = "http://127.0.0.1:8000",
  displayPokemon: typeof pokemon & { is_egg?: boolean | null } = pokemon,
) {
  const pokemon = displayPokemon;
  const commands: {
    path: string;
    body: Record<string, unknown>;
    key: string | undefined;
  }[] = [];
  await page.route(`${apiOrigin}/**`, async (route) => {
    const request = route.request(),
      path = new URL(request.url()).pathname;
    const headers = {
      "Access-Control-Allow-Origin":
        request.headers()["origin"] || "http://127.0.0.1:5173",
      "Access-Control-Allow-Headers":
        "authorization,content-type,idempotency-key",
      "Access-Control-Allow-Methods": "GET,POST,PUT,OPTIONS",
    };
    if (request.method() === "OPTIONS")
      return route.fulfill({ status: 204, headers });
    let result: unknown;
    if (path === "/v1/auth/account-capabilities") result = { enabled: false };
    else if (path.endsWith("/pin-login"))
      result = {
        trainer_id: tid,
        auth_user_id: "user",
        session: {
          user_id: "user",
          access_token: "test-token",
          refresh_token: "test-refresh",
        },
      };
    else if (path === "/v1/me")
      result = {
        trainer_id: tid,
        display_name: "Antonio",
        is_admin: true,
        globally_enabled: true,
      };
    else if (request.method() !== "GET") {
      commands.push({
        path,
        body: request.postDataJSON(),
        key: request.headers()["idempotency-key"],
      });
      result = { operation_id: "receipt", replayed: false };
    } else if (path.endsWith("/incidents"))
      // Phase 28 incident center (also feeds the local design preview).
      result = {
        season_id: sid,
        season_status: "active",
        wallets: players.map(({ trainer_id, display_name }, i) => ({
          trainer_id,
          display_name,
          status: "active",
          balance: 40 - i * 7,
        })),
        purchases: [
          {
            id: "70000000-0000-4000-8000-000000000001",
            trainer_id: players[1].trainer_id,
            display_name: players[1].display_name,
            item_name: "Escudo Pokémon",
            item_code: "blindar_pokemon",
            total_price: 30,
            status: "pending",
            acquisition_type: "paid",
            purchased_at: "2026-10-20T10:00:00Z",
            linked_operation: false,
            cancellable: true,
            refundable: false,
          },
          {
            id: "70000000-0000-4000-8000-000000000002",
            trainer_id: players[2].trainer_id,
            display_name: players[2].display_name,
            item_name: "Baya Zidra",
            item_code: "baya_zidra",
            total_price: 4,
            status: "used",
            acquisition_type: "paid",
            purchased_at: "2026-10-18T10:00:00Z",
            linked_operation: false,
            cancellable: false,
            refundable: true,
          },
        ],
        robberies: [],
        history: [],
      };
    else if (path === "/v1/read/seasons")
      result = { items: [overview.season], next_offset: null };
    else if (path === "/v1/read/trainers")
      result = players.map((p) => ({
        id: p.trainer_id,
        display_name: p.display_name,
      }));
    else if (path.endsWith("/scouting")) {
      const selected =
        new URL(request.url()).searchParams.get("trainer_id") || tid;
      const { species, nickname, level, types, item, moves, is_egg } = pokemon;
      result = {
        season: overview.season,
        day: overview.days[0],
        trainers: players.map(({ trainer_id, display_name, status }) => ({
          trainer_id,
          display_name,
          status,
        })),
        trainer_id: selected,
        team:
          selected === "t4"
            ? null
            : Array.from({ length: 6 }, () => ({
                species,
                is_egg,
                nickname,
                level,
                types,
                item,
                moves: moves.map(({ name }) => ({ name })),
              })),
      };
    } else if (path.endsWith("/team-preview")) {
      const params = new URL(request.url()).searchParams;
      const mode = params.get("mode") || "spectator";
      const first = params.get("trainer_id") || tid;
      const second =
        params.get("second_trainer_id") ||
        players.find((p) => p.trainer_id !== first)!.trainer_id;
      const { ability, nature, ivs, evs, ...publicPokemon } = pokemon;
      const roster = players.map((p) => ({
        trainer_id: p.trainer_id,
        display_name: p.display_name,
        status: p.status,
      }));
      result = {
        season: overview.season,
        day: overview.days[0],
        mode,
        trainers: roster,
        teams: (mode === "spectator" ? [first, second] : [first]).map((id) => ({
          trainer_id: id,
          visibility: mode === "battle" && id === tid ? "self" : "public",
          // 079: without a lock, a provisional party or an explicit reason.
          provisional: null,
          unavailable_reason: id === "t4" ? "no_synced_save" : null,
          lock:
            id === "t4"
              ? null
              : {
                  locked_at: "2026-10-07T10:00:00Z",
                  is_late: false,
                  team: Array.from({ length: 6 }, () =>
                    mode === "battle" && id === tid ? pokemon : publicPokemon,
                  ),
                },
        })),
      };
    } else if (path.endsWith("/overview")) result = overview;
    else if (path.endsWith("/progress")) result = { state: "unknown" };
    else if (path.endsWith("/wipe-revivals"))
      result = {
        season_id: sid,
        revived_after_wipe: 0,
        revision: 0,
        editable: true,
        blocking_reason: null,
        replayed: false,
      };
    else if (path.endsWith("/league"))
      result = {
        season: overview.season,
        days: overview.days,
        rows: players.map((p, i) => ({
          season_player_id: p.id,
          trainer_id: p.trainer_id,
          display_name: p.display_name,
          status: p.status,
          total_points: overview.points[i].sanctioned_points,
          points_source_matchday_id: "old-day",
          coin_balance: String(128 - i),
          dead_count: null,
          dead_count_source: "unknown",
          dead_count_observed_at: null,
        })),
      };
    else if (path.endsWith("/collection")) {
      const { ability, nature, ivs, evs, ...publicPokemon } = pokemon;
      const shieldedRevived = {
          ...publicPokemon,
          status_flags: ["blindado", "revivido"],
        },
        robbed = { ...publicPokemon, status_flags: ["robado"] };
      result = {
        status: "ready",
        revived_after_wipe: 2,
        pokemon: [
          ...Array.from({ length: 6 }, (_, i) => ({
            location: `Equipo · ${i + 1}`,
            pokemon: i === 0 ? shieldedRevived : publicPokemon,
          })),
          {
            location: "Caja 1 · 1",
            pokemon: { ...robbed, nickname: "Reserva" },
          },
          {
            location: "Caja 8 · 1",
            pokemon: { ...shieldedRevived, nickname: "Recuerdo" },
          },
        ],
      };
    } else if (path.endsWith("/pc"))
      result = {
        save: {
          id: "save",
          parser_status: "parsed",
          parser_version: "fixture",
          uploaded_at: "2026-09-28T12:00:00Z",
        },
        status: "ready",
        pokemon: Array.from({ length: 12 }, (_, i) => ({
          location: i < 6 ? `Equipo · ${i + 1}` : `Caja 1 · ${i - 5}`,
          pokemon,
        })),
      };
    else if (path.endsWith("/inventory"))
      result = {
        // Same virtual items the API returns for every trainer since 26C.
        unlimited_items: [
          {
            code: "rare_candy",
            item_id: 50,
            name: "Rare Candy",
            label: "Caramelo Raro",
            description:
              "Sube un nivel a un Pokémon. Gratis e ilimitado: añádelos a tu partida desde PokeApp Launcher.",
            availability: "unlimited",
          },
          {
            code: "heart_scale",
            item_id: 93,
            name: "Heart Scale",
            label: "Escama Corazón",
            description:
              "Permite recordar movimientos. Gratis e ilimitada: añádelas a tu partida desde PokeApp Launcher.",
            availability: "unlimited",
          },
        ],
        purchases: [
          {
            id: "owned-purchase",
            shop_item_id: "item",
            item_name: "Escudo Pokémon",
            item_code: "blindar_pokemon",
            acquisition_type: "paid",
            status: "pending",
            total_price: 30,
            purchased_at: "2026-09-28T12:00:00Z",
          },
        ],
        targets: [
          {
            pokemon_entity_id: "confirmed-entity",
            trainer_id: tid,
            location: "Equipo · 1",
            visibility: "own",
            can_shield: true,
            pokemon,
          },
        ],
      };
    else if (path.endsWith("/trials/trial"))
      result = {
        id: "trial",
        season_id: sid,
        case_number: 1,
        revision: 2,
        title: "Revisión de resultado",
        description: "Decisión acordada en Discord.",
        status: "open",
        verdict: null,
        is_public: true,
        created_at: "2026-09-28T12:00:00Z",
        updated_at: "2026-09-28T12:00:00Z",
        resolved_at: null,
        sanctions: [],
        detail: {
          evidence: "Referencia del acuerdo",
          history: [
            {
              id: "history",
              revision: 1,
              operation: "create",
              actor_trainer_id: tid,
              created_at: "2026-09-28T12:00:00Z",
              previous_decision_id: null,
              details: {
                title: "Revisión de resultado",
                description: "Propuesta",
                is_public: true,
                evidence: "",
              },
              verdict: null,
              decision_summary: "",
              reason: "",
              sanctions: [],
            },
          ],
        },
      };
    else if (path.endsWith("/shop"))
      result = {
        balance: "128",
        season_status: "active",
        items: [
          {
            id: "item",
            code: "blindar_pokemon",
            name: "Escudo Pokémon",
            category: "comodines",
            description: "Protege a un miembro de tu equipo.",
            base_price: 30,
          },
          {
            id: "item2",
            code: "revivir_pokemon",
            name: "Revivir",
            category: "comodines",
            description: "Una nueva oportunidad para seguir luchando.",
            base_price: 45,
          },
          {
            id: "item3",
            code: "robar_pokemon",
            name: "Robo Pokémon",
            category: "comodines",
            description: "Un movimiento inesperado puede cambiar la partida.",
            base_price: 60,
          },
        ],
        promotions: [],
      };
    else if (path.endsWith("/cups")) result = [cup];
    else if (path.endsWith("/cups/" + cid)) result = cup;
    else if (path === "/v1/read/hall")
      result = {
        items: [
          {
            id: "hall",
            season_id: sid,
            competition_type: "cup",
            champion_trainer_id: null,
            finalist_trainer_id: null,
            finalized_at: "2026-09-27T12:00:00Z",
            cup_id: cid,
            cup_certificate_id: "cert",
            champion_side_id: side,
            finalist_side_id: "other-side",
            cup_sides: cup.sides,
            cup_checksum: "fixture-checksum",
          },
        ],
        next_offset: null,
      };
    else if (path.endsWith("/trials"))
      result = {
        season_id: sid,
        cases: [
          {
            id: "trial",
            season_id: sid,
            case_number: 1,
            revision: 2,
            title: "Revisión de resultado",
            description:
              "Acuerdo pendiente de registrar tras la revisión en Discord.",
            status: "open",
            verdict: null,
            is_public: true,
            created_at: "2026-09-28T12:00:00Z",
            updated_at: "2026-09-28T12:00:00Z",
            resolved_at: null,
            sanctions: [],
            detail: null,
          },
        ],
      };
    else if (path.endsWith("/rules"))
      result = {
        season_id: sid,
        revision: 0,
        config_revision: 2,
        badge_reward_coins: 4,
        game_completion_reward_coins: 12,
        effective_at: null,
        editable: true,
      };
    else if (path.endsWith("/setup"))
      result = {
        season: { ...overview.season, started_at: "2026-09-25" },
        setup_revision: 7,
        roster_revision: 3,
        config_revision: 2,
        current_matchday_id: day,
        participants: players.map((p) => ({
          ...p,
          seed_order: 1,
          stats_ready: true,
        })),
        config_versions: [
          {
            id: "config",
            name: "Base",
            version_number: 1,
            effective_from_matchday: 1,
            total_matchdays: 8,
            division_sizes: { A: 2, B: 2 },
            movement_count: 1,
            scoring: { "1": 10, "2": 8, "3": 6, "4": 4 },
            coin_rewards: { "1": 8, "2": 6, "3": 4, "4": 2 },
            rules: { team_lock_required: true, last_b_gets_steal: false },
            roster_revision: 3,
            used: false,
            is_current: true,
          },
        ],
        divisions: [],
        memberships: [],
        first_matchday: null,
        readiness: { checks: {}, blocking_reasons: [], can_activate: false },
      };
    // 079: the opening control and the own death history.
    else if (path.endsWith("/league/readiness"))
      result = {
        season_id: sid,
        state: "open",
        structure: "all_vs_all",
        matchday: { id: day, number: 4, status: "open", revision: 2 },
        next_number: 4,
        can_prepare: false,
        can_open: false,
        can_operate: true,
        reasons: [],
        participants: [],
      };
    else if (path.endsWith("/death-history"))
      result = {
        season_id: sid,
        season_player_id: pid,
        trainer_id: tid,
        revision: 2,
        known: true,
        blocking_reason: null,
        actual_deaths: 1,
        wipe_deaths: 0,
        segment_deaths: 0,
        dead_box_number: 8,
        source_sha256: "a".repeat(64),
        confirmed_at: "2026-10-20T10:00:00Z",
        current_matchday_id: day,
        can_confirm: false,
        confirm_blocker: "death_history_confirmed",
        proposed: null,
        replayed: false,
      };
    else if (path.endsWith("/matchdays/" + day))
      result = {
        season_id: sid,
        matchday_id: day,
        current_matchday_id: day,
        state: "open",
        revision: 2,
        results_revision: 3,
        snapshot_revision: 0,
        matches: overview.matches,
      };
    else
      return route.fulfill({
        status: 404,
        headers,
        json: { detail: { code: "FIXTURE_NOT_FOUND" } },
      });
    if (longNames) {
      result = JSON.parse(
        JSON.stringify(result, (key, value) =>
          (key === "display_name" || key === "name") &&
          typeof value === "string"
            ? value.replaceAll(" ", "_") + "_" + "abcdefghijklmnop".repeat(4)
            : value,
        ),
      );
    }
    await route.fulfill({ status: 200, headers, json: result });
  });
  return commands;
}
export async function login(page: Page) {
  await page.goto("/");
  await page.getByLabel("Entrenador", { exact: true }).fill("Antonio");
  await page.getByLabel("PIN", { exact: true }).fill("1234");
  await page.getByRole("button", { name: "Entrar a PokeApp" }).click();
  await expect(
    page.getByRole("heading", { name: "A por la siguiente, Antonio." }),
  ).toBeVisible();
}
export async function navigate(page: Page, label: string) {
  const menu = page.getByRole("button", { name: "Abrir navegación" });
  if (await menu.isVisible()) await menu.click();
  await page
    .getByRole("navigation", { name: "Principal" })
    .getByRole("link", { name: label, exact: true })
    .click();
}
