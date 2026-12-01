// Browser integration against synthetic HTTP fixtures. No production writes.
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { expect, test, type Page, type Route } from "@playwright/test";
import {
  day,
  fixture,
  login,
  navigate,
  overview,
  pid,
  pokemon,
  sid,
  tid,
} from "./fixtures";

const id = (number: number) =>
  `20000000-0000-4000-8000-${String(number).padStart(12, "0")}`;
const firstDay = id(20),
  cancelledDay = id(21),
  futureDay = id(22);
const people = ["Anto", "Iker", "Aaron", "Samu", "STeelAG", "ByVisan02"].map(
  (name, i) => ({
    id: i === 0 ? pid : id(i),
    trainer_id: i === 0 ? tid : id(i + 100),
    display_name: name,
    status: i === 5 ? "retired" : "active",
    badges_count: 5,
    progress: { state: "unknown" },
  }),
);
const match = (
  number: number,
  when: string,
  a: number,
  b: number,
  winner: number | null,
  status = "completed",
) => ({
  id: id(number),
  matchday_id: when,
  division_id: "division",
  player_a_id: people[a].id,
  player_b_id: people[b].id,
  winner_id: winner === null ? null : people[winner].id,
  status,
});
const matches = [
  match(30, firstDay, 0, 1, 0),
  match(31, firstDay, 0, 2, 2),
  match(32, firstDay, 0, 3, 0),
  match(33, day, 0, 1, 1),
  match(34, day, 0, 4, null, "scheduled"),
  match(35, day, 0, 5, 0, "void"),
  match(36, cancelledDay, 0, 4, 0),
  match(37, futureDay, 0, 5, 0),
];
const season = {
  ...overview.season,
  name: "ChampionsLocke",
  current_matchday_id: day,
};
const days = [
  { id: firstDay, number: 1, status: "closed" },
  { id: day, number: 2, status: "open" },
  { id: cancelledDay, number: 3, status: "cancelled" },
  { id: futureDay, number: 4, status: "scheduled" },
];
const league = {
  ...overview,
  season,
  days,
  players: people,
  matches,
  points: [],
  memberships: [],
  locks: [],
  snapshots: [
    {
      matchday_id: firstDay,
      revision: 1,
      closed_at: "2026-11-30T12:00:00Z",
      standings: people.map((p, i) => ({
        season_player_id: p.id,
        division: "A",
        position: i + 1,
        division_position: i + 1,
        points_awarded: 6 - i,
        score: String(6 - i),
        wins: i === 0 ? 2 : 0,
        losses: i === 0 ? 1 : 0,
        actual_segment_deaths: i,
        point_penalties: "0",
        net_points: String(6 - i),
        placement_rewards: [],
      })),
    },
  ],
};
const standings = {
  season,
  days,
  rows: people.map((p, i) => ({
    season_player_id: p.id,
    trainer_id: p.trainer_id,
    display_name: p.display_name,
    status: p.status,
    total_points: String(5 - i),
    points_source_matchday_id: firstDay,
    coin_balance: "12",
    dead_count: i,
    dead_count_source: "observed_current_save",
    dead_count_observed_at: "2026-12-01T00:00:00Z",
  })),
};
const log =
  "|init|battle\n|gen|6\n|player|p1|Anto|1\n|player|p2|Iker|2\n|gametype|singles\n|tier|[Gen 6] Custom Game\n|start\n|turn|1\n|win|Anto\n";
const downloaded = `<!doctype html><html><head><title>Anto vs Iker</title></head><body><script type="text/plain" class="battle-log-data">${log}</script><script src="https://play.pokemonshowdown.com/js/replay-embed.js"></script></body></html>`;
const shots = path.resolve(
  "..",
  "data",
  "validation",
  "rivals-replays-cap-2026-12-01",
);

function headers(route: Route) {
  return {
    "Access-Control-Allow-Origin":
      route.request().headers().origin || "http://127.0.0.1:5173",
    "Access-Control-Allow-Headers":
      "authorization,content-type,idempotency-key",
    "Access-Control-Allow-Methods": "GET,POST,PUT,OPTIONS",
  };
}
async function json(route: Route, value: unknown) {
  await route.fulfill({
    status: route.request().method() === "OPTIONS" ? 204 : 200,
    headers: headers(route),
    ...(route.request().method() === "OPTIONS" ? {} : { json: value }),
  });
}
async function setup(page: Page) {
  const commands = await fixture(page);
  await page.route(/\/v1\/read\/seasons(?:\?.*)?$/, (route) =>
    json(route, { items: [season], next_offset: null }),
  );
  await page.route("**/v1/read/seasons/*/overview", (route) =>
    json(route, league),
  );
  await page.route("**/v1/read/seasons/*/league", (route) =>
    json(route, standings),
  );
  await page.route("**/v1/seasons/*/matchdays/*", (route) =>
    json(route, {
      season_id: sid,
      matchday_id: day,
      current_matchday_id: day,
      state: "open",
      revision: 2,
      results_revision: 3,
      snapshot_revision: 0,
      matches: matches.filter((m) => m.matchday_id === day),
    }),
  );
  const stored: {
    id: string;
    match_id: string;
    filename: string;
    player_a: string;
    player_b: string;
    winner: string;
    uploaded_at: string;
    revision: number;
    watch_url: string;
    can_edit: boolean;
  }[] = [];
  const uploads: { body: Record<string, unknown>; key: string | undefined }[] =
    [];
  await page.route("**/v1/read/seasons/*/replays", (route) =>
    json(route, { season_id: sid, items: stored }),
  );
  await page.route("**/v1/seasons/*/matches/*/replay**", async (route) => {
    if (route.request().method() === "OPTIONS") return json(route, {});
    if (route.request().url().endsWith("/preview"))
      return json(route, {
        player_a: "Anto",
        player_b: "Iker",
        winner: "Anto",
        turns: 1,
      });
    const body = route.request().postDataJSON();
    uploads.push({ body, key: route.request().headers()["idempotency-key"] });
    const revision = stored.length ? stored[0].revision + 1 : 1;
    const replay = {
      id: id(50),
      match_id: matches[0].id,
      filename: String(body.filename),
      player_a: "Anto",
      player_b: "Iker",
      winner: "Anto",
      uploaded_at: "2026-12-01T00:00:00Z",
      revision,
      watch_url: `/v1/replays/synthetic-token-${revision}/watch`,
      can_edit: true,
    };
    stored.splice(0, stored.length, replay);
    await json(route, replay);
  });
  await page.context().route("**/v1/replays/*/watch", (route) =>
    route.fulfill({
      contentType: "text/html; charset=utf-8",
      body: "<!doctype html><title>Synthetic replay viewer</title><h1>Anto vs Iker — replay de prueba</h1>",
    }),
  );
  const resultWrites: string[] = [];
  page.on("request", (request) => {
    if (
      !["GET", "OPTIONS"].includes(request.method()) &&
      new URL(request.url()).pathname.endsWith("/results")
    )
      resultWrites.push(request.url());
  });
  return { commands, uploads, resultWrites };
}

async function noOverflow(page: Page) {
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 1,
    ),
  ).toBe(true);
}
async function screenshot(page: Page, name: string, fullPage = true) {
  await mkdir(shots, { recursive: true });
  await page.screenshot({
    path: path.join(shots, name),
    fullPage,
    animations: "disabled",
  });
}

for (const width of [1440, 390]) {
  test(`Rivales: own balance, every trainer, provisional and encounter history at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 1000 });
    const { resultWrites } = await setup(page);
    await login(page);
    await navigate(page, "Liga");
    await page.getByRole("button", { name: "RIVALES", exact: true }).click();
    await expect(
      page.getByRole("heading", { name: "Rivales", exact: true }),
    ).toBeVisible();
    await expect(
      page.getByRole("combobox", { name: "Entrenador", exact: true }),
    ).toHaveValue(pid);
    await expect(
      page.getByLabel("Balance de Anto", { exact: true }).locator("strong"),
    ).toHaveText(["Anto", "4", "2", "2"]);
    await expect(page.locator(".league-rival-card")).toHaveCount(5);
    await expect(
      page.getByRole("button", {
        name: "Anto contra Iker: 1 victorias, 1 derrotas",
        exact: true,
      }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", {
        name: "Anto contra Aaron: 0 victorias, 1 derrotas",
        exact: true,
      }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", {
        name: "Anto contra Samu: 1 victorias, 0 derrotas",
        exact: true,
      }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", {
        name: "Anto contra STeelAG: 0 victorias, 0 derrotas",
        exact: true,
      }),
    ).toContainText("Sin enfrentamientos");
    await expect(
      page.getByRole("button", {
        name: "Anto contra ByVisan02: 0 victorias, 0 derrotas",
        exact: true,
      }),
    ).toContainText("Retirado");
    await expect(
      page.getByText(/Incluye resultados registrados de la jornada abierta/),
    ).toBeVisible();
    await noOverflow(page);
    await screenshot(page, `rivales-${width}.png`);

    await page
      .getByRole("button", {
        name: "Anto contra Iker: 1 victorias, 1 derrotas",
        exact: true,
      })
      .click();
    const encounters = page.getByRole("dialog", {
      name: "Anto contra Iker",
      exact: true,
    });
    await expect(
      encounters.getByRole("article", {
        name: "Combate: Anto contra Iker",
        exact: true,
      }),
    ).toHaveCount(2);
    await noOverflow(page);
    await screenshot(page, `rivales-encuentros-${width}.png`, false);
    await encounters
      .getByRole("button", { name: "Cerrar", exact: true })
      .click();
    await page
      .getByRole("combobox", { name: "Entrenador", exact: true })
      .selectOption(people[1].id);
    await expect(
      page.getByRole("button", {
        name: "Iker contra Anto: 1 victorias, 1 derrotas",
        exact: true,
      }),
    ).toBeVisible();
    await expect(
      page.getByLabel("Balance de Iker", { exact: true }).locator("strong"),
    ).toHaveText(["Iker", "2", "1", "1"]);
    expect(resultWrites).toEqual([]);
  });

  test(`Replay: upload closed J1, open external viewer and replace at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 1000 });
    const { uploads, resultWrites } = await setup(page);
    await login(page);
    await navigate(page, "Liga");
    await page.getByRole("button", { name: "J1", exact: true }).click();
    const card = page.getByRole("article", {
      name: "Combate: Anto contra Iker",
      exact: true,
    });
    await card
      .getByRole("button", {
        name: "Añadir replay: Anto contra Iker",
        exact: true,
      })
      .click();
    const editor = page.getByRole("dialog", {
      name: "Replay del combate",
      exact: true,
    });
    await editor
      .getByLabel("Archivo del replay de Pokémon Showdown")
      .setInputFiles({
        name: "Anto-vs-Iker.html",
        mimeType: "text/html",
        buffer: Buffer.from(downloaded),
      });
    const preview = editor.getByRole("region", {
      name: "Vista previa del archivo",
      exact: true,
    });
    await expect(preview).toContainText("Anto");
    await expect(preview).toContainText("Iker");
    await expect(preview).toContainText(
      "El resultado oficial se registra por separado.",
    );
    await noOverflow(page);
    await screenshot(page, `replay-subir-${width}.png`, false);
    await editor
      .getByRole("button", { name: "Guardar replay", exact: true })
      .click();
    await expect(editor).toHaveCount(0);
    expect(uploads).toHaveLength(1);
    expect(uploads[0].body).toMatchObject({
      filename: "Anto-vs-Iker.html",
      html: downloaded,
      expected_revision: 0,
    });
    expect(uploads[0].key).toMatch(
      /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i,
    );
    const link = card.getByRole("link", {
      name: "Ver replay: Anto contra Iker",
      exact: true,
    });
    await expect(link).toHaveAttribute("target", "_blank");
    await expect(link).toHaveAttribute("rel", "noopener noreferrer");
    const [popup] = await Promise.all([
      page.waitForEvent("popup"),
      link.click(),
    ]);
    await expect(
      popup.getByRole("heading", { name: "Anto vs Iker — replay de prueba" }),
    ).toBeVisible();
    await popup.close();

    await card
      .getByRole("button", {
        name: "Editar replay: Anto contra Iker",
        exact: true,
      })
      .click();
    const replacement = page.getByRole("dialog", {
      name: "Replay del combate",
      exact: true,
    });
    await expect(replacement).toContainText("Anto-vs-Iker.html");
    await replacement
      .getByLabel("Archivo del replay de Pokémon Showdown")
      .setInputFiles({
        name: "Anto-vs-Iker-corregido.html",
        mimeType: "text/html",
        buffer: Buffer.from(downloaded),
      });
    await expect(
      replacement.getByRole("region", {
        name: "Vista previa del archivo",
        exact: true,
      }),
    ).toBeVisible();
    await replacement
      .getByRole("button", { name: "Guardar cambio", exact: true })
      .click();
    await expect(replacement).toHaveCount(0);
    expect(uploads).toHaveLength(2);
    expect(uploads[1].body).toMatchObject({
      filename: "Anto-vs-Iker-corregido.html",
      expected_revision: 1,
    });
    expect(uploads[1].key).not.toBe(uploads[0].key);
    await expect(
      card.getByRole("link", {
        name: "Ver replay: Anto contra Iker",
        exact: true,
      }),
    ).toHaveAttribute("href", /synthetic-token-2\/watch$/);
    expect(resultWrites).toEqual([]);
    await noOverflow(page);
    await screenshot(page, `replay-guardado-${width}.png`);
  });

  test(`Paste: fallback dialog explains server cap 44 without changing displayed party at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 1000 });
    const { resultWrites } = await setup(page);
    const timestamp = "2026-12-01T00:00:00Z";
    const save = {
      id: id(70),
      parser_status: "parsed",
      parser_version: "fixture",
      uploaded_at: timestamp,
      game: "Y",
    };
    const personalSave = {
      ...save,
      id: id(71),
      uploaded_at: "2026-12-01T00:00:06Z",
    };
    const team = [46, 20, 44, 80, 100, 1].map((level, i) => ({
      location: `Equipo · ${i + 1}`,
      pokemon: { ...pokemon, level, gender: "M", form: 0, is_egg: false },
    }));
    await page.route("**/v1/read/seasons/*/pc", (route) =>
      json(route, {
        save,
        status: "ready",
        pokemon: team.map((slot) => ({
          ...slot,
          pokemon: { ...slot.pokemon, level: 30 },
        })),
      }),
    );
    await page.route("**/v1/me/pc", (route) =>
      json(route, { save: personalSave, status: "ready", pokemon: team }),
    );
    const text =
      team
        .map(
          () =>
            "Lucario (M) @ Life Orb\nAbility: Inner Focus\nLevel: 44\nEVs: 1 HP / 1 Atk / 1 Def / 1 SpA / 1 SpD / 1 Spe\nModest Nature\nIVs: 31 HP / 20 Atk / 25 Def / 31 SpA / 28 SpD / 30 Spe\n- Aura Sphere",
        )
        .join("\n\n") + "\n";
    const exports: string[] = [];
    await page.route(/\/v1\/me\/pc\/showdown\?.*$/, (route) => {
      exports.push(route.request().url());
      return json(route, {
        save_id: personalSave.id,
        uploaded_at: personalSave.uploaded_at,
        game: "Y",
        text,
        count: 6,
        warnings: [],
        matchday_number: 2,
        level_cap: 44,
      });
    });
    await page.addInitScript(() =>
      Object.defineProperty(navigator, "clipboard", {
        configurable: true,
        value: {
          writeText: async () => {
            throw new DOMException(
              "Synthetic clipboard refusal",
              "NotAllowedError",
            );
          },
        },
      }),
    );
    await login(page);
    await navigate(page, "Entrenadores");
    await page
      .locator(".trainer-card")
      .filter({ has: page.getByRole("heading", { name: "Anto", exact: true }) })
      .getByRole("link")
      .click();
    await page
      .getByRole("button", { name: "Generar Poképaste", exact: true })
      .click();
    const dialog = page.getByRole("dialog", {
      name: "Copia tu equipo",
      exact: true,
    });
    await expect(dialog.getByText("JORNADA 2 · NIVEL 44")).toBeVisible();
    await expect(
      dialog.getByText("Este ajuste solo afecta al texto del paste."),
    ).toBeVisible();
    await expect(
      dialog.getByRole("textbox", {
        name: "Equipo en formato Pokémon Showdown",
      }),
    ).toHaveValue(text);
    expect(text.match(/^Level: 44$/gm)).toHaveLength(6);
    expect(exports).toHaveLength(1);
    expect(new URL(exports[0]).searchParams.get("season_id")).toBe(sid);
    await noOverflow(page);
    await screenshot(page, `paste-cap-${width}.png`, false);
    await dialog.getByRole("button", { name: "Cerrar", exact: true }).click();
    await expect(page.locator(".party-panel")).toContainText("46");
    expect(team[0].pokemon.level).toBe(46);
    expect(resultWrites).toEqual([]);
  });
}
