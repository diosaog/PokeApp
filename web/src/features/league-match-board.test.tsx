import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Overview } from "../api/types";
import { MatchBoard } from "./league-match-board";
import type { LeagueMatch } from "./league-replays";

vi.mock("../state", () => ({
  useApp: () => ({ me: { trainer_id: "t-iker" } }),
}));
afterEach(cleanup);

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
const board = (dayOpen = true) =>
  render(
    <MatchBoard data={data} matches={matches} dayOpen={dayOpen}>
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
