import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";
import type { Overview } from "../api/types";
import { completedLeagueMatches, Rivalries } from "./league-rivals";
const mocks = vi.hoisted(() => ({
  me: { trainer_id: "trainer-a", is_admin: false },
  replays: [] as Record<string, unknown>[],
}));
vi.mock("../state", () => ({
  useApp: () => ({ me: mocks.me, season: "season" }),
  useRead: () => ({
    data: { season_id: "season", items: mocks.replays },
    isPending: false,
    error: null,
  }),
  useOverview: vi.fn(),
  queries: { invalidateQueries: vi.fn() },
  useViewer: () => mocks.me.trainer_id,
}));
beforeAll(() => {
  HTMLDialogElement.prototype.showModal ??= function () {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close ??= function () {
    this.removeAttribute("open");
  };
});
beforeEach(() => {
  mocks.me = { trainer_id: "trainer-a", is_admin: false };
  mocks.replays = [];
});
afterEach(cleanup);
function fixture(): Overview {
  const match = (
    id: string,
    a: string,
    b: string,
    winner: string | null,
    day = "day-1",
    status = "completed",
  ) => ({
    id,
    player_a_id: a,
    player_b_id: b,
    winner_id: winner,
    matchday_id: day,
    status,
    division_id: "division",
  });
  return {
    season: {
      id: "season",
      name: "ChampionsLocke",
      status: "active",
      current_matchday_id: "day-2",
    },
    players: [
      {
        id: "player-a",
        trainer_id: "trainer-a",
        display_name: "Anto",
        status: "active",
      },
      {
        id: "player-b",
        trainer_id: "trainer-b",
        display_name: "Iker",
        status: "retired",
      },
      {
        id: "player-c",
        trainer_id: "trainer-c",
        display_name: "Samu",
        status: "active",
      },
      {
        id: "player-d",
        trainer_id: "trainer-d",
        display_name: "Aaron",
        status: "active",
      },
    ],
    days: [
      { id: "day-1", number: 1, status: "closed" },
      { id: "day-2", number: 2, status: "open" },
      { id: "cancelled", number: 3, status: "cancelled" },
    ],
    matches: [
      match("one", "player-a", "player-b", "player-a"),
      match("two", "player-b", "player-a", "player-b", "day-2"),
      match("three", "player-c", "player-a", "player-a"),
      match("pending", "player-a", "player-d", null, "day-2", "scheduled"),
      match("void", "player-a", "player-b", "player-a", "day-1", "void"),
      match("wrong-winner", "player-a", "player-b", "player-c"),
      match("unknown-player", "player-a", "outside-season", "player-a"),
      match(
        "unknown-day",
        "player-a",
        "player-b",
        "player-a",
        "outside-season",
      ),
      match("cancelled-day", "player-a", "player-b", "player-a", "cancelled"),
      match("self", "player-a", "player-a", "player-a"),
      match("incomplete", "player-a", "player-b", null),
      match("one", "player-a", "player-b", "player-a"),
    ],
    divisions: [],
    memberships: [],
    snapshots: [],
    points: [],
    locks: [],
    balance: null,
  } as unknown as Overview;
}
it("counts season-player IDs once and excludes invalid, cancelled, void and incomplete matches", () => {
  expect(completedLeagueMatches(fixture()).map((m) => m.id)).toEqual([
    "one",
    "two",
    "three",
  ]);
});
it("defaults to the authenticated participant, preserves retired opponents and labels both sides explicitly", () => {
  render(<Rivalries data={fixture()} />);
  expect(screen.getByLabelText("Entrenador")).toHaveValue("player-a");
  const summary = screen.getByLabelText("Balance de Anto");
  expect(summary).toHaveTextContent("3Combates2Victorias1Derrotas");
  const iker = screen.getByRole("button", {
    name: "Anto contra Iker: 1 victorias, 1 derrotas",
  });
  expect(iker).toHaveTextContent("Retirado");
  expect(within(iker).getByText("Victorias")).toBeVisible();
  expect(within(iker).getByText("Derrotas")).toBeVisible();
  expect(screen.getByText(/todavía provisionales/)).toBeVisible();
});
it("keeps no-duel cards neutral and recalculates the entire balance when changing trainer", () => {
  const { container } = render(<Rivalries data={fixture()} />);
  const aaron = screen.getByRole("button", {
    name: "Anto contra Aaron: 0 victorias, 0 derrotas",
  });
  expect(aaron).toHaveTextContent("Sin enfrentamientos");
  expect(aaron.querySelector(".league-rival-bar")).toHaveClass("is-empty");
  expect(aaron.querySelectorAll(".league-rival-bar span")).toHaveLength(0);
  fireEvent.change(screen.getByLabelText("Entrenador"), {
    target: { value: "player-b" },
  });
  expect(screen.getByLabelText("Balance de Iker")).toHaveTextContent(
    "2Combates1Victorias1Derrotas",
  );
  expect(container.querySelectorAll(".league-rival-card")).toHaveLength(3);
  expect(
    screen.getByRole("button", {
      name: "Iker contra Anto: 1 victorias, 1 derrotas",
    }),
  ).toBeVisible();
});
it("opens only this pair's encounters in latest-jornada order, with external replay links", () => {
  mocks.replays = [
    {
      id: "replay",
      match_id: "two",
      revision: 1,
      watch_url: "/v1/replays/test-token/watch",
      can_edit: true,
    },
  ];
  render(<Rivalries data={fixture()} />);
  fireEvent.click(
    screen.getByRole("button", {
      name: "Anto contra Iker: 1 victorias, 1 derrotas",
    }),
  );
  const dialog = screen.getByRole("dialog", { name: "Anto contra Iker" });
  expect(within(dialog).getAllByRole("article")).toHaveLength(2);
  expect(
    within(dialog)
      .getAllByText(/JORNADA/)
      .map((el) => el.textContent),
  ).toEqual(["JORNADA 2", "JORNADA 1"]);
  const link = within(dialog).getByRole("link", {
    name: "Ver replay: Iker contra Anto",
  });
  expect(link).toHaveAttribute("target", "_blank");
  expect(link).toHaveAttribute(
    "href",
    expect.stringContaining("/v1/replays/test-token/watch"),
  );
});
it("uses a season participant as fallback for an administrator who is not in this League", () => {
  mocks.me = { trainer_id: "admin-outside", is_admin: true };
  render(<Rivalries data={fixture()} />);
  expect(screen.getByLabelText("Entrenador")).toHaveValue("player-a");
});
