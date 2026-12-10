import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  CalendarCheck,
  Check,
  Clock3,
  History,
  Info,
  PackageOpen,
  RefreshCw,
  Ticket,
  TimerReset,
  Trophy,
  Volume2,
  VolumeX,
} from "lucide-react";
import { useApp, useRead, queries } from "../state";
import { Heading, Loading, Notice } from "../ui";
import { usePrefs, writePrefs } from "../preferences";
import { RewardArt, WeeklyRoulette } from "./weekly-roulette/WeeklyRoulette";
import { rouletteTiers, rouletteTierLabels } from "./weekly-roulette/contracts";
import {
  readRouletteRecovery,
  rouletteDrawPort,
  rouletteRecoveryStore,
  rouletteStorageKey,
  type RouletteCreditKind,
  type RouletteFeedItem,
  type RouletteResult,
  type RouletteState,
} from "./roulette-api";
import "./roulette.css";

const CYCLE_MS = 72 * 3600 * 1000;
const creditNames: Record<RouletteCreditKind, string> = {
  periodic: "Giro de 72 horas",
  matchday: "Giro de jornada",
  bonus: "Giro extra",
};
const percent = (bp: number) =>
  `${new Intl.NumberFormat("es-ES", { maximumFractionDigits: bp < 100 ? 2 : 1 }).format(bp / 100)} %`;
const dateLabel = (iso: string) =>
  new Intl.DateTimeFormat("es-ES", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Europe/Madrid",
  }).format(new Date(iso));
const shortDate = (iso: string) =>
  new Intl.DateTimeFormat("es-ES", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Europe/Madrid",
  }).format(new Date(iso));

/** While the reel spins, a list keeps what it showed before the draw: a
 * background refresh must not reveal the prize before the needle stops. */
function useHeld<T>(value: T, hold: boolean) {
  const [held, setHeld] = useState(value);
  useEffect(() => {
    if (!hold) setHeld(value);
  }, [hold, value]);
  return hold ? held : value;
}

function NextCredit({
  at,
  serverTime,
}: {
  at: string | null;
  serverTime: string;
}) {
  // Local elapsed time only animates the server's deadline. It never grants.
  const origin = useMemo(
    () => ({ server: Date.parse(serverTime), local: performance.now() }),
    [serverTime],
  );
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    setElapsed(0);
    const timer = setInterval(
      () => setElapsed(performance.now() - origin.local),
      1000,
    );
    return () => clearInterval(timer);
  }, [origin]);
  const remaining = at
    ? Math.max(0, Date.parse(at) - origin.server - elapsed)
    : null;
  const seconds = remaining === null ? null : Math.ceil(remaining / 1000);
  const two = (value: number) => value.toString().padStart(2, "0");
  const countdown =
    seconds === null
      ? "—"
      : seconds === 0
        ? "¡Ya está aquí!"
        : `${two(Math.floor(seconds / 3600))}:${two(Math.floor((seconds % 3600) / 60))}:${two(seconds % 60)}`;
  const progress =
    remaining === null ? 0 : Math.min(1, Math.max(0, 1 - remaining / CYCLE_MS));
  return (
    <div className="roulette-next">
      <span className="roulette-next-icon">
        <TimerReset size={22} />
      </span>
      <div>
        <span>Próximo giro de 72 horas</span>
        <strong aria-label="Tiempo hasta el próximo giro">{countdown}</strong>
        <div
          className="roulette-cycle"
          role="progressbar"
          aria-label="Progreso hacia el próximo giro"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(progress * 100)}
        >
          <i style={{ width: `${progress * 100}%` }} />
        </div>
        <small>
          {at ? dateLabel(at) : "Vuelve a contar cuando la Liga está activa"}
        </small>
      </div>
    </div>
  );
}

function deliveryLabel(result: RouletteResult) {
  if (result.delivery_status === "cancelled") return "Anulado";
  if (result.coin_amount) return `+${result.coin_amount} PK₽ añadidas`;
  if (result.bonus_credits) return `+${result.bonus_credits} giros extra`;
  if (result.delivery_status === "delivered")
    return result.egg_reward_id ? "Huevo en tu Caja 6" : "Entregado";
  return result.egg_reward_id
    ? "Llega a la Caja 6 con el juego cerrado"
    : "Pendiente de recoger";
}

function HistoryItem({
  result,
  trainer,
}: {
  result: RouletteResult;
  trainer: string;
}) {
  const done = result.delivery_status === "delivered";
  return (
    <li className="roulette-history-item" data-tier={result.reward.tier}>
      <RewardArt reward={result.reward} />
      <div>
        <strong>{result.reward.name}</strong>
        <span>
          {rouletteTierLabels[result.reward.tier]} ·{" "}
          {creditNames[result.credit_kind]}
        </span>
        <time dateTime={result.created_at}>{shortDate(result.created_at)}</time>
      </div>
      <div className="roulette-history-status" data-done={done}>
        {result.purchase_id && result.delivery_status === "pending" ? (
          <Link to={`/entrenadores/${trainer}`}>
            Recoger <ArrowRight size={14} />
          </Link>
        ) : (
          <span>
            {done ? <Check size={14} /> : <Clock3 size={13} />}{" "}
            {deliveryLabel(result)}
          </span>
        )}
      </div>
    </li>
  );
}

function FeedItem({ item, mine }: { item: RouletteFeedItem; mine: boolean }) {
  return (
    <li
      className="roulette-feed-item"
      data-tier={item.reward.tier}
      data-mine={mine || undefined}
    >
      <RewardArt reward={item.reward} />
      <div>
        <span className="roulette-feed-who">
          {item.display_name}
          {mine && <small> (tú)</small>}
        </span>
        <strong>{item.reward.name}</strong>
      </div>
      <div className="roulette-feed-meta">
        <span>{rouletteTierLabels[item.reward.tier]}</span>
        <time dateTime={item.created_at} title={dateLabel(item.created_at)}>
          {shortDate(item.created_at)}
        </time>
      </div>
    </li>
  );
}

/** Ruleta › Historial: what the roulette gave to everyone in the League. */
function LeagueFeed({
  base,
  trainer,
  hold,
}: {
  base: string;
  trainer: string;
  hold: boolean;
}) {
  const feed = useRead<{ items: RouletteFeedItem[] }>(
    `${base}/feed`,
    true,
    30000,
  );
  const items = useHeld(feed.data?.items, hold);
  return (
    <section
      className="roulette-history roulette-feed"
      aria-labelledby="roulette-feed-title"
    >
      <header>
        <div>
          <Trophy size={18} />
          <h2 id="roulette-feed-title">Historial</h2>
        </div>
        {!!items?.length && (
          <span className="roulette-feed-count">
            {items.length} {items.length === 1 ? "premio" : "premios"}
          </span>
        )}
      </header>
      <Notice error={feed.error} />
      {feed.isPending ? (
        <Loading />
      ) : items?.length ? (
        <ul
          className="roulette-scroll"
          tabIndex={0}
          aria-label="Premios de toda la Liga"
        >
          {items.map((item) => (
            <FeedItem
              key={item.spin_id}
              item={item}
              mine={item.trainer_id === trainer}
            />
          ))}
        </ul>
      ) : (
        !feed.error && (
          <div className="roulette-history-empty">
            <PackageOpen size={28} />
            <strong>Nadie ha girado todavía</strong>
            <p>Aquí verás lo que le toca a cada entrenador.</p>
          </div>
        )
      )}
    </section>
  );
}

function Odds({ state }: { state: RouletteState }) {
  const nextBonus = state.next_credit_kind === "bonus";
  const [mode, setMode] = useState<"next" | "regular" | "bonus">("next");
  const bonus = mode === "bonus" || (mode === "next" && nextBonus);
  return (
    <section className="roulette-odds" aria-labelledby="roulette-odds-title">
      <header>
        <div>
          <span className="eyebrow">A CARTAS DESCUBIERTAS</span>
          <h2 id="roulette-odds-title">Qué puede tocarte</h2>
        </div>
        <label>
          Probabilidades
          <select
            value={mode}
            onChange={(event) => setMode(event.target.value as typeof mode)}
          >
            <option value="next">
              Tu próximo giro{nextBonus ? " (extra)" : ""}
            </option>
            <option value="regular">Giro de 72 h o de jornada</option>
            <option value="bonus">Giro extra</option>
          </select>
        </label>
      </header>
      <p className="roulette-odds-note">
        {bonus
          ? "Los giros extra mantienen la probabilidad de cada rareza, pero no pueden dar otro vale de tiradas: su parte se reparte entre los demás premios épicos."
          : "Cada porcentaje es la probabilidad total de ese premio en un giro. El servidor sortea con un generador criptográfico: nadie, ni la app, elige el resultado."}
      </p>
      <div className="roulette-tier-grid">
        {rouletteTiers.map((tier) => {
          const prizes = state.catalog.filter((reward) => reward.tier === tier);
          const bp = (reward: (typeof prizes)[number]) =>
            bonus ? reward.bonus_probability_bp : reward.base_probability_bp;
          return (
            <section className="roulette-tier" data-tier={tier} key={tier}>
              <header>
                <h3>
                  <i />
                  {rouletteTierLabels[tier]}
                </h3>
                <strong>
                  {percent(prizes.reduce((sum, reward) => sum + bp(reward), 0))}
                </strong>
              </header>
              <ul>
                {prizes.map((reward) => (
                  <li
                    key={reward.id}
                    className={bp(reward) === 0 ? "is-unavailable" : undefined}
                  >
                    <RewardArt reward={reward} />
                    <span>{reward.name}</span>
                    <b>{percent(bp(reward))}</b>
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
      </div>
      <p className="roulette-odds-note">
        Los vales (bayas, gemas, potenciadores y fósiles) te dejan elegir el
        objeto al recogerlo desde tu inventario. Los objetos llegan a tu bolsa
        con PokeApp Launcher y los huevos aparecen solos en la Caja 6 con el
        juego cerrado, sin desvelar qué Pokémon es hasta que eclosiona.
      </p>
    </section>
  );
}

function RouletteScreen({
  trainer,
  season,
}: {
  trainer: string;
  season: string;
}) {
  const base = `/v1/seasons/${season}/roulette`;
  const state = useRead<RouletteState>(base, Boolean(season), 15000);
  const history = useRead<{ items: RouletteResult[] }>(
    `${base}/history`,
    Boolean(season),
    30000,
  );
  const prefs = usePrefs();
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const key = rouletteStorageKey(trainer, season);
  const [recovery] = useState(() => {
    try {
      return { ...readRouletteRecovery(key), error: null };
    } catch {
      return {
        pending: null,
        receipt: null,
        error: new Error(
          "No se puede leer el giro guardado en este navegador. Revisa el almacenamiento del navegador antes de girar.",
        ),
      };
    }
  });
  const storage = useMemo(() => rouletteRecoveryStore(key), [key]);
  const port = useMemo(
    () => rouletteDrawPort(season, () => alive.current),
    [season],
  );
  const data = state.data;
  const refresh = () => void queries.invalidateQueries({ queryKey: [trainer] });
  // From the request until the needle stops, both lists keep what they showed.
  // A failed spin never reveals, so the hold also ends on its own.
  const [hold, setHold] = useState(false);
  const holdTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const holdLists = (on: boolean) => {
    clearTimeout(holdTimer.current);
    setHold(on);
    if (on) holdTimer.current = setTimeout(() => setHold(false), 20000);
  };
  useEffect(() => () => clearTimeout(holdTimer.current), []);
  const mine = useHeld(history.data?.items, hold);
  const counts = data?.available_credits_by_kind;
  return (
    <div className="roulette-page">
      <div className="roulette-hero">
        <Heading eyebrow="ECONOMÍA · RULETA" title="Ruleta de la Liga">
          <span>
            Un giro cada 72 horas y uno más cada vez que se cierra una jornada.
            Se acumulan aunque no entres.
          </span>
        </Heading>
        <button
          type="button"
          className="roulette-sound"
          onClick={() => writePrefs({ sound: !prefs.sound })}
          aria-pressed={prefs.sound}
        >
          {prefs.sound ? <Volume2 size={16} /> : <VolumeX size={16} />}
          {prefs.sound ? "Sonido activado" : "Sonido desactivado"}
        </button>
      </div>
      <Notice error={state.error} />
      {state.isPending ? (
        <Loading />
      ) : (
        data && (
          <>
            <section className="roulette-bank" aria-label="Tus giros">
              <div className="roulette-balance">
                <span className="roulette-balance-icon">
                  <Ticket />
                </span>
                <div>
                  <span>Giros disponibles</span>
                  <strong>
                    {data.available_credits}
                    <small>
                      {data.available_credits === 1 ? "giro" : "giros"}
                    </small>
                  </strong>
                  <div className="roulette-kinds">
                    <span title="Uno cada 72 horas">
                      <Clock3 size={13} /> {counts?.periodic ?? 0} de 72 h
                    </span>
                    <span title="Uno por cada jornada cerrada">
                      <CalendarCheck size={13} /> {counts?.matchday ?? 0} de
                      jornada
                    </span>
                    {(counts?.bonus ?? 0) > 0 && (
                      <span
                        className="is-bonus"
                        title="Del vale de 2 tiradas extra"
                      >
                        <Ticket size={13} /> {counts?.bonus} extra
                      </span>
                    )}
                  </div>
                </div>
              </div>
              <NextCredit
                at={data.next_credit_at}
                serverTime={data.server_time}
              />
              <button
                type="button"
                className="roulette-refresh"
                onClick={refresh}
                disabled={state.isFetching}
              >
                <RefreshCw
                  size={16}
                  className={state.isFetching ? "spin" : undefined}
                />{" "}
                Actualizar
              </button>
            </section>
            {!data.can_draw && (
              <p className="roulette-paused" role="status">
                <Info size={16} />
                {data.enabled
                  ? "La ruleta solo gira mientras tu Liga está activa. Tus giros e historial se conservan."
                  : "La ruleta está en pausa. Tus giros se conservan y seguirán sumándose."}
              </p>
            )}
            {recovery.error ? (
              <div role="alert" className="notice">
                {recovery.error.message}
              </div>
            ) : (
              <WeeklyRoulette
                catalog={data.catalog}
                configuration={{
                  id: data.configuration_id,
                  enabled: data.enabled,
                }}
                read={{
                  available: data.can_draw && data.available_credits > 0,
                  credits: data.available_credits,
                  available_at: data.next_credit_at,
                  server_time: data.server_time,
                  last_draw: data.last_draw ?? recovery.receipt,
                  pending_draw: recovery.pending,
                }}
                drawPort={port}
                onPendingChange={(pending) => {
                  if (pending) holdLists(true);
                  return storage.pending(pending);
                }}
                onReceipt={(receipt) => storage.receipt(receipt)}
                // Every grant already exists on the server. The bank, history,
                // coins and inventory refresh when the needle stops, so nothing
                // on the page gives the prize away while the reel still spins.
                onRevealed={() => {
                  if (!alive.current) return;
                  holdLists(false);
                  refresh();
                }}
              />
            )}
            <p className="roulette-next-kind">
              <Ticket size={15} />
              {data.next_credit_kind
                ? `Tu próximo giro: ${creditNames[data.next_credit_kind].toLocaleLowerCase("es")}.`
                : "Cuando llegue tu próximo giro aparecerá aquí."}
            </p>
            <Odds state={data} />
          </>
        )
      )}
      <div className="roulette-logs">
        <section
          className="roulette-history roulette-mine"
          aria-labelledby="roulette-history-title"
        >
          <header>
            <div>
              <History size={18} />
              <h2 id="roulette-history-title">Tus últimos giros</h2>
            </div>
            <Link to={`/entrenadores/${trainer}`}>
              Inventario <ArrowRight size={14} />
            </Link>
          </header>
          <Notice error={history.error} />
          {history.isPending ? (
            <Loading />
          ) : mine?.length ? (
            <ul
              className="roulette-scroll"
              tabIndex={0}
              aria-label="Tus premios"
            >
              {mine.map((result) => (
                <HistoryItem
                  key={result.spin_id}
                  result={result}
                  trainer={trainer}
                />
              ))}
            </ul>
          ) : (
            <div className="roulette-history-empty">
              <PackageOpen size={28} />
              <strong>Tu primera sorpresa está por llegar</strong>
              <p>Aquí se guarda cada giro y el estado de su premio.</p>
            </div>
          )}
        </section>
        <LeagueFeed base={base} trainer={trainer} hold={hold} />
      </div>
    </div>
  );
}

export function RoulettePage() {
  const { me, season } = useApp();
  return me && season ? (
    <RouletteScreen
      key={`${me.trainer_id}:${season}`}
      trainer={me.trainer_id}
      season={season}
    />
  ) : (
    <Loading />
  );
}
