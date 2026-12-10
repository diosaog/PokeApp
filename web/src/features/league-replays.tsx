import {
  createContext,
  useContext,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  Check,
  CheckCircle2,
  Crown,
  FileCode2,
  Film,
  LoaderCircle,
  Pencil,
  Play,
  Plus,
  UploadCloud,
} from "lucide-react";
import { api, ApiError, errorText } from "../api/client";
import type { Model, Overview } from "../api/types";
import { TrainerPhoto } from "../pokemon/presentation";
import { useApp, useRead } from "../state";
import { CommandState, Modal, useCommand } from "../ui";

export type LeagueMatch = {
  id: string;
  player_a_id: string;
  player_b_id: string;
  winner_id: string | null;
  status?: string;
};
export type LeagueReplay = Model<"ReplayRead">;
type ReplayPage = Model<"ReplayPage">;
type ReplayPreview = Model<"ReplayPreview">;
type ReplayState = { items: LeagueReplay[]; pending: boolean; error: unknown };
const ReplayContext = createContext<ReplayState | null>(null);
export const replaysPath = (season: string) =>
  `/v1/read/seasons/${season}/replays`;

export function LeagueReplayProvider({
  season,
  children,
}: {
  season: string;
  children: ReactNode;
}) {
  const q = useRead<ReplayPage>(replaysPath(season), !!season);
  const items =
    q.data?.season_id === season && Array.isArray(q.data.items)
      ? q.data.items
      : [];
  return (
    <ReplayContext.Provider
      value={{ items, pending: q.isPending, error: q.error }}
    >
      {children}
    </ReplayContext.Provider>
  );
}

function useReplays(season: string) {
  const shared = useContext(ReplayContext);
  const q = useRead<ReplayPage>(replaysPath(season), !shared && !!season);
  return (
    shared ?? {
      items:
        q.data?.season_id === season && Array.isArray(q.data.items)
          ? q.data.items
          : [],
      pending: q.isPending,
      error: q.error,
    }
  );
}

/** Only the backend's public, opaque replay route can become a clickable link. */
export function replayWatchUrl(value: string) {
  try {
    const base = new URL(api.base || window.location.origin);
    const url = new URL(value, base);
    const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
    if (
      url.origin !== base.origin ||
      url.username ||
      url.password ||
      url.search ||
      url.hash ||
      !(url.protocol === "https:" || (local && url.protocol === "http:")) ||
      !/^\/v1\/replays\/[a-zA-Z0-9_-]+\/watch$/.test(url.pathname)
    )
      return undefined;
    return url.href;
  } catch {
    return undefined;
  }
}

function previewError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 413) return "El archivo supera el límite de 2 MB.";
    if (error.status === 403)
      return "Solo los dos entrenadores del combate y los administradores pueden añadir el replay.";
    if (error.status === 415 || error.status === 422)
      return "Este archivo no contiene un replay válido de Pokémon Showdown. Descárgalo de nuevo y selecciona su archivo HTML.";
  }
  return errorText(error);
}

/** The match's state at a glance: a finished match shows its winner on the
 * card itself (owner 2026-12-10), so no «Victoria de …» line is needed. */
export function matchState(match: LeagueMatch, dayOpen = true) {
  return match.winner_id ? "done" : dayOpen ? "pending" : "none";
}
const stateLabel = {
  done: "Finalizado",
  pending: "Pendiente",
  none: "Sin resultado",
} as const;

export function LeagueReplayCard({
  data,
  match,
  dayNumber,
  showDay = true,
  dayOpen,
  onResult,
  resultDisabled = false,
}: {
  data: Overview;
  match: LeagueMatch;
  dayNumber?: number;
  /** Inside one matchday's list its number is already the heading. */
  showDay?: boolean;
  dayOpen?: boolean;
  onResult?: () => void;
  resultDisabled?: boolean;
}) {
  const { me } = useApp();
  const state = useReplays(data.season.id);
  const replay = state.items.find((item) => item.match_id === match.id);
  const [editing, setEditing] = useState(false);
  const playerA = data.players.find((p) => p.id === match.player_a_id);
  const playerB = data.players.find((p) => p.id === match.player_b_id);
  const first = playerA?.display_name || "Entrenador";
  const second = playerB?.display_name || "Entrenador";
  const matchup = `${first} contra ${second}`;
  const winner =
    match.winner_id === match.player_a_id
      ? first
      : match.winner_id === match.player_b_id
        ? second
        : null;
  const owner =
    me?.is_admin ||
    Boolean(
      me?.trainer_id &&
      [playerA?.trainer_id, playerB?.trainer_id].includes(me.trainer_id),
    );
  const canEdit =
    data.season.status === "active" &&
    Boolean(replay ? replay.can_edit : me && owner);
  const unavailable = !replay && (state.pending || Boolean(state.error));
  const watch = replay && replayWatchUrl(replay.watch_url);
  // While the day is open and the viewer may record results, touching the
  // match chooses its winner (as before the replays arrived, owner 2026-12-02);
  // the replay keeps its own small button in the card's corner (2026-12-10).
  const recording = Boolean(onResult);
  const resultLabel = `${winner ? "Cambiar" : "Registrar"} resultado: ${matchup}`;
  const status = matchState(match, dayOpen ?? data.season.status === "active");
  const side = (id: string) =>
    !match.winner_id ? "" : match.winner_id === id ? " is-winner" : " is-loser";
  const trainer = (id: string, name: string) => (
    <span className={`league-replay-trainer${side(id)}`}>
      <span className="league-replay-photo">
        <TrainerPhoto name={name} />
        {match.winner_id === id && (
          <Crown className="league-replay-crown" size={18} aria-hidden="true" />
        )}
      </span>
      <strong>{name}</strong>
    </span>
  );
  const replayHint = watch
    ? "Ver replay"
    : state.pending
      ? "Consultando replay…"
      : unavailable
        ? "Replay no disponible ahora"
        : canEdit
          ? "Añadir replay"
          : "Sin replay";
  const body = (
    <>
      <span className="league-replay-versus">
        {trainer(match.player_a_id, first)}
        <span className="match-vs">VS</span>
        {trainer(match.player_b_id, second)}
      </span>
      {recording && !winner && (
        <span className="league-replay-caption is-result">
          Toca para elegir el ganador
        </span>
      )}
    </>
  );
  return (
    <>
      <article
        className="league-match-card league-replay-card"
        data-state={status}
        aria-label={`Combate: ${matchup}`}
      >
        <div className="league-replay-head">
          <span className="league-replay-badge" data-state={status}>
            {status === "done" ? (
              <Check size={13} aria-hidden="true" />
            ) : (
              <i aria-hidden="true" />
            )}
            {stateLabel[status]}
            {/* The highlighted winner says it on screen; readers hear it. */}
            {winner && <span className="sr-only"> · Victoria de {winner}</span>}
          </span>
          {showDay && (
            <span className="league-replay-kicker">
              {dayNumber ? `JORNADA ${dayNumber}` : "COMBATE DE LIGA"}
            </span>
          )}
          <span className="league-replay-tools">
            {!recording && (
              // The whole card is the replay action here: this only shows it.
              <span
                className={`league-replay-chip${watch ? " has-replay" : ""}`}
                title={replayHint}
                aria-hidden="true"
              >
                {watch ? <Play size={14} /> : <Film size={14} />}
              </span>
            )}
            {recording &&
              (watch ? (
                <a
                  className="league-replay-icon has-replay"
                  href={watch}
                  target="_blank"
                  rel="noopener noreferrer"
                  title="Ver replay"
                  aria-label={`Ver replay: ${matchup}`}
                >
                  <Play size={15} aria-hidden="true" />
                </a>
              ) : unavailable ? (
                <span
                  className="league-replay-icon is-unavailable"
                  title={replayHint}
                  aria-label={replayHint}
                >
                  <Film size={15} aria-hidden="true" />
                </span>
              ) : (
                canEdit && (
                  <button
                    type="button"
                    className="league-replay-icon"
                    title="Añadir replay"
                    onClick={() => setEditing(true)}
                    aria-label={`Añadir replay: ${matchup}`}
                  >
                    <Plus size={15} aria-hidden="true" />
                  </button>
                )
              ))}
            {canEdit && !unavailable && (!recording || replay) && (
              <button
                type="button"
                className="league-replay-icon league-replay-pencil"
                aria-label={`Editar replay: ${matchup}`}
                title="Editar replay"
                onClick={() => setEditing(true)}
              >
                <Pencil size={14} />
              </button>
            )}
          </span>
        </div>
        {recording ? (
          <button
            type="button"
            className="league-replay-main"
            disabled={resultDisabled}
            onClick={onResult}
            aria-label={resultLabel}
          >
            {body}
          </button>
        ) : watch ? (
          <a
            className="league-replay-main"
            href={watch}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={`Ver replay: ${matchup}`}
          >
            {body}
          </a>
        ) : (
          <button
            type="button"
            className="league-replay-main"
            disabled={unavailable}
            onClick={() => setEditing(true)}
            aria-label={`${canEdit ? "Añadir replay" : "Consultar replay"}: ${matchup}`}
          >
            {body}
          </button>
        )}
      </article>
      {editing && (
        <ReplayEditor
          key={`${match.id}:${replay?.revision ?? 0}`}
          season={data.season.id}
          match={match}
          matchup={matchup}
          first={first}
          second={second}
          winner={winner}
          dayNumber={dayNumber}
          replay={replay}
          canEdit={canEdit}
          finished={data.season.status !== "active"}
          onClose={() => setEditing(false)}
        />
      )}
    </>
  );
}

function ReplayEditor({
  season,
  match,
  matchup,
  first,
  second,
  winner,
  dayNumber,
  replay,
  canEdit,
  finished,
  onClose,
}: {
  season: string;
  match: LeagueMatch;
  matchup: string;
  first: string;
  second: string;
  winner: string | null;
  dayNumber?: number;
  replay?: LeagueReplay;
  canEdit: boolean;
  finished: boolean;
  onClose: () => void;
}) {
  const path = `/v1/seasons/${season}/matches/${match.id}/replay`;
  const command = useCommand([replaysPath(season)]);
  const picker = useRef<HTMLInputElement>(null);
  const selection = useRef(0);
  const [busy, setBusy] = useState(false),
    [dragging, setDragging] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [upload, setUpload] = useState<{
    filename: string;
    html: string;
  } | null>(null);
  const [preview, setPreview] = useState<ReplayPreview | null>(null);
  const locked = busy || command.pending || command.uncertain;
  async function selectFile(file?: File) {
    if (!file || locked || !canEdit) return;
    const turn = ++selection.current;
    setError(null);
    setPreview(null);
    setUpload(null);
    if (!/\.html?$/i.test(file.name)) {
      setError(
        "Selecciona el archivo HTML descargado desde Pokémon Showdown (.html o .htm).",
      );
      return;
    }
    if (file.size > 2 * 1024 * 1024 || file.size === 0) {
      setError("El replay debe ser un archivo HTML de hasta 2 MB.");
      return;
    }
    setBusy(true);
    try {
      const body = { filename: file.name, html: await file.text() };
      if (new TextEncoder().encode(body.html).byteLength > 2 * 1024 * 1024)
        throw new ApiError(413, "REPLAY_TOO_LARGE");
      const result = await api.request<ReplayPreview>(`${path}/preview`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (turn !== selection.current) return;
      setUpload(body);
      setPreview(result);
    } catch (failure) {
      if (turn === selection.current) setError(previewError(failure));
    } finally {
      if (turn === selection.current) setBusy(false);
    }
  }
  const currentWatch = replay && replayWatchUrl(replay.watch_url);
  return (
    <Modal
      title="Replay del combate"
      className="league-replay-dialog"
      onClose={() => {
        if (!command.pending && !command.uncertain) {
          ++selection.current;
          onClose();
        }
      }}
    >
      <div className="league-replay-modal-title">
        <span className="eyebrow">
          {dayNumber ? `JORNADA ${dayNumber}` : "ENFRENTAMIENTO DE LIGA"}
        </span>
        <h3 className="league-replay-modal-versus" aria-label={matchup}>
          <span>
            <TrainerPhoto name={first} />
            <strong>{first}</strong>
          </span>
          <span className="match-vs" aria-hidden="true">
            VS
          </span>
          <span>
            <TrainerPhoto name={second} />
            <strong>{second}</strong>
          </span>
        </h3>
        <p className="league-replay-official-result">
          Resultado registrado: {winner ? `Victoria de ${winner}` : "Pendiente"}
        </p>
      </div>
      {replay && (
        <div className="league-replay-current">
          <FileCode2 size={20} />
          <div>
            <strong>{replay.filename}</strong>
            <span>Replay guardado · versión {replay.revision}</span>
          </div>
          {currentWatch && (
            <a
              className="text-link"
              href={currentWatch}
              target="_blank"
              rel="noopener noreferrer"
            >
              Ver replay ↗
            </a>
          )}
        </div>
      )}
      {canEdit ? (
        <>
          <p>
            Descarga el replay desde Pokémon Showdown y selecciona aquí el
            archivo HTML.
          </p>
          <input
            ref={picker}
            className="league-replay-file"
            type="file"
            accept=".html,.htm,text/html"
            aria-label="Archivo del replay de Pokémon Showdown"
            disabled={locked}
            onChange={(event) => {
              void selectFile(event.target.files?.[0]);
              event.currentTarget.value = "";
            }}
          />
          <div
            className={`league-replay-drop${dragging ? " is-dragging" : ""}`}
            onDragOver={(event) => {
              event.preventDefault();
              if (!locked) setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              if (event.dataTransfer.files.length !== 1) {
                setError("Añade un solo replay por combate.");
                return;
              }
              void selectFile(event.dataTransfer.files[0]);
            }}
          >
            {busy ? (
              <LoaderCircle className="spin" size={32} />
            ) : (
              <UploadCloud size={32} />
            )}
            <strong>
              {busy ? "Comprobando replay…" : "Arrastra aquí tu replay"}
            </strong>
            <span>Archivo .html · máximo 2 MB</span>
            <button
              type="button"
              className="button secondary"
              disabled={locked}
              onClick={() => picker.current?.click()}
            >
              Seleccionar archivo
            </button>
          </div>
          {preview && upload && (
            <section
              className="league-replay-preview"
              aria-label="Vista previa del archivo"
            >
              <span className="league-replay-preview-title">
                <CheckCircle2 size={18} /> Archivo comprobado
              </span>
              <strong>{upload.filename}</strong>
              <dl>
                <div>
                  <dt>Entrenadores del replay</dt>
                  <dd>
                    {preview.player_a} <span>vs</span> {preview.player_b}
                  </dd>
                </div>
                <div>
                  <dt>Ganador del replay</dt>
                  <dd>{preview.winner || "Empate / sin ganador"}</dd>
                </div>
                <div>
                  <dt>Turnos</dt>
                  <dd>{preview.turns}</dd>
                </div>
              </dl>
              <p>
                Comprueba que corresponde a este combate. El resultado oficial
                se registra por separado.
              </p>
            </section>
          )}
          {error && (
            <p role="alert" className="league-replay-error">
              {error}
            </p>
          )}
          <CommandState command={command} />
          <div className="league-replay-modal-actions">
            <button
              type="button"
              className="button secondary"
              disabled={command.pending || command.uncertain}
              onClick={onClose}
            >
              Cancelar
            </button>
            <button
              type="button"
              className="button primary"
              disabled={!preview || !upload || locked}
              onClick={async () => {
                if (
                  upload &&
                  preview &&
                  (await command.execute(
                    path,
                    { ...upload, expected_revision: replay?.revision ?? 0 },
                    "PUT",
                  ))
                )
                  onClose();
              }}
            >
              {command.pending
                ? "Guardando…"
                : replay
                  ? "Guardar cambio"
                  : "Guardar replay"}
            </button>
          </div>
        </>
      ) : (
        <p className="league-replay-empty">
          {finished
            ? "Los replays se retiran al finalizar la temporada."
            : "Todavía no hay un replay. Los entrenadores de este combate y los administradores pueden añadirlo."}
        </p>
      )}
      <p className="league-replay-retention">
        Los replays permanecen disponibles durante todas las jornadas de esta
        temporada y se retiran al finalizarla.
      </p>
    </Modal>
  );
}
