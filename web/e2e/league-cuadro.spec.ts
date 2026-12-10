import { test, expect, type Page } from "@playwright/test";
import { fixture, login, navigate, day, sid, tid, pid } from "./fixtures";

// Liga › matchday «Cuadro» (owner 2026-12-10): the cards stay the default,
// the Cuadro is one click away, remembered by this browser, and a cell opens
// the same card that records the winner.
async function participant(page: Page, signedIn = false) {
  await fixture(page);
  await page.route("**/v1/me", (route) =>
    route.fulfill({
      json: {
        trainer_id: tid,
        display_name: "Antonio",
        slug: "anto",
        is_admin: false,
        globally_enabled: true,
      },
    }),
  );
  const ids = [pid, "rival-player", "p3", "p4"];
  const winners: Record<string, string | null> = {
    "0-1": pid,
    "0-2": "p3",
    "1-3": "p4",
  };
  let revision = 3;
  const bodies: unknown[] = [];
  await page.route(`**/v1/seasons/${sid}/matchdays/${day}`, (route) => {
    const matches = [];
    for (let a = 0; a < 4; a++)
      for (let b = a + 1; b < 4; b++)
        matches.push({
          id: `m${a}${b}`,
          player_a_id: ids[a],
          player_b_id: ids[b],
          winner_id: winners[`${a}-${b}`] ?? null,
        });
    return route.fulfill({
      json: {
        season_id: sid,
        matchday_id: day,
        current_matchday_id: day,
        state: "open",
        revision,
        results_revision: revision,
        snapshot_revision: 0,
        matches,
      },
    });
  });
  await page.route(
    `**/v1/seasons/${sid}/matchdays/${day}/results`,
    async (route) => {
      const body = route.request().postDataJSON();
      bodies.push(body);
      winners["2-3"] = body.results[0].winner_season_player_id;
      revision++;
      return route.fulfill({
        json: { operation_id: "result-receipt", replayed: false },
      });
    },
  );
  const open = async () => {
    await navigate(page, "Liga");
    await page.getByRole("button", { name: "J4", exact: true }).click();
    await expect(
      page.getByRole("heading", { name: "Jornada 4" }),
    ).toBeVisible();
  };
  // A browser reopened on the same profile keeps the session: no login form.
  if (signedIn) await page.goto("/");
  else await login(page);
  await open();
  return { bodies, open };
}

test("the Cuadro records a winner through the picked match's card and is remembered", async ({
  page,
}) => {
  const { bodies, open } = await participant(page);
  const view = page.getByRole("group", { name: "Vista" });
  await expect(view.getByRole("button", { name: "Tarjetas" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.locator(".league-match-grid > *")).toHaveCount(6);

  await view.getByRole("button", { name: "Cuadro" }).click();
  const table = page.getByRole("table", { name: /Cuadro de la jornada/ });
  await expect(table).toBeVisible();
  const detail = page.getByRole("region", { name: "Combate seleccionado" });
  // Opens on the viewer's own pending match.
  await expect(
    detail.getByRole("button", {
      name: /Registrar resultado: Antonio contra Elena/,
    }),
  ).toBeVisible();

  await table
    .getByRole("button", { name: "Marcos contra Elena: pendiente" })
    .click();
  await detail
    .getByRole("button", { name: /Registrar resultado: Marcos contra Elena/ })
    .click();
  const dialog = page.getByRole("dialog", { name: "¿Quién ganó?" });
  await dialog.getByRole("button", { name: /(^| )Marcos$/ }).click();
  await dialog
    .getByRole("button", { name: "Guardar resultado", exact: true })
    .click();
  await expect(dialog).toHaveCount(0);
  expect(bodies).toEqual([
    {
      expected_results_revision: 3,
      results: [{ match_id: "m23", winner_season_player_id: "p3" }],
    },
  ]);
  await expect(
    table.getByRole("button", { name: "Marcos contra Elena: ganó Marcos" }),
  ).toHaveText("V");
  await expect(
    table.getByRole("button", { name: "Elena contra Marcos: ganó Marcos" }),
  ).toHaveText("D");
  // The pick stays on the match just recorded.
  await expect(
    detail.getByRole("button", {
      name: /Cambiar resultado: Marcos contra Elena/,
    }),
  ).toBeVisible();

  // Same browser, new visit: the session survives it and so does the view.
  await page.reload();
  await open();
  await expect(
    page.getByRole("table", { name: /Cuadro de la jornada/ }),
  ).toBeVisible();
  await page
    .getByRole("group", { name: "Vista" })
    .getByRole("button", { name: "Tarjetas" })
    .click();
  await expect(page.locator(".league-match-grid > *")).toHaveCount(6);
});

test("on a phone the Cuadro fits the screen and the card follows it", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await participant(page);
  await page
    .getByRole("group", { name: "Vista" })
    .getByRole("button", { name: "Cuadro" })
    .click();
  const table = page.getByRole("table", { name: /Cuadro de la jornada/ });
  await expect(table).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  const box = await table.boundingBox();
  expect(box!.x + box!.width).toBeLessThanOrEqual(390);
  await table
    .getByRole("button", { name: "Lucía contra Elena: ganó Elena" })
    .click();
  await expect(
    page
      .getByRole("region", { name: "Combate seleccionado" })
      .getByRole("button", { name: /Cambiar resultado: Lucía contra Elena/ }),
  ).toBeInViewport();
});

// The Launcher keeps the web in a persistent profile («persist:pokeapp-web»):
// closing it and opening it again must open the matchday on the last view.
test("the last view survives closing and reopening the browser", async ({
  playwright,
  baseURL,
  channel,
}, testInfo) => {
  const profile = testInfo.outputPath("profile");
  const visit = async (signedIn: boolean) => {
    const context = await playwright.chromium.launchPersistentContext(profile, {
      baseURL,
      channel,
    });
    const page = context.pages()[0] ?? (await context.newPage());
    await participant(page, signedIn);
    return { context, page };
  };
  const first = await visit(false);
  await first.page
    .getByRole("group", { name: "Vista" })
    .getByRole("button", { name: "Cuadro" })
    .click();
  await expect(
    first.page.getByRole("table", { name: /Cuadro de la jornada/ }),
  ).toBeVisible();
  await first.context.close();

  const second = await visit(true);
  await expect(
    second.page.getByRole("table", { name: /Cuadro de la jornada/ }),
  ).toBeVisible();
  await expect(
    second.page
      .getByRole("group", { name: "Vista" })
      .getByRole("button", { name: "Cuadro" }),
  ).toHaveAttribute("aria-pressed", "true");
  await second.context.close();
});
