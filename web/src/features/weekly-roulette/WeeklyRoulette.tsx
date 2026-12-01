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
  Box,
  Check,
  Clock3,
  LoaderCircle,
  PackageOpen,
  Sparkles,
} from "lucide-react";
import { useReducedMotion } from "../../preferences";
import {
  confirmedRouletteReceipt,
  rouletteTierLabels,
  rouletteTiers,
  RouletteRequestError,
  sameRoulettePeriod,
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

function RewardArt({ reward }: { reward?: RouletteReward }) {
  const icon = reward?.icon;
  const safeIcon = icon && (/^\/(?!\/)/.test(icon) || /^https:\/\//.test(icon));
  return (
    <span className="weekly-roulette-art" aria-hidden="true">
      {safeIcon ? <img src={icon} alt="" draggable={false} /> : <PackageOpen />}
    </span>
  );
}

/**
 * Intentionally unmounted: no production route/import or API client is provided.
 * The eventual caller must key this component and its persistence by trainer.
 */
export function WeeklyRoulette({
  catalog = emptyCatalog,
  configuration,
  read,
  drawPort,
  onPendingChange,
  onReceipt,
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
    Number.isFinite(Date.parse(read.period_start ?? "")) &&
    !sameRoulettePeriod(read.period_start, receipt?.period_start),
  );
  const phase: RoulettePhase =
    active !== "idle" && !(active === "revealed" && eligible && !pending)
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

  useEffect(() => {
    const incoming = read?.pending_draw;
    if (
      incoming &&
      !busy.current &&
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
      Date.parse(last.period_start) >
        Date.parse(receiptRef.current?.period_start ?? "1970-01-01")
    ) {
      receiptRef.current = last;
      setReceipt(last);
      setStrip(buildRouletteStrip(catalog, last.reward));
      setActive("idle");
    }
  }, [read?.pending_draw, read?.last_draw, catalog]);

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
    if (!retained && (phase !== "ready" || !configurationId)) return;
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
        if (!configured || configurationId !== request.configuration_id)
          throw new RouletteRequestError(
            "Esta apertura aún no consta. Su configuración no está disponible para reintentarla.",
            "rejected",
          );
        result = await drawPort!.draw(request);
      }
      const confirmed = confirmedRouletteReceipt(result);
      const currentPeriod = sameRoulettePeriod(
        confirmed.period_start,
        read?.period_start,
      );
      receiptRef.current = confirmed;
      confirmedRequestKey.current = request.idempotency_key;
      if (mounted.current) {
        setReceipt(confirmed);
        setStrip(buildRouletteStrip(catalog, confirmed.reward));
        setRecoveredHistory(!currentPeriod);
      }
      try {
        await persistConfirmation(confirmed, request);
      } catch {
        if (mounted.current)
          setIssue(
            "Resultado confirmado. Falta guardar su sincronización; puedes reintentarlo sin abrir otra caja.",
          );
      }
      if (mounted.current) {
        elapsedRef.current = 0;
        setActive(currentPeriod ? "spinning" : "revealed");
      }
    } catch (error) {
      audioRef.current?.stop();
      if (mounted.current) {
        setActive(
          error instanceof RouletteRequestError && error.outcome === "rejected"
            ? "error"
            : "uncertain",
        );
        setIssue(
          error instanceof RouletteRequestError
            ? error.message
            : "No se ha podido confirmar la apertura. Conservamos la misma solicitud para comprobarla.",
        );
      }
    } finally {
      busy.current = false;
    }
  }

  const availableAt = availabilityLabel(read?.available_at);
  const syncPending = phase === "revealed" && Boolean(pending);
  const actionLabels: Record<RoulettePhase, string> = {
    unconfigured: "Próximamente",
    ready: "Abrir caja semanal",
    requesting: "Confirmando apertura…",
    spinning: "Abriendo caja…",
    revealed: syncPending
      ? "Guardar resultado confirmado"
      : "Apertura completada",
    cooldown: "Apertura no disponible",
    error: "Reintentar con la misma solicitud",
    uncertain: "Comprobar apertura",
  };
  const canAct =
    hasController &&
    (phase === "ready" ||
      phase === "error" ||
      phase === "uncertain" ||
      syncPending);
  const statusText =
    phase === "unconfigured"
      ? "La caja se está preparando. Todavía no hay recompensas configuradas."
      : phase === "requesting"
        ? "Comprobando tu apertura. Tu solicitud queda guardada."
        : phase === "spinning"
          ? "Abriendo tu caja semanal…"
          : phase === "revealed"
            ? "Resultado confirmado. Entrega pendiente."
            : phase === "uncertain" || phase === "error"
              ? "Hay una solicitud pendiente. Compruébala antes de iniciar otra apertura."
              : phase === "cooldown"
                ? availableAt
                  ? `Próxima disponibilidad: ${availableAt} (hora de Madrid).`
                  : "La próxima apertura todavía no está disponible."
                : "Tu caja semanal está lista.";

  return (
    <section
      className="weekly-roulette"
      data-phase={phase}
      data-tier={showingResult ? receipt?.reward.tier : undefined}
      aria-labelledby={titleId}
    >
      <header className="weekly-roulette-heading">
        <div>
          <span className="weekly-roulette-eyebrow">
            <Box size={15} /> CAJA SEMANAL
          </span>
          <h2 id={titleId}>El momento de abrirla</h2>
          <p>Cuatro rarezas. Una sorpresa para tu semana.</p>
        </div>
        <span className="weekly-roulette-weekly">
          <Clock3 size={15} /> Semanal
        </span>
      </header>

      <div className="weekly-roulette-case">
        <div className="weekly-roulette-case-top" aria-hidden="true">
          <span />
          <Box />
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
          {phase === "revealed" && celebrate && !recoveredHistory && (
            <div className="weekly-roulette-particles" aria-hidden="true">
              {Array.from({ length: 12 }, (_, index) => (
                <i
                  key={index}
                  style={{ "--particle": index } as CSSProperties}
                />
              ))}
            </div>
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
                  ? "APERTURA RECUPERADA"
                  : phase === "revealed"
                    ? "RESULTADO CONFIRMADO"
                    : "ÚLTIMA APERTURA"}
              </span>
              <h3>{receipt.reward.name}</h3>
              <p>
                {rouletteTierLabels[receipt.reward.tier]} <b>·</b> Entrega
                pendiente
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
