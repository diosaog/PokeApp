import { Fragment, useRef, useState, type ReactNode } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Grid3x3,
  LayoutGrid,
  X,
} from "lucide-react";
import type { Overview } from "../api/types";
import { usePrefs, useReducedMotion, writePrefs } from "../preferences";
import { TrainerPhoto } from "../pokemon/presentation";
import { useApp } from "../state";
import { MatchGrid, type GridFocus } from "./league-match-grid";
import type { LeagueMatch } from "./league-replays";

type Filter = "all" | "pending" | "done";
const views = [
  ["grid", "Cuadro", Grid3x3],
  ["cards", "Tarjetas", LayoutGrid],
] as const;

/**
 * One matchday's matches, easy to find without typing (owner 2026-12-10):
 * state chips with counts, and the trainers' avatars — one avatar shows that
 * trainer's matches, two show the match between them. Pending matches come
 * first (they are the ones to act on), and within each group the viewer's own.
 * The cards are the default; «Cuadro» shows everyone against everyone with the
 * picked match's card beside it, and this browser remembers the choice.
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
  const { matchView } = usePrefs();
  const reduced = useReducedMotion();
  const [filter, setFilter] = useState<Filter>("all");
  const [picked, setPicked] = useState<string[]>([]);
  const [focus, setFocus] = useState<GridFocus | null>(null);
  const detail = useRef<HTMLElement>(null);
  const involves = (match: M, id: string) =>
    match.player_a_id === id || match.player_b_id === id;
  const mine = data.players.find(
    (player) => me?.trainer_id && player.trainer_id === me.trainer_id,
  )?.id;
  const people = data.players.filter((player) =>
    matches.some((match) => involves(match, player.id)),
  );
  const bar = matches.length > 2;
  // With two trainers there is nothing to cross: the cards say it all.
  const canGrid = bar && people.length > 2;
  const grid = canGrid && matchView === "grid";
  const rank = (match: M) =>
    (match.winner_id ? 2 : 0) + (mine && involves(match, mine) ? 0 : 1);
  const ranked = (list: M[]) =>
    list
      .map((match, index) => ({ match, index }))
      .sort((a, b) => rank(a.match) - rank(b.match) || a.index - b.index)
      .map(({ match }) => match);
  const fits = (match: M) =>
    filter === "all" || (filter === "done") === Boolean(match.winner_id);
  // The Cuadro always shows every trainer: the avatars only filter the cards.
  const chosen = grid
    ? matches
    : matches.filter((match) => picked.every((id) => involves(match, id)));
  const done = chosen.filter((match) => match.winner_id).length;
  const shown = ranked(chosen.filter(fits));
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

  // Cuadro: the viewer's row first, then the League's order.
  const order = ranked(matches);
  const rowFor = (match: M) =>
    mine && involves(match, mine) ? mine : match.player_a_id;
  const current = focus && matches.find((match) => match.id === focus.match);
  // Opens on the first match to act on and keeps the pick after a result
  // moves it to the finished group.
  if (grid && !current && order[0])
    setFocus({ match: order[0].id, row: rowFor(order[0]) });
  const pending = order.filter((match) => !match.winner_id);
  const walk = dayOpen && pending.length ? pending : order;
  const at = walk.findIndex((match) => match.id === current?.id);
  const step = (delta: number) => {
    const n = walk.length;
    const next = walk[at < 0 ? (delta > 0 ? 0 : n - 1) : (at + delta + n) % n];
    setFocus({ match: next.id, row: rowFor(next) });
  };
  const [back, ahead] =
    dayOpen && pending.length
      ? ["Pendiente anterior", "Siguiente pendiente"]
      : ["Anterior", "Siguiente"];
  const rows = [
    ...people.filter((player) => player.id === mine),
    ...people.filter((player) => player.id !== mine),
  ];
  const choose = (next: GridFocus) => {
    setFocus(next);
    // On a phone the card sits under the Cuadro: bring it into view.
    detail.current?.scrollIntoView?.({
      block: "nearest",
      behavior: reduced ? "auto" : "smooth",
    });
  };

  return (
    <div className="match-board">
      {bar && (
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
          {canGrid && (
            <div className="match-board-view" role="group" aria-label="Vista">
              {views.map(([id, label, Icon]) => (
                <button
                  type="button"
                  key={id}
                  aria-pressed={(grid ? "grid" : "cards") === id}
                  className={
                    (grid ? "grid" : "cards") === id ? "is-active" : ""
                  }
                  onClick={() => writePrefs({ matchView: id })}
                >
                  <Icon size={15} aria-hidden="true" /> {label}
                </button>
              ))}
            </div>
          )}
          {canGrid && !grid && (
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
      {grid ? (
        <div className="match-cuadro-layout">
          <MatchGrid
            people={rows}
            matches={matches}
            mine={mine}
            dayOpen={dayOpen}
            fits={fits}
            focus={current ? focus : null}
            onFocus={choose}
          />
          <section
            ref={detail}
            className="match-cuadro-detail"
            aria-label="Combate seleccionado"
          >
            <h3 className="match-cuadro-detail-head">Combate seleccionado</h3>
            {current && (
              <Fragment key={current.id}>{children(current)}</Fragment>
            )}
            <p>Toca cualquier casilla del cuadro para ver ese combate aquí.</p>
            {(walk.length > 1 || (walk.length === 1 && at < 0)) && (
              <div className="match-cuadro-nav">
                <button type="button" onClick={() => step(-1)}>
                  <ChevronLeft size={15} aria-hidden="true" /> {back}
                </button>
                <button type="button" onClick={() => step(1)}>
                  {ahead} <ChevronRight size={15} aria-hidden="true" />
                </button>
              </div>
            )}
          </section>
        </div>
      ) : shown.length ? (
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
