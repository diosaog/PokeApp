import { describe, expect, it } from "vitest";
import {
  buildRouletteStrip,
  ROULETTE_DURATION_MS,
  ROULETTE_STRIP_LENGTH,
  ROULETTE_WINNER_INDEX,
  rouletteOffset,
  roulettePosition,
  rouletteProgress,
} from "./animation";
import type { RouletteReward } from "./contracts";

const catalog: RouletteReward[] = [
  { id: "test-a", name: "Prueba A", tier: "common" },
  { id: "test-b", name: "Prueba B", tier: "rare" },
];
const winner: RouletteReward = {
  id: "test-winner",
  name: "Resultado prueba",
  tier: "epic",
};

describe("roulette presentation animation", () => {
  it("accelerates, cruises and slows monotonically to the exact endpoint in six seconds", () => {
    expect(rouletteProgress(-100)).toBe(0);
    expect(rouletteProgress(0)).toBe(0);
    const samples = Array.from({ length: 601 }, (_, index) =>
      rouletteProgress(index * 10),
    );
    expect(
      samples.every(
        (value, index) => index === 0 || value >= samples[index - 1],
      ),
    ).toBe(true);
    expect(rouletteProgress(ROULETTE_DURATION_MS)).toBe(1);
    expect(rouletteProgress(ROULETTE_DURATION_MS * 10)).toBe(1);
    const travel = (start: number) =>
      rouletteProgress(start + 100) - rouletteProgress(start);
    expect(travel(300)).toBeGreaterThan(travel(0));
    expect(travel(1_200)).toBeCloseTo(travel(1_800), 10);
    expect(travel(4_000)).toBeLessThan(travel(2_500));
    expect(travel(5_900)).toBeLessThan(travel(4_000));
  });

  it.each([
    { viewportWidth: 1000, cardWidth: 148, gap: 12 },
    { viewportWidth: 358, cardWidth: 118, gap: 12 },
    { viewportWidth: 279.5, cardWidth: 118, gap: 12 },
  ])(
    "centres the confirmed card exactly after normal, skipped or reduced motion: %j",
    (geometry) => {
      const finish = roulettePosition(ROULETTE_DURATION_MS, geometry);
      expect(finish).toBe(rouletteOffset(ROULETTE_WINNER_INDEX, geometry));
      const winnerCentre =
        finish +
        ROULETTE_WINNER_INDEX * (geometry.cardWidth + geometry.gap) +
        geometry.cardWidth / 2;
      expect(winnerCentre).toBeCloseTo(geometry.viewportWidth / 2, 10);
    },
  );

  it.each([() => 0, () => 1, () => 0.999999, () => -10, () => Number.NaN])(
    "randomises decoys only; never selects or changes the winner",
    (random) => {
      const original = JSON.stringify(catalog);
      const strip = buildRouletteStrip(catalog, winner, random);
      expect(strip).toHaveLength(ROULETTE_STRIP_LENGTH);
      expect(strip[ROULETTE_WINNER_INDEX]).toBe(winner);
      expect(
        strip
          .filter((_, index) => index !== ROULETTE_WINNER_INDEX)
          .every((reward) => catalog.includes(reward)),
      ).toBe(true);
      expect(JSON.stringify(catalog)).toBe(original);
    },
  );

  it("can display a recovered authoritative reward absent from a newer catalog", () => {
    const strip = buildRouletteStrip([], winner);
    expect(strip[ROULETTE_WINNER_INDEX]).toBe(winner);
    expect(strip).toHaveLength(ROULETTE_STRIP_LENGTH);
  });
});
