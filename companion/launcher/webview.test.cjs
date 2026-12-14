const test = require("node:test");
const assert = require("node:assert/strict");
const w = require("./webview.cjs");

const O = "https://pokeapp-web.pokeapp-v2.workers.dev";
test("navigation stays on the web origin; only the quick-item bridge is special", () => {
  assert.deepEqual(w.decide(O + "/tienda", O), { action: "allow" });
  assert.deepEqual(w.decide(O + "/__launcher/quick-items/rare_candy", O), {
    action: "quick-items",
    item: "rare_candy",
  });
  assert.deepEqual(w.decide(O + "/__launcher/quick-items/heart_scale", O), {
    action: "quick-items",
    item: "heart_scale",
  });
  assert.deepEqual(w.decide(O + "/__launcher/quick-items/master_ball", O), {
    action: "block",
  });
  assert.deepEqual(w.decide(O + "/__launcher/restore", O), { action: "block" });
  assert.deepEqual(w.decide("https://example.org/x", O), {
    action: "external",
    url: "https://example.org/x",
  });
  for (const bad of [
    "http://evil.test/",
    "file:///C:/x",
    "javascript:alert(1)",
    "pokeapp-launcher://x",
    "https://u:p@example.org/",
    "nonsense",
  ])
    assert.equal(
      w.decide(bad, O).action === "allow" ||
        w.decide(bad, O).action === "quick-items",
      false,
      bad,
    );
});

test("packaged builds always use the production web; dev override only local or HTTPS", () => {
  assert.equal(
    w.webOrigin(true, { POKEAPP_WEB_ORIGIN: "http://127.0.0.1:9" }),
    w.PRODUCTION_WEB,
  );
  assert.equal(w.webOrigin(false, {}), w.PRODUCTION_WEB);
  assert.equal(
    w.webOrigin(false, { POKEAPP_WEB_ORIGIN: "http://127.0.0.1:5173/x" }),
    "http://127.0.0.1:5173",
  );
  assert.throws(() =>
    w.webOrigin(false, { POKEAPP_WEB_ORIGIN: "http://evil.test" }),
  );
});

test("the preview origin exists only in private -WebPreview packages", () => {
  const preview = {
    pokeappPrivateCandidate: true,
    pokeappWebPreview: w.PREVIEW_ORIGIN,
  };
  assert.equal(w.webOrigin(true, {}, preview), w.PREVIEW_ORIGIN);
  for (const metadata of [
    {},
    { pokeappWebPreview: w.PREVIEW_ORIGIN },
    { pokeappPrivateCandidate: false, pokeappWebPreview: w.PREVIEW_ORIGIN },
    { pokeappPrivateCandidate: true, pokeappWebPreview: "http://127.0.0.1:9" },
    { pokeappPrivateCandidate: true, pokeappWebPreview: "https://evil.test" },
  ])
    assert.equal(w.webOrigin(true, {}, metadata), w.PRODUCTION_WEB);
  // A run-time variable can never redirect a packaged build.
  assert.equal(
    w.webOrigin(true, { POKEAPP_WEB_ORIGIN: w.PREVIEW_ORIGIN }, {}),
    w.PRODUCTION_WEB,
  );
  assert.notEqual(
    w.webPreferences(w.PREVIEW_ORIGIN).partition,
    w.webPreferences(w.PRODUCTION_WEB).partition,
  );
  assert.equal(
    w.decide("http://127.0.0.1:4174/x", w.PREVIEW_ORIGIN).action,
    "block",
  );
});

test("the web view has no preload and is sandboxed in its own session", () => {
  const p = w.webPreferences();
  assert.equal(p.preload, undefined);
  assert.equal(
    p.sandbox && p.contextIsolation && !p.nodeIntegration && p.webSecurity,
    true,
  );
  assert.equal(p.partition, "persist:pokeapp-web");
});

test("only the web's own routes open native views, from a fixed list", () => {
  const o = w.PRODUCTION_WEB;
  // Saves y Launcher is the native hub; the 27C links land in its tabs.
  assert.deepEqual(w.desktopPanel(o + "/saves", o), { panel: "saves" });
  assert.deepEqual(w.desktopPanel(o + "/saves/", o), { panel: "saves" });
  assert.deepEqual(w.desktopPanel(o + "/escritorio/partida", o), {
    panel: "saves",
    tab: "partidas",
  });
  assert.deepEqual(w.desktopPanel(o + "/escritorio/copias/", o), {
    panel: "saves",
    tab: "copias",
  });
  // URLs are normalised first, exactly as the browser navigates them.
  assert.deepEqual(w.desktopPanel(o + "/escritorio/partida/../nube", o), {
    panel: "saves",
    tab: "launcher",
  });
  // Infinite items and robbery deliveries open as dialogs over the web.
  assert.deepEqual(w.desktopPanel(o + "/escritorio/objetos/rare_candy", o), {
    panel: "objetos",
    item: "rare_candy",
    modal: true,
  });
  assert.deepEqual(w.desktopPanel(o + "/escritorio/robos", o), {
    panel: "robos",
    modal: true,
  });
  assert.deepEqual(w.desktopPanel(o + "/escritorio/entrenamiento", o), {
    panel: "entrenamiento",
    modal: true,
  });
  // «Felicidad máxima» from the web Inventory opens the native dialog.
  assert.deepEqual(w.desktopPanel(o + "/escritorio/revivir", o), {
    panel: "revivir",
    modal: true,
  });
  assert.deepEqual(w.desktopPanel(o + "/escritorio/felicidad", o), {
    panel: "felicidad",
    modal: true,
  });
  assert.deepEqual(w.desktopPanel(o + "/escritorio/recompensas-medallas", o), {
    panel: "recompensas-medallas",
    modal: true,
  });
  for (const item of ["menta_naturaleza", "chapa_plateada", "chapa_dorada"])
    assert.deepEqual(
      w.desktopPanel(o + "/escritorio/entrenamiento/" + item, o),
      {
        panel: "entrenamiento",
        item,
        modal: true,
      },
    );
  for (const url of [
    o + "/liga",
    o + "/saves/copias",
    o + "/escritorio",
    o + "/escritorio/admin",
    o + "/escritorio/objetos/master_ball",
    o + "/escritorio/partida/rare_candy",
    o + "/escritorio/robos/abc",
    o + "/escritorio/entrenamiento/rare_candy",
    o + "/escritorio/felicidad/0",
    o + "/escritorio/entrenamiento/a0000000-0000-4000-8000-000000000001",
    "https://evil.test/saves",
    "http://pokeapp-web.pokeapp-v2.workers.dev/saves",
    "not a url",
  ])
    assert.equal(w.desktopPanel(url, o), null, url);
});

test("badge reward door has an exact origin and carries no parameters", () => {
  const o = w.PRODUCTION_WEB;
  assert.deepEqual(w.desktopPanel(o + "/escritorio/recompensas-medallas/", o), {
    panel: "recompensas-medallas", modal: true,
  });
  for (const url of [
    o + "/escritorio/recompensas-medallas?trainer_id=other",
    o + "/escritorio/recompensas-medallas#force",
    o + "/escritorio/recompensas-medallas/443",
    o + "/escritorio/recompensas-medallas/claim",
    o + "/escritorio/recompensas%2Dmedallas",
    "https://u:p@pokeapp-web.pokeapp-v2.workers.dev/escritorio/recompensas-medallas",
    "https://evil.test/escritorio/recompensas-medallas",
    "http://pokeapp-web.pokeapp-v2.workers.dev/escritorio/recompensas-medallas",
  ]) assert.equal(w.desktopPanel(url, o), null, url);
});

test("session bridge codes carry no data and only exist on the web origin", () => {
  const o = w.PRODUCTION_WEB;
  assert.deepEqual(w.decide(o + "/__launcher/session", o), {
    action: "session",
  });
  assert.deepEqual(w.decide(o + "/__launcher/logout", o), {
    action: "logout",
  });
  for (const url of [
    o + "/__launcher/session/x",
    o + "/__launcher/session?token=abc",
    o + "/__launcher/sessions",
    o + "/__launcher/pin",
  ])
    assert.notEqual(w.decide(url, o).action, "session", url);
  assert.equal(w.decide(o + "/__launcher/pin", o).action, "block");
  assert.equal(
    w.decide("https://evil.test/__launcher/session", o).action,
    "external",
  );
});

test("the Box 4 bridge carries nothing: no box, level or Pokémon from the web", () => {
  const o = w.PRODUCTION_WEB;
  assert.deepEqual(w.decide(o + "/__launcher/box-level", o), {
    action: "box-level",
  });
  for (const url of [
    o + "/__launcher/box-level/3",
    o + "/__launcher/box-level?level=100",
    o + "/__launcher/box-level#1",
    o + "/__launcher/box-levels",
  ])
    assert.equal(w.decide(url, o).action, "block", url);
  assert.equal(
    w.decide("https://evil.test/__launcher/box-level", o).action,
    "external",
  );
});

test("the panel edge accepts only a plausible sidebar width", () => {
  assert.equal(w.panelLeft(228, 1280), 228);
  for (const value of [0, -5, 228.5, "228", null, undefined, 900, 700])
    assert.equal(w.panelLeft(value, 1280), 0, String(value));
  assert.equal(w.panelLeft(228, 400), 0); // phone width: sidebar is a drawer
});
