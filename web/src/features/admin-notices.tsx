import { useEffect, useMemo, useState, type CSSProperties } from "react";
import {
  ArrowRight,
  ChevronDown,
  ChevronUp,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { ApiError } from "../api/client";
import type { Model } from "../api/types";
import { useApp, useRead } from "../state";
import { CommandState, Empty, Loading, Notice, Tag, useCommand } from "../ui";
import {
  ItemIcon,
  PokemonSprite,
  SpriteGeneration,
  gameGeneration,
} from "../pokemon/presentation";
import { pokemonName } from "../pokemon/localization";

type Overview = Model<"SaveAuditOverview">;
type Row = Overview["notices"][number];
type Change = Row["changes"][number];
type Status = Row["status"];

// Two verdicts only (owner, 2026-12-10): «Culpable» is the stored «reviewed»
// state, «Inocente» the stored «justified» one. Old «confirmed» notices read as
// «Inocente» too. The database states stay as they are: only the words change.
const statusName: Record<Status, string> = {
  pending: "Pendiente",
  reviewed: "Culpable",
  justified: "Inocente",
  confirmed: "Inocente",
};
type Verdict = "pending" | "reviewed" | "justified";
const verdict = (status: Status): Verdict =>
  status === "confirmed" ? "justified" : status;
const tabs: [Verdict, string][] = [
  ["pending", "Pendientes"],
  ["reviewed", "Culpables"],
  ["justified", "Inocentes"],
];
const genders: Record<string, string> = {
  M: "Macho",
  F: "Hembra",
  N: "Sin sexo",
};
const moment = (value: string) =>
  new Intl.DateTimeFormat("es", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
const placeName = (place: { source: string; box: number; slot: number }) =>
  place.source === "party" ? "Equipo" : `Caja ${place.box}`;

const SCALE: Record<string, number> = { iv: 31, ev: 252 };

// Objects arrive as the save's own IDs ("Item #234"): only the notice's game
// says which item table they belong to (Gen 3 numbers mean other objects).
type ItemTable = 6 | 7 | undefined;
const itemTable = (game: string): ItemTable =>
  (gameGeneration(game) ?? undefined) as ItemTable;

function shown(change: Change, value: Change["before"]) {
  if (value === null || value === undefined) return "—";
  if (change.kind === "ability" || change.kind === "nature")
    return pokemonName(change.kind, value as string);
  if (change.kind === "species") return pokemonName("species", value as string);
  if (change.kind === "moves" && Array.isArray(value))
    return value.map((move) => pokemonName("move", move)).join(", ") || "—";
  if (change.kind === "bool" || typeof value === "boolean")
    return value ? "Sí" : "No";
  if (change.field === "gender") return genders[String(value)] ?? String(value);
  return String(value);
}

/** The heart of a notice: how far a value jumped, against its scale. */
function Jump({ change }: { change: Change }) {
  const max = SCALE[change.kind];
  const before = change.before as number;
  const after = change.after as number;
  const rise = after >= before;
  const position = (value: number) =>
    `${Math.round((Math.min(value, max) / max) * 100)}%`;
  return (
    <span
      className="aviso-meter"
      data-rise={rise}
      role="img"
      aria-label={`${before} antes, ${after} ahora, sobre ${max}`}
      style={
        {
          "--before": position(before),
          "--after": position(after),
        } as CSSProperties
      }
    >
      <span className="aviso-meter-before" />
      <span className="aviso-meter-change" />
    </span>
  );
}

function Values({ change }: { change: Change }) {
  const delta =
    typeof change.before === "number" && typeof change.after === "number"
      ? change.after - change.before
      : null;
  return (
    <span className="aviso-values">
      <span className="aviso-was">{shown(change, change.before)}</span>
      <ArrowRight size={14} aria-hidden="true" />
      <strong>{shown(change, change.after)}</strong>
      {delta !== null && (
        <small>
          {delta > 0 ? "+" : ""}
          {delta}
        </small>
      )}
    </span>
  );
}

function Evidence({ change, table }: { change: Change; table: ItemTable }) {
  if (change.kind === "item") {
    const name = pokemonName("item", change.item ?? "", table);
    return (
      <li className="aviso-item" data-severity={change.severity}>
        <span className="aviso-item-art">
          <ItemIcon name={name} />
        </span>
        <span className="aviso-item-name">
          <strong>{name}</strong>
          {!!change.holders?.length && (
            <small>Equipado en {change.holders.join(", ")}</small>
          )}
        </span>
        <span className="aviso-count-jump">
          <span>{String(change.before)}</span>
          <ArrowRight size={16} aria-hidden="true" />
          <strong>{String(change.after)}</strong>
        </span>
        {!!change.justified && (
          <small className="aviso-item-known">
            {change.justified} de PokeApp
          </small>
        )}
      </li>
    );
  }
  const numeric =
    (change.kind === "iv" || change.kind === "ev") &&
    typeof change.before === "number" &&
    typeof change.after === "number";
  return (
    <li className="aviso-evidence" data-severity={change.severity}>
      <span className="aviso-field">{change.label}</span>
      {numeric ? <Jump change={change} /> : <span aria-hidden="true" />}
      <Values change={change} />
    </li>
  );
}

function Details({
  notice,
  path,
  canAct,
}: {
  notice: Row;
  path: string;
  canAct: boolean;
}) {
  // An object row already says everything; the other changes keep their why.
  const reasons = [
    ...new Set(
      notice.changes.filter((c) => c.kind !== "item").map((c) => c.reason),
    ),
  ];
  return (
    <div className="aviso-detail">
      <ul className="aviso-evidences" aria-label="Qué ha cambiado">
        {notice.changes.map((change) => (
          <Evidence
            change={change}
            table={itemTable(notice.game)}
            key={change.field}
          />
        ))}
      </ul>
      {reasons.map((reason) => (
        <p className="aviso-reason" key={reason}>
          {reason}
        </p>
      ))}
      {!!notice.operations.length && (
        <p className="aviso-known">
          <ShieldCheck size={15} aria-hidden="true" />
          <span>
            Registrado en PokeApp:{" "}
            {notice.operations
              .map((op) =>
                op.at ? `${op.label} (${moment(op.at)})` : op.label,
              )
              .join(", ")}
          </span>
        </p>
      )}
      {canAct && <Decide notice={notice} path={path} />}
      {!!notice.events.length && (
        <ol className="aviso-history" aria-label="Historial">
          {notice.events.map((event, index) => (
            <li key={index}>
              {moment(event.at)} · {event.actor ?? "—"}:{" "}
              {statusName[event.from_status]}{" "}
              <ArrowRight size={12} aria-hidden="true" />{" "}
              {statusName[event.to_status]}
              {event.note && <q>{event.note}</q>}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

// The administrator's decision: one click. It only changes this notice's
// administrative state, never a save, the points or the trainer.
function Decide({ notice, path }: { notice: Row; path: string }) {
  const { holdAdminNavigation } = useApp();
  const command = useCommand([path]);
  const [note, setNote] = useState("");
  useEffect(
    () =>
      command.pending || command.uncertain ? holdAdminNavigation() : undefined,
    [command.pending, command.uncertain, holdAdminNavigation],
  );
  const busy = command.pending || command.uncertain;
  async function decide(status: Status) {
    const text = note.trim();
    // The database asks for a word for «Inocente» (084, «justified»): an
    // empty observation is recorded as exactly that.
    const sent =
      status === "justified" && text.length < 3
        ? text
          ? `«${text}»`
          : "Sin observación"
        : text;
    const ok = await command.execute(`${path}/${notice.id}/status`, {
      status,
      note: sent,
    } satisfies Model<"NoticeStatusBody">);
    if (ok) setNote("");
  }
  const actions: [Verdict, string][] = [
    ["reviewed", "Culpable"],
    ["justified", "Inocente"],
    ["pending", "Reabrir"],
  ];
  return (
    <div className="aviso-decide">
      <div className="aviso-decide-row">
        <input
          type="text"
          value={note}
          maxLength={1000}
          aria-label="Observación"
          placeholder="Observación (opcional)"
          disabled={busy}
          onChange={(event) => setNote(event.target.value)}
        />
        {actions
          .filter(([status]) => status !== verdict(notice.status))
          .map(([status, label]) => (
            <button
              type="button"
              key={status}
              className="aviso-action"
              data-status={status}
              disabled={busy}
              onClick={() => void decide(status)}
            >
              {label}
            </button>
          ))}
      </div>
      <CommandState command={command} />
    </div>
  );
}

function NoticeCard({
  notice,
  path,
  canAct,
  open,
  showStatus,
  onToggle,
}: {
  notice: Row;
  path: string;
  canAct: boolean;
  open: boolean;
  showStatus: boolean;
  onToggle: () => void;
}) {
  const p = notice.pokemon;
  const generation = gameGeneration(notice.game);
  const who = [
    notice.display_name,
    p &&
      [
        p.nickname
          ? `${p.nickname} (${pokemonName("species", p.species)})`
          : pokemonName("species", p.species),
        p.level ? `Nv. ${p.level}` : "",
      ]
        .filter(Boolean)
        .join(" "),
    p && placeName(p.location),
    moment(notice.detected_at),
  ].filter(Boolean);
  return (
    <li
      className="aviso"
      data-severity={notice.severity}
      data-status={notice.status}
    >
      <button
        type="button"
        className="aviso-head"
        aria-expanded={open}
        onClick={onToggle}
      >
        <span className="aviso-lamp" aria-hidden="true" />
        <span className="aviso-art" aria-hidden="true">
          {p ? (
            <SpriteGeneration.Provider value={generation}>
              <PokemonSprite
                isEgg={p.is_egg}
                species={p.species}
                form={p.form}
                shiny={p.shiny}
              />
            </SpriteGeneration.Provider>
          ) : (
            notice.changes[0]?.item && (
              <ItemIcon
                name={pokemonName(
                  "item",
                  notice.changes[0].item,
                  itemTable(notice.game),
                )}
              />
            )
          )}
        </span>
        <span className="aviso-summary">
          <strong>{notice.title}</strong>
          <span className="aviso-who">{who.join(" · ")}</span>
        </span>
        {showStatus && <Tag>{statusName[notice.status]}</Tag>}
        <span className="aviso-chevron" aria-hidden="true">
          {open ? <ChevronUp size={18} /> : <ChevronDown size={18} />}
        </span>
      </button>
      {open && <Details notice={notice} path={path} canAct={canAct} />}
    </li>
  );
}

export function NoticesDesk() {
  const { season, me } = useApp();
  const path = `/v1/admin/seasons/${season}/notices`;
  const [off, setOff] = useState(false);
  const q = useRead<Overview>(path, !!season, off ? undefined : 30000);
  const unavailable =
    q.error instanceof ApiError &&
    (q.error.code === "NOTICES_UNAVAILABLE" || q.error.status === 404);
  useEffect(() => setOff(unavailable), [unavailable]);
  const analyze = useCommand([path]);
  const [status, setStatus] = useState<Verdict | "all">("pending");
  const [trainer, setTrainer] = useState("all");
  const [open, setOpen] = useState<string | null>(null);
  const notices = useMemo(() => q.data?.notices ?? [], [q.data]);
  const mine = useMemo(
    () => notices.filter((n) => trainer === "all" || n.trainer_id === trainer),
    [notices, trainer],
  );
  if (unavailable)
    return (
      <section className="empty">
        <h2>Los avisos todavía no están activos</h2>
      </section>
    );
  if (q.isPending) return <Loading />;
  if (!q.data) return <Notice error={q.error} />;
  const count = (id: Verdict) =>
    mine.filter((n) => verdict(n.status) === id).length;
  const visible = mine.filter(
    (n) => status === "all" || verdict(n.status) === status,
  );
  const pending = notices.filter((n) => n.status === "pending");
  const high = pending.filter((n) => n.severity === "alta").length;
  const waiting = q.data.pending_saves;
  return (
    <div className="avisos">
      <Notice error={q.error} />
      <header
        className="avisos-top"
        data-severity={high ? "alta" : pending.length ? "media" : undefined}
      >
        <h2>
          {pending.length
            ? `${pending.length} pendiente${pending.length === 1 ? "" : "s"}`
            : "Todo revisado"}{" "}
          {!!high && <small>{high} de gravedad alta</small>}
        </h2>
        {waiting > 0 && (
          <button
            type="button"
            className="secondary"
            disabled={analyze.pending}
            onClick={() => void analyze.execute(`${path}/analyze`, {})}
          >
            <RefreshCw size={15} aria-hidden="true" /> Analizar {waiting}{" "}
            partida{waiting === 1 ? "" : "s"}
          </button>
        )}
      </header>
      <CommandState command={analyze} />

      <div className="avisos-bar">
        <nav className="tabs" aria-label="Filtrar por estado">
          {tabs.map(([id, label]) => (
            <button
              type="button"
              key={id}
              aria-pressed={status === id}
              className={status === id ? "active" : ""}
              onClick={() => setStatus(id)}
            >
              {label} <b>{count(id)}</b>
            </button>
          ))}
          <button
            type="button"
            aria-pressed={status === "all"}
            className={status === "all" ? "active" : ""}
            onClick={() => setStatus("all")}
          >
            Todos
          </button>
        </nav>
        {q.data.trainers.length > 1 && (
          <select
            aria-label="Entrenador"
            value={trainer}
            onChange={(e) => setTrainer(e.target.value)}
          >
            <option value="all">Todos los entrenadores</option>
            {q.data.trainers.map((t) => (
              <option key={t.trainer_id} value={t.trainer_id}>
                {t.display_name}
              </option>
            ))}
          </select>
        )}
      </div>

      {visible.length ? (
        <ol className="avisos-list">
          {visible.map((notice) => (
            <NoticeCard
              key={notice.id}
              notice={notice}
              path={path}
              canAct={Boolean(me?.is_admin)}
              open={open === notice.id}
              showStatus={status === "all"}
              onToggle={() => setOpen(open === notice.id ? null : notice.id)}
            />
          ))}
        </ol>
      ) : (
        <Empty>
          {notices.length
            ? "No hay avisos aquí."
            : "Todavía no hay avisos esta temporada."}
        </Empty>
      )}
    </div>
  );
}
