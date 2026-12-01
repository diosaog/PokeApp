const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

// Render the real isolated robbery section with a minimal local DOM. No
// Electron process, account, filesystem save or network operation is involved.
function render(transfers) {
  const element = (tag) => ({
    tag,
    dataset: {},
    children: [],
    textContent: "",
    classList: { toggle() {} },
    append(...children) {
      this.children.push(...children);
    },
    replaceChildren(...children) {
      this.children = children;
    },
    querySelector() {
      return element("tile");
    },
  });
  const nodes = new Map();
  const get = (id) => {
    if (!nodes.has(id)) nodes.set(id, element("section"));
    return nodes.get(id);
  };
  const calls = [];
  const source = fs.readFileSync(path.join(__dirname, "renderer.js"), "utf8");
  const section = source.slice(
    source.indexOf("const transferProgress ="),
    source.indexOf("// Quick items:"),
  );
  assert.ok(section.includes("function renderTransfers("));
  const state = {
    cloud: { data: { transfers } },
    selected_save: "C:/synthetic/main",
    write: { transfer_application_enabled: true, busy: false, status: "IDLE" },
  };
  vm.runInNewContext(section + "\nrenderTransfers(state)", {
    state,
    document: { createElement: element },
    $: get,
    text: (id, value) => {
      get(id).textContent = value;
    },
    observation: null,
    revision: 1,
    confirmWith: () => {
      throw new Error("An automatic robbery must not ask for consent");
    },
    action: (callback) => callback(),
    window: {
      launcher: {
        transfer: (...args) => {
          calls.push(args);
        },
      },
    },
  });
  return {
    cards: get("transfer-list").children,
    calls,
    summary: get("transfer-summary").textContent,
  };
}

test("decided robberies show automatic sync and only a read-only status action", async () => {
  const transfers = [
    {
      status: "COMPETITIVELY_ADJUDICATED",
      side: "source",
      obligation: "DONOR_PHYSICAL_PENDING",
    },
    {
      status: "COMPETITIVELY_ADJUDICATED",
      side: "destination",
      obligation: "RECIPIENT_PHYSICAL_PENDING",
    },
    // Missing obligation or an older phase label cannot revive manual consent.
    { status: "COMPETITIVELY_ADJUDICATED", side: "source" },
    {
      status: "WAITING_OTHER",
      side: "destination",
      obligation: "RECIPIENT_PHYSICAL_PENDING",
      planned: true,
    },
  ].map((value, index) => ({ ...value, authorization_id: String(index) }));
  const { cards, calls } = render(transfers);
  assert.equal(cards.length, 4);
  for (const [index, card] of cards.entries()) {
    const buttons = card.children.filter((child) => child.tag === "button");
    assert.deepEqual(
      buttons.map((button) => button.textContent),
      ["Comprobar estado"],
    );
    const content = card.children.map((child) => child.textContent).join(" ");
    assert.match(content, /Robo adjudicado/);
    assert.match(content, /automática/);
    assert.doesNotMatch(
      content,
      /Esperando al otro entrenador|NO es definitivo/,
    );
    await buttons[0].onclick();
    assert.deepEqual(calls[index], ["refresh", String(index), true, null]);
  }
});

test("recovery obligations need administrator review and never promise an automatic retry", () => {
  const { cards, summary } = render([
    {
      authorization_id: "donor",
      side: "source",
      status: "COMPETITIVELY_ADJUDICATED",
      obligation: "DONOR_RECOVERY_REQUIRED",
    },
    {
      authorization_id: "recipient",
      side: "destination",
      status: "COMPETITIVELY_ADJUDICATED",
      obligation: "RECIPIENT_RECOVERY_REQUIRED",
    },
  ]);
  assert.match(summary, /necesita revisión del administrador/);
  for (const card of cards) {
    const content = card.children.map((child) => child.textContent).join(" ");
    assert.match(content, /necesita revisión del administrador/);
    assert.match(content, /No tienes que aceptar el robo/);
    assert.doesNotMatch(content, /reintentará.*automáticamente/);
    assert.deepEqual(
      card.children
        .filter((child) => child.tag === "button")
        .map((button) => button.textContent),
      ["Comprobar estado"],
    );
  }
});

test("verified own sides leave the robbery screen while legacy recovery keeps its actions", () => {
  const { cards } = render([
    {
      authorization_id: "done",
      status: "COMPETITIVELY_ADJUDICATED",
      side: "destination",
      obligation: "RECIPIENT_VERIFIED",
    },
    {
      authorization_id: "legacy",
      status: "PENDING_SOURCE",
      side: "source",
      apply_started: true,
    },
  ]);
  assert.equal(cards.length, 1);
  assert.deepEqual(
    cards[0].children
      .filter((child) => child.tag === "button")
      .map((button) => button.textContent),
    ["Reanudar mi parte", "Comprobar estado"],
  );
});
