const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

// Execute the actual isolated renderer section, with only a tiny DOM and the
// native method stub. No account, game file, Electron or network is involved.
function render(state) {
  const element = (tag) => ({
    tag, dataset: {}, children: [], textContent: "", disabled: false,
    append(...children) { this.children.push(...children); },
    replaceChildren(...children) { this.children = children; },
    setAttribute() {},
  });
  const nodes = new Map();
  const get = (id) => {
    if (!nodes.has(id)) nodes.set(id, element("section"));
    return nodes.get(id);
  };
  const source = fs.readFileSync(path.join(__dirname, "renderer.js"), "utf8");
  const section = source.slice(source.indexOf("// Badge rewards:"), source.indexOf("const friendshipRead ="));
  assert.ok(section.includes("function renderBadgeEggRewards("));
  const calls = [];
  const context = {
    state, document: { createElement: element }, $: get,
    text: (id, value) => { get(id).textContent = value; },
    lastState: state, action: (callback) => Promise.resolve(callback()),
    window: { launcher: { badgeEggsReview: (...args) => { calls.push(args); return { status: "QUEUED" }; } } },
  };
  vm.runInNewContext(section + "\nrenderBadgeEggRewards(state)", context);
  return { get, calls, context };
}

const state = (items, changes = {}) => ({
  write: { busy: false }, badge_eggs_seq: 2,
  badge_eggs: { status: "WAITING", checked_at: "2026-12-01T22:00:00+01:00", message: "Cierra el emulador para entregar los huevos pendientes.", items },
  ...changes,
});

test("badge review distinguishes delivered, pending and unearned milestones", () => {
  const { get, calls } = render(state([
    { threshold: 2, status: "COMPLETED" },
    { threshold: 4, status: "PENDING" },
  ]));
  assert.equal(get("badge-eggs-summary").textContent, "1 de 2 huevos entregados");
  const tiles = get("badge-eggs-milestones").children;
  assert.equal(tiles.length, 4);
  assert.deepEqual(tiles.map((tile) => tile.dataset.status), ["COMPLETED", "PENDING", "UNKNOWN", "UNKNOWN"]);
  assert.deepEqual(tiles.map((tile) => tile.children[2].textContent), ["Entregado", "Pendiente", "Próximo", "Próximo"]);
  assert.match(get("badge-eggs-state").textContent, /Cierra el emulador/);
  assert.deepEqual(calls, []);
});

test("unverified or unavailable data never claims an egg has been delivered", () => {
  const { get } = render({ write: {}, badge_eggs: { status: "LOGIN_REQUIRED", message: "Inicia sesión para revisar tus recompensas." } });
  assert.equal(get("badge-eggs-summary").textContent, "Revisa tus recompensas");
  assert.ok(get("badge-eggs-milestones").children.every((tile) => tile.children[2].textContent === "Sin comprobar"));
  assert.equal(get("badge-eggs-checked").textContent, "");
});

test("repeat clicks queue one data-free review and wait for its sequence", async () => {
  const { get, calls, context } = render(state([{ threshold: 2, status: "PENDING" }]));
  get("badge-eggs-review").onclick();
  get("badge-eggs-review").onclick();
  await Promise.resolve();
  assert.deepEqual(calls, [[]]);
  assert.equal(get("badge-eggs-review").disabled, true);
  context.state.badge_eggs_seq++;
  vm.runInNewContext("renderBadgeEggRewards(state)", context);
  assert.equal(get("badge-eggs-review").disabled, false);
});

test("reserved delivery stays in checking state and a busy write disables review", () => {
  const { get } = render(state([{ threshold: 2, status: "RESERVED" }], { write: { busy: true } }));
  assert.equal(get("badge-eggs-milestones").children[0].children[2].textContent, "En comprobación");
  assert.equal(get("badge-eggs-review").disabled, true);
});

test("native review IPC authorizes its frame and accepts no renderer parameters", () => {
  const source = fs.readFileSync(path.join(__dirname, "main.cjs"), "utf8");
  const start = source.indexOf('ipcMain.handle("launcher:badge-eggs-review"');
  const end = source.indexOf("\n  });", start) + "\n  });".length;
  let handler;
  const calls = [];
  vm.runInNewContext(source.slice(start, end), {
    ipcMain: { handle: (_channel, callback) => { handler = callback; } },
    authorize: (event) => { if (!event.native) throw new Error("denied"); },
    request: (...args) => { calls.push(args); return { status: "QUEUED" }; },
  });
  assert.throws(() => handler({ native: false }), /denied/);
  assert.throws(() => handler({ native: true }, { species_id: 443 }), /Solicitud no permitida/);
  assert.throws(() => handler({ native: true }, undefined), /Solicitud no permitida/);
  assert.equal(handler({ native: true }).status, "QUEUED");
  assert.deepEqual(calls, [["badge_eggs_review"]]);
});

test("the actual preload delivers the fixed reward modal and forwards no review arguments", async () => {
  const source = fs.readFileSync(path.join(__dirname, "preload.cjs"), "utf8");
  const listeners = new Map(), calls = [], navigations = [];
  let api;
  vm.runInNewContext(source, {
    require: (name) => {
      assert.equal(name, "electron");
      return {
        contextBridge: { exposeInMainWorld: (_name, value) => { api = value; } },
        ipcRenderer: {
          on: (channel, callback) => { listeners.set(channel, callback); },
          invoke: (...args) => { calls.push(args); return Promise.resolve({ status: "QUEUED" }); },
        },
      };
    },
  });
  api.onNavigate((navigation) => navigations.push(navigation));
  const receive = listeners.get("launcher:navigate");
  receive({}, { view: "modal", panel: "recompensas-medallas", item: "force" });
  assert.equal(navigations.length, 1);
  assert.equal(navigations[0].view, "modal");
  assert.equal(navigations[0].panel, "recompensas-medallas");
  assert.equal(navigations[0].item, undefined);
  for (const panel of ["recompensas-medallas?force=true", "recompensas-medallas/443", "unknown"])
    receive({}, { view: "modal", panel });
  assert.equal(navigations.length, 1);
  await api.badgeEggsReview({ force: true, species_id: 443 });
  assert.deepEqual(calls, [["launcher:badge-eggs-review"]]);
});
