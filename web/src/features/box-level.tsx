import { useEffect, useRef, useState } from "react";
import { ChevronsUp } from "lucide-react";
import {
  insideLauncher,
  launcherLevelsBox,
  requestBoxLevel,
  type BoxLevelAnswer,
} from "../launcher";
import type { Model } from "../api/types";
import { stretches } from "./normativa-content";

/** «Caja 4» is where trainers level up; no other box is ever touched. */
export const LEVEL_BOX = 4;
// Room left below the next leader's cap, so a Pokémon can still evolve.
const MARGIN = 3;

/**
 * The level the Launcher will use, three below the lower of two caps: the next
 * challenge's and the current matchday's. Seven badges during matchday 3 still
 * mean 58; the cap moves on when that day closes.
 */
export function boxLevelTarget(
  game?: string | null,
  badges?: number | null,
  matchday?: number | null,
) {
  if (!hasLevelCaps(game) || badges == null || matchday == null) return null;
  const next = stretches.flatMap((s) => s.challenges)[badges];
  if (!next) return null;
  const day = stretches.find((s) => s.matchday === matchday);
  return Math.min(next.level, day?.cap ?? next.level) - MARGIN;
}
/** The matchday whose cap applies now; null when this page cannot tell, and
 * then the button names no level (the Launcher asks the server itself). */
export function currentMatchday(
  league: Pick<Model<"OverviewRead">, "season" | "days"> | undefined,
) {
  if (league?.season.status !== "active") return null;
  const current = league.season.current_matchday_id;
  // Started, with its first matchday still to be prepared.
  if (!current) return league.days.length ? null : 1;
  return league.days.find((d) => d.id === current)?.number ?? null;
}
/** The rulebook's level caps belong to Pokémon X and Y. */
export const hasLevelCaps = (game?: string | null) =>
  game === "X" || game === "Y";

/**
 * One click, one answer. It lives in the trainer's page, not in the box, so
 * the answer survives the sync that follows and a look at another box.
 */
export function useBoxLevel() {
  const [pending, setPending] = useState(false),
    [answer, setAnswer] = useState<BoxLevelAnswer | null>(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const run = async () => {
    if (pending) return;
    if (!insideLauncher() || !launcherLevelsBox()) {
      setAnswer({
        ok: false,
        message: insideLauncher()
          ? "Tu Launcher es antiguo. Actualízalo en Saves y Launcher y vuelve a pulsar."
          : "Abre PokeApp Launcher y pulsa allí: el navegador no puede cambiar tu partida.",
      });
      return;
    }
    setPending(true);
    setAnswer(null);
    const result = await requestBoxLevel();
    if (!mounted.current) return;
    setPending(false);
    setAnswer(result);
  };
  return { pending, answer, run };
}

export function BoxLevelButton({
  level,
  state: { pending, answer, run },
}: {
  level: number | null;
  state: ReturnType<typeof useBoxLevel>;
}) {
  return (
    <div className="box-level">
      <button
        type="button"
        className="button primary fix-team-button"
        disabled={pending}
        onClick={() => void run()}
      >
        <ChevronsUp size={16} aria-hidden="true" />{" "}
        {pending
          ? "Subiendo…"
          : level == null
            ? "Subir de nivel"
            : `Subir a nivel ${level}`}
      </button>
      {answer && (
        <p
          className={`box-level-answer ${answer.ok ? "is-ok" : "is-error"}`}
          role={answer.ok ? "status" : "alert"}
        >
          {answer.message}
          {answer.ok && " Lo verás aquí en cuanto se sincronice."}
        </p>
      )}
    </div>
  );
}
