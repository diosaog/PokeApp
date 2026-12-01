import { expect, test, type Page } from "@playwright/test";
import { fixture, login, sid, tid } from "./fixtures";

const launcherAgent =
  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/140.0.0.0 Safari/537.36 PokeAppLauncher/0.26.22";

async function rewards(page: Page) {
  await fixture(page);
  const methods: string[] = [];
  let delivered = false;
  await page.route(`**/v1/launcher/seasons/${sid}/badge-eggs`, (route) => {
    const method = route.request().method();
    if (method === "OPTIONS") return route.fallback();
    methods.push(method);
    return route.fulfill({
      json: {
        season_id: sid,
        trainer_id: tid,
        items: [2, 4].map((threshold) => ({
          threshold,
          status: delivered ? "COMPLETED" : "PENDING",
        })),
      },
    });
  });
  await login(page);
  await page.getByRole("link", { name: "Ver mi equipo y cajas →" }).click();
  const card = page.locator(".badge-egg-rewards");
  await expect(card).toBeVisible();
  await expect(card).toContainText("0 de 2 huevos entregados");
  return {
    card,
    methods,
    complete: () => {
      delivered = true;
    },
  };
}

test.describe("inside an updated Launcher", () => {
  test.use({ userAgent: launcherAgent });

  test("review stays below wipe, opens only the fixed native door and waits for real confirmation", async ({
    page,
  }, info) => {
    const native: string[] = [];
    await page.route("**/__launcher/**", (route) =>
      route.fulfill({ status: 204 }),
    );
    const { card, methods, complete } = await rewards(page);
    // The real Launcher observes SPA in-page navigation. Do not mask a full
    // document reload with a 204 route: that would hide a lost web session.
    page.on("framenavigated", (frame) => {
      if (
        frame === page.mainFrame() &&
        new URL(frame.url()).pathname === "/escritorio/recompensas-medallas"
      )
        native.push(new URL(frame.url()).pathname);
    });
    const documentRequests: string[] = [];
    page.on("request", (request) => {
      if (request.resourceType() === "document")
        documentRequests.push(request.url());
    });
    const originalDocument = await page.evaluate(() => {
      (window as unknown as Record<string, unknown>).__badgeReviewMemory =
        "session-kept";
      return performance.timeOrigin;
    });
    expect(
      await card.evaluate((element) =>
        element.previousElementSibling?.classList.contains("wipe-revivals"),
      ),
    ).toBe(true);
    await expect(
      card.getByRole("link", { name: "Descargar Launcher" }),
    ).toHaveCount(0);
    const review = card.getByRole("button", {
      name: "Revisar recompensas de medallas",
    });
    await review.click();
    await expect.poll(() => native.length).toBe(1);
    await expect(page).toHaveURL(/\/escritorio\/recompensas-medallas$/);
    await expect(
      page.getByRole("heading", { name: "Recompensas de medallas" }),
    ).toBeVisible();
    expect(
      await page.evaluate(
        () =>
          (window as unknown as Record<string, unknown>).__badgeReviewMemory,
      ),
    ).toBe("session-kept");
    expect(await page.evaluate(() => performance.timeOrigin)).toBe(
      originalDocument,
    );
    expect(documentRequests).toEqual([]);
    await expect(
      page.getByRole("button", { name: "Entrar a PokeApp" }),
    ).toHaveCount(0);
    await page.goBack();
    await expect(card).toContainText("0 de 2 huevos entregados");
    await review.click();
    await expect.poll(() => native.length).toBe(2);
    expect(native).toEqual([
      "/escritorio/recompensas-medallas",
      "/escritorio/recompensas-medallas",
    ]);
    expect(methods.every((method) => method === "GET")).toBe(true);
    expect(documentRequests).toEqual([]);
    await page.goBack();
    await expect(card).toContainText("0 de 2 huevos entregados");
    complete();
    await page.evaluate(() =>
      window.__pokeappLauncherEvent?.({ type: "save-synced" }),
    );
    await expect(card).toContainText("2 de 2 huevos entregados");
    await page
      .locator(".profile-licence-column")
      .screenshot({ path: info.outputPath("badge-egg-profile-desktop.png") });
  });
});

test("the browser checks status without opening a native tool or issuing a write", async ({
  page,
}) => {
  const { card, methods } = await rewards(page);
  const before = page.url();
  await card
    .getByRole("button", { name: "Revisar recompensas de medallas" })
    .click();
  await expect(card).toContainText("Estado revisado.");
  await expect(
    card.getByRole("link", { name: "Descargar Launcher" }),
  ).toHaveAttribute("href", "/launcher/download");
  expect(page.url()).toBe(before);
  expect(methods.length).toBeGreaterThanOrEqual(2);
  expect(methods.every((method) => method === "GET")).toBe(true);
});

test("the mobile profile keeps every milestone and review action visible without overflow", async ({
  page,
}, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const { card } = await rewards(page);
  const review = card.getByRole("button", {
    name: "Revisar recompensas de medallas",
  });
  await expect(review).toBeVisible();
  await expect(card.getByRole("listitem")).toHaveCount(4);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth + 1,
    ),
  ).toBe(true);
  await card.screenshot({ path: info.outputPath("badge-egg-card-mobile.png") });
});
