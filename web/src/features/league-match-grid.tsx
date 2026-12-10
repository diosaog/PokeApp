import type { Overview } from "../api/types";
import { TrainerPhoto } from "../pokemon/presentation";
import type { LeagueMatch } from "./league-replays";

type Player = Overview["players"][number];
/** The match a cell picked, and from whose row it was picked. */
export type GridFocus = { match: string; row: string };
type Outcome = "v" | "d" | "p";

const pairKey = (a: string, b: string) => (a < b ? `${a}|${b}` : `${b}|${a}`);

/**
 * The «Cuadro» of one matchday (owner 2026-12-10, a view next to the cards):
 * every trainer against every other. A cell reads from its row's side, V won,
 * D lost, a gold dot still to play, so each match appears twice, once in each
 * trainer's row. Touching a cell picks that match; the board shows its card.
 */
export function MatchGrid<M extends LeagueMatch>({
  people,
  matches,
  mine,
  dayOpen,
  fits,
  focus,
  onFocus,
}: {
  people: Player[];
  matches: M[];
  mine?: string;
  dayOpen: boolean;
  fits: (match: M) => boolean;
  focus: GridFocus | null;
  onFocus: (focus: GridFocus) => void;
}) {
  const byPair = new Map<string, M>();
  for (const match of matches) {
    const key = pairKey(match.player_a_id, match.player_b_id);
    if (!byPair.has(key)) byPair.set(key, match);
  }
  const focused = focus && matches.find((match) => match.id === focus.match);
  const rowId = focused ? focus.row : undefined;
  const colId = focused
    ? focused.player_a_id === rowId
      ? focused.player_b_id
      : focused.player_a_id
    : undefined;
  const unplayed = dayOpen ? "Pendiente" : "Sin resultado";
  const showUnplayed = dayOpen || matches.some((match) => !match.winner_id);
  return (
    <div className="match-cuadro">
      <div className="match-cuadro-title">
        <b>Cuadro de la jornada</b>
        <span>Fila: entrenador · Columna: rival</span>
      </div>
      <div className="match-cuadro-scroll">
        <table>
          <caption className="sr-only">
            Cuadro de la jornada: cada fila es un entrenador y cada columna, su
            rival
          </caption>
          <thead>
            <tr>
              <td />
              {people.map((player) => (
                <th scope="col" key={player.id} title={player.display_name}>
                  <span
                    className={`match-cuadro-col${player.id === colId ? " is-hot" : ""}`}
                  >
                    <span aria-hidden="true">
                      <TrainerPhoto name={player.display_name} />
                    </span>
                    <span>{player.display_name}</span>
                  </span>
                </th>
              ))}
              <th scope="col" className="match-cuadro-sum" title="Victorias">
                V
              </th>
              <th scope="col" className="match-cuadro-sum" title="Derrotas">
                D
              </th>
              {showUnplayed && (
                <th
                  scope="col"
                  className="match-cuadro-sum"
                  title={dayOpen ? "Pendientes" : "Sin resultado"}
                >
                  {dayOpen ? "Pend." : "Sin res."}
                </th>
              )}
              <th
                scope="col"
                className="match-cuadro-mini"
                title="Victorias y derrotas"
              >
                V-D
              </th>
            </tr>
          </thead>
          <tbody>
            {people.map((row) => {
              const tally: Record<Outcome, number> = { v: 0, d: 0, p: 0 };
              const cells = people.map((col) => {
                if (col.id === row.id)
                  return (
                    <td key={col.id}>
                      <span className="match-cuadro-cell is-self" />
                    </td>
                  );
                const match = byPair.get(pairKey(row.id, col.id));
                // Divisions: two trainers who do not meet this matchday.
                if (!match)
                  return (
                    <td key={col.id}>
                      <span
                        className="match-cuadro-cell is-none"
                        title="Sin combate en esta jornada"
                      />
                    </td>
                  );
                const outcome: Outcome =
                  match.winner_id === row.id
                    ? "v"
                    : match.winner_id === col.id
                      ? "d"
                      : "p";
                tally[outcome]++;
                const picked = match.id === focused?.id && row.id === rowId;
                const mark =
                  match.id === focused?.id
                    ? picked
                      ? " is-picked"
                      : " is-mirror"
                    : row.id === rowId || col.id === colId
                      ? " is-cross"
                      : "";
                const said =
                  outcome === "v"
                    ? `ganó ${row.display_name}`
                    : outcome === "d"
                      ? `ganó ${col.display_name}`
                      : unplayed.toLowerCase();
                return (
                  <td key={col.id}>
                    <button
                      type="button"
                      className={`match-cuadro-cell is-${outcome}${mark}${fits(match) ? "" : " is-dim"}`}
                      aria-pressed={picked}
                      aria-label={`${row.display_name} contra ${col.display_name}: ${said}`}
                      onClick={() => onFocus({ match: match.id, row: row.id })}
                    >
                      {outcome === "v" ? "V" : outcome === "d" ? "D" : null}
                    </button>
                  </td>
                );
              });
              return (
                <tr key={row.id}>
                  <th scope="row">
                    <span
                      className={`match-cuadro-who${row.id === mine ? " is-me" : ""}${row.id === rowId ? " is-hot" : ""}`}
                    >
                      <span aria-hidden="true">
                        <TrainerPhoto name={row.display_name} />
                      </span>
                      <span className="match-cuadro-name">
                        {row.display_name}
                        {row.id === mine && <small> Tú</small>}
                      </span>
                    </span>
                  </th>
                  {cells}
                  <td className="match-cuadro-sum is-v">{tally.v}</td>
                  <td className="match-cuadro-sum is-d">{tally.d}</td>
                  {showUnplayed && (
                    <td className="match-cuadro-sum is-p">{tally.p}</td>
                  )}
                  <td className="match-cuadro-mini">
                    {tally.v}-{tally.d}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="match-cuadro-legend">
        <span>
          <i className="is-v">V</i> Ganó
        </span>
        <span>
          <i className="is-d">D</i> Perdió
        </span>
        <span>
          <i className="is-p" /> {unplayed}
        </span>
        <span>Cada combate sale dos veces: en la fila de cada uno</span>
      </p>
    </div>
  );
}
