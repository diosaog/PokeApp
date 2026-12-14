import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Model } from "../api/types";
import { Collection } from "./collection";
import {
  BoxLevelButton,
  LEVEL_BOX,
  boxLevelTarget,
  currentMatchday,
  hasLevelCaps,
  useBoxLevel,
} from "./box-level";

const mon = {
  species: "Pokémon #25",
  nickname: "",
  level: 30,
  types: [],
  item: "",
  moves: [],
  is_shiny: false,
  ability: "",
  nature: "",
};
const slot = (location: string, nickname = "") => ({
  location,
  pokemon: { ...mon, nickname },
});

// The own profile's wiring: the state outlives the box and the sync.
function Own({ slots }: { slots: Model<"SlotRead">[] }) {
  const state = useBoxLevel();
  return (
    <Collection
      slots={slots}
      boxAction={{
        box: LEVEL_BOX,
        action: <BoxLevelButton level={55} state={state} />,
      }}
    />
  );
}
const button = () => screen.queryByRole("button", { name: /Subir a nivel 55/ });
const next = () =>
  fireEvent.click(screen.getByRole("button", { name: "Caja siguiente" }));

let agent = "";
const assign = vi.fn();
beforeEach(() => {
  agent = "Electron PokeAppLauncher/0.26.26";
  vi.spyOn(navigator, "userAgent", "get").mockImplementation(() => agent);
  vi.stubGlobal("location", { ...window.location, assign });
});
afterEach(() => {
  cleanup();
  assign.mockReset();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  delete window.__pokeappLauncherBoxLevel;
});

describe("the level", () => {
  it("is the next leader's cap minus three, as in the owner's examples", () => {
    expect(boxLevelTarget("Y", 6, 3)).toBe(55);
    expect(boxLevelTarget("X", 5, 3)).toBe(47);
    expect(
      [0, 1, 2, 3, 4, 5, 6, 7, 8].map((n) => boxLevelTarget("Y", n, 4)),
    ).toEqual([11, 27, 35, 38, 41, 47, 55, 67, 75]);
  });
  it("stays at the matchday's cap until that matchday closes", () => {
    expect([1, 2, 3, 4].map((day) => boxLevelTarget("Y", 7, day))).toEqual([
      27, 41, 55, 67,
    ]);
    expect([5, 6, 7, 8].map((n) => boxLevelTarget("Y", n, 3))).toEqual([
      47, 55, 55, 55,
    ]);
  });
  it("takes the League's current matchday, or names no level", () => {
    const league = (
      current_matchday_id: string | null,
      numbers: number[],
      status = "active",
    ) =>
      currentMatchday({
        season: { id: "s", name: "Liga", status, current_matchday_id },
        days: numbers.map((number) => ({
          id: `d${number}`,
          number,
          status: "closed",
        })),
      });
    expect(league("d3", [1, 2, 3])).toBe(3);
    expect(league(null, [])).toBe(1);
    expect(league(null, [1])).toBeNull();
    expect(league("d9", [1])).toBeNull();
    expect(league("d3", [1, 2, 3], "finished")).toBeNull();
    expect(currentMatchday(undefined)).toBeNull();
    expect(boxLevelTarget("Y", 7, null)).toBeNull();
  });
  it("does not exist for other games or unknown badges", () => {
    expect(boxLevelTarget("OR", 6, 3)).toBeNull();
    expect(boxLevelTarget("Y", null, 3)).toBeNull();
    expect([hasLevelCaps("Y"), hasLevelCaps("US"), hasLevelCaps(null)]).toEqual(
      [true, false, false],
    );
  });
});

describe("«Caja 4»", () => {
  it("shows its button in Box 4 alone", () => {
    render(
      <Own
        slots={[slot("Caja 1 · 1"), slot("Caja 4 · 1"), slot("Caja 7 · 1")]}
      />,
    );
    expect(button()).toBeNull();
    next();
    expect(screen.getByRole("heading", { name: "Caja 4" })).toBeVisible();
    expect(button()).toBeVisible();
    next();
    expect(screen.getByRole("heading", { name: "Caja 7" })).toBeVisible();
    expect(button()).toBeNull();
  });

  it("can be opened while it is still empty", () => {
    render(<Own slots={[slot("Caja 1 · 1")]} />);
    expect(screen.getByText("1 / 2 cajas")).toBeVisible();
    next();
    expect(screen.getByRole("heading", { name: "Caja 4" })).toBeVisible();
    expect(button()).toBeVisible();
  });

  it("asks the Launcher once, with no data and no dialog, and shows its answer", async () => {
    const view = render(<Own slots={[slot("Caja 4 · 1", "Uno")]} />);
    fireEvent.click(button()!);
    const busy = screen.getByRole("button", { name: "Subiendo…" });
    expect(busy).toBeDisabled();
    fireEvent.click(busy);
    expect(assign.mock.calls).toEqual([["/__launcher/box-level"]]);
    await act(async () =>
      window.__pokeappLauncherBoxLevel!({
        ok: true,
        message: "6 Pokémon de la Caja 4 subidos al nivel 55.",
      }),
    );
    expect(screen.getByRole("status")).toHaveTextContent(
      "6 Pokémon de la Caja 4 subidos al nivel 55. Lo verás aquí en cuanto se sincronice.",
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    // The sync that follows keeps Box 4 open and the answer in place.
    view.rerender(
      <Own slots={[slot("Caja 1 · 1"), slot("Caja 4 · 1", "Uno")]} />,
    );
    expect(button()).toBeEnabled();
    expect(screen.getByRole("status")).toBeVisible();
  });

  it("shows why it could not be done and lets the trainer try again", async () => {
    render(<Own slots={[slot("Caja 4 · 1")]} />);
    fireEvent.click(button()!);
    await act(async () =>
      window.__pokeappLauncherBoxLevel!({
        ok: false,
        message: "El emulador está abierto.",
      }),
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      /^El emulador está abierto\.$/,
    );
    fireEvent.click(button()!);
    expect(assign).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("never claims success for an answer it does not understand", async () => {
    render(<Own slots={[slot("Caja 4 · 1")]} />);
    for (const answer of [null, {}, { ok: "yes" }, { ok: 1, message: 3 }]) {
      fireEvent.click(button()!);
      await act(async () => window.__pokeappLauncherBoxLevel!(answer));
      expect(screen.getByRole("alert")).toHaveTextContent(
        "No se pudo saber cómo terminó",
      );
    }
  });

  it("stops waiting for a Launcher that never answers", async () => {
    vi.useFakeTimers();
    render(<Own slots={[slot("Caja 4 · 1")]} />);
    fireEvent.click(button()!);
    await act(async () => vi.advanceTimersByTimeAsync(190000));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "El Launcher no responde",
    );
  });

  it.each([
    ["Mozilla/5.0 Chrome/140", "Abre PokeApp Launcher"],
    // 0.26.25 raised by badges alone: it must not answer this button any more.
    ["Electron PokeAppLauncher/0.26.25", "Tu Launcher es antiguo"],
  ])("explains what is missing in %s", async (where, text) => {
    agent = where;
    render(<Own slots={[slot("Caja 4 · 1")]} />);
    await act(async () => fireEvent.click(button()!));
    expect(screen.getByRole("alert")).toHaveTextContent(text);
    expect(assign).not.toHaveBeenCalled();
  });
});
