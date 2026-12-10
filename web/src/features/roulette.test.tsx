import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type {
  RouletteFeedItem,
  RouletteResult,
  RouletteState,
} from "./roulette-api";
import { RoulettePage } from "./roulette";

const mocks = vi.hoisted(() => ({
  state: undefined as unknown,
  history: { items: [] as unknown[] },
  feed: { items: [] as unknown[] },
  invalidate: vi.fn(),
  request: vi.fn(),
}));
vi.mock("../api/client", async (original) => ({
  ...(await original<typeof import("../api/client")>()),
  api: { request: mocks.request },
}));
vi.mock("../state", () => ({
  useApp: () => ({ season: "season", me: { trainer_id: "owner" } }),
  useRead: (path: string) => ({
    data: path.endsWith("/history")
      ? mocks.history
      : path.endsWith("/feed")
        ? mocks.feed
        : mocks.state,
    isPending: false,
    isFetching: false,
    error: null,
  }),
  queries: { invalidateQueries: mocks.invalidate },
}));
vi.mock("./weekly-roulette/roulette-sound", () => ({
  createRouletteAudio: () => ({
    arm: vi.fn(() => Promise.resolve()),
    start: vi.fn(),
    tick: vi.fn(),
    reveal: vi.fn(),
    stop: vi.fn(),
    dispose: vi.fn(),
  }),
}));

const catalog: RouletteState["catalog"] = [
  {
    id: "common.coins",
    name: "Saco de 2 monedas",
    tier: "common",
    base_probability_bp: 3500,
    bonus_probability_bp: 3500,
  },
  {
    id: "common.berry-voucher",
    name: "Vale Bayas",
    tier: "common",
    icon: "/visuals/v1/items/158.png",
    base_probability_bp: 1500,
    bonus_probability_bp: 1500,
  },
  {
    id: "rare.wide-lens",
    name: "Lupa",
    tier: "rare",
    icon: "/visuals/v1/items/265.png",
    base_probability_bp: 3500,
    bonus_probability_bp: 3500,
  },
  {
    id: "epic.extra-spins",
    name: "Vale de 2 tiradas extra",
    tier: "epic",
    base_probability_bp: 100,
    bonus_probability_bp: 0,
  },
  {
    id: "epic.egg",
    name: "Huevo misterioso",
    tier: "epic",
    icon: "/visuals/v1/pokemon/egg.png",
    base_probability_bp: 1100,
    bonus_probability_bp: 1200,
  },
  {
    id: "legendary.leftovers",
    name: "Restos",
    tier: "legendary",
    icon: "/visuals/v1/items/234.png",
    base_probability_bp: 300,
    bonus_probability_bp: 300,
  },
];
const receipt = (changes: Partial<RouletteResult> = {}): RouletteResult => ({
  spin_id: "10000000-0000-4000-8000-000000000001",
  season_id: "season",
  configuration_id: "20000000-0000-4000-8000-000000000001",
  credit_id: "30000000-0000-4000-8000-000000000001",
  credit_kind: "periodic",
  created_at: "2026-12-02T10:00:00Z",
  reward: { id: "common.coins", name: "Saco de 2 monedas", tier: "common" },
  delivery_status: "delivered",
  purchase_id: null,
  egg_reward_id: null,
  bonus_credits: 0,
  coin_amount: 2,
  ...changes,
});
const state = (changes: Partial<RouletteState> = {}): RouletteState => ({
  enabled: true,
  can_draw: true,
  available_credits: 3,
  available_credits_by_kind: { periodic: 2, matchday: 1, bonus: 0 },
  next_credit_kind: "periodic",
  next_credit_at: "2026-12-04T10:00:00Z",
  server_time: "2026-12-02T10:00:00Z",
  configuration_id: "20000000-0000-4000-8000-000000000001",
  catalog,
  last_draw: null,
  ...changes,
});

beforeEach(() => {
  localStorage.clear();
  mocks.state = state();
  mocks.history = { items: [] };
  mocks.feed = { items: [] };
  mocks.invalidate.mockReset();
  mocks.request.mockReset();
});
afterEach(cleanup);

const page = () =>
  render(
    <MemoryRouter>
      <RoulettePage />
    </MemoryRouter>,
  );

it("shows the spin bank by kind, the 72-hour countdown and a ready reel", () => {
  page();
  expect(
    screen.getByRole("heading", { name: "Ruleta de la Liga" }),
  ).toBeInTheDocument();
  const bank = screen.getByLabelText("Tus giros");
  expect(within(bank).getByText("Giros disponibles")).toBeInTheDocument();
  expect(bank).toHaveTextContent("3giros");
  expect(bank).toHaveTextContent("2 de 72 h");
  expect(bank).toHaveTextContent("1 de jornada");
  expect(bank).not.toHaveTextContent("extra");
  expect(
    screen.getByLabelText("Tiempo hasta el próximo giro"),
  ).toHaveTextContent("48:00:00");
  expect(
    screen.getByRole("progressbar", { name: "Progreso hacia el próximo giro" }),
  ).toHaveAttribute("aria-valuenow", "33");
  expect(
    screen.getByRole("button", { name: "Girar la ruleta · 3 giros" }),
  ).toBeEnabled();
  expect(
    screen.getByText("Tu próximo giro: giro de 72 horas."),
  ).toBeInTheDocument();
});

it("publishes every tier's odds and switches to the bonus-spin table", () => {
  page();
  const odds = screen.getByRole("region", { name: "Qué puede tocarte" });
  expect(odds).toHaveTextContent("Común");
  expect(odds).toHaveTextContent("Saco de 2 monedas35 %");
  expect(odds).toHaveTextContent("Vale de 2 tiradas extra1 %");
  fireEvent.change(within(odds).getByRole("combobox"), {
    target: { value: "bonus" },
  });
  expect(odds).toHaveTextContent("Vale de 2 tiradas extra0 %");
  expect(odds).toHaveTextContent("no pueden dar otro vale de tiradas");
});

it("explains a paused or finished League and never offers a spin", () => {
  mocks.state = state({ can_draw: false });
  page();
  expect(
    screen.getByText(/solo gira mientras tu Liga está activa/),
  ).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: /Girar la ruleta/ }),
  ).not.toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: "Sin giros por ahora" }),
  ).toBeDisabled();
});

it("lists history with honest delivery states and a pickup link for objects", () => {
  mocks.history = {
    items: [
      receipt(),
      receipt({
        spin_id: "10000000-0000-4000-8000-000000000002",
        reward: {
          id: "rare.wide-lens",
          name: "Lupa",
          tier: "rare",
          icon: "/visuals/v1/items/265.png",
        },
        delivery_status: "pending",
        purchase_id: "40000000-0000-4000-8000-000000000001",
        coin_amount: 0,
      }),
      receipt({
        spin_id: "10000000-0000-4000-8000-000000000003",
        reward: {
          id: "epic.egg",
          name: "Huevo misterioso",
          tier: "epic",
          icon: "/visuals/v1/pokemon/egg.png",
        },
        delivery_status: "pending",
        egg_reward_id: "50000000-0000-4000-8000-000000000001",
        coin_amount: 0,
      }),
      receipt({
        spin_id: "10000000-0000-4000-8000-000000000004",
        reward: {
          id: "epic.extra-spins",
          name: "Vale de 2 tiradas extra",
          tier: "epic",
        },
        bonus_credits: 2,
        coin_amount: 0,
      }),
    ],
  };
  page();
  const history = screen.getByRole("region", { name: "Tus últimos giros" });
  expect(history).toHaveTextContent("+2 PK₽ añadidas");
  expect(
    within(history).getByRole("link", { name: "Recoger" }),
  ).toHaveAttribute("href", "/entrenadores/owner");
  expect(history).toHaveTextContent("Llega a la Caja 6 con el juego cerrado");
  expect(history).toHaveTextContent("+2 giros extra");
});

it("shows extra spins first when the next credit is a bonus spin", () => {
  mocks.state = state({
    available_credits: 2,
    available_credits_by_kind: { periodic: 0, matchday: 0, bonus: 2 },
    next_credit_kind: "bonus",
  });
  page();
  expect(screen.getByLabelText("Tus giros")).toHaveTextContent("2 extra");
  expect(screen.getByText("Tu próximo giro: giro extra.")).toBeInTheDocument();
  expect(
    screen.getByRole("region", { name: "Qué puede tocarte" }),
  ).toHaveTextContent("Vale de 2 tiradas extra0 %");
});

const won = (changes: Partial<RouletteFeedItem> = {}): RouletteFeedItem => ({
  spin_id: "60000000-0000-4000-8000-000000000001",
  trainer_id: "rival",
  display_name: "Bea",
  credit_kind: "matchday",
  created_at: "2026-12-09T20:05:00Z",
  reward: {
    id: "legendary.leftovers",
    name: "Restos",
    tier: "legendary",
    icon: "/visuals/v1/items/234.png",
  },
  ...changes,
});

it("puts your spins on the left and the whole League's Historial on the right", () => {
  mocks.history = { items: [receipt()] };
  mocks.feed = {
    items: [
      won(),
      won({
        spin_id: "60000000-0000-4000-8000-000000000002",
        trainer_id: "owner",
        display_name: "Anto",
        credit_kind: "periodic",
        reward: {
          id: "common.coins",
          name: "Saco de 2 monedas",
          tier: "common",
        },
      }),
    ],
  };
  const { container } = page();
  const [left, right] = Array.from(
    container.querySelectorAll(".roulette-logs > section"),
  );
  expect(left).toHaveAccessibleName("Tus últimos giros");
  expect(right).toHaveAccessibleName("Historial");
  const feed = screen.getByRole("region", { name: "Historial" });
  expect(feed).toHaveTextContent("2 premios");
  const list = within(feed).getByRole("list", {
    name: "Premios de toda la Liga",
  });
  expect(list).toHaveClass("roulette-scroll");
  const rows = within(list).getAllByRole("listitem");
  expect(rows[0]).toHaveTextContent("Bea");
  expect(rows[0]).toHaveTextContent("Restos");
  expect(rows[0]).toHaveTextContent("Legendario");
  expect(rows[0]).toHaveTextContent("9 dic, 21:05");
  expect(rows[1]).toHaveTextContent("Anto (tú)");
  expect(rows[1]).toHaveAttribute("data-mine", "true");
  // Only what was won: never another trainer's delivery or pickup link.
  expect(within(feed).queryByRole("link")).toBeNull();
  expect(feed).not.toHaveTextContent("Recoger");
  expect(screen.getByRole("list", { name: "Tus premios" })).toHaveClass(
    "roulette-scroll",
  );
});

it("says when nobody has spun yet", () => {
  page();
  const feed = screen.getByRole("region", { name: "Historial" });
  expect(feed).toHaveTextContent("Nadie ha girado todavía");
});

it("keeps both lists as they were while a spin is being drawn", async () => {
  mocks.feed = { items: [won()] };
  // The server has drawn but not answered yet: the reel is about to spin.
  mocks.request.mockReturnValue(new Promise(() => {}));
  const view = page();
  fireEvent.click(
    screen.getByRole("button", { name: "Girar la ruleta · 3 giros" }),
  );
  await waitFor(() => expect(mocks.request).toHaveBeenCalled());
  // A background refresh arrives with the new prize before the needle stops.
  mocks.feed = {
    items: [
      won({
        spin_id: "60000000-0000-4000-8000-000000000009",
        trainer_id: "owner",
        display_name: "Anto",
      }),
      won(),
    ],
  };
  mocks.history = { items: [receipt()] };
  view.rerender(
    <MemoryRouter>
      <RoulettePage />
    </MemoryRouter>,
  );
  const feed = screen.getByRole("region", { name: "Historial" });
  expect(feed).toHaveTextContent("1 premio");
  expect(feed).not.toHaveTextContent("Anto");
  expect(
    screen.getByRole("region", { name: "Tus últimos giros" }),
  ).toHaveTextContent("Tu primera sorpresa está por llegar");
});
