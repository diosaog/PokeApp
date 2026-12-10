import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Overview } from "../api/types";
import { writePrefs } from "../preferences";
import { MatchBoard } from "./league-match-board";
import type { LeagueMatch } from "./league-replays";

vi.mock("../state", () => ({
  useApp: () => ({ me: { trainer_id: "t-iker" } }),
}));
afterEach(() => {
  cleanup();
  writePrefs({ matchView: "cards" });
  localStorage.clear();
});

const names = ["Anto", "Aaron", "Iker", "Samu"];
const data = {
  players: names.map((name) => ({
    id: name,
    trainer_id: `t-${name.toLowerCase()}`,
    display_name: name,
  })),
} as unknown as Overview;
// All against all: 6 matches, 3 finished.
const pairs: [string, string, string | null][] = [
  ["Anto", "Aaron", "Anto"],
  ["Iker", "Samu", null],
  ["Anto", "Iker", "Iker"],
  ["Aaron", "Samu", null],
  ["Anto", "Samu", "Samu"],
  ["Aaron", "Iker", null],
];
const matches: LeagueMatch[] = pairs.map(([a, b, winner]) => ({
  id: `${a}-${b}`,
  player_a_id: a,
  player_b_id: b,
  winner_id: winner,
}));
const board = (dayOpen = true, list = matches) =>
  render(
    <MatchBoard data={data} matches={list} dayOpen={dayOpen}>
      {(match) => <article aria-label={match.id}>{match.id}</article>}
    </MatchBoard>,
  );
const shown = () => screen.queryAllByRole("article").map((a) => a.textContent);

it("puts pending matches first and, within each group, the viewer's own", () => {
  board();
  expect(shown()).toEqual([
    "Iker-Samu",
    "Aaron-Iker",
    "Aaron-Samu",
    "Anto-Iker",
    "Anto-Aaron",
    "Anto-Samu",
  ]);
  expect(screen.getByRole("button", { name: "Todos 6" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.getByRole("button", { name: "Pendientes 3" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Finalizados 3" })).toBeVisible();
});

it("filters by state without typing", () => {
  board();
  fireEvent.click(screen.getByRole("button", { name: "Finalizados 3" }));
  expect(shown()).toEqual(["Anto-Iker", "Anto-Aaron", "Anto-Samu"]);
  fireEvent.click(screen.getByRole("button", { name: "Pendientes 3" }));
  expect(shown()).toEqual(["Iker-Samu", "Aaron-Iker", "Aaron-Samu"]);
});

it("one avatar shows that trainer's matches; two show the match between them", () => {
  board();
  const people = screen.getByRole("group", { name: "Entrenadores" });
  fireEvent.click(screen.getByRole("button", { name: "Samu" }));
  expect(shown()).toEqual(["Iker-Samu", "Aaron-Samu", "Anto-Samu"]);
  // The state chips count what the avatar left visible.
  expect(screen.getByRole("button", { name: "Pendientes 2" })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Anto" }));
  expect(shown()).toEqual(["Anto-Samu"]);
  // A third avatar replaces the oldest: Anto and Aaron now.
  fireEvent.click(screen.getByRole("button", { name: "Aaron" }));
  expect(shown()).toEqual(["Anto-Aaron"]);
  expect(screen.getByRole("button", { name: "Samu" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  fireEvent.click(screen.getByRole("button", { name: "Pendientes 0" }));
  expect(shown()).toEqual([]);
  expect(screen.getByText("Ningún combate con este filtro.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Quitar" }));
  expect(shown()).toHaveLength(3);
  expect(people.querySelectorAll('[aria-pressed="true"]')).toHaveLength(0);
});

it("a closed matchday calls unplayed matches «Sin resultado»", () => {
  board(false);
  expect(screen.getByRole("button", { name: "Sin resultado 3" })).toBeVisible();
  expect(screen.queryByRole("button", { name: /Pendientes/ })).toBeNull();
});

const cell = (name: string) => screen.getByRole("button", { name });
const selected = () =>
  within(screen.getByRole("region", { name: "Combate seleccionado" }))
    .queryAllByRole("article")
    .map((a) => a.textContent);
const openGrid = () =>
  fireEvent.click(screen.getByRole("button", { name: "Cuadro" }));

it("shows the cards by default; «Cuadro» is one click away and remembered", () => {
  board();
  expect(screen.getByRole("button", { name: "Tarjetas" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(screen.queryByRole("table")).toBeNull();
  expect(shown()).toHaveLength(6);
  openGrid();
  expect(
    screen.getByRole("table", { name: /Cuadro de la jornada/ }),
  ).toBeVisible();
  expect(screen.getByRole("button", { name: "Cuadro" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  // The avatars only filter the cards: the Cuadro already crosses everyone.
  expect(screen.queryByRole("group", { name: "Entrenadores" })).toBeNull();
  expect(
    JSON.parse(localStorage.getItem("pokeapp.preferences.v1") || "{}"),
  ).toMatchObject({ matchView: "grid" });
  cleanup();
  board();
  expect(screen.getByRole("table")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Tarjetas" }));
  expect(screen.queryByRole("table")).toBeNull();
  expect(shown()).toHaveLength(6);
});

it("reads every cell from its row's side, the viewer's row first", () => {
  board();
  openGrid();
  expect(cell("Anto contra Aaron: ganó Anto")).toHaveTextContent("V");
  expect(cell("Aaron contra Anto: ganó Anto")).toHaveTextContent("D");
  expect(cell("Iker contra Samu: pendiente")).toHaveTextContent("");
  const rows = within(screen.getByRole("table")).getAllByRole("row");
  const sums = (i: number) =>
    [...rows[i].querySelectorAll("td.match-cuadro-sum")].map(
      (td) => td.textContent,
    );
  expect(rows[1]).toHaveTextContent(/Iker\s*Tú/);
  expect(sums(1)).toEqual(["1", "0", "2"]);
  expect(rows[2]).toHaveTextContent("Anto");
  expect(sums(2)).toEqual(["1", "2", "0"]);
  // Nobody plays themselves: four trainers, twelve cells, six matches.
  expect(
    screen.getByRole("table").querySelectorAll("button.match-cuadro-cell"),
  ).toHaveLength(12);
});

it("a cell shows its match beside the Cuadro; the arrows walk the pending ones", () => {
  board();
  openGrid();
  // Opens on the first match to act on: the viewer's own pending one.
  expect(selected()).toEqual(["Iker-Samu"]);
  expect(cell("Iker contra Samu: pendiente")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(cell("Samu contra Iker: pendiente")).toHaveClass("is-mirror");
  fireEvent.click(cell("Anto contra Samu: ganó Samu"));
  expect(selected()).toEqual(["Anto-Samu"]);
  expect(cell("Anto contra Samu: ganó Samu")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  const next = () =>
    fireEvent.click(
      screen.getByRole("button", { name: "Siguiente pendiente" }),
    );
  next();
  expect(selected()).toEqual(["Iker-Samu"]);
  next();
  expect(selected()).toEqual(["Aaron-Iker"]);
  expect(cell("Iker contra Aaron: pendiente")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  next();
  expect(selected()).toEqual(["Aaron-Samu"]);
  next();
  expect(selected()).toEqual(["Iker-Samu"]);
  fireEvent.click(screen.getByRole("button", { name: "Pendiente anterior" }));
  expect(selected()).toEqual(["Aaron-Samu"]);
});

it("state chips dim the other cells and count the whole matchday", () => {
  board();
  fireEvent.click(screen.getByRole("button", { name: "Samu" }));
  expect(screen.getByRole("button", { name: "Pendientes 2" })).toBeVisible();
  openGrid();
  fireEvent.click(screen.getByRole("button", { name: "Finalizados 3" }));
  expect(cell("Aaron contra Samu: pendiente")).toHaveClass("is-dim");
  expect(cell("Anto contra Aaron: ganó Anto")).not.toHaveClass("is-dim");
  expect(screen.getByRole("button", { name: "Pendientes 3" })).toBeVisible();
  // Back to the cards: the avatar picked before still applies.
  fireEvent.click(screen.getByRole("button", { name: "Tarjetas" }));
  expect(screen.getByRole("button", { name: "Pendientes 2" })).toBeVisible();
  expect(shown()).toEqual(["Anto-Samu"]);
});

it("a closed matchday's Cuadro says «sin resultado» and walks every match", () => {
  board(false);
  openGrid();
  expect(cell("Iker contra Samu: sin resultado")).toBeVisible();
  expect(screen.getByRole("columnheader", { name: "Sin res." })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Siguiente" }));
  expect(selected()).toEqual(["Aaron-Iker"]);
  fireEvent.click(screen.getByRole("button", { name: "Anterior" }));
  fireEvent.click(screen.getByRole("button", { name: "Anterior" }));
  expect(selected()).toEqual(["Anto-Samu"]);
});

it("trainers who do not meet this matchday get an empty cell", () => {
  board(true, matches.slice(0, 3));
  openGrid();
  expect(
    screen.queryByRole("button", { name: /^Aaron contra Iker/ }),
  ).toBeNull();
  expect(
    screen.getByRole("table").querySelectorAll("button.match-cuadro-cell"),
  ).toHaveLength(6);
});

it("two trainers keep the cards even if this browser prefers the Cuadro", () => {
  writePrefs({ matchView: "grid" });
  board(true, matches.slice(0, 1));
  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.queryByRole("button", { name: "Cuadro" })).toBeNull();
  expect(shown()).toEqual(["Anto-Aaron"]);
});
