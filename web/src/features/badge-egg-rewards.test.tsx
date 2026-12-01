import {
  cleanup,
  fireEvent,
  render as renderInDom,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { MemoryRouter, useLocation } from "react-router-dom";
import type { ReactElement, ReactNode } from "react";
import { ApiError, api } from "../api/client";
import { BadgeEggRewards, type BadgeEggRewardsRead } from "./badge-egg-rewards";

const mocks = vi.hoisted(() => ({
  trainer: "owner",
  season: "season",
  data: undefined as BadgeEggRewardsRead | undefined,
  error: null as ApiError | null,
  pending: false,
  fetching: false,
  refetch: vi.fn(),
  read: vi.fn(),
}));
function CurrentRoute() {
  const location = useLocation();
  return (
    <output data-testid="review-route" hidden>
      {location.pathname}
      {location.search}
      {location.hash}
    </output>
  );
}
function Router({ children }: { children: ReactNode }) {
  return (
    <MemoryRouter initialEntries={["/entrenadores/owner"]}>
      {children}
      <CurrentRoute />
    </MemoryRouter>
  );
}
const render = (ui: ReactElement) => renderInDom(ui, { wrapper: Router });
vi.mock("../state", () => ({
  useApp: () => ({ me: { trainer_id: mocks.trainer }, season: mocks.season }),
  useRead: (path: string) => {
    mocks.read(path);
    return {
      data: mocks.data,
      error: mocks.error,
      isPending: mocks.pending,
      isFetching: mocks.fetching,
      refetch: mocks.refetch,
    };
  },
}));
const button = () =>
  screen.getByRole("button", { name: "Revisar recompensas de medallas" });
const navigation = (version: string | null = "0.26.22") => {
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(
    version ? `Mozilla/5.0 PokeAppLauncher/${version}` : "Mozilla/5.0",
  );
  const assign = vi.fn();
  vi.spyOn(window, "location", "get").mockReturnValue({
    ...window.location,
    assign,
  });
  return assign;
};
beforeEach(() => {
  vi.clearAllMocks();
  mocks.trainer = "owner";
  mocks.season = "season";
  mocks.error = null;
  mocks.pending = false;
  mocks.fetching = false;
  mocks.refetch.mockResolvedValue({});
  mocks.data = {
    season_id: "season",
    trainer_id: "owner",
    items: [
      { threshold: 2, status: "PENDING" },
      { threshold: 4, status: "PENDING" },
    ],
  };
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("shows pending grants separately from completed deliveries and unearned milestones", () => {
  navigation();
  render(<BadgeEggRewards trainerId="owner" active />);
  expect(mocks.read).toHaveBeenCalledWith(
    "/v1/launcher/seasons/season/badge-eggs",
  );
  expect(screen.getByText("0 de 2 huevos entregados")).toBeVisible();
  const list = screen.getByRole("list", { name: "Huevos por medallas" });
  expect(within(list).getAllByText("Pendiente")).toHaveLength(2);
  expect(within(list).getAllByText("Sin conseguir")).toHaveLength(2);
  expect(within(list).queryByText("Entregado")).not.toBeInTheDocument();
  expect(button()).toBeEnabled();
});

it("only independently completed rewards count as delivered", () => {
  navigation();
  mocks.data!.items = [
    { threshold: 2, status: "COMPLETED" },
    { threshold: 4, status: "RESERVED" },
  ];
  render(<BadgeEggRewards trainerId="owner" active />);
  expect(screen.getByText("1 de 2 huevos entregados")).toBeVisible();
  expect(screen.getByText("Entregado")).toBeVisible();
  expect(screen.getByText("Comprobando")).toBeVisible();
});

it("repeated reviews only refetch GET status and open the fixed native door", async () => {
  const assign = navigation();
  const request = vi.spyOn(api, "request");
  render(<BadgeEggRewards trainerId="owner" active />);
  fireEvent.click(button());
  await waitFor(() =>
    expect(screen.getByTestId("review-route")).toHaveTextContent(
      "/escritorio/recompensas-medallas",
    ),
  );
  fireEvent.click(button());
  await waitFor(() => expect(mocks.refetch).toHaveBeenCalledTimes(2));
  expect(assign).not.toHaveBeenCalled();
  expect(mocks.refetch).toHaveBeenCalledTimes(2);
  expect(request).not.toHaveBeenCalled();
  expect(screen.getByText("0 de 2 huevos entregados")).toBeVisible();
});

it("a review already in flight cannot enqueue another native request", async () => {
  const assign = navigation();
  let done!: () => void;
  mocks.refetch.mockImplementation(
    () =>
      new Promise<void>((resolve) => {
        done = resolve;
      }),
  );
  render(<BadgeEggRewards trainerId="owner" active />);
  fireEvent.click(button());
  expect(button()).toBeDisabled();
  fireEvent.click(button());
  expect(mocks.refetch).toHaveBeenCalledTimes(1);
  expect(assign).not.toHaveBeenCalled();
  expect(screen.getByTestId("review-route")).toHaveTextContent(
    "/entrenadores/owner",
  );
  done();
  await waitFor(() =>
    expect(screen.getByTestId("review-route")).toHaveTextContent(
      "/escritorio/recompensas-medallas",
    ),
  );
  expect(assign).not.toHaveBeenCalled();
});

it("changing account or season while reading cancels the old native navigation", async () => {
  const assign = navigation();
  let done!: () => void;
  mocks.refetch.mockImplementation(
    () =>
      new Promise<void>((resolve) => {
        done = resolve;
      }),
  );
  const view = render(<BadgeEggRewards trainerId="owner" active />);
  fireEvent.click(button());
  mocks.trainer = "different-trainer";
  mocks.season = "other-season";
  view.rerender(<BadgeEggRewards trainerId="owner" active />);
  done();
  await waitFor(() => expect(mocks.refetch).toHaveBeenCalledTimes(1));
  expect(assign).not.toHaveBeenCalled();
  expect(screen.getByTestId("review-route")).toHaveTextContent(
    "/entrenadores/owner",
  );
});

it.each(["0.26.21", null])(
  "%s can refresh status without issuing an unsupported native action",
  async (version) => {
    const assign = navigation(version);
    render(<BadgeEggRewards trainerId="owner" active />);
    expect(
      screen.getByRole("link", { name: "Descargar Launcher" }),
    ).toHaveAttribute("href", "/launcher/download");
    fireEvent.click(button());
    await waitFor(() =>
      expect(screen.getByText(/Estado revisado/)).toBeVisible(),
    );
    expect(mocks.refetch).toHaveBeenCalledTimes(1);
    expect(assign).not.toHaveBeenCalled();
    expect(screen.getByTestId("review-route")).toHaveTextContent(
      "/entrenadores/owner",
    );
    expect(screen.getByText(/0\.26\.22 o posterior/)).toBeVisible();
  },
);

it("has no reward read or action on another trainer, inactive profile or absent season", () => {
  const view = render(<BadgeEggRewards trainerId="rival" active />);
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
  view.rerender(<BadgeEggRewards trainerId="owner" active={false} />);
  mocks.season = "";
  view.rerender(<BadgeEggRewards trainerId="owner" active />);
  expect(mocks.read).not.toHaveBeenCalled();
});

it("does not present another trainer or season's stale rewards as delivered", () => {
  navigation();
  mocks.data = {
    season_id: "other-season",
    trainer_id: "owner",
    items: [{ threshold: 2, status: "COMPLETED" }],
  };
  render(<BadgeEggRewards trainerId="owner" active />);
  expect(screen.getByText(/pendiente de comprobar/)).toBeVisible();
  expect(
    screen.queryByText("1 de 1 huevos entregados"),
  ).not.toBeInTheDocument();
});

it("read failures keep an honest unknown status and allow native diagnosis", async () => {
  const assign = navigation();
  mocks.data = undefined;
  mocks.error = new ApiError(503, "BACKEND_UNAVAILABLE");
  mocks.refetch.mockRejectedValue(mocks.error);
  render(<BadgeEggRewards trainerId="owner" active />);
  expect(screen.getByRole("alert")).toBeVisible();
  expect(screen.getByText(/pendiente de comprobar/)).toBeVisible();
  expect(
    screen.queryByText(/0 de 0 huevos entregados/),
  ).not.toBeInTheDocument();
  fireEvent.click(button());
  await waitFor(() =>
    expect(screen.getByTestId("review-route")).toHaveTextContent(
      "/escritorio/recompensas-medallas",
    ),
  );
  expect(assign).not.toHaveBeenCalled();
});

it("an unearned season has no misleading delivered or pending grant", () => {
  navigation();
  mocks.data!.items = [];
  render(<BadgeEggRewards trainerId="owner" active />);
  expect(
    screen.getByText("Todavía no hay recompensas disponibles."),
  ).toBeVisible();
  expect(screen.getAllByText("Sin conseguir")).toHaveLength(4);
  expect(screen.queryByText("Pendiente")).not.toBeInTheDocument();
});
