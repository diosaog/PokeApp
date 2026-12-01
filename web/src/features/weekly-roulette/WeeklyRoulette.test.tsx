import { StrictMode } from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
  type Mock,
} from "vitest";
import { WeeklyRoulette } from "./WeeklyRoulette";
import {
  confirmedRouletteReceipt,
  sameRoulettePeriod,
  RouletteRequestError,
  type RouletteDrawRequest,
  type RouletteRead,
  type RouletteReceipt,
  type RouletteReward,
  type WeeklyRouletteProps,
} from "./contracts";
import {
  ROULETTE_DURATION_MS,
  rouletteOffset,
  ROULETTE_START_INDEX,
  ROULETTE_WINNER_INDEX,
} from "./animation";

const mocks = vi.hoisted(() => ({
  reduced: false,
  audio: {
    arm: vi.fn(async () => {}),
    start: vi.fn(),
    tick: vi.fn(),
    reveal: vi.fn(),
    stop: vi.fn(),
    dispose: vi.fn(),
  },
}));
vi.mock("../../preferences", () => ({ useReducedMotion: () => mocks.reduced }));
vi.mock("./roulette-sound", () => ({ createRouletteAudio: () => mocks.audio }));

// Deliberately synthetic fixtures. They configure no real reward or probability.
const catalog: RouletteReward[] = [
  { id: "fixture-common", name: "Prueba común", tier: "common" },
  { id: "fixture-rare", name: "Prueba rara", tier: "rare" },
];
const result: RouletteReceipt = {
  spin_id: "fixture-spin",
  configuration_id: "fixture-config",
  period_start: "2026-11-29T23:00:00Z",
  week_ends_at: "2026-12-06T23:00:00Z",
  reward: { id: "fixture-result", name: "Resultado de prueba", tier: "epic" },
  delivery_status: "pending",
};
const read: RouletteRead = {
  period_start: result.period_start,
  available: true,
  available_at: result.period_start,
  last_draw: null,
};
const geometry = { viewportWidth: 640, cardWidth: 148, gap: 12 };
const oldRequest: RouletteDrawRequest = {
  configuration_id: result.configuration_id,
  idempotency_key: "019a0000-0000-4000-8000-000000000001",
};

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

type TestProps = Omit<
  WeeklyRouletteProps,
  "drawPort" | "onPendingChange" | "onReceipt"
> & {
  drawPort: {
    draw: Mock<(request: RouletteDrawRequest) => Promise<RouletteReceipt>>;
    recover: Mock<
      (request: RouletteDrawRequest) => Promise<RouletteReceipt | null>
    >;
  };
  onPendingChange: Mock<(pending: RouletteDrawRequest | null) => Promise<void>>;
  onReceipt: Mock<(receipt: RouletteReceipt) => Promise<void>>;
};

function props(overrides: Partial<TestProps> = {}): TestProps {
  return {
    catalog,
    configuration: { id: result.configuration_id, enabled: true },
    read,
    drawPort: {
      draw: vi.fn(async (_request: RouletteDrawRequest) => result),
      recover: vi.fn(
        async (
          _request: RouletteDrawRequest,
        ): Promise<RouletteReceipt | null> => null,
      ),
    },
    onPendingChange: vi.fn(async (_pending: RouletteDrawRequest | null) => {}),
    onReceipt: vi.fn(async (_receipt: RouletteReceipt) => {}),
    ...overrides,
  };
}

let frames: Map<number, FrameRequestCallback>;
let nextFrame: number;
function frame(time: number) {
  act(() => {
    const callbacks = [...frames.values()];
    frames.clear();
    callbacks.forEach((callback) => callback(time));
  });
}

beforeEach(() => {
  mocks.reduced = false;
  Object.values(mocks.audio).forEach((fn) => fn.mockClear());
  frames = new Map();
  nextFrame = 0;
  vi.stubGlobal(
    "requestAnimationFrame",
    vi.fn((callback: FrameRequestCallback) => {
      frames.set(++nextFrame, callback);
      return nextFrame;
    }),
  );
  vi.stubGlobal(
    "cancelAnimationFrame",
    vi.fn((id: number) => frames.delete(id)),
  );
  vi.spyOn(document, "hidden", "get").mockReturnValue(false);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("hidden weekly roulette", () => {
  it("has no default rewards or actionable draw without an explicit configuration/controller", () => {
    render(<WeeklyRoulette />);
    expect(screen.getByRole("button", { name: "Próximamente" })).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Todavía no hay recompensas configuradas",
    );
    expect(screen.getByLabelText("Rarezas")).toHaveTextContent(
      "ComúnRaroÉpicoLegendario",
    );
    expect(mocks.audio.arm).not.toHaveBeenCalled();
  });

  it("accepts the unconfigured backend DTO with a null configuration id", () => {
    render(
      <WeeklyRoulette
        {...props({ catalog: [], configuration: { id: null, enabled: false } })}
      />,
    );
    expect(screen.getByRole("button", { name: "Próximamente" })).toBeDisabled();
  });

  it("requires server eligibility even if the displayed availability is in the past", () => {
    const input = props({
      read: { ...read, available: false, available_at: "2020-01-01T00:00:00Z" },
    });
    render(<WeeklyRoulette {...input} />);
    expect(
      screen.getByRole("button", { name: "Apertura no disponible" }),
    ).toBeDisabled();
    expect(input.drawPort.draw).not.toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent("hora de Madrid");
  });

  it("persists one request before sending, suppresses duplicate clicks and centres the immutable server winner", async () => {
    const draw = deferred<RouletteReceipt>();
    const input = props();
    input.drawPort.draw.mockImplementation(() => draw.promise);
    render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    fireEvent.click(
      screen.getByRole("button", { name: "Confirmando apertura…" }),
    );
    await waitFor(() => expect(input.drawPort.draw).toHaveBeenCalledTimes(1));
    const request = input.drawPort.draw.mock.calls[0][0];
    expect(input.onPendingChange).toHaveBeenCalledWith(request);
    expect(input.onPendingChange.mock.invocationCallOrder[0]).toBeLessThan(
      input.drawPort.draw.mock.invocationCallOrder[0],
    );
    expect(
      screen.queryByRole("heading", { name: result.reward.name }),
    ).not.toBeInTheDocument();
    await act(async () => draw.resolve(result));
    await screen.findByRole("button", { name: "Omitir animación" });
    const saved = input.onReceipt.mock.calls[0][0];
    expect(saved.reward).toEqual(result.reward);
    expect(Object.isFrozen(saved)).toBe(true);
    expect(Object.isFrozen(saved.reward)).toBe(true);
    frame(0);
    frame(ROULETTE_DURATION_MS);
    expect(
      screen.getByRole("heading", { name: result.reward.name }),
    ).toBeInTheDocument();
    expect(document.querySelector(".weekly-roulette-strip")).toHaveStyle({
      transform: `translate3d(${rouletteOffset(ROULETTE_WINNER_INDEX, geometry)}px, 0, 0)`,
    });
    expect(input.onPendingChange).toHaveBeenLastCalledWith(null);
    expect(
      screen.getByRole("button", { name: "Apertura completada" }),
    ).toBeDisabled();
    expect(mocks.audio.reveal).toHaveBeenCalledExactlyOnceWith("epic");
    const revealOrder = mocks.audio.reveal.mock.invocationCallOrder[0];
    expect(
      mocks.audio.stop.mock.invocationCallOrder.every(
        (order) => order < revealOrder,
      ),
    ).toBe(true);
  });

  it("does not put the winner under the needle while confirmation persistence is still pending", async () => {
    const storage = deferred<void>();
    const input = props({ onReceipt: vi.fn(() => storage.promise) });
    render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    await waitFor(() => expect(input.onReceipt).toHaveBeenCalledTimes(1));
    expect(
      screen.getByRole("button", { name: "Confirmando apertura…" }),
    ).toBeDisabled();
    expect(document.querySelector(".weekly-roulette-strip")).toHaveStyle({
      transform: `translate3d(${rouletteOffset(ROULETTE_START_INDEX, geometry)}px, 0, 0)`,
    });
    expect(mocks.audio.start).not.toHaveBeenCalled();
    expect(mocks.audio.reveal).not.toHaveBeenCalled();
    await act(async () => storage.resolve());
    await screen.findByRole("button", { name: "Omitir animación" });
  });

  it("skip reveals that same receipt once and preserves the reveal sound tail", async () => {
    const input = props();
    render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Omitir animación" }),
    );
    expect(
      screen.getByRole("heading", { name: result.reward.name }),
    ).toBeInTheDocument();
    expect(frames.size).toBe(0);
    expect(input.drawPort.draw).toHaveBeenCalledTimes(1);
    expect(mocks.audio.reveal).toHaveBeenCalledTimes(1);
    expect(mocks.audio.stop.mock.invocationCallOrder.at(-1)).toBeLessThan(
      mocks.audio.reveal.mock.invocationCallOrder[0],
    );
  });

  it("reduced motion presents the identical confirmed result without frames or spinning audio", async () => {
    mocks.reduced = true;
    render(<WeeklyRoulette {...props()} />);
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    await screen.findByRole("heading", { name: result.reward.name });
    expect(frames.size).toBe(0);
    expect(mocks.audio.start).not.toHaveBeenCalled();
    expect(mocks.audio.reveal).toHaveBeenCalledExactlyOnceWith("epic");
    expect(mocks.audio.stop.mock.invocationCallOrder.at(-1)).toBeLessThan(
      mocks.audio.reveal.mock.invocationCallOrder[0],
    );
  });

  it("never waits for audio permission before animating or showing its confirmed result", async () => {
    mocks.audio.arm.mockImplementationOnce(() => new Promise<void>(() => {}));
    const input = props();
    render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Omitir animación" }),
    );
    expect(
      screen.getByRole("heading", { name: result.reward.name }),
    ).toBeInTheDocument();
    expect(input.drawPort.draw).toHaveBeenCalledTimes(1);
    expect(mocks.audio.start).not.toHaveBeenCalled();
    expect(mocks.audio.reveal).not.toHaveBeenCalled();
  });

  it("retains the key after a timeout and recovers the committed result instead of drawing again", async () => {
    mocks.reduced = true;
    const input = props();
    input.drawPort.draw.mockRejectedValueOnce(new Error("network timeout"));
    input.drawPort.recover.mockResolvedValue(result);
    render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    const recover = await screen.findByRole("button", {
      name: "Comprobar apertura",
    });
    const original = input.drawPort.draw.mock.calls[0][0];
    expect(input.onPendingChange).not.toHaveBeenCalledWith(null);
    fireEvent.click(recover);
    await screen.findByRole("heading", { name: result.reward.name });
    expect(input.drawPort.recover).toHaveBeenCalledExactlyOnceWith(original);
    expect(input.drawPort.draw).toHaveBeenCalledTimes(1);
  });

  it("authoritative recovery with no receipt retries only the same stored request", async () => {
    mocks.reduced = true;
    const input = props({ read: { ...read, pending_draw: oldRequest } });
    render(<WeeklyRoulette {...input} />);
    expect(input.drawPort.draw).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Comprobar apertura" }));
    await screen.findByRole("heading", { name: result.reward.name });
    expect(input.drawPort.recover).toHaveBeenCalledExactlyOnceWith(oldRequest);
    expect(input.drawPort.draw).toHaveBeenCalledExactlyOnceWith(oldRequest);
  });

  it("does not contact the draw port until pending persistence succeeds, then reuses that key", async () => {
    mocks.reduced = true;
    const input = props();
    input.onPendingChange.mockRejectedValueOnce(
      new Error("storage unavailable"),
    );
    render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    const recover = await screen.findByRole("button", {
      name: "Comprobar apertura",
    });
    const retained = input.onPendingChange.mock.calls[0][0];
    expect(input.drawPort.draw).not.toHaveBeenCalled();
    expect(input.drawPort.recover).not.toHaveBeenCalled();
    fireEvent.click(recover);
    await screen.findByRole("heading", { name: result.reward.name });
    expect(input.drawPort.draw).toHaveBeenCalledExactlyOnceWith(retained);
  });

  it("retries receipt persistence without another server draw or recovery", async () => {
    mocks.reduced = true;
    const input = props();
    input.onReceipt.mockRejectedValueOnce(new Error("storage unavailable"));
    render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Guardar resultado confirmado",
      }),
    );
    await screen.findByRole("button", { name: "Apertura completada" });
    expect(input.drawPort.draw).toHaveBeenCalledTimes(1);
    expect(input.drawPort.recover).not.toHaveBeenCalled();
    expect(input.onReceipt).toHaveBeenCalledTimes(2);
    expect(input.onPendingChange).toHaveBeenLastCalledWith(null);
  });

  it("can recover after config was disabled and accepts the linked result from another configuration", async () => {
    mocks.reduced = true;
    const otherConfigResult = {
      ...result,
      configuration_id: "previous-configuration",
    };
    const input = props({
      configuration: { id: "new-disabled-config", enabled: false },
      catalog: [],
      read: { ...read, pending_draw: oldRequest },
    });
    input.drawPort.recover.mockResolvedValue(otherConfigResult);
    render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Comprobar apertura" }));
    await screen.findByRole("heading", { name: result.reward.name });
    expect(input.drawPort.draw).not.toHaveBeenCalled();
    expect(input.onReceipt).toHaveBeenCalledWith(otherConfigResult);
  });

  it("does not retry a not-yet-drawn request against a changed/disabled configuration", async () => {
    const input = props({
      configuration: null,
      read: { ...read, pending_draw: oldRequest },
    });
    render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Comprobar apertura" }));
    await screen.findByRole("button", {
      name: "Reintentar con la misma solicitud",
    });
    expect(input.drawPort.draw).not.toHaveBeenCalled();
    expect(input.onPendingChange).not.toHaveBeenCalledWith(null);
  });

  it("displays a historical linked receipt without animating or inventing eligibility", async () => {
    const history = {
      ...result,
      period_start: "2026-11-22T23:00:00Z",
      week_ends_at: "2026-11-29T23:00:00Z",
    };
    const input = props({
      read: { ...read, available: false, pending_draw: oldRequest },
    });
    input.drawPort.recover.mockResolvedValue(history);
    render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Comprobar apertura" }));
    await screen.findByRole("heading", { name: result.reward.name });
    expect(screen.getByText("APERTURA RECUPERADA")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Omitir animación" }),
    ).not.toBeInTheDocument();
    expect(mocks.audio.start).not.toHaveBeenCalled();
    expect(mocks.audio.reveal).not.toHaveBeenCalled();
    expect(
      document.querySelector(".weekly-roulette-particles"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Apertura completada" }),
    ).toBeDisabled();
  });

  it("blocks another draw of the same period, then accepts a newly eligible server period", async () => {
    mocks.reduced = true;
    const input = props();
    const view = render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    await screen.findByRole("heading", { name: result.reward.name });
    view.rerender(
      <WeeklyRoulette
        {...input}
        read={{ ...read, available: true, last_draw: result }}
      />,
    );
    expect(
      screen.getByRole("button", { name: "Apertura completada" }),
    ).toBeDisabled();
    view.rerender(
      <WeeklyRoulette
        {...input}
        read={{
          ...read,
          period_start: result.week_ends_at,
          available_at: result.week_ends_at,
          last_draw: result,
        }}
      />,
    );
    expect(
      screen.getByRole("button", { name: "Abrir caja semanal" }),
    ).toBeEnabled();
    expect(input.drawPort.draw).toHaveBeenCalledTimes(1);
  });

  it("retains uncertainty on a malformed result and never manufactures a prize", async () => {
    const input = props();
    input.drawPort.draw.mockResolvedValue({
      ...result,
      delivery_status: "delivered",
    } as unknown as RouletteReceipt);
    render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    await screen.findByRole("button", { name: "Comprobar apertura" });
    expect(input.onReceipt).not.toHaveBeenCalled();
    expect(input.onPendingChange).not.toHaveBeenCalledWith(null);
    expect(mocks.audio.start).not.toHaveBeenCalled();
  });

  it("stops frames/audio when hidden and reveals the known result silently with no catch-up ticks", async () => {
    render(<WeeklyRoulette {...props()} />);
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    await screen.findByRole("button", { name: "Omitir animación" });
    frame(0);
    frame(1_500);
    mocks.audio.tick.mockClear();
    vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    fireEvent(document, new Event("visibilitychange"));
    expect(
      screen.getByRole("heading", { name: result.reward.name }),
    ).toBeInTheDocument();
    expect(frames.size).toBe(0);
    expect(mocks.audio.reveal).not.toHaveBeenCalled();
    expect(
      document.querySelector(".weekly-roulette-particles"),
    ).not.toBeInTheDocument();
    vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    fireEvent(document, new Event("visibilitychange"));
    frame(30_000);
    expect(mocks.audio.tick).not.toHaveBeenCalled();
  });

  it("works inside StrictMode and disposes resources on actual unmount", async () => {
    const input = props();
    const view = render(
      <StrictMode>
        <WeeklyRoulette {...input} />
      </StrictMode>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    await screen.findByRole("button", { name: "Omitir animación" });
    expect(mocks.audio.arm).toHaveBeenCalledTimes(1);
    expect(mocks.audio.start).toHaveBeenCalledTimes(1);
    view.unmount();
    expect(frames.size).toBe(0);
    expect(mocks.audio.dispose).toHaveBeenCalledTimes(1);
  });

  it("never starts animation/audio after unmount while preserving a late confirmed receipt", async () => {
    const draw = deferred<RouletteReceipt>();
    const input = props();
    input.drawPort.draw.mockImplementation(() => draw.promise);
    const view = render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    await waitFor(() => expect(input.drawPort.draw).toHaveBeenCalledTimes(1));
    view.unmount();
    await act(async () => draw.resolve(result));
    expect(input.onReceipt).toHaveBeenCalledWith(result);
    expect(input.onPendingChange).toHaveBeenLastCalledWith(null);
    expect(mocks.audio.start).not.toHaveBeenCalled();
    expect(mocks.audio.reveal).not.toHaveBeenCalled();
    expect(frames.size).toBe(0);
  });

  it("does not send a new draw after unmount while pending persistence is finishing", async () => {
    const storage = deferred<void>();
    const input = props({ onPendingChange: vi.fn(() => storage.promise) });
    const view = render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    await waitFor(() => expect(input.onPendingChange).toHaveBeenCalledTimes(1));
    view.unmount();
    await act(async () => storage.resolve());
    expect(input.drawPort.draw).not.toHaveBeenCalled();
    expect(input.drawPort.recover).not.toHaveBeenCalled();
    expect(input.onPendingChange).not.toHaveBeenCalledWith(null);
  });

  it("does not send a new draw after unmount during a recovery that returns no receipt", async () => {
    const recovery = deferred<RouletteReceipt | null>();
    const input = props({ read: { ...read, pending_draw: oldRequest } });
    input.drawPort.recover.mockImplementation(() => recovery.promise);
    const view = render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Comprobar apertura" }));
    await waitFor(() =>
      expect(input.drawPort.recover).toHaveBeenCalledTimes(1),
    );
    view.unmount();
    await act(async () => recovery.resolve(null));
    expect(input.drawPort.draw).not.toHaveBeenCalled();
    expect(input.onPendingChange).not.toHaveBeenCalledWith(null);
  });

  it.each([
    ["2026-11-29T23:00:00+00:00", "2026-11-29T23:00:00Z"],
    ["2026-11-29T23:00:00Z", "2026-11-29T23:00:00+00:00"],
  ])(
    "treats equivalent UTC period encodings as one draw: %s / %s",
    async (readStart, receiptStart) => {
      mocks.reduced = true;
      const input = props({ read: { ...read, period_start: readStart } });
      input.drawPort.draw.mockResolvedValue({
        ...result,
        period_start: receiptStart,
      });
      render(<WeeklyRoulette {...input} />);
      fireEvent.click(
        screen.getByRole("button", { name: "Abrir caja semanal" }),
      );
      await screen.findByRole("heading", { name: result.reward.name });
      expect(
        screen.getByRole("button", { name: "Apertura completada" }),
      ).toBeDisabled();
      expect(screen.getByText("RESULTADO CONFIRMADO")).toBeInTheDocument();
      expect(input.drawPort.draw).toHaveBeenCalledTimes(1);
    },
  );

  it("renders the backend's root-relative public reward artwork", async () => {
    mocks.reduced = true;
    const input = props();
    input.drawPort.draw.mockResolvedValue({
      ...result,
      reward: { ...result.reward, icon: "/visuals/fixture.png" },
    });
    render(<WeeklyRoulette {...input} />);
    fireEvent.click(screen.getByRole("button", { name: "Abrir caja semanal" }));
    await screen.findByRole("heading", { name: result.reward.name });
    expect(
      document.querySelector(".weekly-roulette-result img"),
    ).toHaveAttribute("src", "/visuals/fixture.png");
  });
});

describe("receipt boundary", () => {
  it("compares periods by their finite instant, including the UTC offset", () => {
    expect(
      sameRoulettePeriod(result.period_start, "2026-11-30T00:00:00+01:00"),
    ).toBe(true);
    expect(sameRoulettePeriod(result.period_start, result.week_ends_at)).toBe(
      false,
    );
    expect(sameRoulettePeriod("bad", "bad")).toBe(false);
    expect(sameRoulettePeriod(null, null)).toBe(false);
  });
  it.each([
    { ...result, reward: { ...result.reward, tier: "unknown" } },
    { ...result, week_ends_at: result.period_start },
    { ...result, period_start: "invalid" },
    { ...result, spin_id: "" },
  ])("rejects malformed confirmed data: %j", (value) => {
    expect(() => confirmedRouletteReceipt(value)).toThrow(RouletteRequestError);
  });
});
