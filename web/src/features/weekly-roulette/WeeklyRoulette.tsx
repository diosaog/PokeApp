import {
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
} from "react";
import {
  Check,
  Coins,
  Crown,
  Gem,
  LoaderCircle,
  PackageOpen,
  Sparkles,
  Ticket,
} from "lucide-react";
import { useReducedMotion } from "../../preferences";
import {
  confirmedRouletteReceipt,
  rouletteTierLabels,
  rouletteTiers,
  RouletteRequestError,
  validRouletteReward,
  type RouletteDrawRequest,
  type RoulettePhase,
  type RouletteReceipt,
  type RouletteReward,
  type WeeklyRouletteProps,
} from "./contracts";
import {
  buildRouletteStrip,
  ROULETTE_DURATION_MS,
  ROULETTE_START_INDEX,
  ROULETTE_WINNER_INDEX,
  rouletteOffset,
  roulettePosition,
  type RouletteGeometry,
} from "./animation";
import { createRouletteAudio, type RouletteAudio } from "./roulette-sound";
import "./weekly-roulette.css";

const emptyCatalog: readonly RouletteReward[] = [];

function existingReceipt(value: RouletteReceipt | null | undefined) {
  try {
    return value ? confirmedRouletteReceipt(value) : null;
  } catch {
    return null;
  }
}

function availabilityLabel(value: string | null | undefined) {
  const date = value ? new Date(value) : null;
  return date && Number.isFinite(date.getTime())
    ? new Intl.DateTimeFormat("es-ES", {
        dateStyle: "medium",
        timeStyle: "short",
        timeZone: "Europe/Madrid",
      }).format(date)
    : null;
}

export function RewardArt({ reward }: { reward?: RouletteReward }) {
  const icon = reward?.icon;
  const safeIcon = icon && (/^\/(?!\/)/.test(icon) || /^https:\/\//.test(icon));
  const coins = reward?.id.endsWith(".coins");
  const amount = coins ? /\d+/.exec(reward?.name ?? "")?.[0] : undefined;
  return (
    <span
      className={`weekly-roulette-art${coins ? " is-coins" : ""}`}
      aria-hidden="true"
    >
      {safeIcon ? (
        <img src={icon} alt="" draggable={false} />
      ) : coins ? (
        <>
          <Coins />
          {amount && <b className="weekly-roulette-amount">{amount}</b>}
        </>
      ) : reward?.id.endsWith(".extra-spins") ? (
        <Ticket />
      ) : (
        <PackageOpen />
      )}
    </span>
  );
}

const revealTitles: Record<RouletteReward["tier"], string> = {
  common: "¡Premio!",
  rare: "¡Raro!",
  epic: "¡ÉPICO!",
  legendary: "¡LEGENDARIO!",
};

/** The full-window moment after the needle stops; stronger for rarer prizes. */
function RevealBurst({ reward }: { reward: RouletteReward }) {
  const rays = reward.tier === "epic" || reward.tier === "legendary";
  const sparks =
    { common: 8, rare: 12, epic: 18, legendary: 28 }[reward.tier] ?? 8;
  return (
    <div
      className="weekly-roulette-burst"
      data-tier={reward.tier}
      aria-hidden="true"
    >
      {rays && <span className="weekly-roulette-rays" />}
      <span className="weekly-roulette-flash" />
      <div className="weekly-roulette-burst-card">
        <span className="weekly-roulette-burst-kicker">
          {reward.tier === "legendary" ? (
            <Crown size={15} />
          ) : reward.tier === "epic" ? (
            <Gem size={15} />
          ) : (
            <Sparkles size={15} />
          )}
          {revealTitles[reward.tier]}
        </span>
        <RewardArt reward={reward} />
        <strong>{reward.name}</strong>
      </div>
      <div className="weekly-roulette-particles">
        {Array.from({ length: sparks }, (_, index) => (
          <i
            key={index}
            style={
              {
                "--particle": index,
                "--particles": sparks,
              } as CSSProperties
            }
          />
        ))}
      </div>
    </div>
  );
}

/** The caller keys this component and durable recovery by trainer and season. */
export function WeeklyRoulette({
  catalog = emptyCatalog,
  configuration,
  read,
  drawPort,
  onPendingChange,
  onReceipt,
  onRevealed,
}: WeeklyRouletteProps) {
  const titleId = useId();
  const reduced = useReducedMotion();
  const [receipt, setReceipt] = useState(() =>
    existingReceipt(read?.last_draw),
  );
  const [pending, setPending] = useState(read?.pending_draw ?? null);
  const [active, setActive] = useState<"idle" | RoulettePhase>(
    read?.pending_draw ? "uncertain" : "idle",
  );
  const [issue, setIssue] = useState<string | null>(null);
  const [recoveredHistory, setRecoveredHistory] = useState(false);
  const [celebrate, setCelebrate] = useState(false);
  const [strip, setStrip] = useState<readonly RouletteReward[] | null>(() => {
    const last = existingReceipt(read?.last_draw);
    return last ? buildRouletteStrip(catalog, last.reward) : null;
  });
  const viewportRef = useRef<HTMLDivElement>(null);
  const stripRef = useRef<HTMLDivElement>(null);
  const mounted = useRef(true);
  const busy = useRef(false);
  const pendingRef = useRef(pending);
  const receiptRef = useRef(receipt);
  const confirmedRequestKey = useRef<string | null>(null);
  const acknowledgedKeys = useRef(new Set<string>());
  const audioRef = useRef<RouletteAudio | null>(null);
  const audioReady = useRef(false);
  const resumeAudio = useRef<(() => void) | null>(null);
  const elapsedRef = useRef(0);
  const finishRef = useRef<(() => void) | null>(null);
  const geometryRef = useRef<RouletteGeometry>({
    viewportWidth: 640,
    cardWidth: 148,
    gap: 12,
  });

  const hasCatalog =
    catalog.length > 0 &&
    catalog.every(validRouletteReward) &&
    new Set(catalog.map((reward) => reward.id)).size === catalog.length;
  const hasController = Boolean(drawPort && onPendingChange && onReceipt);
  const configurationId =
    typeof configuration?.id === "string" && configuration.id.trim()
      ? configuration.id
      : null;
  const configured = Boolean(
    configuration?.enabled && configurationId && hasCatalog && hasController,
  );
  const eligible = Boolean(
    read?.available &&
    // A previous response may still advertise the credit just consumed. Wait
    // until a server read acknowledges that receipt before permitting another.
    (!receipt || read.last_draw?.spin_id === receipt.spin_id),
  );
  const phase: RoulettePhase =
    active !== "idle"
      ? active
      : pending
        ? "uncertain"
        : !configured
          ? "unconfigured"
          : eligible
            ? "ready"
            : "cooldown";
  const showingResult = Boolean(
    receipt && phase !== "spinning" && phase !== "requesting",
  );
  const cards = useMemo(
    () =>
      strip ??
      (hasCatalog
        ? Array.from(
            { length: 10 },
            (_, index) => catalog[index % catalog.length],
          )
        : Array.from<undefined>({ length: 10 })),
    [catalog, hasCatalog, strip],
  );

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      audioRef.current?.dispose();
      audioRef.current = null;
      audioReady.current = false;
      resumeAudio.current = null;
    };
  }, []);

  // Other views (history, coins, inventory) refresh only once the needle has
  // stopped, so nothing below the reel spoils the prize while it spins.
  const revealedSpin = useRef<string | null>(null);
  const onRevealedRef = useRef(onRevealed);
  onRevealedRef.current = onRevealed;
  useEffect(() => {
    if (
      phase !== "revealed" ||
      !receipt ||
      revealedSpin.current === receipt.spin_id
    )
      return;
    revealedSpin.current = receipt.spin_id;
    onRevealedRef.current?.(receipt);
  }, [phase, receipt]);

  useEffect(() => {
    const incoming = read?.pending_draw;
    if (
      incoming &&
      !busy.current &&
      active !== "spinning" &&
      !pendingRef.current &&
      !acknowledgedKeys.current.has(incoming.idempotency_key)
    ) {
      pendingRef.current = incoming;
      setPending(incoming);
      setActive("uncertain");
    }
    const last = existingReceipt(read?.last_draw);
    if (
      last &&
      !busy.current &&
      !pendingRef.current &&
      last.spin_id !== receiptRef.current?.spin_id &&
      Date.parse(last.created_at) >
        Date.parse(receiptRef.current?.created_at ?? "1970-01-01")
    ) {
      receiptRef.current = last;
      setReceipt(last);
      setStrip(buildRouletteStrip(catalog, last.reward));
      setActive("idle");
    }
  }, [read?.pending_draw, read?.last_draw, catalog, active]);

  useLayoutEffect(() => {
    const viewport = viewportRef.current;
    const belt = stripRef.current;
    if (!viewport || !belt) return;
    const measure = () => {
      const card = belt.firstElementChild as HTMLElement | null;
      geometryRef.current = {
        viewportWidth: viewport.getBoundingClientRect().width || 640,
        cardWidth: card?.getBoundingClientRect().width || 148,
        gap: Number.parseFloat(getComputedStyle(belt).columnGap) || 12,
      };
      const x = strip
        ? roulettePosition(
            phase === "spinning" || phase === "requesting"
              ? elapsedRef.current
              : ROULETTE_DURATION_MS,
            geometryRef.current,
          )
        : rouletteOffset(ROULETTE_START_INDEX, geometryRef.current);
      belt.style.transform = `translate3d(${x}px, 0, 0)`;
    };
    measure();
    const observer =
      typeof ResizeObserver === "function" ? new ResizeObserver(measure) : null;
    observer?.observe(viewport);
    window.addEventListener("resize", measure);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", measure);
    };
  }, [cards, phase, strip]);

  useEffect(() => {
    if (phase !== "spinning" || !receipt || !stripRef.current) return;
    const belt = stripRef.current;
    let frame = 0;
    let ended = false;
    let soundStarted = false;
    let started: number | null = null;
    let crossed = ROULETTE_START_INDEX;
    const finish = (audible: boolean) => {
      if (ended) return;
      ended = true;
      resumeAudio.current = null;
      cancelAnimationFrame(frame);
      elapsedRef.current = ROULETTE_DURATION_MS;
      belt.style.transform = `translate3d(${rouletteOffset(ROULETTE_WINNER_INDEX, geometryRef.current)}px, 0, 0)`;
      audioRef.current?.stop();
      if (audible && !document.hidden && audioReady.current)
        audioRef.current?.reveal(receipt.reward.tier);
      if (mounted.current) {
        setCelebrate(audible && !document.hidden);
        setActive("revealed");
      }
    };
    finishRef.current = () => finish(true);
    const onVisibility = () => {
      if (document.hidden) finish(false);
    };
    document.addEventListener("visibilitychange", onVisibility);
    if (reduced || document.hidden) finish(!document.hidden);
    else {
      elapsedRef.current = 0;
      const startSound = () => {
        if (ended || soundStarted || !mounted.current || document.hidden)
          return;
        soundStarted = true;
        audioRef.current?.start();
      };
      resumeAudio.current = startSound;
      if (audioReady.current) startSound();
      const animate = (time: number) => {
        if (ended) return;
        started ??= time;
        const elapsed = Math.min(ROULETTE_DURATION_MS, time - started);
        elapsedRef.current = elapsed;
        const geometry = geometryRef.current;
        const position = roulettePosition(elapsed, geometry);
        belt.style.transform = `translate3d(${position}px, 0, 0)`;
        const index = Math.floor(
          (geometry.viewportWidth / 2 - geometry.cardWidth / 2 - position) /
            (geometry.cardWidth + geometry.gap),
        );
        if (index !== crossed) {
          // At most one tick per frame: never replay a backlog after a stall.
          audioRef.current?.tick(1 - elapsed / ROULETTE_DURATION_MS);
          crossed = index;
        }
        if (elapsed >= ROULETTE_DURATION_MS) finish(true);
        else frame = requestAnimationFrame(animate);
      };
      frame = requestAnimationFrame(animate);
    }
    return () => {
      // A completed reveal owns its short tail. Phase cleanup must not cut it.
      if (!ended) audioRef.current?.stop();
      ended = true;
      resumeAudio.current = null;
      cancelAnimationFrame(frame);
      finishRef.current = null;
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [phase, receipt, reduced]);

  async function persistConfirmation(
    result: RouletteReceipt,
    request: RouletteDrawRequest,
  ) {
    await onReceipt!(result);
    await onPendingChange!(null);
    acknowledgedKeys.current.add(request.idempotency_key);
    pendingRef.current = null;
    if (mounted.current) setPending(null);
  }

  async function open() {
    if (busy.current || !hasController) return;
    const retained = pendingRef.current;
    if (
      !retained &&
      (!eligible ||
        !configured ||
        !["ready", "revealed"].includes(phase) ||
        !configurationId)
    )
      return;
    busy.current = true;
    elapsedRef.current = 0;
    audioRef.current ??= createRouletteAudio();
    const audio = audioRef.current;
    audioReady.current = false;
    // Audio permission/resume must never hold a confirmed visual result hostage.
    void audio
      .arm()
      .then(() => {
        if (!mounted.current || audioRef.current !== audio) return;
        audioReady.current = true;
        resumeAudio.current?.();
      })
      .catch(() => {
        /* An audio failure never changes the draw. */
      });
    if (mounted.current) {
      setActive("requesting");
      setIssue(null);
      setCelebrate(false);
    }
    let request = retained;
    try {
      // A receipt already confirmed in this session only needs local persistence.
      if (
        retained &&
        confirmedRequestKey.current === retained.idempotency_key &&
        receiptRef.current
      ) {
        await persistConfirmation(receiptRef.current, retained);
        if (mounted.current) setActive("revealed");
        return;
      }
      if (!request) {
        request = Object.freeze({
          configuration_id: configurationId!,
          idempotency_key: crypto.randomUUID(),
        });
        pendingRef.current = request;
        if (mounted.current) setPending(request);
      }
      // Retrying persistence is safe; no request is sent until this succeeds.
      await onPendingChange!(request);
      if (!mounted.current) return;
      let result = retained ? await drawPort!.recover(request) : null;
      if (!result) {
        if (!mounted.current) return;
        if (!configured)
          throw new RouletteRequestError(
            "Este giro aún no consta y la ruleta está en pausa. Tu giro se conserva.",
            "rejected",
          );
        result = await drawPort!.draw(request);
      }
      const confirmed = confirmedRouletteReceipt(result);
      const historical = Boolean(
        retained && result.spin_id === read?.last_draw?.spin_id,
      );
      receiptRef.current = confirmed;
      confirmedRequestKey.current = request.idempotency_key;
      if (mounted.current) {
        setReceipt(confirmed);
        setStrip(buildRouletteStrip(catalog, confirmed.reward));
        setRecoveredHistory(historical);
      }
      try {
        await persistConfirmation(confirmed, request);
      } catch {
        if (mounted.current)
          setIssue(
            "Premio confirmado. Falta guardarlo en este navegador; reinténtalo sin gastar otro giro.",
          );
      }
      if (mounted.current) {
        elapsedRef.current = 0;
        setActive(historical ? "revealed" : "spinning");
      }
    } catch (error) {
      audioRef.current?.stop();
      let rejected =
        error instanceof RouletteRequestError && error.outcome === "rejected";
      if (rejected) {
        try {
          await onPendingChange!(null);
          pendingRef.current = null;
          if (mounted.current) setPending(null);
        } catch {
          rejected = false;
        }
      }
      if (mounted.current) {
        setActive(rejected ? "idle" : "uncertain");
        setIssue(
          error instanceof RouletteRequestError
            ? error.message
            : "No se ha podido confirmar el giro. Conservamos la misma solicitud para comprobarla.",
        );
      }
    } finally {
      busy.current = false;
    }
  }

  const availableAt = availabilityLabel(read?.available_at);
  const syncPending = phase === "revealed" && Boolean(pending);
  const credits = read?.credits ?? 0;
  const spinLabel =
    credits > 1 ? `Girar la ruleta · ${credits} giros` : "Girar la ruleta";
  const actionLabels: Record<RoulettePhase, string> = {
    unconfigured: "Ruleta en pausa",
    ready: spinLabel,
    requesting: "Preparando tu giro…",
    spinning: "Girando…",
    revealed: syncPending
      ? "Guardar resultado confirmado"
      : eligible
        ? credits > 1
          ? `Girar otra vez · ${credits} giros`
          : "Girar otra vez"
        : "Sin giros por ahora",
    cooldown: "Sin giros por ahora",
    error: "Reintentar con la misma solicitud",
    uncertain: "Comprobar mi giro",
  };
  const canAct =
    hasController &&
    (phase === "ready" ||
      phase === "error" ||
      phase === "uncertain" ||
      (phase === "revealed" && eligible && configured) ||
      syncPending);
  const statusText =
    phase === "unconfigured"
      ? "La ruleta está en pausa. Tus giros se conservan."
      : phase === "requesting"
        ? "Sorteando en el servidor. Tu giro queda guardado aunque cierres."
        : phase === "spinning"
          ? "Que empiece la suerte…"
          : phase === "revealed"
            ? "Premio confirmado y guardado en tu historial."
            : phase === "uncertain" || phase === "error"
              ? "Hay un giro sin comprobar. Compruébalo antes de girar otra vez."
              : phase === "cooldown"
                ? availableAt
                  ? `Tu próximo giro llega el ${availableAt} (hora de Madrid).`
                  : "Ahora mismo no tienes giros."
                : "Tu giro está listo. ¡Mucha suerte!";
  const deliveryText =
    receipt?.delivery_status === "cancelled"
      ? "Anulado por administración"
      : receipt?.coin_amount
        ? `+${receipt.coin_amount} PK₽ en tu saldo`
        : receipt?.bonus_credits
          ? `+${receipt.bonus_credits} giros extra para usar ya`
          : receipt?.delivery_status === "delivered"
            ? "Ya es tuyo"
            : receipt?.egg_reward_id
              ? "Llega solo a tu Caja 6 con el juego cerrado"
              : "Recógelo desde tu inventario";

  return (
    <section
      className="weekly-roulette"
      data-phase={phase}
      data-tier={showingResult ? receipt?.reward.tier : undefined}
      aria-labelledby={titleId}
    >
      <h2 id={titleId} className="sr-only">
        Tu giro
      </h2>
      <div className="weekly-roulette-case">
        <div className="weekly-roulette-case-top" aria-hidden="true">
          <span />
          <Sparkles />
          <span />
        </div>
        <div className="weekly-roulette-window">
          <span className="weekly-roulette-needle" aria-hidden="true" />
          <div
            className="weekly-roulette-viewport"
            ref={viewportRef}
            aria-hidden="true"
          >
            <div className="weekly-roulette-strip" ref={stripRef}>
              {cards.map((reward, index) => (
                <div
                  key={index}
                  className={`weekly-roulette-card${strip && index === ROULETTE_WINNER_INDEX && showingResult ? " is-winner" : ""}${!reward ? " is-placeholder" : ""}`}
                  data-tier={reward?.tier ?? "common"}
                >
                  <span className="weekly-roulette-card-tier">
                    {reward ? rouletteTierLabels[reward.tier] : "· · ·"}
                  </span>
                  <RewardArt reward={reward} />
                  <strong>{reward?.name ?? "Por descubrir"}</strong>
                  <span className="weekly-roulette-card-line" />
                </div>
              ))}
            </div>
          </div>
          {phase === "revealed" &&
            celebrate &&
            !recoveredHistory &&
            receipt && (
              <RevealBurst key={receipt.spin_id} reward={receipt.reward} />
            )}
        </div>
        <div className="weekly-roulette-rarities" aria-label="Rarezas">
          {rouletteTiers.map((tier) => (
            <span key={tier} data-tier={tier}>
              <i />
              {rouletteTierLabels[tier]}
            </span>
          ))}
        </div>
      </div>

      <div className="weekly-roulette-feedback">
        {showingResult && receipt && (
          <div
            className="weekly-roulette-result"
            data-tier={receipt.reward.tier}
          >
            <span className="weekly-roulette-result-check">
              <Check size={18} />
            </span>
            <div>
              <span>
                {recoveredHistory
                  ? "GIRO RECUPERADO"
                  : phase === "revealed"
                    ? "¡TE HA TOCADO!"
                    : "TU ÚLTIMO PREMIO"}
              </span>
              <h3>{receipt.reward.name}</h3>
              <p>
                {rouletteTierLabels[receipt.reward.tier]} <b>·</b>{" "}
                {deliveryText}
              </p>
            </div>
            <RewardArt reward={receipt.reward} />
          </div>
        )}
        <p className="weekly-roulette-status" role="status" aria-live="polite">
          {statusText}
        </p>
        {issue && (
          <p className="weekly-roulette-issue" role="alert">
            {issue}
          </p>
        )}
        <div className="weekly-roulette-actions">
          <button
            type="button"
            className="weekly-roulette-open"
            disabled={!canAct}
            onClick={() => void open()}
          >
            {phase === "requesting" ? (
              <LoaderCircle className="weekly-roulette-loading" size={19} />
            ) : (
              <Sparkles size={19} />
            )}
            {actionLabels[phase]}
          </button>
          {phase === "spinning" && (
            <button
              type="button"
              className="weekly-roulette-skip"
              onClick={() => finishRef.current?.()}
            >
              Omitir animación
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
