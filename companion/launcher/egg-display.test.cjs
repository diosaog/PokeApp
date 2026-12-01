const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { createHash } = require("node:crypto");
const training = require("./training.js");

function nativePC() {
  const element = (tag) => ({
    tag, children: [], textContent: "", style: {}, listeners: {},
    append(...children) { this.children.push(...children); },
    replaceChildren(...children) { this.children = children; },
    addEventListener(event, callback) { this.listeners[event] = callback; },
    showModal() { this.open = true; },
  });
  const nodes = new Map();
  const get = (id) => {
    if (!nodes.has(id)) nodes.set(id, element("section"));
    return nodes.get(id);
  };
  const source = fs.readFileSync(path.join(__dirname, "renderer.js"), "utf8");
  const section = source.slice(source.indexOf("function details("), source.indexOf("const errorText ="));
  const context = {
    document: { createElement: element }, $: get, PokeTraining: training,
    text: (id, value) => { get(id).textContent = value; },
  };
  vm.runInNewContext(section, context);
  return { get, ...context };
}

test("native party slots and their detail dialog never inspect unhatched species facts", () => {
  const pc = nativePC();
  // An egg's identifying fields must not even be consulted by these views.
  const egg = new Proxy({ is_egg: true }, {
    get(target, key) {
      assert.equal(key, "is_egg", `unhatched detail read: ${String(key)}`);
      return target[key];
    },
  });
  pc.slots("party", [egg], "Equipo");
  const slot = pc.get("party").children[0];
  assert.equal(slot.children[0].src, "assets/pokemon/egg.png");
  assert.equal(slot.children[1].textContent, "Huevo");
  assert.equal(slot.children[2].textContent, "Sin eclosionar");
  slot.listeners.click();
  assert.equal(pc.get("pokemon-title").textContent, "Huevo");
  assert.deepEqual(pc.get("pokemon-details").children.map((node) => node.textContent),
    ["Estado", "Huevo sin eclosionar", "Ubicación", "Equipo · 1"]);
  assert.equal(pc.get("details").open, true);
});

test("different species, forms and shiny eggs share one sprite and one name", () => {
  for (const species_id of [23, 504, 1, 807]) {
    const egg = { is_egg: true, species_id, species_name: "Spoiler", nickname: "Spoiler", form: 1, shiny: true };
    assert.equal(training.sprite(egg), "assets/pokemon/egg.png");
    assert.equal(training.speciesName(egg), "Huevo");
    assert.equal(training.name(egg), "Huevo");
  }
});

test("a hatched party member keeps its normal sprite, nickname and details", () => {
  const pc = nativePC();
  const pokemon = { species_id: 23, nickname: "Serpiente", is_egg: false,
    level: 1, item_id: 0, moves: [], nature_id: 0, ability_id: 54,
    ivs: [1, 2, 3, 4, 5, 6], evs: [0, 0, 0, 0, 0, 0], shiny: false };
  pc.slots("party", [pokemon], "Equipo");
  const slot = pc.get("party").children[0];
  assert.equal(slot.children[0].src, "https://pokeapp-web.pokeapp-v2.workers.dev/visuals/v1/pokemon/23.png");
  assert.equal(slot.children[1].textContent, "Serpiente");
  assert.equal(slot.children[2].textContent, "Ekans · Nv. 1");
  slot.listeners.click();
  assert.equal(pc.get("pokemon-title").textContent, "Serpiente");
  assert.equal(pc.get("pokemon-details").children[1].textContent, "#23");
  assert.equal(pc.get("pokemon-details").children.length, 20);
});

test("public packages contain the same pinned egg image and its attribution", () => {
  const config = { exports: {} };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "electron-builder.cjs"), "utf8"), {
    module: config, require, __dirname,
    process: { env: { POKEAPP_PACKAGE_STAGE: "fixture", POKEAPP_PACKAGE_OUTPUT: "fixture" } },
  });
  for (const asset of ["assets/pokemon/egg.png", "assets/pokemon/ATTRIBUTION.md"])
    assert.ok(config.exports.files.includes(asset), asset);
  const image = fs.readFileSync(path.join(__dirname, "assets/pokemon/egg.png"));
  const webImage = fs.readFileSync(path.join(__dirname, "../../web/public/visuals/v1/pokemon/egg.png"));
  assert.ok(image.equals(webImage));
  assert.equal(createHash("sha256").update(image).digest("hex"),
    "c55ef84e1ed9f98b579233c64c76bdc0011ebb77f258c3a992aedc1d256a5490");
});
