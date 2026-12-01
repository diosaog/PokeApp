import { useEffect, useRef, useState } from "react";
import { Check, Egg, LoaderCircle, Medal, RefreshCw } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { useApp, useRead } from "../state";
import {
  insideLauncher,
  launcherReviewsBadgeEggs,
  requestBadgeEggReview,
} from "../launcher";
import { Card, Notice } from "../ui";
import { LauncherDownload } from "./launcher-download";
import "./badge-egg-rewards.css";

type EggReward = {
  threshold: 2 | 4 | 6 | 8;
  status: "PENDING" | "RESERVED" | "COMPLETED";
};
export type BadgeEggRewardsRead = {
  season_id: string;
  trainer_id: string;
  items: EggReward[];
};
const thresholds = [2, 4, 6, 8] as const;
const labels = {
  PENDING: "Pendiente",
  RESERVED: "Comprobando",
  COMPLETED: "Entregado",
};

/** Only the signed-in trainer can inspect their own season rewards here. */
export function BadgeEggRewards({
  trainerId,
  active,
}: {
  trainerId: string;
  active: boolean;
}) {
  const { me, season } = useApp();
  if (!active || !season || trainerId !== me?.trainer_id) return null;
  return (
    <OwnBadgeEggRewards
      key={`${season}:${trainerId}`}
      seasonId={season}
      trainerId={trainerId}
    />
  );
}

function OwnBadgeEggRewards({
  seasonId,
  trainerId,
}: {
  seasonId: string;
  trainerId: string;
}) {
  const navigate = useNavigate(),
    query = useRead<BadgeEggRewardsRead>(
      `/v1/launcher/seasons/${seasonId}/badge-eggs`,
    ),
    [checking, setChecking] = useState(false),
    [reviewed, setReviewed] = useState(false),
    inFlight = useRef(false),
    currentScope = useRef(true),
    nativeReview = launcherReviewsBadgeEggs(),
    data =
      query.data?.season_id === seasonId &&
      query.data.trainer_id === trainerId &&
      Array.isArray(query.data.items)
        ? query.data
        : undefined,
    delivered = data?.items.filter(
      (reward) => reward.status === "COMPLETED",
    ).length,
    busy = checking || query.isFetching;

  useEffect(() => {
    currentScope.current = true;
    return () => {
      currentScope.current = false;
    };
  }, []);

  const review = async () => {
    if (busy || inFlight.current) return;
    inFlight.current = true;
    setChecking(true);
    try {
      // A repeated review only reads status. The native coordinator alone
      // decides whether an eligible grant can safely reach the actual save.
      await query.refetch();
      if (currentScope.current) setReviewed(true);
    } catch {
      // The query renders its read error. A native review can still explain
      // the local reason when the ordinary status read is unavailable.
      if (currentScope.current) setReviewed(false);
    } finally {
      inFlight.current = false;
      if (currentScope.current) {
        setChecking(false);
        if (nativeReview) requestBadgeEggReview(navigate);
      }
    }
  };

  return (
    <Card className="badge-egg-rewards">
      <div className="badge-egg-heading">
        <span className="badge-egg-emblem" aria-hidden="true">
          <Egg size={23} />
        </span>
        <div>
          <h2>Recompensas de medallas</h2>
          <p>Un huevo cada dos medallas · Caja 6</p>
        </div>
      </div>
      <p className="badge-egg-summary" aria-live="polite">
        {query.isPending
          ? "Consultando tus recompensas…"
          : data
            ? data.items.length
              ? `${delivered} de ${data.items.length} huevos entregados`
              : "Todavía no hay recompensas disponibles."
            : "Estado de las recompensas pendiente de comprobar."}
      </p>
      {data && (
        <ol className="badge-egg-milestones" aria-label="Huevos por medallas">
          {thresholds.map((threshold) => {
            const reward = data.items.find(
              (item) => item.threshold === threshold,
            );
            return (
              <li
                key={threshold}
                className={`badge-egg-milestone ${reward?.status.toLowerCase() || "unearned"}`}
              >
                {reward?.status === "COMPLETED" ? (
                  <Check size={16} aria-hidden="true" />
                ) : (
                  <Medal size={16} aria-hidden="true" />
                )}
                <strong>{threshold} medallas</strong>
                <span>{reward ? labels[reward.status] : "Sin conseguir"}</span>
              </li>
            );
          })}
        </ol>
      )}
      <button
        type="button"
        className="button primary badge-egg-review"
        disabled={busy}
        onClick={() => void review()}
      >
        {busy ? (
          <LoaderCircle size={17} className="spin" aria-hidden="true" />
        ) : (
          <RefreshCw size={17} aria-hidden="true" />
        )}
        Revisar recompensas de medallas
      </button>
      <Notice error={query.error} />
      {nativeReview ? (
        <p className="badge-egg-help">
          Comprueba la entrega en tu partida. Si falta un huevo, se añadirá
          cuando el juego y el emulador estén cerrados.
        </p>
      ) : (
        <div className="badge-egg-launcher-help">
          <p>
            {reviewed ? "Estado revisado. " : ""}
            {insideLauncher()
              ? "Actualiza PokeApp Launcher a la versión 0.26.22 o posterior para comprobar la entrega en tu partida."
              : "Comprueba la entrega en tu partida desde PokeApp Launcher 0.26.22 o posterior."}
          </p>
          <LauncherDownload />
        </div>
      )}
    </Card>
  );
}
