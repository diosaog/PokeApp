const test = require("node:test");
const assert = require("node:assert/strict");
const { createConfirmations, STALE } = require("./confirmations.cjs");

test("a ticket confirms exactly one action, once", () => {
  const c = createConfirmations();
  const id = c.issue("restore", "op-1", ["save", "op-1", "Y"]);
  c.redeem(id, "restore", "op-1", ["save", "op-1", "Y"]);
  assert.throws(() => c.redeem(id, "restore", "op-1", ["save", "op-1", "Y"]), {
    message: STALE,
  });
});

test("another kind, target or state is refused and spends the ticket", () => {
  const c = createConfirmations();
  for (const [kind, target, print] of [
    ["write", "op-1", ["save", "op-1", "Y"]],
    ["restore", "op-2", ["save", "op-1", "Y"]],
    ["restore", "op-1", ["other-save", "op-1", "Y"]],
  ]) {
    const id = c.issue("restore", "op-1", ["save", "op-1", "Y"]);
    assert.throws(() => c.redeem(id, kind, target, print), { message: STALE });
    assert.throws(
      () => c.redeem(id, "restore", "op-1", ["save", "op-1", "Y"]),
      {
        message: STALE,
      },
    );
  }
});

test("tickets expire and a new dialog supersedes the old one", () => {
  let clock = 1000;
  const c = createConfirmations({ ttlMs: 50, now: () => clock });
  const old = c.issue("transfer:apply", "a", [1]);
  const fresh = c.issue("transfer:apply", "a", [1]);
  assert.throws(() => c.redeem(old, "transfer:apply", "a", [1]));
  clock += 60;
  assert.throws(() => c.redeem(fresh, "transfer:apply", "a", [1]));
  assert.equal(c.size, 0);
});

test("forged or missing tickets are refused", () => {
  const c = createConfirmations();
  c.issue("install", "1.0.0", ["1.0.0"]);
  for (const id of [undefined, null, "", "x", 42, {}])
    assert.throws(() => c.redeem(id, "install", "1.0.0", ["1.0.0"]));
  assert.throws(() => c.issue("install", 1, []));
});

const {
  describe: summary,
  fingerprint,
  robberyOpen,
} = require("./confirmations.cjs");
const backup = {
  operation_id: "op-1",
  role: "original",
  can_restore: true,
  verified: true,
  game: "Y",
  created_at: "2026-10-26T10:00:00+00:00",
};
const base = {
  selected_save: "C:/fx/main",
  write: { backups: [backup], busy: false },
  cloud: { data: { transfers: [] } },
};

test("a restore ticket is bound to that backup of that save", () => {
  const c = createConfirmations();
  const id = c.issue("restore", "op-1", fingerprint("restore", "op-1", base));
  const otherSave = { ...base, selected_save: "C:/fx/other" };
  assert.throws(() =>
    c.redeem(id, "restore", "op-1", fingerprint("restore", "op-1", otherSave)),
  );
  const again = c.issue(
    "restore",
    "op-1",
    fingerprint("restore", "op-1", base),
  );
  c.redeem(again, "restore", "op-1", fingerprint("restore", "op-1", base));
  assert.match(summary("restore", "op-1", base).facts[0][1], /^Y$/);
  assert.throws(() => summary("restore", "op-2", base), /no disponible/);
  assert.throws(
    () =>
      summary("restore", "op-1", {
        ...base,
        write: { ...base.write, busy: true },
      }),
    /no disponible/,
  );
});

test("a robbery ticket dies when the robbery moves on", () => {
  const t = {
    authorization_id: "a".repeat(36),
    side: "source",
    status: "PENDING_SOURCE",
    apply_started: false,
    location: { box: 1, slot: 2 },
  };
  const at = (status) => ({
    ...base,
    cloud: { data: { transfers: [{ ...t, status }] } },
  });
  const c = createConfirmations();
  const id = c.issue(
    "transfer:apply",
    t.authorization_id,
    fingerprint("transfer:apply", t.authorization_id, at("PENDING_SOURCE")),
  );
  assert.throws(() =>
    c.redeem(
      id,
      "transfer:apply",
      t.authorization_id,
      fingerprint("transfer:apply", t.authorization_id, at("VERIFYING_SOURCE")),
    ),
  );
  assert.match(
    summary("transfer:apply", t.authorization_id, at("PENDING_SOURCE")).detail,
    /Caja 1, posición 2/,
  );
  // The victim cannot cancel; nobody cancels after applying.
  assert.throws(() =>
    summary("transfer:cancel", t.authorization_id, at("PENDING_SOURCE")),
  );
  assert.throws(() => summary("transfer:steal", t.authorization_id, at("X")));
});

test("a write ticket needs the pending operation it describes", () => {
  const state = {
    ...base,
    write: { can_confirm: true, operation_id: "w1", description: "Añadir 3" },
  };
  assert.match(summary("write", "w1", state).message, /Añadir 3/);
  assert.throws(() => summary("write", "w2", state), /ya no está pendiente/);
  assert.notDeepEqual(
    fingerprint("write", "w1", state),
    fingerprint("write", "w1", {
      ...state,
      write: { ...state.write, description: "Añadir 999" },
    }),
  );
});

test("a decided robbery never opens legacy preparation, application or cancellation consent", () => {
  for (const transfer of [
    { status: "COMPETITIVELY_ADJUDICATED", side: "source" },
    { status: "COMPETITIVELY_ADJUDICATED", side: "destination" },
    {
      status: "WAITING_OTHER",
      side: "destination",
      obligation: "RECIPIENT_PHYSICAL_PENDING",
    },
  ]) {
    const state = {
      ...base,
      cloud: {
        data: { transfers: [{ ...transfer, authorization_id: "robbery" }] },
      },
    };
    for (const kind of [
      "transfer:prepare",
      "transfer:apply",
      "transfer:cancel",
    ])
      assert.throws(
        () => summary(kind, "robbery", state),
        /se sincroniza automáticamente/,
      );
  }
});

test("open robberies block restores until their delivery is verified", () => {
  assert.equal(robberyOpen([]), false);
  assert.equal(
    robberyOpen([{ obligation: "RECIPIENT_PHYSICAL_PENDING" }]),
    true,
  );
  assert.equal(robberyOpen([{ obligation: "RECIPIENT_VERIFIED" }]), false);
  assert.equal(
    robberyOpen([{ apply_started: true, status: "VERIFYING_BOTH" }]),
    true,
  );
  assert.equal(
    robberyOpen([{ apply_started: true, status: "COMMITTED" }]),
    false,
  );
  assert.equal(robberyOpen([{ mandatory: true }]), true);
});

test("«Añadir a la bolsa» is one confirmation bound to the save and its reading", () => {
  const { describe, fingerprint } = require("./confirmations.cjs");
  const state = {
    selected_save: "C:/saves/main",
    receipt_id: "r1",
    observation: { game: "Y", trainer: { name: "Ami" } },
    quick_items: { items: { rare_candy: { count: 3 } } },
    write: { busy: false, status: "IDLE" },
  };
  const offer = describe("quick-item", "rare_candy:5", state);
  assert.equal(offer.go, "Añadir a la bolsa");
  assert.match(offer.message, /5 × Caramelo Raro · Pokémon Y · Ami/);
  assert.match(offer.detail, /tendrás 8/);
  // No checkbox: the text says the Launcher checks the emulator itself.
  assert.match(offer.detail, /comprueba antes que el emulador está cerrado/);
  const c = createConfirmations();
  const id = c.issue(
    "quick-item",
    "rare_candy:5",
    fingerprint("quick-item", "rare_candy:5", state),
  );
  // The save was re-read (new receipt) after the dialog opened: refused.
  assert.throws(
    () =>
      c.redeem(
        id,
        "quick-item",
        "rare_candy:5",
        fingerprint("quick-item", "rare_candy:5", { ...state, receipt_id: "r2" }),
      ),
    { message: STALE },
  );
  assert.throws(
    () => describe("quick-item", "rare_candy:5", { ...state, write: { busy: true } }),
    /otra operación/,
  );
  assert.throws(
    () => describe("quick-item", "rare_candy:5", { ...state, selected_save: null }),
    /Selecciona tu partida/,
  );
  assert.throws(() => describe("quick-item", "nugget:1", state), /objeto/);
});

test("«Felicidad máxima» confirms one Pokémon by its exact place and bytes, never promising evolution", () => {
  const { describe, fingerprint } = require("./confirmations.cjs");
  const hash = "c".repeat(64);
  const boxed = "f".repeat(64);
  const state = {
    selected_save: "C:/saves/main",
    receipt_id: "r1",
    observation: { game: "Y", trainer: { name: "Ami" } },
    friendship: {
      application_enabled: true,
      party: [
        { slot_index: 0, species: 711, nickname: "Jalowin", level: 31, friendship: 70, eligible: true, pokemon_sha256: hash },
        { slot_index: 1, species: 25, nickname: "", level: 9, friendship: 255, eligible: true, pokemon_sha256: "d".repeat(64) },
      ],
      boxes: [
        { box_index: 4, slot_index: 17, species: 448, nickname: "Caja", level: 40, friendship: 50, eligible: true, pokemon_sha256: boxed },
        { box_index: 5, slot_index: 0, species: 175, nickname: "", level: 0, friendship: 0, eligible: false, pokemon_sha256: "a".repeat(64) },
      ],
    },
    write: { busy: false, status: "IDLE" },
  };
  const offer = describe("friendship", `party:0:${hash}`, state);
  assert.equal(offer.go, "Subir a 255");
  assert.match(offer.message, /^Jalowin \(Gourgeist\) · Nv\. 31 · Equipo, posición 1 · Pokémon Y · Ami$/);
  assert.match(offer.detail, /70 → 255/);
  assert.match(offer.detail, /se queda donde está/);
  assert.match(offer.detail, /no toca el afecto de Pokémon-Amie/);
  assert.match(offer.detail, /No hace evolucionar/);
  // A PC Pokémon names its box and slot; it is never moved to the party.
  const pc = describe("friendship", `box:4:17:${boxed}`, state);
  assert.match(pc.message, /^Caja \(Lucario\) · Nv\. 40 · Caja 5, posición 18 · Pokémon Y · Ami$/);
  assert.match(pc.detail, /50 → 255/);
  const c = createConfirmations();
  const id = c.issue("friendship", `party:0:${hash}`, fingerprint("friendship", `party:0:${hash}`, state));
  assert.throws(
    () => c.redeem(id, "friendship", `party:0:${hash}`, fingerprint("friendship", `party:0:${hash}`, { ...state, receipt_id: "r2" })),
    { message: STALE },
  );
  // Wrong place, wrong bytes, old target format, egg: never a Pokémon by mistake.
  for (const target of [
    `party:0:${"e".repeat(64)}`,
    `box:4:16:${boxed}`,
    `box:3:17:${boxed}`,
    `party:0:${boxed}`,
    `0:${hash}`,
    `box:5:0:${"a".repeat(64)}`,
  ])
    assert.throws(() => describe("friendship", target, state), /Vuelve a leer equipo y cajas/, target);
  assert.throws(() => describe("friendship", `party:1:${"d".repeat(64)}`, state), /ya tiene la felicidad máxima/);
  assert.throws(
    () => describe("friendship", `box:4:17:${boxed}`, { ...state, friendship: { ...state.friendship, application_enabled: false } }),
    /aún no está activado/,
  );
  assert.throws(() => describe("friendship", `party:0:${hash}`, { ...state, write: { busy: true } }), /otra operación/);
});

test("072: a Shop delivery confirms one purchase and one object of the league save", () => {
  const { describe, fingerprint } = require("./confirmations.cjs");
  const purchase = "c0000000-0000-4000-8000-000000000001";
  const state = {
    selected_save: "C:/saves/main",
    receipt_id: "r1",
    observation: { game: "US", trainer: { name: "Samu" } },
    deliveries: {
      save_game: "US",
      items: [
        {
          purchase_id: purchase,
          name: "Objeto Evolutivo",
          mode: "choice",
          state: "READY",
          options: [
            { code: "ice_stone", name: "Piedra Hielo", compatible: true },
            { code: "fire_stone", name: "Piedra Fuego", compatible: true },
          ],
        },
      ],
    },
    write: { busy: false, status: "IDLE" },
  };
  const target = `${purchase}:ice_stone`;
  const offer = describe("delivery", target, state);
  assert.equal(offer.go, "Añadir a la bolsa");
  assert.match(offer.message, /1 × Piedra Hielo · Pokémon Ultrasol · Samu/);
  assert.match(offer.detail, /Compra de la Tienda: Objeto Evolutivo/);
  assert.match(offer.detail, /Se gasta solo cuando el objeto está en tu bolsa/);
  const c = createConfirmations();
  const id = c.issue("delivery", target, fingerprint("delivery", target, state));
  // Another object of the family than the one confirmed: refused.
  assert.throws(
    () =>
      c.redeem(id, "delivery", `${purchase}:fire_stone`, fingerprint("delivery", target, state)),
    { message: STALE },
  );
  const blocked = (changes) => () => describe("delivery", target, { ...state, ...changes });
  assert.throws(blocked({ selected_save: null }), /Selecciona tu partida/);
  assert.throws(blocked({ write: { busy: true } }), /otra operación/);
  assert.throws(
    blocked({ deliveries: { items: [{ ...state.deliveries.items[0], state: "ELSEWHERE" }] } }),
    /ya no se puede entregar/,
  );
  assert.throws(
    () => describe("delivery", `${purchase}:dusk_stone`, state),
    /ya no se puede entregar/,
  );
  const absent = {
    ...state.deliveries.items[0],
    options: [{ code: "ice_stone", name: "Piedra Hielo", compatible: false }],
  };
  assert.throws(blocked({ deliveries: { items: [absent] } }), /no existe en el juego/);
});

test("revive confirmation names the Pokémon and keeps the NET penalty explicit", () => {
  const { describe } = require("./confirmations.cjs");
  const purchase = "a".repeat(8) + "-0000-4000-8000-" + "0".repeat(12);
  const entity = "b".repeat(8) + "-0000-4000-8000-" + "0".repeat(12);
  const state = {
    selected_save: "main",
    receipt_id: "r1",
    write: {},
    revive: {
      application_enabled: true,
      dead_box_number: 7,
      purchases: [purchase],
      candidates: [{ pokemon_entity_id: entity, slot_number: 3, species: 711, nickname: "Jalowin", level: 31 }],
    },
  };
  const target = `${purchase}:${entity}`;
  const offer = describe("revive", target, state);
  assert.match(offer.message, /Jalowin/);
  assert.match(offer.message, /Caja 7, posición 3/);
  assert.match(offer.detail, /Su muerte sigue registrada y la penalización NET no desaparece/);
  assert.throws(
    () => describe("revive", `${purchase}:${"c".repeat(36)}`, state),
    /Vuelve a leer la Caja de Muertos/,
  );
  assert.throws(
    () => describe("revive", target, { ...state, revive: { ...state.revive, application_enabled: false } }),
    /no puede aplicar Revivir/,
  );
  assert.throws(() => describe("revive", target, { ...state, write: { busy: true } }), /otra operación/);
});
