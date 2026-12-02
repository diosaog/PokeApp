import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "../api/client";
import {
  readRouletteRecovery,
  rouletteDrawPort,
  rouletteRecoveryStore,
  rouletteStorageKey,
} from "./roulette-api";

const request = {
  configuration_id: "config",
  idempotency_key: "10000000-0000-4000-8000-000000000001",
};
const receipt = {
  spin_id: "spin",
  created_at: "2026-12-01T10:00:00Z",
  configuration_id: "config",
  reward: {
    id: "egg",
    name: "Huevo random",
    tier: "epic" as const,
    icon: "/visuals/v1/pokemon/egg.png",
  },
  delivery_status: "pending" as const,
};
beforeEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

describe("roulette durable request adapter", () => {
  it("scopes recovery by trainer and season and retains the receipt before clearing the pending request", async () => {
    const key = rouletteStorageKey("trainer-a", "season-a");
    const storage = rouletteRecoveryStore(key);
    await storage.pending(request);
    expect(readRouletteRecovery(key).pending).toEqual(request);
    expect(
      readRouletteRecovery(rouletteStorageKey("trainer-b", "season-a")).pending,
    ).toBeNull();
    expect(
      readRouletteRecovery(rouletteStorageKey("trainer-a", "season-b")).pending,
    ).toBeNull();
    await storage.receipt(receipt);
    expect(readRouletteRecovery(key)).toEqual({ pending: request, receipt });
    await storage.pending(null);
    expect(readRouletteRecovery(key)).toEqual({ pending: null, receipt });
  });

  it("does not overwrite a pending draw from another window with a new request", async () => {
    const key = rouletteStorageKey("trainer", "season");
    await rouletteRecoveryStore(key).pending(request);
    const other = {
      ...request,
      idempotency_key: "20000000-0000-4000-8000-000000000001",
    };
    await expect(rouletteRecoveryStore(key).pending(other)).rejects.toThrow(
      "otra ventana",
    );
    expect(readRouletteRecovery(key).pending).toEqual(request);
  });

  it("a reopened page adopts its original pending key, confirms it, and can persist the next draw", async () => {
    const key = rouletteStorageKey("trainer", "season");
    await rouletteRecoveryStore(key).pending(request);
    const reopened = rouletteRecoveryStore(key);
    await reopened.pending(readRouletteRecovery(key).pending);
    await reopened.receipt(receipt);
    await reopened.pending(null);
    const next = {
      ...request,
      idempotency_key: "20000000-0000-4000-8000-000000000001",
    };
    await reopened.pending(next);
    expect(readRouletteRecovery(key)).toEqual({ pending: next, receipt });
  });

  it("does not let a late receipt overwrite another window's newer pending request", async () => {
    const key = rouletteStorageKey("trainer", "season");
    const first = rouletteRecoveryStore(key);
    await first.pending(request);
    await first.receipt(receipt);
    await first.pending(null);
    const next = {
      ...request,
      idempotency_key: "20000000-0000-4000-8000-000000000001",
    };
    await rouletteRecoveryStore(key).pending(next);
    await expect(
      first.receipt({ ...receipt, spin_id: "late" }),
    ).rejects.toThrow("otra ventana");
    expect(readRouletteRecovery(key)).toEqual({ pending: next, receipt });
  });

  it.each([
    "null",
    "[]",
    '{"pending":{"configuration_id":"config","idempotency_key":"bad"}}',
  ])("fails closed on corrupted recovery storage: %s", (raw) => {
    localStorage.setItem("fixture", raw);
    expect(() => readRouletteRecovery("fixture")).toThrow();
  });

  it("sends no client reward, odds, configuration or clock and recovers only the original operation", async () => {
    const send = vi
      .spyOn(api, "request")
      .mockResolvedValueOnce(receipt)
      .mockResolvedValueOnce({ receipt });
    const port = rouletteDrawPort("season", () => true);
    await port.draw(request);
    expect(send).toHaveBeenNthCalledWith(
      1,
      "/v1/seasons/season/roulette/draw",
      {
        method: "POST",
        body: "{}",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": request.idempotency_key,
        },
      },
    );
    expect(await port.recover(request)).toEqual(receipt);
    expect(send).toHaveBeenNthCalledWith(
      2,
      `/v1/seasons/season/roulette/operations/${request.idempotency_key}`,
    );
  });

  it("cannot start a new draw or recovery after its trainer screen has unmounted", async () => {
    const send = vi.spyOn(api, "request");
    const port = rouletteDrawPort("season", () => false);
    await expect(port.draw(request)).rejects.toThrow("sesión ha cambiado");
    await expect(port.recover(request)).rejects.toThrow("sesión ha cambiado");
    expect(send).not.toHaveBeenCalled();
  });

  it("only releases a terminal refusal after authoritative recovery confirms no receipt", async () => {
    vi.spyOn(api, "request")
      .mockRejectedValueOnce(new ApiError(409, "ROULETTE_NO_CREDITS"))
      .mockResolvedValueOnce({ receipt: null });
    await expect(
      rouletteDrawPort("season", () => true).draw(request),
    ).rejects.toMatchObject({ outcome: "rejected" });
  });

  it("keeps uncertainty when refusal recovery also loses its connection", async () => {
    vi.spyOn(api, "request")
      .mockRejectedValueOnce(new ApiError(409, "ROULETTE_NO_CREDITS"))
      .mockRejectedValueOnce(new Error("offline"));
    await expect(
      rouletteDrawPort("season", () => true).draw(request),
    ).rejects.not.toMatchObject({ outcome: "rejected" });
  });
});
