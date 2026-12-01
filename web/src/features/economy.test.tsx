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
import type { Model } from "../api/types";
import { ShopPage } from "./core";
import { Inventory, itemUseLabels, transferLabels } from "./inventory";

const mocks = vi.hoisted(() => ({
  shop: {} as Model<"ShopRead">,
  inventory: {} as Model<"InventoryRead">,
  itemUses: {
    items: [],
    physical_application_enabled: false,
  } as Model<"ItemUseListResponse">,
  transfers: {
    items: [],
    transfer_enabled: false,
  } as Model<"TransferListResponse">,
  execute: vi.fn(),
  paths: vi.fn(),
  reads: vi.fn(),
  uncertain: false,
  trainers: [{ id: "owner", display_name: "Antonio" }] as
    Model<"TrainerRead">[] | undefined,
  board: {
    round: 1,
    has_voucher: true,
    own_official_save: true,
    trainers: [],
  } as Model<"RobberyBoardResponse">,
}));
vi.mock("../state", () => ({
  useApp: () => ({ season: "season", me: { trainer_id: "owner" } }),
  useRead: (path: string, enabled = true) => {
    mocks.reads(path, enabled);
    return {
      data: !enabled
        ? undefined
        : path === "/v1/read/trainers"
          ? mocks.trainers
          : path.endsWith("/shop")
            ? mocks.shop
            : path.endsWith("/robbery/board")
              ? mocks.board
              : path.endsWith("/item-uses")
                ? mocks.itemUses
                : path.endsWith("/transfers")
                  ? mocks.transfers
                  : mocks.inventory,
      isPending: false,
      error: null,
    };
  },
  useOverview: () => ({
    data: { players: [{ trainer_id: "owner", display_name: "Antonio" }] },
  }),
  usePC: () => ({}),
}));
vi.mock("../ui", async (original) => ({
  ...(await original<typeof import("../ui")>()),
  Modal: ({
    children,
    title,
  }: {
    children: React.ReactNode;
    title: string;
  }) => (
    <div role="dialog" aria-label={title}>
      {children}
    </div>
  ),
  useCommand: (paths: string[]) => {
    mocks.paths(paths);
    return {
      pending: false,
      uncertain: mocks.uncertain,
      error: null,
      success: false,
      execute: mocks.execute,
    };
  },
}));
afterEach(cleanup);
beforeEach(() => {
  vi.clearAllMocks();
  mocks.uncertain = false;
  mocks.itemUses = { items: [], physical_application_enabled: false };
  mocks.transfers = { items: [], transfer_enabled: false };
  mocks.trainers = [{ id: "owner", display_name: "Antonio" }];
  mocks.board = {
    round: 1,
    has_voucher: true,
    own_official_save: true,
    trainers: [],
  };
  mocks.execute.mockResolvedValue(true);
  mocks.shop = {
    balance: "9007199254740993",
    season_status: "archived",
    promotions: [],
    items: [
      {
        id: "item",
        code: "blindar_pokemon",
        name: "Escudo",
        category: "competitivos",
        description: "Protección",
        base_price: 30,
      },
    ],
  };
  mocks.inventory = { purchases: [], targets: [], physical_items: true };
});
it.each(Object.entries(itemUseLabels))(
  "shows %s without consuming a physical entitlement",
  (status, label) => {
    mocks.inventory = {
      physical_items: true,
      targets: [],
      purchases: [
        {
          id: "physical",
          shop_item_id: "revive",
          item_name: "Revivir Pokémon",
          item_code: "revivir_pokemon",
          acquisition_type: "paid",
          status: "pending",
          physical_state: status,
          total_price: 12,
          purchased_at: "2026-10-25T10:00:00Z",
        },
      ],
    };
    render(<Inventory />);
    expect(screen.getByText(label)).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Canjear" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Canjeado")).not.toBeInTheDocument();
    expect(mocks.execute).not.toHaveBeenCalled();
  },
);
it("renders exact large and negative wallets and allows explicit post-League purchases", async () => {
  const view = render(
    <MemoryRouter>
      <ShopPage />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Competitivos" }));
  expect(screen.getByText("9007199254740993 PK₽")).toBeInTheDocument();
  expect(screen.getByText(/La Liga ha terminado/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Comprar" }));
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Confirmar compra" }));
  await waitFor(() =>
    expect(mocks.execute).toHaveBeenCalledWith(
      "/v1/seasons/season/shop/purchases",
      { item_id: "item", confirm_base_price: true },
    ),
  );
  mocks.shop.balance = "-9007199254740993";
  view.rerender(
    <MemoryRouter>
      <ShopPage />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Competitivos" }));
  expect(screen.getByText("-9007199254740993 PK₽")).toBeInTheDocument();
  expect(mocks.paths).toHaveBeenCalledWith(
    expect.arrayContaining([
      "/v1/read/seasons/season/shop",
      "/v1/read/seasons/season/league",
    ]),
  );
});
it("says «Saldo insuficiente» before trying when the price exceeds the balance", () => {
  mocks.shop.balance = "20";
  mocks.shop.season_status = "active";
  render(
    <MemoryRouter>
      <ShopPage />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Competitivos" }));
  expect(
    screen.getByRole("button", { name: "Saldo insuficiente" }),
  ).toBeDisabled();
  mocks.shop.balance = "32";
  cleanup();
  render(
    <MemoryRouter>
      <ShopPage />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Competitivos" }));
  expect(screen.getByRole("button", { name: "Comprar" })).toBeEnabled();
});
it("shows pending promotions without inventing activation dates or enabling their price", () => {
  mocks.shop.promotions = [
    {
      id: "offer",
      shop_item_id: "item",
      status: "pending",
      effective_price: 3,
      stock_total: 2,
      stock_used: 0,
      activates_at: null,
      ends_at: null,
    },
  ];
  render(
    <MemoryRouter>
      <ShopPage />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Competitivos" }));
  expect(screen.getByText("Próxima promoción")).toBeInTheDocument();
  expect(screen.getByText(/3 PK₽ · Aún no disponible/)).toBeInTheDocument();
  expect(screen.queryByText(/Desde/)).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Comprar" })).toBeDisabled();
});
it("uses only the authoritative active offer ID for its promotional price", async () => {
  mocks.shop.promotions = [
    {
      id: "offer",
      shop_item_id: "item",
      status: "active",
      effective_price: 3,
      stock_total: 2,
      stock_used: 1,
      activates_at: null,
      ends_at: null,
    },
  ];
  render(
    <MemoryRouter>
      <ShopPage />
    </MemoryRouter>,
  );
  expect(screen.getByRole("button", { name: "Competitivos" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "Competitivos" }));
  expect(
    screen.getByText(/Promoción activa · 1 disponibles/),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Comprar" }));
  expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Confirmar compra" }));
  await waitFor(() =>
    expect(mocks.execute).toHaveBeenCalledWith(
      "/v1/seasons/season/shop/promotions/offer/purchases",
      {},
    ),
  );
});
it("087: a leftover «Blindaje por Robo» voucher is retired, never redeemable", () => {
  mocks.inventory = {
    physical_items: true,
    purchases: [
      {
        id: "gift",
        shop_item_id: "voucher",
        item_name: "Vale de blindaje por robo",
        item_code: "robbery_shield_voucher",
        acquisition_type: "reward",
        status: "pending",
        total_price: 0,
        purchased_at: "2026-10-07T12:00:00Z",
      },
    ],
    targets: [
      {
        pokemon_entity_id: "eligible",
        trainer_id: "owner",
        visibility: "own",
        can_shield: true,
        location: "Equipo 1",
        pokemon: {
          species: "Pikachu",
          nickname: "",
          item: "",
          is_shiny: false,
        },
      },
    ],
  };
  render(<Inventory />);
  expect(screen.getByText(/Comodín retirado/)).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: /Canjear|Usar/ }),
  ).not.toBeInTheDocument();
  expect(mocks.execute).not.toHaveBeenCalled();
});

const robbery = {
  id: "steal",
  shop_item_id: "robar",
  item_name: "Robar Pokémon",
  item_code: "robar_pokemon",
  acquisition_type: "paid",
  status: "pending",
  physical_state: "AVAILABLE",
  total_price: 40,
  purchased_at: "2026-10-25T10:00:00Z",
} as Model<"PurchaseRead">;
const leg = (
  status: Model<"TransferSummary">["status"],
  side: "source" | "destination" = "destination",
) =>
  ({
    authorization_id: "aid",
    side,
    status,
    purchase_id: side === "destination" ? "steal" : null,
    pokemon_entity_id: "rival",
    claimed: false,
    apply_started: false,
    verified: false,
    accepted_save_id: null,
    expires_at: "2026-10-25T11:00:00Z",
    created_at: "2026-10-25T10:00:00Z",
  }) as Model<"TransferSummary">;

it("keeps robbery unavailable unless the backend enables this account", () => {
  mocks.inventory = { purchases: [robbery], targets: [], physical_items: true };
  render(<Inventory />);
  expect(
    screen.getByText(/Ahora mismo no se puede aplicar/),
  ).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Canjear" }),
  ).not.toBeInTheDocument();
});

it("requests an enabled robbery through the paired transfer route only", async () => {
  mocks.transfers = { items: [], transfer_enabled: true };
  mocks.board = {
    round: 2,
    has_voucher: true,
    own_official_save: true,
    trainers: [
      {
        trainer_id: "rival",
        display_name: "Rival",
        status: "available",
        message: null,
        targets: [
          {
            pokemon_entity_id: "free",
            location: "Caja 1 · 1",
            available_at: "2026-10-01T10:00:00Z",
            blocked: null,
            pokemon: {
              species: "Eevee",
              nickname: "",
              item: "",
              is_shiny: false,
            },
          },
          {
            pokemon_entity_id: "shielded",
            location: "Caja 1 · 2",
            available_at: "2026-10-01T10:00:00Z",
            blocked: "shielded",
            message: "Este Pokémon está blindado.",
            pokemon: {
              species: "Mew",
              nickname: "",
              item: "",
              is_shiny: false,
            },
          },
        ],
      },
      {
        trainer_id: "done",
        display_name: "Robado",
        status: "already_robbed",
        message: "Este entrenador ya ha sido robado durante la ronda actual.",
        targets: [],
      },
    ],
  };
  mocks.inventory = { physical_items: true, purchases: [robbery], targets: [] };
  render(<Inventory />);
  fireEvent.click(screen.getByRole("button", { name: "Canjear" }));
  expect(screen.getByText(/Ronda de robos 2/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Robado/ })).toBeDisabled();
  expect(
    screen.getByText(
      "Este entrenador ya ha sido robado durante la ronda actual.",
    ),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Rival/ }));
  expect(screen.getByRole("button", { name: /Mew/ })).toBeDisabled();
  expect(screen.getByText("Este Pokémon está blindado.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Eevee/ }));
  fireEvent.click(screen.getByRole("button", { name: "Sí, robar" }));
  await waitFor(() =>
    expect(mocks.execute).toHaveBeenCalledWith(
      "/v1/seasons/season/shop/purchases/steal/transfer",
      { pokemon_entity_id: "free" },
    ),
  );
  expect(mocks.paths).toHaveBeenCalledWith(
    expect.arrayContaining(["/v1/seasons/season/transfers"]),
  );
});

it("keeps a bought Revivir until the trainer uses it in the Launcher", () => {
  mocks.inventory = {
    physical_items: true,
    targets: [],
    purchases: [
      {
        id: "revive",
        shop_item_id: "revivir",
        item_name: "Revivir Pokémon",
        item_code: "revivir_pokemon",
        acquisition_type: "paid",
        status: "pending",
        total_price: 12,
        purchased_at: "2026-11-09T10:00:00Z",
        physical_state: "AVAILABLE",
      },
    ],
  };
  render(<Inventory />);
  expect(screen.getByText("Objeto disponible")).toBeInTheDocument();
  expect(screen.getByText(/cuando\s+quieras/)).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Canjear" }),
  ).not.toBeInTheDocument();
});

it.each(Object.entries(transferLabels))(
  "shows transfer %s without claiming an unconfirmed robbery",
  (status, label) => {
    mocks.transfers = {
      items: [
        {
          ...leg(status as Model<"TransferSummary">["status"]),
          // A cancelled attempt is listed for a day, with its reason.
          created_at: new Date().toISOString(),
        },
      ],
      transfer_enabled: true,
    };
    mocks.inventory = {
      purchases: [robbery],
      targets: [],
      physical_items: true,
    };
    render(<Inventory />);
    expect(screen.getAllByText(label).length).toBeGreaterThan(0);
    expect(screen.queryAllByText("Robo completado").length > 0).toBe(
      status === "COMMITTED",
    );
    // A cancelled attempt leaves the comodín free for another one.
    expect(screen.queryByRole("button", { name: "Canjear" }) !== null).toBe(
      status === "CANCELLED",
    );
    expect(
      screen.queryByRole("button", { name: "Cancelar robo" }) !== null,
    ).toBe(
      ["REQUESTED", "PREPARING", "WAITING_OTHER", "PENDING_SOURCE"].includes(
        status,
      ),
    );
  },
);

it("tells the victim to use the Launcher and offers no web cancellation", () => {
  mocks.transfers = {
    items: [leg("WAITING_OTHER", "source")],
    transfer_enabled: true,
  };
  render(<Inventory />);
  expect(screen.getByText(/No necesita tu aprobación/)).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Cancelar robo" }),
  ).not.toBeInTheDocument();
});

it("separates the decided robbery from each save's pending delivery", () => {
  mocks.transfers = {
    items: [
      {
        ...leg("COMPETITIVELY_ADJUDICATED", "source"),
        obligation: "DONOR_PHYSICAL_PENDING",
      },
      {
        ...leg("COMPETITIVELY_ADJUDICATED"),
        authorization_id: "other",
        obligation: "RECIPIENT_PHYSICAL_PENDING",
      },
    ],
    transfer_enabled: true,
  };
  render(<Inventory />);
  expect(screen.getAllByText("Robo adjudicado · definitivo")).toHaveLength(2);
  expect(screen.getByText(/Retirada pendiente/)).toBeInTheDocument();
  expect(screen.getByText(/Pendiente de recepción/)).toBeInTheDocument();
  expect(screen.queryAllByText(/Robo completado/)).toHaveLength(0);
  expect(
    screen.queryByRole("button", { name: "Cancelar robo" }),
  ).not.toBeInTheDocument();
  expect(screen.getAllByText(/sin aceptar ni confirmar nada/)).toHaveLength(2);
  expect(screen.getAllByText(/el juego y el emulador cerrados/)).toHaveLength(
    2,
  );
  expect(mocks.execute).not.toHaveBeenCalled();
});

it("keeps a decided robbery automatic even with an older phase label", () => {
  mocks.transfers = {
    items: [
      { ...leg("WAITING_OTHER"), obligation: "RECIPIENT_PHYSICAL_PENDING" },
    ],
    transfer_enabled: true,
  };
  render(<Inventory />);
  expect(screen.getByText("Robo adjudicado · definitivo")).toBeInTheDocument();
  expect(
    screen.queryByText(/Sincronización pendiente en la otra partida/),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Cancelar robo" }),
  ).not.toBeInTheDocument();
  expect(mocks.execute).not.toHaveBeenCalled();
});

it.each(["DONOR_RECOVERY_REQUIRED", "RECIPIENT_RECOVERY_REQUIRED"] as const)(
  "explains %s as assisted review without consent or an automatic retry promise",
  (obligation) => {
    mocks.transfers = {
      items: [{ ...leg("COMPETITIVELY_ADJUDICATED", "source"), obligation }],
      transfer_enabled: true,
    };
    render(<Inventory />);
    expect(
      screen.getByText(/necesita revisión del administrador/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/No tienes que aceptar el robo/),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/reintentará.*automáticamente/),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", {
        name: /Aceptar|Confirmar|Aplicar|Preparar|Cancelar robo/i,
      }),
    ).not.toBeInTheDocument();
    expect(mocks.execute).not.toHaveBeenCalled();
  },
);

it("only opens the automatic sync status in the Launcher, with no acceptance action", () => {
  const agent = vi
    .spyOn(navigator, "userAgent", "get")
    .mockReturnValue("PokeAppLauncher/0.26.19");
  try {
    mocks.transfers = {
      items: [
        {
          ...leg("COMPETITIVELY_ADJUDICATED", "source"),
          obligation: "DONOR_PHYSICAL_PENDING",
        },
      ],
      transfer_enabled: true,
    };
    render(
      <MemoryRouter>
        <Inventory />
      </MemoryRouter>,
    );
    expect(
      screen.getByRole("link", {
        name: "Ver sincronización automática en el Launcher →",
      }),
    ).toHaveAttribute("href", "/escritorio/robos");
    expect(
      screen.queryByRole("button", {
        name: /Aceptar|Confirmar|Aplicar|Preparar|Cancelar robo/i,
      }),
    ).not.toBeInTheDocument();
    expect(mocks.execute).not.toHaveBeenCalled();
  } finally {
    agent.mockRestore();
  }
});

it("2026-11-18: finished robberies, old cancelled attempts and retired comodines leave the inventory", () => {
  mocks.transfers = {
    items: [
      // The victim's side, proven: the robbery is over for this trainer.
      {
        ...leg("RECONCILED", "source"),
        authorization_id: "done",
        obligation: "DONOR_VERIFIED",
      },
      // The robber's side proven while the victim's is still pending.
      {
        ...leg("COMPETITIVELY_ADJUDICATED"),
        authorization_id: "mine",
        purchase_id: "used",
        obligation: "RECIPIENT_VERIFIED",
      },
      { ...leg("CANCELLED"), authorization_id: "old", purchase_id: null },
      // Still in progress: the only one listed.
      {
        ...leg("COMPETITIVELY_ADJUDICATED", "source"),
        authorization_id: "open",
        obligation: "DONOR_PHYSICAL_PENDING",
      },
    ],
    transfer_enabled: true,
  };
  mocks.inventory = {
    physical_items: true,
    purchases: [
      {
        ...robbery,
        id: "shield",
        item_name: "Blindar Pokémon",
        item_code: "blindar_pokemon",
        acquisition_type: "reward",
        status: "cancelled",
      },
    ],
    targets: [],
  };
  render(<Inventory />);
  const section = screen.getByRole("region", { name: "Robos entre guardados" });
  expect(
    within(section).getAllByText(/No necesita tu aprobación/),
  ).toHaveLength(1);
  expect(within(section).getByText(/Retirada pendiente/)).toBeInTheDocument();
  expect(
    within(section).queryByText(/Robo completado/),
  ).not.toBeInTheDocument();
  expect(within(section).queryByText(/Robo cancelado/)).not.toBeInTheDocument();
  expect(screen.queryByText("Blindar Pokémon")).not.toBeInTheDocument();
  expect(screen.queryByText("Cancelado")).not.toBeInTheDocument();
  expect(screen.getByText(/Aún no hay compras/)).toBeInTheDocument();
});

it("withdraws a requested robbery before any application", async () => {
  mocks.transfers = { items: [leg("PENDING_SOURCE")], transfer_enabled: true };
  render(<Inventory />);
  fireEvent.click(screen.getByRole("button", { name: "Cancelar robo" }));
  await waitFor(() =>
    expect(mocks.execute).toHaveBeenCalledWith(
      "/v1/seasons/season/transfers/aid/cancel",
      {},
    ),
  );
});

const unlimited = [
  {
    code: "rare_candy",
    item_id: 50,
    name: "Rare Candy",
    label: "Caramelo Raro",
    description: "Gratis e ilimitado.",
    availability: "unlimited",
  },
  {
    code: "heart_scale",
    item_id: 93,
    name: "Heart Scale",
    label: "Escama Corazón",
    description: "Gratis e ilimitada.",
    availability: "unlimited",
  },
] as Model<"InventoryRead">["unlimited_items"];

it("shows Rare Candy and Heart Scale as compact, infinite and free with no purchase action", () => {
  mocks.inventory = {
    purchases: [],
    targets: [],
    unlimited_items: unlimited,
    physical_items: true,
  };
  render(<Inventory />);
  expect(screen.getByText("Caramelo Raro")).toBeInTheDocument();
  expect(screen.getByText("Escama Corazón")).toBeInTheDocument();
  expect(screen.getAllByText("∞ · Gratis")).toHaveLength(2);
  const add = screen.getAllByRole("button", { name: "Añadir a la bolsa" });
  expect(add).toHaveLength(2);
  // The description stays available to assistive technology.
  expect(add[0]).toHaveAccessibleDescription("Gratis e ilimitado.");
  expect(
    screen.queryByRole("link", { name: "Añadir a la bolsa" }),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Canjear" }),
  ).not.toBeInTheDocument();
  expect(mocks.execute).not.toHaveBeenCalled();
});

it("in a browser, an infinite item opens a popup that points to the Launcher honestly", () => {
  mocks.inventory = {
    purchases: [],
    targets: [],
    unlimited_items: unlimited,
    physical_items: true,
  };
  render(<Inventory />);
  fireEvent.click(
    screen.getAllByRole("button", { name: "Añadir a la bolsa" })[1],
  );
  const dialog = screen.getByRole("dialog", { name: "Escama Corazón" });
  expect(dialog).toHaveTextContent(
    /a la bolsa de tu partida desde PokeApp Launcher/,
  );
  expect(
    screen.getByRole("link", { name: /Descargar Launcher/ }),
  ).toHaveAttribute("href", "/launcher/download");
  expect(mocks.execute).not.toHaveBeenCalled();
});

it("inside the Launcher opens each infinite item in the native popup", () => {
  const agent = vi
    .spyOn(navigator, "userAgent", "get")
    .mockReturnValue("Mozilla/5.0 PokeAppLauncher/0.23.0");
  mocks.inventory = {
    purchases: [],
    targets: [],
    unlimited_items: unlimited,
    physical_items: true,
  };
  // In-app navigation (no reload, the web session stays); the Launcher maps
  // /escritorio/objetos/<item> to its quick-item panel.
  render(
    <MemoryRouter>
      <Inventory />
    </MemoryRouter>,
  );
  const links = screen.getAllByRole("link", { name: "Añadir a la bolsa" });
  expect(links.map((a) => a.getAttribute("href"))).toEqual([
    "/escritorio/objetos/rare_candy",
    "/escritorio/objetos/heart_scale",
  ]);
  expect(mocks.execute).not.toHaveBeenCalled();
  agent.mockRestore();
});

it("offers «Felicidad máxima» only where it works: the native dialog of Launcher 0.26.12+", () => {
  mocks.inventory = {
    purchases: [],
    targets: [],
    unlimited_items: unlimited,
    physical_items: true,
  };
  for (const [agent, native, pc] of [
    ["Mozilla/5.0 PokeAppLauncher/0.26.15", true, true],
    ["Mozilla/5.0 PokeAppLauncher/0.26.14", true, false],
    ["Mozilla/5.0 PokeAppLauncher/0.26.12", true, false],
    ["Mozilla/5.0 PokeAppLauncher/0.26.11", false, false],
    ["Mozilla/5.0 (Windows NT 10.0) Chrome/130", false, false],
  ] as const) {
    const spy = vi.spyOn(navigator, "userAgent", "get").mockReturnValue(agent);
    const { unmount } = render(
      <MemoryRouter>
        <Inventory />
      </MemoryRouter>,
    );
    if (native) {
      expect(
        screen.getByRole("link", { name: "Subir felicidad" }),
      ).toHaveAttribute("href", "/escritorio/felicidad");
      expect(screen.getByText("Felicidad máxima")).toBeInTheDocument();
      // 0.26.15+: the dialog also lists the PC boxes; older ones the party.
      expect(
        document.getElementById("unlimited-felicidad")?.textContent,
      ).toContain(pc ? "de tu equipo o de tus cajas del PC" : "de tu equipo.");
    } else
      expect(screen.queryByText("Felicidad máxima")).not.toBeInTheDocument();
    unmount();
    spy.mockRestore();
  }
  expect(mocks.execute).not.toHaveBeenCalled();
});

// The production API before the Launcher item flow (no `physical_items`):
// the redesigned web must keep its direct redemption exactly as before.
const legacy = (inventory: object) =>
  inventory as unknown as Model<"InventoryRead">;

it("keeps direct revive redemption with an API that predates the Launcher flow", async () => {
  mocks.inventory = legacy({
    purchases: [
      {
        id: "revive",
        shop_item_id: "revivir",
        item_name: "Revivir Pokémon",
        item_code: "revivir_pokemon",
        acquisition_type: "paid",
        status: "pending",
        total_price: 12,
        purchased_at: "2026-10-25T10:00:00Z",
      },
    ],
    targets: [
      {
        pokemon_entity_id: "fallen",
        trainer_id: "owner",
        visibility: "own",
        can_shield: false,
        location: "Caja 7 · 1",
        pokemon: {
          species: "Pikachu",
          nickname: "",
          item: "",
          is_shiny: false,
        },
      },
    ],
  });
  render(<Inventory />);
  expect(screen.getByText("Objeto disponible")).toBeInTheDocument();
  expect(
    screen.queryByText(/aún no está\s+habilitada/),
  ).not.toBeInTheDocument();
  expect(mocks.reads).toHaveBeenCalledWith(
    "/v1/seasons/season/transfers",
    false,
  );
  expect(mocks.reads).not.toHaveBeenCalledWith(
    "/v1/seasons/season/transfers",
    true,
  );
  fireEvent.click(screen.getByRole("button", { name: "Canjear" }));
  fireEvent.click(screen.getByRole("button", { name: /Pikachu/ }));
  fireEvent.click(screen.getByRole("button", { name: "Sí, revivir" }));
  await waitFor(() =>
    expect(mocks.execute).toHaveBeenCalledWith(
      "/v1/seasons/season/shop/purchases/revive/redemptions",
      { pokemon_entity_id: "fallen" },
    ),
  );
});

// 072: an honest Shop and bag delivery through PokeApp Launcher.
const gen7 = ["SN", "MN", "US", "UM"] as const;
const all = ["X", "Y", "OR", "AS", ...gen7] as const;
const objectPurchase = (
  overrides: Partial<Model<"PurchaseRead">>,
): Model<"PurchaseRead"> => ({
  id: "p-object",
  shop_item_id: "item-object",
  item_name: "Objeto Evolutivo",
  item_code: "objeto_evolutivo",
  acquisition_type: "paid",
  status: "pending",
  total_price: 8,
  purchased_at: "2026-10-29T10:00:00Z",
  use: {
    mode: "choice",
    games: [...all],
    compatible: true,
    reason: null,
    options: [],
  },
  ...overrides,
});

it("the Shop offers virtual Mints and Caps in Y and distinguishes ordinary bag objects", () => {
  mocks.shop = {
    balance: "100",
    season_status: "active",
    promotions: [],
    league_game: "Y",
    items: [
      {
        id: "cap",
        code: "chapa_plateada",
        name: "Chapa Plateada",
        category: "crianza",
        description: "Entrena una estadística al máximo.",
        base_price: 6,
        use: {
          mode: "training",
          training_effect: "iv",
          games: [...all],
          compatible: true,
          reason: null,
          options: [],
        },
      },
      {
        id: "mint",
        code: "menta_naturaleza",
        name: "Menta de Naturaleza",
        category: "crianza",
        description: "Cambia la naturaleza.",
        base_price: 6,
        use: {
          mode: "training",
          training_effect: "nature",
          games: [...all],
          compatible: true,
          reason: null,
          options: [],
        },
      },
      {
        id: "capsule",
        code: "capsula_habilidad",
        name: "Cápsula Habilidad",
        category: "crianza",
        description: "Cambia la habilidad.",
        base_price: 6,
        use: {
          mode: "bag",
          games: [...all],
          compatible: true,
          reason: null,
          options: [],
        },
      },
    ],
  };
  render(
    <MemoryRouter>
      <ShopPage />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Crianza" }));
  expect(
    screen.queryByRole("button", { name: "No existe en tu juego" }),
  ).not.toBeInTheDocument();
  expect(screen.getByText(/maximiza un IV real a 31/)).toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "No disponible" }),
  ).not.toBeInTheDocument();
  expect(
    screen.getByText(/cambia la naturaleza real de un Pokémon/),
  ).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "Comprar" })).toHaveLength(3);
  for (const button of screen.getAllByRole("button", { name: "Comprar" }))
    expect(button).toBeEnabled();
  expect(screen.getAllByText("Para tu Pokémon Y")).toHaveLength(3);
  expect(
    screen.getByText(
      /PokeApp Launcher lo añade a la bolsa de tu partida\. Existe en los 8 juegos de 3DS\./,
    ),
  ).toBeInTheDocument();
});

it("072: a pending object is added to the bag from PokeApp Launcher 0.26.8, once", () => {
  mocks.inventory = {
    purchases: [objectPurchase({})],
    targets: [],
    physical_items: true,
    league_game: "Y",
  };
  const { unmount } = render(
    <MemoryRouter>
      <Inventory />
    </MemoryRouter>,
  );
  expect(
    screen.getByText("Se añade a la bolsa de tu partida con PokeApp Launcher."),
  ).toBeInTheDocument();
  unmount();
  for (const [agent, link] of [
    ["Mozilla/5.0 PokeAppLauncher/0.26.8", true],
    ["Mozilla/5.0 PokeAppLauncher/0.26.7", false],
  ] as const) {
    const spy = vi.spyOn(navigator, "userAgent", "get").mockReturnValue(agent);
    const view = render(
      <MemoryRouter>
        <Inventory />
      </MemoryRouter>,
    );
    if (link)
      expect(
        screen.getByRole("link", { name: "Añadir a la bolsa" }),
      ).toHaveAttribute("href", "/escritorio/objetos");
    else
      expect(
        screen.getByText(
          "Actualiza PokeApp Launcher para añadirla a tu bolsa.",
        ),
      ).toBeInTheDocument();
    view.unmount();
    spy.mockRestore();
  }
  expect(mocks.execute).not.toHaveBeenCalled();
});

it("delivered and pending bag objects keep their state, while an old Silver Cap becomes usable", () => {
  mocks.inventory = {
    targets: [],
    physical_items: true,
    league_game: "Y",
    purchases: [
      objectPurchase({
        id: "done",
        status: "used",
        delivery: {
          status: "DELIVERED",
          kind: "bag",
          item_code: "dusk_stone",
          item_name: "Piedra Noche",
          game: "Y",
          finished_at: "2026-10-29T12:00:00Z",
        },
      }),
      objectPurchase({
        id: "going",
        delivery: {
          status: "RESERVED",
          kind: "bag",
          item_code: "fire_stone",
          item_name: "Piedra Fuego",
          game: "Y",
          finished_at: null,
        },
      }),
      objectPurchase({
        id: "cap",
        item_name: "Chapa Plateada",
        item_code: "chapa_plateada",
        use: {
          mode: "bag",
          games: [...gen7],
          compatible: false,
          reason: "ITEM_INCOMPATIBLE_WITH_GAME",
          options: [],
        },
      }),
    ],
  };
  render(
    <MemoryRouter>
      <Inventory />
    </MemoryRouter>,
  );
  expect(screen.getByText("En tu bolsa")).toBeInTheDocument();
  expect(screen.getByText(/Piedra Noche · Pokémon Y · /)).toBeInTheDocument();
  expect(screen.getByText("Entregándose")).toBeInTheDocument();
  expect(
    screen.getByText("PokeApp Launcher la está añadiendo a tu bolsa."),
  ).toBeInTheDocument();
  expect(
    screen.getByText(
      /Usa Chapa Plateada desde tu inventario en PokeApp Launcher 0.26.9 o posterior\./,
    ),
  ).toBeInTheDocument();
  expect(screen.queryByText("Sin canje disponible.")).not.toBeInTheDocument();
});

it.each([
  ["menta_naturaleza", "Menta de Naturaleza", "nature"],
  ["chapa_plateada", "Chapa Plateada", "iv"],
  ["chapa_dorada", "Chapa Dorada", "ivs"],
] as const)(
  "virtual %s opens its native wizard only in Launcher 0.26.9 or later",
  (code, name, effect) => {
    mocks.inventory = {
      targets: [],
      physical_items: true,
      league_game: "Y",
      purchases: [
        objectPurchase({
          item_code: code,
          item_name: name,
          use: {
            mode: "training",
            training_effect: effect,
            games: [...all],
            compatible: true,
            reason: null,
            options: [],
          },
        }),
      ],
    };
    for (const version of ["0.26.8", "0.26.9", "0.27.0"]) {
      const agent = vi
        .spyOn(navigator, "userAgent", "get")
        .mockReturnValue(`Mozilla/5.0 PokeAppLauncher/${version}`);
      const view = render(
        <MemoryRouter>
          <Inventory />
        </MemoryRouter>,
      );
      if (version === "0.26.8") {
        expect(
          screen.getByText(new RegExp(`Actualiza PokeApp Launcher.*${name}`)),
        ).toBeInTheDocument();
        expect(
          screen.queryByRole("link", { name: `Usar ${name}` }),
        ).not.toBeInTheDocument();
      } else
        expect(
          screen.getByRole("link", { name: `Usar ${name}` }),
        ).toHaveAttribute("href", `/escritorio/entrenamiento/${code}`);
      expect(
        screen.queryByRole("link", { name: "Añadir a la bolsa" }),
      ).not.toBeInTheDocument();
      view.unmount();
      agent.mockRestore();
    }
    expect(mocks.execute).not.toHaveBeenCalled();
  },
);

it("072: Captura Extra is used once from the inventory, not sent to the bag", async () => {
  mocks.inventory = {
    targets: [],
    physical_items: true,
    purchases: [
      objectPurchase({
        id: "capture",
        item_name: "Captura Extra",
        item_code: "captura_extra",
        use: {
          mode: "permission",
          games: [...all],
          compatible: true,
          reason: null,
          options: [],
        },
      }),
    ],
  };
  render(
    <MemoryRouter>
      <Inventory />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Usar" }));
  await waitFor(() =>
    expect(mocks.execute).toHaveBeenCalledWith(
      "/v1/seasons/season/shop/purchases/capture/use",
      {},
    ),
  );
});

it("reserved virtual training stays separate from a bag delivery and opens its recovery panel", () => {
  mocks.inventory = {
    targets: [],
    physical_items: true,
    league_game: "Y",
    purchases: [
      objectPurchase({
        id: "old-purchase",
        item_code: "chapa_plateada",
        item_name: "Chapa Plateada",
        purchase_season_id: "old-season",
        training_status: "RESERVED",
        use: {
          mode: "training",
          training_effect: "iv",
          games: [...all],
          compatible: true,
          reason: null,
          options: [],
        },
      }),
    ],
  };
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(
    "Mozilla/5.0 PokeAppLauncher/0.26.9",
  );
  render(
    <MemoryRouter>
      <Inventory />
    </MemoryRouter>,
  );
  expect(screen.getByText("Aplicándose")).toBeInTheDocument();
  expect(
    screen.getByRole("link", { name: "Comprobar aplicación" }),
  ).toHaveAttribute("href", "/escritorio/entrenamiento/chapa_plateada");
  expect(screen.queryByText("Entregándose")).not.toBeInTheDocument();
  expect(mocks.execute).not.toHaveBeenCalled();
});
