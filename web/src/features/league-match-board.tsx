import { Fragment, useState, type ReactNode } from "react";
import { X } from "lucide-react";
import type { Overview } from "../api/types";
import { TrainerPhoto } from "../pokemon/presentation";
import { useApp } from "../state";
import type { LeagueMatch } from "./league-replays";

type Filter = "all" | "pending" | "done";

/**
 * One matchday's matches, easy to find without typing (owner 2026-12-10):
 * state chips with counts, and the trainers' avatars — one avatar shows that
 * trainer's matches, two show the match between them. Pending matches come
 * first (they are the ones to act on), and within each group the viewer's own.
 */
export function MatchBoard<M extends LeagueMatch>({
  data,
  matches,
  dayOpen,
  children,
}: {
  data: Overview;
  matches: M[];
  dayOpen: boolean;
  children: (match: M) => ReactNode;
}) {
  const { me } = useApp();
  const [filter, setFilter] = useState<Filter>("all");
  const [picked, setPicked] = useState<string[]>([]);
  const involves = (match: M, id: string) =>
    match.player_a_id === id || match.player_b_id === id;
  const mine = data.players.find(
    (player) => me?.trainer_id && player.trainer_id === me.trainer_id,
  )?.id;
  const people = data.players.filter((player) =>
    matches.some((match) => involves(match, player.id)),
  );
  const chosen = matches.filter((match) =>
    picked.every((id) => involves(match, id)),
  );
  const done = chosen.filter((match) => match.winner_id).length;
  const rank = (match: M) =>
    (match.winner_id ? 2 : 0) + (mine && involves(match, mine) ? 0 : 1);
  const shown = chosen
    .filter(
      (match) =>
        filter === "all" || (filter === "done") === Boolean(match.winner_id),
    )
    .map((match, index) => ({ match, index }))
    .sort((a, b) => rank(a.match) - rank(b.match) || a.index - b.index)
    .map(({ match }) => match);
  // A third avatar replaces the oldest of two: always one pair at most.
  const pick = (id: string) =>
    setPicked((current) =>
      current.includes(id)
        ? current.filter((other) => other !== id)
        : [...current, id].slice(-2),
    );
  const states: [Filter, string, number][] = [
    ["all", "Todos", chosen.length],
    ["pending", dayOpen ? "Pendientes" : "Sin resultado", chosen.length - done],
    ["done", "Finalizados", done],
  ];
  return (
    <div className="match-board">
      {matches.length > 2 && (
        <div className="match-board-bar">
          <div
            className="match-board-states"
            role="group"
            aria-label="Estado de los combates"
          >
            {states.map(([id, label, count]) => (
              <button
                type="button"
                key={id}
                data-filter={id}
                aria-pressed={filter === id}
                className={filter === id ? "is-active" : ""}
                onClick={() => setFilter(id)}
              >
                {label} <b>{count}</b>
              </button>
            ))}
          </div>
          {people.length > 2 && (
            <div
              className="match-board-people"
              role="group"
              aria-label="Entrenadores"
            >
              {people.map((player) => (
                <button
                  type="button"
                  key={player.id}
                  aria-pressed={picked.includes(player.id)}
                  aria-label={player.display_name}
                  className={picked.includes(player.id) ? "is-active" : ""}
                  onClick={() => pick(player.id)}
                >
                  <TrainerPhoto name={player.display_name} />
                  <span>{player.display_name}</span>
                </button>
              ))}
              {/* Always laid out, so tapping an avatar never moves the row. */}
              <button
                type="button"
                className={`match-board-clear${picked.length ? "" : " is-idle"}`}
                disabled={!picked.length}
                aria-hidden={!picked.length || undefined}
                tabIndex={picked.length ? undefined : -1}
                onClick={() => setPicked([])}
              >
                <X size={14} aria-hidden="true" /> Quitar
              </button>
            </div>
          )}
        </div>
      )}
      {shown.length ? (
        <div className="league-match-grid">
          {shown.map((match) => (
            <Fragment key={match.id}>{children(match)}</Fragment>
          ))}
        </div>
      ) : (
        <p className="match-board-empty">Ningún combate con este filtro.</p>
      )}
    </div>
  );
}
