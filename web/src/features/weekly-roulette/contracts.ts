/** Presentation boundary. Eligibility and reward selection always come from the server. */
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
  /** Public odds in basis points; only used to make decoy cards realistic. */
  base_probability_bp?: number;
}>;

/** Odds shown elsewhere are informational; this component never draws a prize. */
export type RouletteConfiguration = Readonly<{
  id: string | null;
  enabled: boolean;
}>;

export type RouletteDeliveryStatus = "pending" | "delivered" | "cancelled";

export type RouletteReceipt = Readonly<{
  spin_id: string;
  created_at: string;
  configuration_id: string;
  reward: RouletteReward;
  delivery_status: RouletteDeliveryStatus;
  /** How the server granted it (only describes the delivery to the player). */
  coin_amount?: number;
  bonus_credits?: number;
  purchase_id?: string | null;
  egg_reward_id?: string | null;
}>;

export type RouletteDrawRequest = Readonly<{
  configuration_id: string;
  idempotency_key: string;
}>;

export type RouletteRead = Readonly<{
  /** The server has a spin for this trainer and the League is active. */
  available: boolean;
  /** Spins the server reports; only labels the button. */
  credits?: number;
  available_at: string | null;
  last_draw: RouletteReceipt | null;
  pending_draw?: RouletteDrawRequest | null;
  server_time?: string;
}>;

export interface RouletteDrawPort {
  /** The adapter must remain bound to its trainer, including after unmount. */
  /** May replay an existing receipt, including an older configuration. */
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
  /** Once per spin, when the needle has stopped: safe to refresh other views. */
  onRevealed?: (receipt: RouletteReceipt) => void;
};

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
  const created = Date.parse(receipt?.created_at ?? "");
  if (
    !receipt ||
    typeof receipt.spin_id !== "string" ||
    !receipt.spin_id.trim() ||
    typeof receipt.configuration_id !== "string" ||
    !receipt.configuration_id.trim() ||
    !Number.isFinite(created) ||
    !["pending", "delivered", "cancelled"].includes(
      receipt.delivery_status ?? "",
    ) ||
    !validRouletteReward(receipt.reward)
  )
    throw new RouletteRequestError(
      "No se ha podido comprobar el resultado. Conservamos tu solicitud para recuperarlo.",
    );
  return Object.freeze({
    spin_id: receipt.spin_id,
    ...receipt,
    created_at: receipt.created_at!,
    configuration_id: receipt.configuration_id,
    reward: Object.freeze({ ...receipt.reward }),
    delivery_status: receipt.delivery_status!,
  });
}
