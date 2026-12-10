import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, expect, it, vi } from "vitest";
import type { Overview } from "../api/types";
import { ApiError, api } from "../api/client";
import {
  LeagueReplayCard,
  LeagueReplayProvider,
  replayWatchUrl,
  type LeagueReplay,
} from "./league-replays";
import { ParticipantResults } from "./league-results";

const mocks = vi.hoisted(() => ({
  me: { trainer_id: "trainer-a", is_admin: false },
  response: { season_id: "season", items: [] } as unknown,
  request: vi.fn(),
  execute: vi.fn(),
  pending: false,
  uncertain: false,
  error: null as unknown,
  readError: null as unknown,
  readPending: false,
}));
vi.mock("../state", () => ({
  useApp: () => ({ me: mocks.me, season: "season" }),
  useViewer: () => mocks.me.trainer_id,
  queries: { invalidateQueries: vi.fn() },
  useRead: (path: string) =>
    path.includes("/matchdays/")
      ? {
          data: {
            state: "open",
            current_matchday_id: "day",
            results_revision: 3,
            matches: [
              {
                id: "match",
                player_a_id: "player-a",
                player_b_id: "player-b",
                winner_id: "player-a",
              },
            ],
          },
          isPending: false,
          error: null,
        }
      : {
          data: mocks.response,
          isPending: mocks.readPending,
          error: mocks.readError,
        },
}));
vi.mock("../api/client", async (original) => ({
  ...(await original<typeof import("../api/client")>()),
  api: { base: "https://api.example.test", request: mocks.request },
}));
vi.mock("../ui", async (original) => ({
  ...(await original<typeof import("../ui")>()),
  useCommand: () => ({
    pending: mocks.pending,
    uncertain: mocks.uncertain,
    error: mocks.error,
    success: false,
    execute: mocks.execute,
    retry: vi.fn(),
  }),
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
  vi.clearAllMocks();
  mocks.me = { trainer_id: "trainer-a", is_admin: false };
  mocks.response = { season_id: "season", items: [] };
  mocks.pending = false;
  mocks.uncertain = false;
  mocks.error = null;
  mocks.readError = null;
  mocks.readPending = false;
  mocks.execute.mockResolvedValue(true);
  mocks.request.mockResolvedValue({
    player_a: "Showdown A",
    player_b: "Showdown B",
    winner: "Showdown B",
    turns: 24,
  });
});
afterEach(cleanup);
const data = {
  season: { id: "season", name: "ChampionsLocke", status: "active" },
  players: [
    { id: "player-a", trainer_id: "trainer-a", display_name: "Anto" },
    { id: "player-b", trainer_id: "trainer-b", display_name: "Iker" },
  ],
} as unknown as Overview;
const match = {
  id: "match",
  player_a_id: "player-a",
  player_b_id: "player-b",
  winner_id: "player-a",
};
const record = (changes: Partial<LeagueReplay> = {}): LeagueReplay => ({
  id: "replay",
  match_id: "match",
  filename: "battle.html",
  player_a: "A",
  player_b: "B",
  winner: "A",
  uploaded_at: "2026-12-01T10:00:00Z",
  revision: 3,
  watch_url: "/v1/replays/opaque-token/watch",
  can_edit: true,
  ...changes,
});
function file(name = "battle.html", html = "<html>replay bytes</html>") {
  const upload = new File([html], name, { type: "text/html" });
  Object.defineProperty(upload, "text", { value: async () => html });
  return upload;
}
function open() {
  render(<LeagueReplayCard data={data} match={match} dayNumber={1} />);
  fireEvent.click(
    screen.getByRole("button", { name: "Añadir replay: Anto contra Iker" }),
  );
  return screen.getByRole("dialog", { name: "Replay del combate" });
}
it("existing replay opens the server viewer in a new tab; its pencil separately opens editing", () => {
  mocks.response = { season_id: "season", items: [record()] };
  const { container } = render(<LeagueReplayCard data={data} match={match} />);
  const link = screen.getByRole("link", {
    name: "Ver replay: Anto contra Iker",
  });
  expect(link).toHaveAttribute(
    "href",
    "https://api.example.test/v1/replays/opaque-token/watch",
  );
  expect(link).toHaveAttribute("target", "_blank");
  expect(link).toHaveAttribute("rel", "noopener noreferrer");
  const pencil = screen.getByRole("button", {
    name: "Editar replay: Anto contra Iker",
  });
  expect(pencil.closest("a")).toBeNull();
  expect(container.querySelector("button button, a button")).toBeNull();
  fireEvent.click(pencil);
  expect(
    screen.getByRole("dialog", { name: "Replay del combate" }),
  ).toHaveTextContent("battle.html");
});
it("checks the selected file and previews detected metadata without modifying the official winner", async () => {
  const dialog = open();
  expect(
    within(dialog).getByRole("heading", { name: "Anto contra Iker" }),
  ).toBeVisible();
  expect(dialog).toHaveTextContent("JORNADA 1");
  expect(dialog).toHaveTextContent("Resultado registrado: Victoria de Anto");
  expect(within(dialog).getByAltText("Retrato de Anto")).toBeVisible();
  expect(within(dialog).getByAltText("Retrato de Iker")).toBeVisible();
  const upload = file();
  fireEvent.change(
    within(dialog).getByLabelText("Archivo del replay de Pokémon Showdown"),
    { target: { files: [upload] } },
  );
  const preview = await screen.findByRole("region", {
    name: "Vista previa del archivo",
  });
  expect(preview).toHaveTextContent("Showdown A vs Showdown B");
  expect(preview).toHaveTextContent("Showdown B");
  expect(preview).toHaveTextContent("24");
  expect(preview).toHaveTextContent(
    "El resultado oficial se registra por separado",
  );
  expect(screen.getByRole("article")).toHaveTextContent("Victoria de Anto");
  expect(mocks.execute).not.toHaveBeenCalled();
  expect(api.request).toHaveBeenCalledWith(
    "/v1/seasons/season/matches/match/replay/preview",
    expect.objectContaining({ method: "POST" }),
  );
  fireEvent.click(
    within(dialog).getByRole("button", { name: "Guardar replay" }),
  );
  await waitFor(() =>
    expect(mocks.execute).toHaveBeenCalledWith(
      "/v1/seasons/season/matches/match/replay",
      {
        filename: upload.name,
        html: "<html>replay bytes</html>",
        expected_revision: 0,
      },
      "PUT",
    ),
  );
  await waitFor(() =>
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
  );
});
it("uses the stored revision when replacing a replay", async () => {
  mocks.response = { season_id: "season", items: [record()] };
  render(<LeagueReplayCard data={data} match={match} />);
  fireEvent.click(
    screen.getByRole("button", { name: "Editar replay: Anto contra Iker" }),
  );
  fireEvent.change(
    screen.getByLabelText("Archivo del replay de Pokémon Showdown"),
    { target: { files: [file("replacement.htm")] } },
  );
  await screen.findByRole("region", { name: "Vista previa del archivo" });
  fireEvent.click(screen.getByRole("button", { name: "Guardar cambio" }));
  await waitFor(() =>
    expect(mocks.execute).toHaveBeenCalledWith(
      expect.anything(),
      expect.objectContaining({
        expected_revision: 3,
        filename: "replacement.htm",
      }),
      "PUT",
    ),
  );
});
it.each(["trainer-b", "administrator"])(
  "allows the other contender or administrator (%s) to upload",
  (trainer) => {
    mocks.me = { trainer_id: trainer, is_admin: trainer === "administrator" };
    open();
    expect(
      screen.getByLabelText("Archivo del replay de Pokémon Showdown"),
    ).toBeEnabled();
  },
);
it("other viewers can watch but cannot add or correct a replay", () => {
  mocks.me = { trainer_id: "other", is_admin: false };
  render(<LeagueReplayCard data={data} match={match} />);
  expect(
    screen.queryByRole("button", { name: /Editar replay/ }),
  ).not.toBeInTheDocument();
  fireEvent.click(
    screen.getByRole("button", { name: "Consultar replay: Anto contra Iker" }),
  );
  expect(
    screen.queryByLabelText("Archivo del replay de Pokémon Showdown"),
  ).not.toBeInTheDocument();
  expect(screen.getByRole("dialog")).toHaveTextContent(
    "Los entrenadores de este combate y los administradores",
  );
});
it("respects server edit denial and does not offer new uploads after season finish", () => {
  mocks.response = {
    season_id: "season",
    items: [record({ can_edit: false })],
  };
  const view = render(<LeagueReplayCard data={data} match={match} />);
  expect(
    screen.queryByRole("button", { name: /Editar replay/ }),
  ).not.toBeInTheDocument();
  mocks.response = { season_id: "season", items: [] };
  view.rerender(
    <LeagueReplayCard
      data={{ ...data, season: { ...data.season, status: "finished" } }}
      match={match}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: /Consultar replay/ }));
  expect(screen.getByRole("dialog")).toHaveTextContent(
    "se retiran al finalizar",
  );
  expect(
    screen.queryByLabelText("Archivo del replay de Pokémon Showdown"),
  ).not.toBeInTheDocument();
});
it("rejects non-HTML or oversized files before reading/uploading them", async () => {
  const dialog = open();
  const input = within(dialog).getByLabelText(
    "Archivo del replay de Pokémon Showdown",
  );
  fireEvent.change(input, { target: { files: [file("wrong.txt")] } });
  expect(screen.getByRole("alert")).toHaveTextContent(
    "Selecciona el archivo HTML",
  );
  const huge = file();
  Object.defineProperty(huge, "size", { value: 2 * 1024 * 1024 + 1 });
  fireEvent.change(input, { target: { files: [huge] } });
  expect(screen.getByRole("alert")).toHaveTextContent("hasta 2 MB");
  expect(mocks.request).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Guardar replay" })).toBeDisabled();
});
it("does not enable saving an invalid server preview or expose an unsafe HTML viewer", async () => {
  mocks.request.mockRejectedValue(new ApiError(422, "REPLAY_INVALID"));
  open();
  fireEvent.change(
    screen.getByLabelText("Archivo del replay de Pokémon Showdown"),
    { target: { files: [file()] } },
  );
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "no contiene un replay válido",
  );
  expect(screen.getByRole("button", { name: "Guardar replay" })).toBeDisabled();
  for (const url of [
    "javascript:alert(1)",
    "data:text/html,test",
    "https://other.example/v1/replays/t/watch",
    "/v1/replays/t/watch?file=bad",
    "/other/path",
  ])
    expect(replayWatchUrl(url)).toBeUndefined();
});
it("keeps uncertain requests locked and does not close their dialog", async () => {
  mocks.uncertain = true;
  const dialog = open();
  expect(
    within(dialog).getByLabelText("Archivo del replay de Pokémon Showdown"),
  ).toBeDisabled();
  fireEvent.click(within(dialog).getByRole("button", { name: "Cerrar" }));
  expect(screen.getByRole("dialog")).toBeInTheDocument();
});
it("tolerates legacy read mocks and ignores another season's replay records", () => {
  mocks.response = { season: { id: "season" }, rows: [] };
  const view = render(
    <LeagueReplayProvider season="season">
      <LeagueReplayCard data={data} match={match} />
    </LeagueReplayProvider>,
  );
  expect(
    screen.getByRole("button", { name: /Añadir replay: Anto/ }),
  ).toBeVisible();
  mocks.response = { season_id: "other-season", items: [record()] };
  view.rerender(
    <LeagueReplayProvider season="season">
      <LeagueReplayCard data={data} match={match} />
    </LeagueReplayProvider>,
  );
  expect(
    screen.queryByRole("link", { name: /Ver replay/ }),
  ).not.toBeInTheDocument();
});
it("on an open matchday, touching the match chooses its winner (owner 2026-12-02)", () => {
  const { container } = render(
    <ParticipantResults data={data} dayId="day" dayNumber={1} />,
  );
  const card = screen.getByRole("button", {
    name: "Cambiar resultado: Anto contra Iker",
  });
  // The whole card is the result action, as before the replays arrived.
  expect(card).toHaveClass("league-replay-main");
  // Finished (owner 2026-12-10): a badge and the winner's glow, no sentence.
  expect(card).not.toHaveTextContent("Toca para");
  const article = screen.getByRole("article", {
    name: "Combate: Anto contra Iker",
  });
  expect(article).toHaveAttribute("data-state", "done");
  expect(article).toHaveTextContent("Finalizado · Victoria de Anto");
  expect(article).not.toHaveTextContent("JORNADA 1");
  expect(
    within(article).getByText("Anto").closest(".league-replay-trainer"),
  ).toHaveClass("is-winner");
  expect(
    within(article).getByText("Iker").closest(".league-replay-trainer"),
  ).toHaveClass("is-loser");
  fireEvent.click(card);
  expect(screen.getByRole("dialog", { name: "¿Quién ganó?" })).toBeVisible();
  expect(
    screen.queryByRole("dialog", { name: "Replay del combate" }),
  ).not.toBeInTheDocument();
  expect(container.querySelector("button button, a button")).toBeNull();
});
it("on an open matchday the replay keeps its own button in the card's corner", () => {
  render(<ParticipantResults data={data} dayId="day" dayNumber={1} />);
  // No replay yet: one «Añadir replay» button, no duplicate pencil.
  expect(
    screen.queryByRole("button", { name: /Editar replay/ }),
  ).not.toBeInTheDocument();
  fireEvent.click(
    screen.getByRole("button", { name: "Añadir replay: Anto contra Iker" }),
  );
  expect(
    screen.getByRole("dialog", { name: "Replay del combate" }),
  ).toBeVisible();
  expect(
    screen.queryByRole("dialog", { name: "¿Quién ganó?" }),
  ).not.toBeInTheDocument();
});
it("on an open matchday an existing replay is a corner link and stays editable", () => {
  mocks.response = { season_id: "season", items: [record()] };
  render(<ParticipantResults data={data} dayId="day" dayNumber={1} />);
  const link = screen.getByRole("link", {
    name: "Ver replay: Anto contra Iker",
  });
  expect(link).toHaveAttribute(
    "href",
    "https://api.example.test/v1/replays/opaque-token/watch",
  );
  expect(link).toHaveAttribute("target", "_blank");
  fireEvent.click(
    screen.getByRole("button", { name: "Editar replay: Anto contra Iker" }),
  );
  expect(
    screen.getByRole("dialog", { name: "Replay del combate" }),
  ).toBeVisible();
});
it("a pending match says so and invites to choose the winner", () => {
  render(
    <LeagueReplayCard
      data={data}
      match={{ ...match, winner_id: null }}
      dayNumber={1}
      onResult={() => undefined}
    />,
  );
  const article = screen.getByRole("article");
  expect(article).toHaveAttribute("data-state", "pending");
  expect(article).toHaveTextContent("Pendiente");
  expect(article).toHaveTextContent("Toca para elegir el ganador");
  expect(article.querySelector(".is-winner, .is-loser")).toBeNull();
});
