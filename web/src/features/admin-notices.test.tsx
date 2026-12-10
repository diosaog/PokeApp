import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import type { Model } from "../api/types";
import { ApiError } from "../api/client";
import { NoticesDesk } from "./admin-notices";

type Overview = Model<"SaveAuditOverview">;
const mocks = vi.hoisted(() => ({
  data: undefined as Overview | undefined,
  error: null as unknown,
  execute: vi.fn(async () => true),
}));
vi.mock("../state", () => ({
  useApp: () => ({
    season: "s",
    me: { is_admin: true },
    holdAdminNavigation: () => () => {},
  }),
  useRead: () => ({ data: mocks.data, error: mocks.error, isPending: false }),
}));
vi.mock("../ui", async (original) => ({
  ...(await original<typeof import("../ui")>()),
  useCommand: () => ({
    pending: false,
    uncertain: false,
    error: null,
    success: false,
    execute: mocks.execute,
    retry: vi.fn(),
    refresh: vi.fn(),
  }),
}));
afterEach(() => {
  cleanup();
  mocks.execute.mockClear();
  mocks.data = undefined;
  mocks.error = null;
});

const side = (revision: number) => ({
  save_file_id: "f",
  sha256: "a".repeat(64),
  uploaded_at: "2026-11-08T10:00:00Z",
  revision,
});
const base = {
  trainer_id: "t1",
  display_name: "Samu",
  game: "X",
  detected_at: "2026-11-08T10:00:00Z",
  updated_at: "2026-11-08T10:00:00Z",
  origin: "desconocido",
  summary: "Comparar partidas no prueba el origen.",
  operations: [],
  compared: {
    previous: side(4),
    current: side(5),
    inventory_status: "compared",
  },
  detector_version: 1,
  events: [],
};
const ivs: Overview["notices"][number] = {
  ...base,
  id: "n1",
  category: "pokemon",
  severity: "alta",
  status: "pending",
  title: "Los seis IVs han pasado a 31",
  pokemon: {
    key: "1:2",
    species: "Pokémon #25",
    form: 0,
    nickname: "Nido",
    level: 30,
    gender: "M",
    shiny: false,
    is_egg: false,
    location: { source: "box", box: 3, slot: 12 },
    previous_location: null,
    previous_species: null,
    item: null,
  },
  changes: [
    {
      field: "iv_hp",
      label: "IV de PS",
      kind: "iv",
      before: 10,
      after: 31,
      severity: "alta",
      reason: "Los IVs reales no cambian jugando.",
      holders: [],
    },
  ],
};
const capsules: Overview["notices"][number] = {
  ...base,
  id: "n2",
  category: "objetos",
  severity: "media",
  status: "pending",
  title: "Objeto con aumento sin verificar",
  pokemon: null,
  changes: [
    {
      field: "item_645",
      label: "Objeto",
      kind: "item",
      before: 0,
      after: 5,
      severity: "media",
      reason: "Sin compras registradas.",
      item: "Item #645",
      category: "Crianza",
      delta: 5,
      justified: 0,
      unjustified: 5,
      holders: [],
    },
  ],
};
const overview = (notices: Overview["notices"]): Overview => ({
  season_id: "s",
  season_status: "active",
  activated_at: "2026-11-08T09:00:00Z",
  pending_saves: 0,
  analyzed_saves: 1,
  last_analyzed_at: "2026-11-08T10:00:00Z",
  trainers: [{ trainer_id: "t1", display_name: "Samu" }],
  notices,
});

it("uses the standard egg art in administrative scouting while retaining audit facts", () => {
  mocks.data = overview([
    { ...ivs, pokemon: { ...ivs.pokemon!, is_egg: true } },
  ]);
  render(<NoticesDesk />);
  expect(screen.getByAltText("Huevo")).toHaveAttribute(
    "src",
    "/visuals/v1/pokemon/egg.png",
  );
  fireEvent.click(
    screen.getByRole("button", { name: /Los seis IVs han pasado a 31/ }),
  );
  expect(screen.getByText("IV de PS")).toBeVisible();
});

it("names exactly what changed: IVs before and after, with the reason", () => {
  mocks.data = overview([ivs]);
  render(<NoticesDesk />);
  expect(
    screen.getByRole("heading", { name: "1 pendiente 1 de gravedad alta" }),
  ).toBeInTheDocument();
  fireEvent.click(
    screen.getByRole("button", { name: /Los seis IVs han pasado a 31/ }),
  );
  expect(screen.getByText("IV de PS")).toBeInTheDocument();
  expect(screen.getByText("+21")).toBeInTheDocument();
  expect(
    screen.getByText("Los IVs reales no cambian jugando."),
  ).toBeInTheDocument();
  // Only what matters: no disclaimers, hashes or empty sections.
  expect(screen.queryByText(/Comparar partidas no prueba/)).toBeNull();
  expect(screen.queryByText(/huella/)).toBeNull();
  expect(screen.queryByText(/Registrado en PokeApp/)).toBeNull();
});

it("shows object jumps and what PokeApp already explains", () => {
  mocks.data = overview([
    {
      ...capsules,
      operations: [
        { kind: "delivery", label: "Cápsula Habilidad", at: null, detail: "" },
      ],
      changes: [{ ...capsules.changes[0], justified: 1, unjustified: 4 }],
    },
  ]);
  render(<NoticesDesk />);
  fireEvent.click(screen.getByRole("button", { name: /Objeto con aumento/ }));
  const row = screen
    .getByText("Cápsula Habilidad")
    .closest("li") as HTMLElement;
  expect(within(row).getByText("0")).toBeInTheDocument();
  expect(within(row).getByText("5")).toBeInTheDocument();
  expect(within(row).getByText("1 de PokeApp")).toBeInTheDocument();
  expect(
    screen.getByText("Registrado en PokeApp: Cápsula Habilidad"),
  ).toBeInTheDocument();
  // The row says it all: its reason is not repeated below.
  expect(screen.queryByText("Sin compras registradas.")).toBeNull();
});

it("names low-numbered objects with the notice's own game, never as unidentified", () => {
  // Item #287 is Choice Scarf and #280 Destiny Knot in X/Y and Sun/Moon, but
  // other objects in Gen 3: without the game they were «sin identificar».
  const gear = {
    ...capsules,
    id: "n3",
    title: "Objeto añadido sin origen verificado",
    changes: [
      { ...capsules.changes[0], field: "item_287", item: "Item #287" },
      { ...capsules.changes[0], field: "item_280", item: "Item #280" },
    ],
  };
  for (const game of ["X", "UM"]) {
    mocks.data = overview([{ ...gear, game }]);
    const view = render(<NoticesDesk />);
    fireEvent.click(
      screen.getByRole("button", { name: /sin origen verificado/ }),
    );
    expect(screen.getByText("Pañuelo Elección")).toBeInTheDocument();
    expect(screen.getByText("Lazo Destino")).toBeInTheDocument();
    expect(screen.queryByText(/sin identificar/)).not.toBeInTheDocument();
    view.unmount();
  }
});

it("decides with one click; the observation is optional", () => {
  mocks.data = overview([capsules]);
  render(<NoticesDesk />);
  fireEvent.click(screen.getByRole("button", { name: /Objeto con aumento/ }));
  expect(
    screen.queryByRole("button", { name: /confirmado/i }),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Reabrir" }),
  ).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Inocente" }));
  expect(mocks.execute).toHaveBeenLastCalledWith(
    "/v1/admin/seasons/s/notices/n2/status",
    { status: "justified", note: "Sin observación" },
  );
  fireEvent.change(screen.getByRole("textbox", { name: "Observación" }), {
    target: { value: "  Cápsulas compradas a Ziuela  " },
  });
  fireEvent.click(screen.getByRole("button", { name: "Culpable" }));
  expect(mocks.execute).toHaveBeenLastCalledWith(
    "/v1/admin/seasons/s/notices/n2/status",
    { status: "reviewed", note: "Cápsulas compradas a Ziuela" },
  );
});

it("a decided notice can be reopened", () => {
  mocks.data = overview([{ ...capsules, status: "reviewed" }]);
  render(<NoticesDesk />);
  fireEvent.click(screen.getByRole("button", { name: /^Culpables/ }));
  fireEvent.click(screen.getByRole("button", { name: /Objeto con aumento/ }));
  expect(
    screen.queryByRole("button", { name: "Culpable" }),
  ).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Inocente" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Reabrir" }));
  expect(mocks.execute).toHaveBeenLastCalledWith(
    "/v1/admin/seasons/s/notices/n2/status",
    { status: "pending", note: "" },
  );
});

it("filters by verdict with counts and says when the system is not active yet", () => {
  mocks.data = overview([
    ivs,
    { ...capsules, status: "justified" },
    { ...capsules, id: "n9", title: "Antiguo confirmado", status: "confirmed" },
  ]);
  const { unmount } = render(<NoticesDesk />);
  expect(screen.queryByText("Objeto con aumento sin verificar")).toBeNull();
  // Only two verdicts: an old «confirmed» notice counts as «Inocente».
  expect(
    screen.queryByRole("button", { name: /Revisad|Justificad|Confirmad/ }),
  ).toBeNull();
  expect(
    screen.getByRole("button", { name: "Culpables 0" }),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Inocentes 2" }));
  expect(
    screen.getByText("Objeto con aumento sin verificar"),
  ).toBeInTheDocument();
  expect(screen.getByText("Antiguo confirmado")).toBeInTheDocument();
  expect(screen.queryByText("Los seis IVs han pasado a 31")).toBeNull();
  unmount();
  mocks.data = undefined;
  mocks.error = new ApiError(503, "NOTICES_UNAVAILABLE");
  render(<NoticesDesk />);
  expect(
    screen.getByRole("heading", {
      name: "Los avisos todavía no están activos",
    }),
  ).toBeInTheDocument();
});
