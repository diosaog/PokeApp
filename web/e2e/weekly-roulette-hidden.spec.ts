// A private, intercepted HTML harness. Nothing here is an application route or API.
import { mkdir, readFile } from "node:fs/promises";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const privatePath = "/__private-weekly-roulette-proof";
const screenshots = path.resolve(
  "..",
  "data",
  "validation",
  "weekly-roulette-2026-12-01",
);
const tiers = ["common", "rare", "epic", "legendary"] as const;
type Tier = (typeof tiers)[number];
const names: Record<Tier, string> = {
  common: "Muestra común",
  rare: "Muestra rara",
  epic: "Muestra épica",
  legendary: "Muestra legendaria",
};
const revealFrequency: Record<Tier, number> = {
  common: 392,
  rare: 440,
  epic: 329.63,
  legendary: 261.63,
};

const privateHtml = `<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Private roulette proof</title>
<link rel="stylesheet" href="/node_modules/@fontsource-variable/rubik/wght.css"><link rel="stylesheet" href="/src/design/tokens.css">
<style>*{box-sizing:border-box}body{margin:0;background:var(--c-bg-0);color:var(--c-text);font-family:'Rubik Variable',sans-serif}main{max-width:1160px;margin:0 auto;padding:52px 32px}.private-label{font-size:11px;letter-spacing:.1em;color:var(--c-text-muted);margin:0 0 30px}.private-controls{display:flex;flex-wrap:wrap;gap:8px;margin-top:48px;padding-top:18px;border-top:1px solid var(--c-line)}.private-controls button{font:inherit;font-size:11px;color:var(--c-text-soft);background:var(--c-bg-1);border:1px solid var(--c-line);border-radius:8px;padding:8px;cursor:pointer}@media(max-width:640px){main{padding:24px 16px}.private-label{line-height:1.6;margin-bottom:24px}}</style></head>
<body><main><p class="private-label">VISTA PRIVADA · CATÁLOGO SINTÉTICO · SIN CONEXIÓN A LA API</p><div id="root"></div></main><script type="module">
import RefreshRuntime from '/@react-refresh';
RefreshRuntime.injectIntoGlobalHook(window);window.$RefreshReg$=()=>{};window.$RefreshSig$=()=>type=>type;window.__vite_plugin_react_preamble_installed__=true;
const [ReactModule,DomModule,{WeeklyRoulette},{RouletteRequestError},{writePrefs}]=await Promise.all([
  import('/node_modules/.vite/deps/react.js?v=__PREBUNDLE_HASH__'),import('/node_modules/.vite/deps/react-dom_client.js?v=__PREBUNDLE_HASH__'),
  import('/src/features/weekly-roulette/WeeklyRoulette.tsx'),import('/src/features/weekly-roulette/contracts.ts'),import('/src/preferences.ts')]);
const React=ReactModule.default||ReactModule,ReactDOM=DomModule.default||DomModule;
writePrefs({sound:true,volume:0.5,motion:'full'});
const qa=window.rouletteProof={draw:[],recover:[],pending:[],receipts:[],audio:{contexts:0,closed:0,frequencies:[],active:new Set(),started:0}};
const NativeAudio=window.AudioContext;
if(NativeAudio){window.AudioContext=class extends NativeAudio{
  constructor(){super();qa.audio.contexts++;}
  createOscillator(){const node=super.createOscillator();const set=node.frequency.setValueAtTime.bind(node.frequency);node.frequency.setValueAtTime=(value,at)=>{qa.audio.frequencies.push(value);return set(value,at)};return this.observe(node);}
  createBufferSource(){return this.observe(super.createBufferSource());}
  observe(node){const start=node.start.bind(node);node.start=(...args)=>{qa.audio.started++;qa.audio.active.add(node);return start(...args)};node.addEventListener('ended',()=>qa.audio.active.delete(node));return node;}
  close(){qa.audio.closed++;return super.close();}
};}
const h=React.createElement;
const samples=[{id:'sample-common',name:'Muestra común',tier:'common'},{id:'sample-rare',name:'Muestra rara',tier:'rare'},{id:'sample-epic',name:'Muestra épica',tier:'epic'},{id:'sample-legendary',name:'Muestra legendaria',tier:'legendary'}];
const stored=new Map(),attempts=new Map();let receiptIndex=0;
function Harness(){
  const [fixture,setFixture]=React.useState({key:0,enabled:false,tier:'common',scenario:'normal',period:'2026-11-30T00:00:00Z',available:true,last:null});
  function reset(tier,scenario='normal'){stored.clear();attempts.clear();setFixture(previous=>({key:previous.key+1,enabled:scenario!=='unconfigured',tier,scenario,period:'2026-11-30T00:00:00Z',available:scenario!=='cooldown',last:null}));}
  const port=React.useMemo(()=>({
    async draw(request){
      qa.draw.push({...request});const count=(attempts.get(request.idempotency_key)||0)+1;attempts.set(request.idempotency_key,count);
      await new Promise(resolve=>setTimeout(resolve,80));
      const reward=samples.find(sample=>sample.tier===fixture.tier);
      const result={spin_id:'private-spin-'+(++receiptIndex),period_start:fixture.period,week_ends_at:fixture.period==='2026-11-30T00:00:00Z'?'2026-12-07T00:00:00Z':'2026-12-14T00:00:00Z',configuration_id:request.configuration_id,reward,delivery_status:'pending'};
      if(fixture.scenario==='recover'&&count===1){stored.set(request.idempotency_key,result);throw new RouletteRequestError('Espera sintética: comprobación pendiente.','uncertain');}
      if(fixture.scenario==='retry'&&count===1)throw new RouletteRequestError('Espera sintética sin recibo recuperado.','uncertain');
      stored.set(request.idempotency_key,result);return result;
    },
    async recover(request){qa.recover.push({...request});return stored.get(request.idempotency_key)||null;}
  }),[fixture.tier,fixture.scenario,fixture.period]);
  const props={catalog:fixture.enabled?samples:[],configuration:fixture.enabled?{id:'private-sample-configuration',enabled:true}:null,
    read:{period_start:fixture.period,available:fixture.available,available_at:'2026-11-23T00:00:00Z',last_draw:fixture.last,pending_draw:null,server_time:'2026-12-01T00:00:00Z'},
    drawPort:port,onPendingChange:value=>{qa.pending.push(value?{...value}:null)},onReceipt:value=>{qa.receipts.push(value);setFixture(previous=>({...previous,available:false,last:value}))}};
  return h(React.Fragment,null,h(WeeklyRoulette,{...props,key:fixture.key}),h('div',{className:'private-controls','aria-label':'Controles privados de prueba'},
    ...samples.map(sample=>h('button',{key:sample.tier,type:'button','data-testid':'private-'+sample.tier,onClick:()=>reset(sample.tier)},sample.name)),
    h('button',{type:'button','data-testid':'private-empty',onClick:()=>reset('common','unconfigured')},'Configuración vacía'),
    h('button',{type:'button','data-testid':'private-recover',onClick:()=>reset('rare','recover')},'Espera con recibo recuperable'),
    h('button',{type:'button','data-testid':'private-retry',onClick:()=>reset('epic','retry')},'Espera sin recibo'),
    h('button',{type:'button','data-testid':'private-cooldown',onClick:()=>reset('common','cooldown')},'Disponibilidad denegada'),
    h('button',{type:'button','data-testid':'private-next-week',onClick:()=>setFixture(previous=>({...previous,period:'2026-12-07T00:00:00Z',available:true,scenario:'normal'}))},'Semana siguiente del servidor')
  ));
}
ReactDOM.createRoot(document.querySelector('#root')).render(h(React.StrictMode,null,h(Harness)));
</script></body></html>`;

type Proof = {
  draw: { configuration_id: string; idempotency_key: string }[];
  recover: { configuration_id: string; idempotency_key: string }[];
  pending: ({ configuration_id: string; idempotency_key: string } | null)[];
  receipts: {
    spin_id: string;
    period_start: string;
    reward: { id: string; name: string; tier: Tier };
  }[];
  audio: {
    contexts: number;
    closed: number;
    frequencies: number[];
    active: Set<unknown>;
    started: number;
  };
};
type ProofWindow = Window & { rouletteProof: Proof };

async function harness(page: Page) {
  const optimized = JSON.parse(
    await readFile(
      path.resolve("node_modules/.vite/deps/_metadata.json"),
      "utf-8",
    ),
  );
  const body = privateHtml.replaceAll(
    "__PREBUNDLE_HASH__",
    optimized.browserHash,
  );
  const errors: string[] = [],
    apiRequests: string[] = [],
    appImports: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname === "/src/App.tsx" || url.pathname === "/src/main.tsx")
      appImports.push(url.pathname);
  });
  await page.route("**/v1/**", (route) => {
    apiRequests.push(route.request().url());
    return route.abort();
  });
  // Only development's HMR transport is suppressed in this intercepted page.
  // CSS module updates still inject the actual source styles unchanged.
  await page.route("**/@vite/client", (route) =>
    route.fulfill({
      contentType: "text/javascript",
      body: `
    const styles=new Map();
    export function updateStyle(id,content){let style=styles.get(id);if(!style){style=document.createElement('style');style.dataset.viteDevId=id;styles.set(id,style);document.head.append(style)}style.textContent=content}
    export function removeStyle(id){styles.get(id)?.remove();styles.delete(id)}
    export function createHotContext(){return {data:{},accept(){},dispose(){},prune(){},on(){},off(){},send(){},invalidate(){}}}
    export function injectQuery(url,query){return url+(url.includes('?')?'&':'?')+query}
    export class ErrorOverlay extends HTMLElement{}
  `,
    }),
  );
  await page.route(`**${privatePath}`, (route) =>
    route.fulfill({
      contentType: "text/html; charset=utf-8",
      body,
    }),
  );
  await page.goto(privatePath);
  await expect(page.locator(".weekly-roulette")).toHaveAttribute(
    "data-phase",
    "unconfigured",
  );
  return { errors, apiRequests, appImports };
}
async function expectNoOverflow(page: Page) {
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 1,
    ),
  ).toBe(true);
}
async function expectWinner(page: Page, tier: Tier) {
  const section = page.locator(".weekly-roulette");
  await expect(section).toHaveAttribute("data-phase", "revealed", {
    timeout: 9500,
  });
  await expect(section).toHaveAttribute("data-tier", tier);
  await expect(section.locator(".weekly-roulette-card.is-winner")).toHaveCount(
    1,
  );
  await expect(
    section.locator(".weekly-roulette-card.is-winner"),
  ).toHaveAttribute("data-tier", tier);
  await expect(
    section.locator(".weekly-roulette-card.is-winner strong"),
  ).toHaveText(names[tier]);
  await expect(section.locator(".weekly-roulette-result h3")).toHaveText(
    names[tier],
  );
  const delta = await section.evaluate((root) => {
    const winner = root
      .querySelector(".weekly-roulette-card.is-winner")!
      .getBoundingClientRect();
    const viewport = root
      .querySelector(".weekly-roulette-viewport")!
      .getBoundingClientRect();
    const needle = root
      .querySelector(".weekly-roulette-needle")!
      .getBoundingClientRect();
    return {
      card: Math.abs(
        winner.x + winner.width / 2 - viewport.x - viewport.width / 2,
      ),
      needle: Math.abs(
        winner.x + winner.width / 2 - needle.x - needle.width / 2,
      ),
    };
  });
  expect(delta.card).toBeLessThan(0.75);
  expect(delta.needle).toBeLessThan(1.5);
  const actual = await page.evaluate(() =>
    (window as unknown as ProofWindow).rouletteProof.receipts.at(-1),
  );
  expect(actual?.reward.tier).toBe(tier);
  expect(actual?.reward.name).toBe(names[tier]);
  await expectNoOverflow(page);
}
async function snapshot(page: Page, name: string, finished = true) {
  await mkdir(screenshots, { recursive: true });
  await page.locator(".weekly-roulette").screenshot({
    path: path.join(screenshots, name),
    animations: finished ? "disabled" : "allow",
  });
}
async function clickSample(page: Page, tier: Tier) {
  await page.getByTestId(`private-${tier}`).click();
  await expect(
    page.getByRole("button", { name: "Abrir caja semanal", exact: true }),
  ).toBeEnabled();
}

for (const width of [1440, 390]) {
  test(`hidden roulette stays empty and makes no requests at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 1000 });
    const checks = await harness(page);
    await expect(
      page.getByRole("button", { name: "Próximamente", exact: true }),
    ).toBeDisabled();
    await expect(
      page.getByText(
        "La caja se está preparando. Todavía no hay recompensas configuradas.",
      ),
    ).toBeVisible();
    expect(
      await page.evaluate(
        () => (window as unknown as ProofWindow).rouletteProof.draw,
      ),
    ).toEqual([]);
    expect(
      await page.evaluate(
        () => (window as unknown as ProofWindow).rouletteProof.audio.contexts,
      ),
    ).toBe(0);
    await expectNoOverflow(page);
    await snapshot(page, `weekly-empty-${width}.png`);
    expect(checks).toEqual({ errors: [], apiRequests: [], appImports: [] });
  });

  for (const tier of tiers) {
    test(`hidden roulette animates actual six-second ${tier} draw at ${width}px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 1000 });
      const checks = await harness(page);
      await clickSample(page, tier);
      const started = Date.now();
      await page
        .getByRole("button", { name: "Abrir caja semanal", exact: true })
        .dblclick();
      await expect(page.locator(".weekly-roulette")).toHaveAttribute(
        "data-phase",
        "spinning",
      );
      if (tier === "rare") {
        await page.waitForTimeout(1000);
        await snapshot(page, `weekly-mid-spin-${width}.png`, false);
      }
      await expectWinner(page, tier);
      expect(Date.now() - started).toBeGreaterThanOrEqual(5800);
      const proof = await page.evaluate(() => {
        const q = (window as unknown as ProofWindow).rouletteProof;
        return {
          calls: q.draw,
          frequencies: q.audio.frequencies,
          contexts: q.audio.contexts,
        };
      });
      expect(proof.calls).toHaveLength(1);
      expect(proof.calls[0].idempotency_key).toMatch(
        /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i,
      );
      expect(proof.frequencies).toContain(revealFrequency[tier]);
      expect(proof.contexts).toBe(1);
      if (tier === "legendary") {
        // The spinning effect's cleanup must leave the reveal's shimmer intact.
        await page.waitForTimeout(140);
        expect(
          await page.evaluate(
            () =>
              (window as unknown as ProofWindow).rouletteProof.audio.active
                .size,
          ),
        ).toBeGreaterThan(0);
      }
      await snapshot(page, `weekly-${tier}-${width}.png`);
      expect(checks).toEqual({ errors: [], apiRequests: [], appImports: [] });
    });
  }

  test(`hidden roulette skip and reduced motion preserve the confirmed winner at ${width}px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 1000 });
    const checks = await harness(page);
    await clickSample(page, "epic");
    await page
      .getByRole("button", { name: "Abrir caja semanal", exact: true })
      .click();
    await page
      .getByRole("button", { name: "Omitir animación", exact: true })
      .click();
    await expectWinner(page, "epic");
    await page.emulateMedia({ reducedMotion: "reduce" });
    await clickSample(page, "legendary");
    const started = Date.now();
    await page
      .getByRole("button", { name: "Abrir caja semanal", exact: true })
      .click();
    await expectWinner(page, "legendary");
    expect(Date.now() - started).toBeLessThan(1800);
    await expect(
      page.getByRole("button", { name: "Omitir animación", exact: true }),
    ).toHaveCount(0);
    expect(checks).toEqual({ errors: [], apiRequests: [], appImports: [] });
  });
}

test("hidden roulette resizes during a real spin without moving the final centre", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const checks = await harness(page);
  await clickSample(page, "legendary");
  await page
    .getByRole("button", { name: "Abrir caja semanal", exact: true })
    .click();
  await expect(page.locator(".weekly-roulette")).toHaveAttribute(
    "data-phase",
    "spinning",
  );
  await page.waitForTimeout(900);
  await page.setViewportSize({ width: 390, height: 1000 });
  await expectWinner(page, "legendary");
  await snapshot(page, "weekly-resized-winner-390.png");
  expect(checks).toEqual({ errors: [], apiRequests: [], appImports: [] });
});

test("hidden roulette visibility signal stops audio and never rerolls on return", async ({
  page,
}) => {
  const checks = await harness(page);
  await clickSample(page, "rare");
  await page
    .getByRole("button", { name: "Abrir caja semanal", exact: true })
    .click();
  await expect(page.locator(".weekly-roulette")).toHaveAttribute(
    "data-phase",
    "spinning",
  );
  const before = await page.evaluate(
    () => (window as unknown as ProofWindow).rouletteProof.audio.started,
  );
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", {
      configurable: true,
      get: () => true,
    });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expectWinner(page, "rare");
  await expect
    .poll(() =>
      page.evaluate(
        () =>
          (window as unknown as ProofWindow).rouletteProof.audio.active.size,
      ),
    )
    .toBe(0);
  await page.evaluate(() => {
    Object.defineProperty(document, "hidden", {
      configurable: true,
      get: () => false,
    });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  expect(
    await page.evaluate(
      () => (window as unknown as ProofWindow).rouletteProof.audio.started,
    ),
  ).toBe(before);
  expect(
    await page.evaluate(
      () => (window as unknown as ProofWindow).rouletteProof.draw.length,
    ),
  ).toBe(1);
  expect(checks).toEqual({ errors: [], apiRequests: [], appImports: [] });
});

for (const scenario of ["recover", "retry"]) {
  test(`hidden roulette ${scenario} keeps the original durable request key`, async ({
    page,
  }) => {
    const checks = await harness(page);
    await page.getByTestId(`private-${scenario}`).click();
    await page
      .getByRole("button", { name: "Abrir caja semanal", exact: true })
      .click();
    await expect(page.locator(".weekly-roulette")).toHaveAttribute(
      "data-phase",
      "uncertain",
    );
    const first = await page.evaluate(
      () => (window as unknown as ProofWindow).rouletteProof.draw[0],
    );
    await page
      .getByRole("button", { name: "Comprobar apertura", exact: true })
      .click();
    await page
      .getByRole("button", { name: "Omitir animación", exact: true })
      .click();
    await expectWinner(page, scenario === "recover" ? "rare" : "epic");
    const state = await page.evaluate(() => {
      const q = (window as unknown as ProofWindow).rouletteProof;
      return { draws: q.draw, recoveries: q.recover, pending: q.pending };
    });
    expect(state.recoveries).toEqual([first]);
    expect(state.draws).toHaveLength(scenario === "recover" ? 1 : 2);
    expect(
      state.draws.every(
        (draw) => draw.idempotency_key === first.idempotency_key,
      ),
    ).toBe(true);
    expect(state.pending.at(-1)).toBeNull();
    expect(checks).toEqual({ errors: [], apiRequests: [], appImports: [] });
  });
}

test("hidden roulette waits for a new server week, never the local clock", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const checks = await harness(page);
  await page.getByTestId("private-cooldown").click();
  await page.clock.setFixedTime(new Date("2040-01-01T00:00:00Z"));
  await expect(
    page.getByRole("button", { name: "Apertura no disponible", exact: true }),
  ).toBeDisabled();
  expect(
    await page.evaluate(
      () => (window as unknown as ProofWindow).rouletteProof.draw.length,
    ),
  ).toBe(0);
  await clickSample(page, "common");
  await page
    .getByRole("button", { name: "Abrir caja semanal", exact: true })
    .click();
  await expectWinner(page, "common");
  await expect(
    page.getByRole("button", { name: "Apertura completada", exact: true }),
  ).toBeDisabled();
  await page.getByTestId("private-next-week").click();
  await page
    .getByRole("button", { name: "Abrir caja semanal", exact: true })
    .click();
  await expectWinner(page, "common");
  const state = await page.evaluate(() => {
    const q = (window as unknown as ProofWindow).rouletteProof;
    return {
      requests: q.draw,
      periods: q.receipts.map((receipt) => receipt.period_start),
    };
  });
  expect(state.requests).toHaveLength(2);
  expect(state.requests[0].idempotency_key).not.toBe(
    state.requests[1].idempotency_key,
  );
  expect(state.periods).toEqual([
    "2026-11-30T00:00:00Z",
    "2026-12-07T00:00:00Z",
  ]);
  expect(checks).toEqual({ errors: [], apiRequests: [], appImports: [] });
});
