import { api, ApiError, errorText } from "../api/client";
import type { Model } from "../api/types";
import {
  confirmedRouletteReceipt,
  RouletteRequestError,
  type RouletteDrawRequest,
  type RouletteReceipt,
} from "./weekly-roulette/contracts";

export type RouletteResult = Model<"RouletteReceiptRead">;
export type RouletteState = Model<"RouletteStateRead">;
export type RouletteCreditKind = RouletteResult["credit_kind"];
export type RouletteFeedItem = Model<"RouletteFeedItemRead">;

type Recovery = {
  pending: RouletteDrawRequest | null;
  receipt: RouletteReceipt | null;
};
const uuid = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;
export const rouletteStorageKey = (trainer: string, season: string) =>
  `pokeapp:roulette:v1:${trainer}:${season}`;

/** Local storage remembers a request, never credits or authority to grant. */
export function readRouletteRecovery(key: string): Recovery {
  const raw = localStorage.getItem(key);
  if (!raw) return { pending: null, receipt: null };
  const parsed: unknown = JSON.parse(raw);
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed))
    throw new Error("invalid roulette recovery");
  const value = parsed as Partial<Recovery>;
  const pending = value.pending;
  if (
    pending &&
    (!uuid.test(pending.idempotency_key) || !pending.configuration_id)
  )
    throw new Error("invalid roulette recovery");
  return {
    pending: pending ?? null,
    receipt: value.receipt ? confirmedRouletteReceipt(value.receipt) : null,
  };
}

async function storageLock<T>(key: string, operation: () => T): Promise<T> {
  return navigator.locks
    ? navigator.locks.request(key, operation)
    : operation();
}

export function rouletteRecoveryStore(key: string) {
  let ownedKey: string | null = null;
  return {
    async pending(pending: RouletteDrawRequest | null) {
      await storageLock(key, () => {
        const previous = readRouletteRecovery(key);
        if (
          pending &&
          previous.pending &&
          previous.pending.idempotency_key !== pending.idempotency_key
        )
          throw new RouletteRequestError(
            "Ya hay un giro pendiente en otra ventana. Vuelve a abrir la ruleta para comprobarlo.",
          );
        if (
          !pending &&
          previous.pending &&
          previous.pending.idempotency_key !== ownedKey
        )
          throw new RouletteRequestError(
            "Hay otro giro pendiente. Vuelve a abrir la ruleta para comprobarlo.",
          );
        localStorage.setItem(key, JSON.stringify({ ...previous, pending }));
        if (pending) ownedKey = pending.idempotency_key;
      });
    },
    async receipt(receipt: RouletteReceipt) {
      await storageLock(key, () => {
        const previous = readRouletteRecovery(key);
        if (previous.pending && previous.pending.idempotency_key !== ownedKey)
          throw new RouletteRequestError(
            "Hay otro giro pendiente en otra ventana. Tu resultado ya está guardado en el historial.",
          );
        if (
          previous.receipt &&
          Date.parse(previous.receipt.created_at) >
            Date.parse(receipt.created_at)
        )
          return;
        localStorage.setItem(key, JSON.stringify({ ...previous, receipt }));
      });
    },
  };
}

export function rouletteDrawPort(season: string, isCurrent: () => boolean) {
  const base = `/v1/seasons/${season}/roulette`;
  return {
    async draw(request: RouletteDrawRequest) {
      if (!isCurrent())
        throw new RouletteRequestError(
          "La sesión ha cambiado. Vuelve a abrir la ruleta.",
        );
      try {
        // Empty command body. The server alone chooses the credit and reward.
        return await api.request<RouletteResult>(`${base}/draw`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Idempotency-Key": request.idempotency_key,
          },
          body: "{}",
        });
      } catch (error) {
        const messages: Record<string, string> = {
          ROULETTE_NO_CREDITS:
            "No te quedan giros. El próximo llega con el contador de 72 horas o al cerrar la jornada.",
          ROULETTE_DISABLED: "La ruleta está en pausa. Tus giros se conservan.",
          ROULETTE_NOT_ELIGIBLE:
            "Tu participación en esta Liga no está activa.",
          ROULETTE_NOT_PARTICIPANT: "No participas en esta Liga.",
          ROULETTE_TRAINER_DISABLED: "Tu entrenador no está activo.",
          ROULETTE_SEASON_UNAVAILABLE:
            "La ruleta solo gira mientras la Liga está activa.",
          ROULETTE_IDEMPOTENCY_CONFLICT:
            "Ese giro pertenece a otra Liga. Recarga la ruleta.",
          ROULETTE_REWARD_UNAVAILABLE:
            "Ese premio no está disponible ahora. Conservas tu giro; vuelve a intentarlo.",
        };
        if (
          error instanceof ApiError &&
          error.status >= 400 &&
          error.status < 500 &&
          messages[error.code]
        ) {
          // A refusal is terminal only after the operation read confirms that
          // no receipt exists. A failed recovery keeps the original UUID.
          if (!isCurrent())
            throw new RouletteRequestError(
              "La sesión ha cambiado. Conservamos la solicitud para comprobarla.",
            );
          const known = await api.request<{ receipt: RouletteResult | null }>(
            `${base}/operations/${request.idempotency_key}`,
          );
          if (known.receipt) return known.receipt;
          throw new RouletteRequestError(messages[error.code], "rejected");
        }
        throw new RouletteRequestError(errorText(error));
      }
    },
    async recover(request: RouletteDrawRequest) {
      if (!isCurrent())
        throw new RouletteRequestError(
          "La sesión ha cambiado. Vuelve a abrir la ruleta.",
        );
      const response = await api.request<{ receipt: RouletteResult | null }>(
        `${base}/operations/${request.idempotency_key}`,
      );
      return response.receipt;
    },
  };
}
