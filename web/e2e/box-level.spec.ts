import { expect, test, type Page } from "@playwright/test";
import { fixture, login, navigate, overview, pokemon, tid } from "./fixtures";

// «Caja 4» (owner request 2026-12-14): the button lives in the top right
// corner of that box alone, asks the Launcher with no data and shows the
// answer beside it: no dialog, no toast, no page load.
const SHOTS = process.env.BOX_LEVEL_SHOTS;
const launcherAgent =
  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36 PokeAppLauncher/0.26.26";
const mon = (nickname: string, level: number) => ({
  ...pokemon,
  nickname,
  level,
});

async function ownBoxes(page: Page) {
  const bridge: string[] = [];
  await page.route("**/__launcher/**", (route) => {
    bridge.push(new URL(route.request().url()).pathname);
    return route.fulfill({ status: 204 });
  });
  await fixture(page);
  const pc = {
    status: "ready",
    save: {
      id: "40000000-0000-4000-8000-000000000001",
      trainer_id: tid,
      game: "Y",
      original_name: "main",
      uploaded_at: "2026-12-14T10:00:00Z",
      is_current: true,
      processing_status: "ready",
    },
    dead_box: 8,
    pokemon: [
      { location: "Equipo · 1", pokemon: mon("Zorrilla", 56) },
      ...Array.from({ length: 25 }, (_, i) => ({
        location: `Caja 1 · ${i + 1}`,
        pokemon: mon(`Uno ${i + 1}`, 30),
      })),
      ...Array.from({ length: 6 }, (_, i) => ({
        location: `Caja 4 · ${i + 1}`,
        pokemon: mon(`Cuatro ${i + 1}`, 24 + i),
      })),
    ],
  };
  await page.route(/\/v1\/(me|read\/seasons\/[^/]+)\/pc$/, (route) =>
    route.fulfill({ json: pc }),
  );
  await page.route(/\/v1\/read\/seasons\/[^/]+\/overview$/, (route) =>
    route.fulfill({
      json: {
        ...overview,
        days: [{ ...overview.days[0], number: 3, status: "open" }],
      },
    }),
  );
  await page.route("**/v1/read/active-saves", (route) =>
    route.fulfill({
      json: {
        items: [
          {
            trainer_id: tid,
            game: "Y",
            uploaded_at: "2026-12-14T10:00:00Z",
            progress: {
              state: "observed",
              game: "Y",
              // The seventh badge, won while matchday 3 is still open: the
              // level stays at 58 - 3 until that matchday closes.
              badges_count: 7,
              native_model: "gym_badges",
              regions: [],
            },
          },
        ],
      },
    }),
  );
  await login(page);
  await navigate(page, "Entrenadores");
  await page.locator(`a[href='/entrenadores/${tid}']`).click();
  await page.locator(".box-panel").scrollIntoViewIfNeeded();
  return bridge;
}
const answer = (page: Page, ok: boolean, message: string) =>
  page.evaluate(
    (value) =>
      (
        window as unknown as {
          __pokeappLauncherBoxLevel: (v: unknown) => void;
        }
      ).__pokeappLauncherBoxLevel(value),
    { ok, message },
  );
const LONGEST =
  "La Caja 4 está vacía en tu último guardado. Mete ahí tus Pokémon, guarda en el juego y vuelve a pulsar.";

test.describe("inside PokeApp Launcher", () => {
  test.use({ userAgent: launcherAgent });
  for (const [width, height] of [
    [2544, 1340],
    [1440, 900],
    [1200, 800],
    [1024, 768],
    [390, 844],
  ])
    test(`Caja 4 at ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height });
      const bridge = await ownBoxes(page);
      const panel = page.locator(".box-panel");
      const button = panel.getByRole("button", { name: "Subir a nivel 55" });
      await expect(
        panel.getByRole("heading", { name: "Caja 1" }),
      ).toBeVisible();
      await expect(button).toHaveCount(0);
      await panel.getByRole("button", { name: "Caja siguiente" }).click();
      await expect(
        panel.getByRole("heading", { name: "Caja 4" }),
      ).toBeVisible();
      await expect(button).toBeVisible();
      if (SHOTS)
        await panel.screenshot({ path: `${SHOTS}/caja4-${width}.png` });

      // Wide screens: the top right corner, clear of the centred controls.
      const box = (await panel.boundingBox())!,
        at = (await button.boundingBox())!,
        controls = (await panel
          .getByRole("button", { name: "Caja siguiente" })
          .boundingBox())!;
      if (width > 1100) {
        expect(box.x + box.width - (at.x + at.width)).toBeLessThan(40);
        expect(at.y - box.y).toBeLessThan(40);
        expect(at.x).toBeGreaterThan(controls.x + controls.width);
      }
      await button.click();
      await expect(
        panel.getByRole("button", { name: "Subiendo…" }),
      ).toBeDisabled();
      await answer(page, false, LONGEST);
      const alert = panel.getByRole("alert");
      await expect(alert).toHaveText(LONGEST);
      if (SHOTS)
        await panel.screenshot({ path: `${SHOTS}/error-${width}.png` });
      // The longest answer stays inside the header, over nothing else.
      const text = (await alert.boundingBox())!,
        slots = (await panel.locator(".box-slots").boundingBox())!,
        search = (await panel.locator(".pc-search").boundingBox())!;
      expect(text.y + text.height).toBeLessThanOrEqual(slots.y);
      expect(
        text.x >= search.x + search.width ||
          text.y >= search.y + search.height ||
          text.y + text.height <= search.y,
      ).toBe(true);
      expect(text.x + text.width).toBeLessThanOrEqual(box.x + box.width);

      await button.click();
      await answer(page, true, "6 Pokémon de la Caja 4 subidos al nivel 55.");
      await expect(panel.getByRole("status")).toHaveText(
        "6 Pokémon de la Caja 4 subidos al nivel 55. Lo verás aquí en cuanto se sincronice.",
      );
      if (SHOTS) await panel.screenshot({ path: `${SHOTS}/ok-${width}.png` });
      await expect(page.getByRole("dialog")).toHaveCount(0);
      expect(bridge.filter((path) => path.endsWith("box-level"))).toEqual([
        "/__launcher/box-level",
        "/__launcher/box-level",
      ]);
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth - innerWidth,
        ),
      ).toBeLessThanOrEqual(0);
    });
});

test("a browser explains that the Launcher does it and asks for nothing", async ({
  page,
}) => {
  const bridge = await ownBoxes(page);
  await page.getByRole("button", { name: "Caja siguiente" }).click();
  await page.getByRole("button", { name: "Subir a nivel 55" }).click();
  await expect(page.locator(".box-panel").getByRole("alert")).toContainText(
    "Abre PokeApp Launcher",
  );
  expect(bridge).toEqual([]);
});
