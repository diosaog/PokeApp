// Economía › Ruleta in a real browser, against synthetic HTTP fixtures only.
// The fixture server plays the database: it owns credits and draws a fixed,
// scripted reward. No production request or write is ever made.
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { expect, test, type Page, type Route } from "@playwright/test";
import { fixture, login, navigate, sid, tid } from "./fixtures";

type Tier = "common" | "rare" | "epic" | "legendary";
const rows: [string, string, Tier, string | null, number, number][] = [
  ["common.coins", "Saco de 2 monedas", "common", null, 3500, 3500],
  [
    "common.berry-voucher",
    "Vale Bayas",
    "common",
    "/visuals/v1/items/158.png",
    1500,
    1500,
  ],
  ["rare.coins", "Saco de 4 monedas", "rare", null, 650, 650],
  [
    "rare.gem-voucher",
    "Vale Gema Elemental",
    "rare",
    "/visuals/v1/items/548.png",
    600,
    600,
  ],
  [
    "rare.white-herb",
    "Hierba Blanca",
    "rare",
    "/visuals/v1/items/214.png",
    500,
    500,
  ],
  ["rare.wide-lens", "Lupa", "rare", "/visuals/v1/items/265.png", 400, 400],
  [
    "rare.scope-lens",
    "Periscopio",
    "rare",
    "/visuals/v1/items/232.png",
    300,
    300,
  ],
  [
    "rare.type-booster-voucher",
    "Vale Potenciador de Tipo",
    "rare",
    "/visuals/v1/items/251.png",
    650,
    650,
  ],
  [
    "rare.eject-button",
    "Botón Escape",
    "rare",
    "/visuals/v1/items/547.png",
    200,
    200,
  ],
  [
    "rare.red-card",
    "Tarjeta Roja",
    "rare",
    "/visuals/v1/items/542.png",
    200,
    200,
  ],
  ["epic.coins", "Saco de 6 monedas", "epic", null, 360, 392.73],
  [
    "epic.focus-sash",
    "Banda Focus",
    "epic",
    "/visuals/v1/items/275.png",
    150,
    163.64,
  ],
  [
    "epic.air-balloon",
    "Globo Helio",
    "epic",
    "/visuals/v1/items/541.png",
    100,
    109.09,
  ],
  [
    "epic.toxic-orb",
    "Toxisfera",
    "epic",
    "/visuals/v1/items/272.png",
    60,
    65.45,
  ],
  [
    "epic.flame-orb",
    "Llamasfera",
    "epic",
    "/visuals/v1/items/273.png",
    60,
    65.45,
  ],
  [
    "epic.egg",
    "Huevo misterioso",
    "epic",
    "/visuals/v1/pokemon/egg.png",
    150,
    163.64,
  ],
  [
    "epic.fossil-voucher",
    "Vale Fósil",
    "epic",
    "/visuals/v1/shop/fosil.png",
    100,
    109.09,
  ],
  ["epic.extra-spins", "Vale de 2 tiradas extra", "epic", null, 100, 0],
  [
    "epic.extra-capture",
    "Captura Extra",
    "epic",
    "/visuals/v1/shop/captura-extra.png",
    120,
    130.91,
  ],
  ["legendary.coins", "Saco de 8 monedas", "legendary", null, 60, 60],
  [
    "legendary.leftovers",
    "Restos",
    "legendary",
    "/visuals/v1/items/234.png",
    40,
    40,
  ],
  [
    "legendary.life-orb",
    "Vidasfera",
    "legendary",
    "/visuals/v1/items/270.png",
    20,
    20,
  ],
  [
    "legendary.ability-capsule",
    "Cápsula Habilidad",
    "legendary",
    "/visuals/v1/items/645.png",
    40,
    40,
  ],
  [
    "legendary.mint",
    "Menta de Naturaleza",
    "legendary",
    "/visuals/v1/shop/menta.svg",
    30,
    30,
  ],
  [
    "legendary.silver-cap",
    "Chapa Plateada",
    "legendary",
    "/visuals/v1/shop/bottle-cap.png",
    20,
    20,
  ],
  [
    "legendary.choice-scarf",
    "Pañuelo Elegido",
    "legendary",
    "/visuals/v1/items/287.png",
    30,
    30,
  ],
  [
    "legendary.choice-specs",
    "Gafas Elegidas",
    "legendary",
    "/visuals/v1/items/297.png",
    30,
    30,
  ],
  [
    "legendary.choice-band",
    "Cinta Elegida",
    "legendary",
    "/visuals/v1/items/220.png",
    30,
    30,
  ],
];
const catalog = rows.map(([id, name, tier, icon, base, bonus]) => ({
  id,
  name,
  tier,
  ...(icon ? { icon } : {}),
  base_probability_bp: base,
  bonus_probability_bp: bonus,
}));
const reward = (id: string) => {
  const {
    base_probability_bp: _b,
    bonus_probability_bp: _p,
    ...value
  } = catalog.find((r) => r.id === id)!;
  return value;
};
const configuration = "7c1f3a52-96d4-4b8e-a0f5-2d6e8b9c4a17";
const uuid = (n: number) =>
  `30000000-0000-4000-8000-${String(n).padStart(12, "0")}`;

function cors(route: Route) {
  return {
    "Access-Control-Allow-Origin":
      route.request().headers().origin || "http://127.0.0.1:5173",
    "Access-Control-Allow-Headers":
      "authorization,content-type,idempotency-key",
    "Access-Control-Allow-Methods": "GET,POST,PUT,OPTIONS",
  };
}
async function reply(route: Route, value: unknown, status = 200) {
  if (route.request().method() === "OPTIONS")
    return route.fulfill({ status: 204, headers: cors(route) });
  await route.fulfill({ status, headers: cors(route), json: value });
}

async function roulette(page: Page, script: string[]) {
  const server = {
    credits: 3,
    draws: [] as Record<string, unknown>[],
    keys: new Map<string, Record<string, unknown>>(),
  };
  // Another trainer's earlier prize: the League's Historial shows it too.
  const rival = {
    spin_id: uuid(900),
    trainer_id: "rival-trainer",
    display_name: "Lucía",
    credit_kind: "periodic",
    created_at: "2026-12-01T19:30:00Z",
    reward: reward("rare.wide-lens"),
  };
  const state = () => ({
    enabled: true,
    can_draw: true,
    available_credits: server.credits,
    available_credits_by_kind: {
      periodic: Math.max(0, server.credits - 1),
      matchday: Math.min(1, server.credits),
      bonus: 0,
    },
    next_credit_kind: server.credits ? "matchday" : null,
    next_credit_at: "2026-12-04T22:00:00Z",
    server_time: "2026-12-02T10:00:00Z",
    configuration_id: configuration,
    catalog,
    last_draw: server.draws[0] ?? null,
  });
  await page.route(`**/v1/seasons/${sid}/roulette`, (route) =>
    reply(route, state()),
  );
  await page.route(`**/v1/seasons/${sid}/roulette/history`, (route) =>
    reply(route, { items: server.draws }),
  );
  await page.route(`**/v1/seasons/${sid}/roulette/feed`, (route) =>
    reply(route, {
      items: [
        ...server.draws.map((draw) => ({
          spin_id: draw.spin_id,
          trainer_id: tid,
          display_name: "Antonio",
          credit_kind: draw.credit_kind,
          created_at: draw.created_at,
          reward: draw.reward,
        })),
        rival,
      ],
    }),
  );
  await page.route(`**/v1/seasons/${sid}/roulette/operations/*`, (route) =>
    reply(route, {
      receipt: server.keys.get(route.request().url().split("/").pop()!) ?? null,
    }),
  );
  await page.route(`**/v1/seasons/${sid}/roulette/draw`, async (route) => {
    if (route.request().method() === "OPTIONS") return reply(route, null);
    const key = route.request().headers()["idempotency-key"];
    expect(route.request().postData()).toBe("{}");
    const known = server.keys.get(key);
    if (known) return reply(route, known);
    if (!server.credits)
      return reply(
        route,
        { detail: { code: "ROULETTE_NO_CREDITS", message: "Sin giros" } },
        409,
      );
    const id = script[server.draws.length];
    const n = server.draws.length + 1;
    const receipt = {
      spin_id: uuid(n),
      season_id: sid,
      configuration_id: configuration,
      credit_id: uuid(100 + n),
      credit_kind: "matchday",
      created_at: `2026-12-02T10:0${n}:00Z`,
      reward: reward(id),
      delivery_status: id.endsWith(".coins") ? "delivered" : "pending",
      purchase_id:
        id.endsWith(".coins") || id === "epic.egg" ? null : uuid(200 + n),
      egg_reward_id: id === "epic.egg" ? uuid(300 + n) : null,
      bonus_credits: 0,
      coin_amount: id.endsWith(".coins")
        ? Number(/\d+/.exec(reward(id).name)![0])
        : 0,
    };
    server.credits -= 1;
    server.draws.unshift(receipt);
    server.keys.set(key, receipt);
    await new Promise((resolve) => setTimeout(resolve, 150));
    await reply(route, receipt);
  });
  return server;
}

async function shot(page: Page, name: string) {
  const directory = process.env.ROULETTE_SHOTS;
  if (!directory) return;
  await mkdir(directory, { recursive: true });
  await page.screenshot({
    path: path.join(directory, `${name}.png`),
    fullPage: name.endsWith("full"),
  });
}

for (const width of [1440, 390]) {
  test(`Economía › Ruleta spins, celebrates and records the prize at ${width}px`, async ({
    page,
  }) => {
    test.setTimeout(60_000);
    await page.setViewportSize({ width, height: 1000 });
    await fixture(page);
    const server = await roulette(page, ["legendary.leftovers", "epic.egg"]);
    await login(page);
    await navigate(page, "Ruleta");
    await expect(page).toHaveURL(/\/ruleta$/);
    await expect(
      page.getByRole("heading", { name: "Ruleta de la Liga" }),
    ).toBeVisible();
    const bank = page.getByLabel("Tus giros");
    await expect(bank).toContainText("3giros");
    const feed = page.getByRole("region", { name: "Historial" });
    await expect(feed).toContainText("Lucía");
    await expect(feed).toContainText("Lupa");
    await expect(feed).toContainText("1 premio");
    await expect(page.getByLabel("Tiempo hasta el próximo giro")).toHaveText(
      /\d\d:\d\d:\d\d/,
    );
    await shot(page, `ruleta-${width}-inicio-full`);

    await page
      .getByRole("button", { name: "Girar la ruleta · 3 giros", exact: true })
      .click();
    await expect(page.locator(".weekly-roulette")).toHaveAttribute(
      "data-phase",
      "spinning",
    );
    // Nothing below the reel gives the prize away while it spins.
    await expect(feed).not.toContainText("Restos");
    await page.waitForTimeout(2000);
    await shot(page, `ruleta-${width}-girando`);
    await expect(page.locator(".weekly-roulette")).toHaveAttribute(
      "data-phase",
      "revealed",
      { timeout: 10_000 },
    );
    await expect(page.locator(".weekly-roulette-burst")).toContainText(
      "¡LEGENDARIO!",
    );
    await page.waitForTimeout(900);
    await shot(page, `ruleta-${width}-legendario`);
    await expect(page.getByRole("heading", { name: "Restos" })).toBeVisible();
    await expect(bank).toContainText("2giros");
    const history = page.getByRole("region", { name: "Tus últimos giros" });
    await expect(history).toContainText("Restos");
    await expect(history.getByRole("link", { name: "Recoger" })).toBeVisible();
    await expect(feed).toContainText("Antonio (tú)");
    await expect(feed).toContainText("Restos");
    await expect(feed).toContainText("2 premios");
    await expect(feed.getByRole("link")).toHaveCount(0);

    // The celebration steps aside, then a second spin can start at once.
    await page
      .getByRole("button", { name: "Girar otra vez · 2 giros", exact: true })
      .click();
    await page
      .getByRole("button", { name: "Omitir animación", exact: true })
      .click();
    await expect(page.locator(".weekly-roulette-burst")).toContainText(
      "¡ÉPICO!",
    );
    await expect(
      page.getByRole("heading", { name: "Huevo misterioso" }),
    ).toBeVisible();
    await expect(page.locator(".weekly-roulette-result")).toContainText(
      "Llega solo a tu Caja 6 con el juego cerrado",
    );
    await expect(history).toContainText(
      "Llega a la Caja 6 con el juego cerrado",
    );
    expect(server.draws).toHaveLength(2);
    await expect(feed).toContainText("3 premios");
    // Side by side on a wide screen (yours smaller, on the left), stacked on a
    // phone; each list scrolls inside its own box.
    const mine = await history.boundingBox();
    const league = await feed.boundingBox();
    if (width > 900) {
      expect(mine!.x + mine!.width).toBeLessThanOrEqual(league!.x);
      expect(mine!.width).toBeLessThan(league!.width);
    } else {
      expect(mine!.y + mine!.height).toBeLessThanOrEqual(league!.y);
    }
    for (const list of [history.getByRole("list"), feed.getByRole("list")])
      await expect(list).toHaveCSS("overflow-y", "auto");
    await page.waitForTimeout(900);
    await shot(page, `ruleta-${width}-final-full`);

    // Overflow guard: the page never scrolls sideways on a phone.
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
}
