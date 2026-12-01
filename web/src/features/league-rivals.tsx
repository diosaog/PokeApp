import { useState } from "react";
import { ArrowUpRight, Swords, Trophy } from "lucide-react";
import type { Overview } from "../api/types";
import { TrainerPhoto } from "../pokemon/presentation";
import { useApp, useOverview } from "../state";
import { Empty, Field, Loading, Modal, Notice } from "../ui";
import { LeagueReplayCard } from "./league-replays";
import { participantLabel } from "./admin-labels";

export function completedLeagueMatches(data: Overview) {
  const players = new Set(data.players.map((p) => p.id));
  const days = new Map(data.days.map((d) => [d.id, d]));
  const seen = new Set<string>();
  return data.matches.filter((match) => {
    const day = days.get(match.matchday_id);
    if (
      seen.has(match.id) ||
      !day ||
      !["open", "closed"].includes(day.status) ||
      match.status !== "completed" ||
      match.player_a_id === match.player_b_id ||
      !players.has(match.player_a_id) ||
      !players.has(match.player_b_id) ||
      ![match.player_a_id, match.player_b_id].includes(match.winner_id ?? "")
    )
      return false;
    seen.add(match.id);
    return true;
  });
}

export function LeagueRivals() {
  const query = useOverview();
  return query.isPending ? (
    <Loading />
  ) : query.error ? (
    <Notice error={query.error} />
  ) : query.data ? (
    <Rivalries key={query.data.season.id} data={query.data} />
  ) : null;
}

export function Rivalries({ data }: { data: Overview }) {
  const { me } = useApp();
  const [selected, setSelected] = useState(
    () =>
      data.players.find((p) => p.trainer_id === me?.trainer_id)?.id ??
      data.players[0]?.id ??
      "",
  );
  const [opponent, setOpponent] = useState<string | null>(null);
  const owner =
    data.players.find((p) => p.id === selected) ??
    data.players.find((p) => p.trainer_id === me?.trainer_id) ??
    data.players[0];
  if (!owner)
    return <Empty>Todavía no hay entrenadores en esta temporada.</Empty>;
  const matches = completedLeagueMatches(data).filter(
    (m) => m.player_a_id === owner.id || m.player_b_id === owner.id,
  );
  const wins = matches.filter((m) => m.winner_id === owner.id).length;
  const losses = matches.length - wins;
  const rivals = data.players.filter((p) => p.id !== owner.id);
  const rival = rivals.find((p) => p.id === opponent);
  const encounters = rival
    ? matches
        .filter((m) => m.player_a_id === rival.id || m.player_b_id === rival.id)
        .sort(
          (a, b) =>
            (data.days.find((d) => d.id === b.matchday_id)?.number ?? 0) -
            (data.days.find((d) => d.id === a.matchday_id)?.number ?? 0),
        )
    : [];
  const provisional = matches.some(
    (m) => data.days.find((d) => d.id === m.matchday_id)?.status === "open",
  );
  return (
    <section className="league-rivals" aria-labelledby="league-rivals-title">
      <div className="league-rivals-heading">
        <div>
          <span className="eyebrow">CADA ENFRENTAMIENTO DEJA HUELLA</span>
          <h2 id="league-rivals-title">Rivales</h2>
          <p>
            El balance de {owner.display_name} contra los entrenadores de{" "}
            {data.season.name}.
          </p>
        </div>
        <Field label="Entrenador">
          <select
            value={owner.id}
            onChange={(event) => {
              setSelected(event.target.value);
              setOpponent(null);
            }}
          >
            {data.players.map((p) => (
              <option key={p.id} value={p.id}>
                {p.display_name}
                {p.trainer_id === me?.trainer_id ? " · Tú" : ""}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <div
        className="league-rivals-summary"
        aria-label={`Balance de ${owner.display_name}`}
      >
        <div className="league-rivals-identity">
          <TrainerPhoto name={owner.display_name} />
          <strong>{owner.display_name}</strong>
        </div>
        <div>
          <Swords size={19} />
          <strong>{matches.length}</strong>
          <span>Combates</span>
        </div>
        <div className="rival-wins">
          <Trophy size={19} />
          <strong>{wins}</strong>
          <span>Victorias</span>
        </div>
        <div className="rival-losses">
          <strong>{losses}</strong>
          <span>Derrotas</span>
        </div>
      </div>
      {provisional && (
        <p className="league-rivals-provisional">
          Incluye resultados registrados de la jornada abierta, todavía
          provisionales.
        </p>
      )}
      <div className="league-rivals-grid">
        {rivals.map((p) => {
          const played = matches.filter(
            (m) => m.player_a_id === p.id || m.player_b_id === p.id,
          );
          const won = played.filter((m) => m.winner_id === owner.id).length,
            lost = played.length - won;
          return (
            <button
              type="button"
              key={p.id}
              className="league-rival-card"
              onClick={() => setOpponent(p.id)}
              aria-label={`${owner.display_name} contra ${p.display_name}: ${won} victorias, ${lost} derrotas`}
            >
              <div className="league-rival-identity">
                <TrainerPhoto name={p.display_name} />
                <div>
                  <strong>{p.display_name}</strong>
                  <span>
                    {played.length
                      ? `${played.length} ${played.length === 1 ? "combate" : "combates"}`
                      : "Sin enfrentamientos"}
                    {p.status !== "active"
                      ? ` · ${participantLabel(p.status)}`
                      : ""}
                  </span>
                </div>
              </div>
              <div className="league-rival-score">
                <div className="rival-wins">
                  <strong>{won}</strong>
                  <span>Victorias</span>
                </div>
                <span className="league-rival-score-divider">/</span>
                <div className="rival-losses">
                  <strong>{lost}</strong>
                  <span>Derrotas</span>
                </div>
              </div>
              <div
                className={`league-rival-bar${played.length ? "" : " is-empty"}`}
                aria-hidden="true"
              >
                {!!played.length && (
                  <>
                    <span
                      style={{ width: `${(won / played.length) * 100}%` }}
                    />
                    <span
                      style={{ width: `${(lost / played.length) * 100}%` }}
                    />
                  </>
                )}
              </div>
              <span className="league-rival-link">
                Ver encuentros <ArrowUpRight size={17} />
              </span>
            </button>
          );
        })}
      </div>
      {!rivals.length && (
        <Empty>
          El balance aparecerá cuando haya más entrenadores en esta temporada.
        </Empty>
      )}
      {rival && (
        <Modal
          title={`${owner.display_name} contra ${rival.display_name}`}
          className="league-rival-encounters"
          size="lg"
          onClose={() => setOpponent(null)}
        >
          <p>
            Encuentros de esta temporada. Las victorias y derrotas se muestran
            desde el lado de {owner.display_name}.
          </p>
          {encounters.length ? (
            <div className="league-rival-encounter-list">
              {encounters.map((match) => (
                <LeagueReplayCard
                  key={match.id}
                  data={data}
                  match={match}
                  dayNumber={
                    data.days.find((d) => d.id === match.matchday_id)?.number
                  }
                />
              ))}
            </div>
          ) : (
            <Empty>Todavía no hay combates entre estos entrenadores.</Empty>
          )}
        </Modal>
      )}
    </section>
  );
}
