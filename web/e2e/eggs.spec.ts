import { expect, test } from "@playwright/test";
import { fixture, login, navigate, pokemon, tid } from "./fixtures";

const egg = {
  ...pokemon,
  species: "Ekans",
  nickname: "Ekans secreto",
  is_egg: true,
  is_shiny: true,
  form: 3,
};

for (const width of [1440, 390]) {
  test(`unhatched eggs remain a surprise across the PC and public views at ${width}px`, async ({
    page,
  }, info) => {
    await page.setViewportSize({ width, height: 980 });
    const errors: string[] = [],
      images: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("request", (request) => {
      if (request.resourceType() === "image") images.push(request.url());
    });
    const commands = await fixture(page, false, undefined, egg);
    await page.route("http://127.0.0.1:8000/**/pc", (route) =>
      route.fulfill({
        headers: { "Access-Control-Allow-Origin": "http://127.0.0.1:5173" },
        json: {
          save: {
            id: "save",
            game: "Y",
            parser_status: "parsed",
            parser_version: "fixture",
            uploaded_at: "2026-12-01T10:00:00Z",
          },
          status: "ready",
          pokemon: [
            ...Array.from({ length: 6 }, (_, index) => ({
              location: `Equipo · ${index + 1}`,
              pokemon: index === 0 ? egg : pokemon,
            })),
            { location: "Caja 6 · 1", pokemon: egg },
            {
              location: "Caja 6 · 2",
              pokemon: {
                ...egg,
                species: "Patrat",
                nickname: "Patrat secreto",
                is_shiny: false,
                form: 0,
              },
            },
          ],
        },
      }),
    );
    await login(page);
    await expect(
      page.locator(".home-party").getByAltText("Huevo"),
    ).toBeVisible();
    await page.locator(`a[href='/entrenadores/${tid}']`).click();
    const box = page.locator(".box-panel");
    await expect(box.getByRole("heading", { name: "Caja 6" })).toBeVisible();
    await expect(box.getByAltText("Huevo")).toHaveCount(2);
    for (const image of await box.getByAltText("Huevo").all()) {
      await expect(image).toHaveAttribute("src", "/visuals/v1/pokemon/egg.png");
      await expect(image).toBeVisible();
    }
    await expect(box).not.toContainText(/Ekans|Patrat|Forma/);
    const search = page.getByLabel("Buscar Pokémon");
    for (const text of ["Ekans", "Patrat", "secreto"]) {
      await search.fill(text);
      await expect(box.getByText("0 coincidencias")).toBeVisible();
    }
    await search.fill("huevo");
    await expect(box.getByText("3 coincidencias")).toBeVisible();
    await search.clear();
    await box.scrollIntoViewIfNeeded();
    await box.screenshot({ path: info.outputPath(`box6-eggs-${width}.png`) });
    await box
      .getByRole("button", { name: /Huevo · Caja 6/ })
      .first()
      .click();
    const dialog = page.getByRole("dialog", { name: "Huevo", exact: true });
    await expect(dialog.getByAltText("Huevo")).toBeVisible();
    await expect(dialog).not.toContainText(
      /Ekans|Patrat|Foco interno|Modesta|IVs|Movimientos|Veneno|Forma/,
    );
    await dialog.screenshot({
      path: info.outputPath(`egg-detail-${width}.png`),
    });
    await page.keyboard.press("Escape");
    await navigate(page, "Entrenadores");
    await page.locator("a[href='/entrenadores/rival-trainer']").click();
    await expect(
      page.locator(".public-party").getByAltText("Huevo"),
    ).toHaveCount(6);
    await expect(page.locator("main")).not.toContainText(
      /Ekans|Patrat|secreto/,
    );
    await page.locator(".public-party button").first().click();
    await expect(dialog.getByAltText("Huevo")).toBeVisible();
    await expect(dialog).not.toContainText(
      /Ekans|Patrat|Foco interno|Modesta|IVs|Movimientos|Forma/,
    );
    await page.keyboard.press("Escape");
    await navigate(page, "Batallas");
    await expect(
      page.locator(".battle-roster").getByAltText("Huevo"),
    ).toHaveCount(12);
    await expect(page.locator("main")).not.toContainText(
      /Ekans|secreto|Foco interno|Modesta|IVs/,
    );
    await page.getByRole("tab", { name: "Batalla", exact: true }).click();
    await expect(
      page.locator(".battle-roster").getByAltText("Huevo"),
    ).toHaveCount(6);
    await expect(page.locator("main")).not.toContainText(
      /Ekans|secreto|Foco interno|Modesta|IVs/,
    );
    expect(
      images.some((url) => /\/(23|504)(?:\.png|\.gif|[-/])/.test(url)),
    ).toBe(false);
    expect(commands).toHaveLength(0);
    expect(errors).toEqual([]);
  });
}
