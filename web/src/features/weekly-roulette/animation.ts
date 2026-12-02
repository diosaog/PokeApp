import type { RouletteReward } from "./contracts";

export const ROULETTE_DURATION_MS = 6_000;
export const ROULETTE_WINNER_INDEX = 44;
export const ROULETTE_STRIP_LENGTH = 52;
export const ROULETTE_START_INDEX = 3;

/** Integrated velocity: accelerate, cruise, then a long, gentle deceleration. */
export function rouletteProgress(elapsedMs: number): number {
  const t = Math.min(1, Math.max(0, elapsedMs / ROULETTE_DURATION_MS));
  const acceleration = 0.12;
  const cruiseEnd = 0.4;
  const deceleration = 1 - cruiseEnd;
  const distance =
    acceleration / 2 + (cruiseEnd - acceleration) + deceleration / 4;
  if (t <= acceleration) return (t * t) / (2 * acceleration * distance);
  if (t <= cruiseEnd) return (acceleration / 2 + t - acceleration) / distance;
  const remaining = 1 - (t - cruiseEnd) / deceleration;
  return (
    (acceleration / 2 +
      cruiseEnd -
      acceleration +
      (deceleration / 4) * (1 - remaining ** 4)) /
    distance
  );
}

export type RouletteGeometry = {
  viewportWidth: number;
  cardWidth: number;
  gap: number;
};

/** Align the exact centre of a card with the viewport's central needle. */
export function rouletteOffset(
  index: number,
  geometry: RouletteGeometry,
): number {
  return (
    geometry.viewportWidth / 2 -
    geometry.cardWidth / 2 -
    index * (geometry.cardWidth + geometry.gap)
  );
}

export function roulettePosition(
  elapsedMs: number,
  geometry: RouletteGeometry,
): number {
  const start = rouletteOffset(ROULETTE_START_INDEX, geometry);
  return (
    start +
    (rouletteOffset(ROULETTE_WINNER_INDEX, geometry) - start) *
      rouletteProgress(elapsedMs)
  );
}

/**
 * How often a decoy card shows a reward: its real odds, gently softened
 * (power 0.8) so a rare prize still rolls past now and then while the strip
 * keeps looking like the real roulette. Without odds, uniform.
 */
export function decoyWeight(reward: RouletteReward): number {
  const odds = reward.base_probability_bp;
  return typeof odds === "number" && Number.isFinite(odds) && odds > 0
    ? odds ** 0.8
    : 1;
}

/** Randomness decorates the strip only. The server receipt fixes its winner. */
export function buildRouletteStrip(
  catalog: readonly RouletteReward[],
  winner: RouletteReward,
  visualRandom: () => number = Math.random,
): readonly RouletteReward[] {
  const decoys = catalog.length ? catalog : [winner];
  const weights = decoys.map(decoyWeight);
  const total = weights.reduce((sum, weight) => sum + weight, 0);
  return Array.from({ length: ROULETTE_STRIP_LENGTH }, (_, index) => {
    if (index === ROULETTE_WINNER_INDEX) return winner;
    const random = visualRandom();
    const normalized = Number.isFinite(random)
      ? Math.min(1 - Number.EPSILON, Math.max(0, random))
      : 0;
    let target = normalized * total;
    for (let choice = 0; choice < decoys.length; choice += 1) {
      target -= weights[choice];
      if (target < 0) return decoys[choice];
    }
    return decoys[decoys.length - 1];
  });
}
