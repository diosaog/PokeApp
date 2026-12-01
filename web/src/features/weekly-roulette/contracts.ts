/** Hidden presentation contract. No endpoint, eligibility rule or reward grant lives here. */
export const rouletteTiers = ["common", "rare", "epic", "legendary"] as const;
export type RouletteTier = (typeof rouletteTiers)[number];

export const rouletteTierLabels: Record<RouletteTier, string> = {
  common: "Común",
  rare: "Raro",
  epic: "Épico",
  legendary: "Legendario",
};

export type RouletteReward = Readonly<{
  id: string;
  name: string;
  tier: RouletteTier;
  icon?: string | null;
}>;

/** Public settings deliberately contain no client-side weights. */
export type RouletteConfiguration = Readonly<{
  id: string | null;
  enabled: boolean;
}>;

export type RouletteReceipt = Readonly<{
  spin_id: string;
  period_start: string;
  week_ends_at: string;
  configuration_id: string;
  reward: RouletteReward;
  delivery_status: "pending";
}>;

export type RouletteDrawRequest = Readonly<{
  configuration_id: string;
  idempotency_key: string;
}>;

export type RouletteRead = Readonly<{
  /** Both this window and eligibility are computed by the server. */
  period_start: string | null;
  week_ends_at?: string | null;
  available: boolean;
  available_at: string | null;
  last_draw: RouletteReceipt | null;
  pending_draw?: RouletteDrawRequest | null;
  server_time?: string;
}>;

export interface RouletteDrawPort {
  /** The adapter must remain bound to its trainer, including after unmount. */
  /** May replay an existing weekly receipt, including an older configuration. */
  draw(request: RouletteDrawRequest): Promise<RouletteReceipt>;
  /** Authoritatively linked to this request. Null permits retry with the SAME key. */
  recover(request: RouletteDrawRequest): Promise<RouletteReceipt | null>;
}

/** Unknown/network errors must retain the request and use recovery. */
export class RouletteRequestError extends Error {
  readonly outcome: "rejected" | "uncertain";

  constructor(
    message: string,
    outcome: "rejected" | "uncertain" = "uncertain",
  ) {
    super(message);
    this.name = "RouletteRequestError";
    this.outcome = outcome;
  }
}

export type RoulettePhase =
  | "unconfigured"
  | "ready"
  | "requesting"
  | "spinning"
  | "revealed"
  | "cooldown"
  | "error"
  | "uncertain";

export type WeeklyRouletteProps = {
  catalog?: readonly RouletteReward[];
  configuration?: RouletteConfiguration | null;
  read?: RouletteRead | null;
  drawPort?: RouletteDrawPort;
  /** Persist before sending draw. Storage must be scoped to the current trainer. */
  onPendingChange?: (
    pending: RouletteDrawRequest | null,
  ) => void | Promise<void>;
  /** Persist idempotently by spin_id before pending is cleared. Never grant here. */
  onReceipt?: (receipt: RouletteReceipt) => void | Promise<void>;
};

/** PostgreSQL and API timestamps may encode the same UTC instant differently. */
export function sameRoulettePeriod(
  first: string | null | undefined,
  second: string | null | undefined,
): boolean {
  const start = Date.parse(first ?? "");
  return Number.isFinite(start) && start === Date.parse(second ?? "");
}

export function validRouletteReward(value: unknown): value is RouletteReward {
  if (!value || typeof value !== "object") return false;
  const reward = value as Partial<RouletteReward>;
  return (
    typeof reward.id === "string" &&
    reward.id.trim().length > 0 &&
    typeof reward.name === "string" &&
    reward.name.trim().length > 0 &&
    rouletteTiers.includes(reward.tier as RouletteTier) &&
    (reward.icon == null || typeof reward.icon === "string")
  );
}

/** Fail closed if a port accidentally returns malformed or unrelated data. */
export function confirmedRouletteReceipt(value: unknown): RouletteReceipt {
  const receipt = value as Partial<RouletteReceipt> | null;
  const start = Date.parse(receipt?.period_start ?? "");
  const end = Date.parse(receipt?.week_ends_at ?? "");
  if (
    !receipt ||
    typeof receipt.spin_id !== "string" ||
    !receipt.spin_id.trim() ||
    typeof receipt.configuration_id !== "string" ||
    !receipt.configuration_id.trim() ||
    !Number.isFinite(start) ||
    !Number.isFinite(end) ||
    end <= start ||
    receipt.delivery_status !== "pending" ||
    !validRouletteReward(receipt.reward)
  )
    throw new RouletteRequestError(
      "No se ha podido comprobar el resultado. Conservamos tu solicitud para recuperarlo.",
    );
  return Object.freeze({
    spin_id: receipt.spin_id,
    period_start: receipt.period_start!,
    week_ends_at: receipt.week_ends_at!,
    configuration_id: receipt.configuration_id,
    reward: Object.freeze({ ...receipt.reward }),
    delivery_status: "pending",
  });
}
