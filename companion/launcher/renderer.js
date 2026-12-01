/* All navigation uses this in-memory local DTO. No browser network access. */
const $ = (id) => document.getElementById(id);
let observation = null,
  revision = null,
  polling = false,
  pendingWrite = null,
  backupRows = [],
  backupKey = "",
  selectedSave = null,
  exportAvailable = false,
  backupBusy = false,
  lastState = null,
  lastUpdate = null;
const text = (id, value) => {
  $(id).textContent = value;
};
const gameNames = {
  X: "X",
  Y: "Y",
  OR: "Rubí Omega",
  AS: "Zafiro Alfa",
  SN: "Sol",
  MN: "Luna",
  US: "Ultrasol",
  UM: "Ultraluna",
};
// "hace 3 min" for recent moments, a short date otherwise. Seconds since epoch.
function when(seconds) {
  const elapsed = Date.now() / 1000 - seconds;
  if (elapsed < 60) return "hace un momento";
  if (elapsed < 3600) return `hace ${Math.floor(elapsed / 60)} min`;
  return new Date(seconds * 1000).toLocaleString("es-ES", {
    dateStyle: "short",
    timeStyle: "short",
  });
}
// A robbery whose physical delivery is not verified yet (main checks the same).
const robberyOpen = (transfers) =>
  (transfers || []).some(
    (t) =>
      t.mandatory ||
      // A side PokeApp has proven (…_VERIFIED) is over, whatever the other
      // side does; RECONCILED is the finished state of a decided robbery.
      (t.obligation
        ? !t.obligation.endsWith("_VERIFIED")
        : t.apply_started &&
          !["COMMITTED", "CANCELLED", "RECONCILED"].includes(t.status)),
  );
function details(p, location) {
  const egg = p.is_egg === true;
  text("pokemon-title", egg ? "Huevo" : p.nickname || `Pokémon #${p.species_id}`);
  $("pokemon-details").replaceChildren();
  const fields = egg ? {
    Estado: "Huevo sin eclosionar",
    Ubicación: location,
  } : {
    Especie: `#${p.species_id}`,
    Nivel: p.level,
    Ubicación: location,
    Objeto: p.item_id ? `#${p.item_id}` : "Sin objeto",
    Movimientos:
      p.moves
        .filter((m) => m.id)
        .map((m) => `#${m.id} (${m.pp} PP)`)
        .join(", ") || "Sin movimientos",
    Naturaleza: `#${p.nature_id}`,
    Habilidad: `#${p.ability_id}`,
    IV: p.ivs.join(" / "),
    EV: p.evs.join(" / "),
    Estado: p.is_egg ? "Huevo" : p.shiny ? "Variocolor" : "Observado en save",
  };
  for (const [label, value] of Object.entries(fields)) {
    const dt = document.createElement("dt"),
      dd = document.createElement("dd");
    dt.textContent = label;
    dd.textContent = String(value);
    $("pokemon-details").append(dt, dd);
  }
  $("details").showModal();
}
function slots(id, data, prefix) {
  $(id).replaceChildren();
  data.forEach((p, i) => {
    const el = document.createElement(p ? "button" : "div");
    el.className = "slot" + (p ? "" : " empty");
    if (p) {
      // 2026-11-18: the team is drawn, not listed by number.
      const egg = p.is_egg === true;
      const species = PokeTraining.speciesName(p);
      const sprite = PokeTraining.sprite(p);
      const image = document.createElement("img");
      image.className = "slot-sprite";
      image.alt = "";
      image.onerror = () => {
        image.style.visibility = "hidden";
      };
      if (sprite) image.src = sprite;
      const name = document.createElement("strong"),
        meta = document.createElement("span");
      name.textContent = egg ? "Huevo" : p.nickname || species;
      meta.textContent = egg ? "Sin eclosionar" : `${species} · Nv. ${p.level}`;
      el.append(image, name, meta);
      el.addEventListener("click", () => details(p, `${prefix} · ${i + 1}`));
    } else el.textContent = `Vacío · ${i + 1}`;
    $(id).append(el);
  });
}
const errorText = {
  LOGIN_REQUIRED: "Inicia sesión en PokeApp para sincronizar.",
  SESSION_REJECTED:
    "No se pudo sincronizar: la sesión ha caducado o se cerró en otro sitio. Vuelve a iniciar sesión.",
  ACCOUNT_DISABLED:
    "Tu cuenta de PokeApp está deshabilitada. Contacta con la administración.",
  FORBIDDEN:
    "PokeApp no permite esta operación a tu cuenta. Tu partida sigue guardada en este equipo.",
  RATE_LIMITED:
    "PokeApp está recibiendo muchas solicitudes. Lo reintentamos en unos segundos.",
  OBSERVATION_REJECTED:
    "PokeApp no ha aceptado esta partida. Tu lectura local sigue disponible.",
  SAVE_REJECTED:
    "PokeApp no ha aceptado esta partida. Tu lectura local sigue disponible.",
  SAVE_SUPERSEDED:
    "PokeApp ya tiene otra versión más reciente de tu partida, enviada desde otro equipo.",
  SAVE_PARSE_MISMATCH:
    "La lectura de este Launcher no coincide con la de PokeApp. Actualiza el Launcher.",
  SAVE_CHANGED_DURING_READ:
    "El archivo ha cambiado. Esperando una lectura estable.",
  OUTBOX_FULL:
    "Hay demasiadas versiones pendientes de enviar. Se enviará la más reciente.",
  BACKEND_UNAVAILABLE:
    "Sin conexión con PokeApp. Tu partida se enviará sola al volver la conexión.",
  SYNC_UNAVAILABLE:
    "No se pudo sincronizar ahora. Lo reintentamos solo en un minuto.",
};
// The API's own reason, when it gave one: more precise than the code above.
const detailText = {
  SAVE_TRAINER_MISMATCH:
    "Esta partida es de otro juego o entrenador distinto del que ya usa PokeApp para ti.",
  SAVE_PARSE_MISMATCH: errorText.SAVE_PARSE_MISMATCH,
  INVALID_SAVE_SIZE: "El archivo no tiene el tamaño de una partida válida.",
  SAVE_HASH_MISMATCH: "El archivo cambió durante el envío. Se reintentará.",
  CORRUPT_SAVE:
    "PokeApp no ha podido leer esta partida: parece dañada o incompleta.",
  UNSUPPORTED_GAME: "PokeApp no admite este juego.",
};
const gameLabel = (code) => `Pokémon ${gameNames[code] || code || "?"}`;
// The core reached PokeApp but could not verify its certificate: something on
// this PC (an antivirus that scans HTTPS, a proxy) is intercepting it.
const tlsText =
  "No se puede verificar la conexión segura con PokeApp: un antivirus o un proxy de este equipo la está interceptando.";
// The active season's relation to the selected save, in one line.
function seasonLine(state) {
  const data = state.cloud?.data;
  const season = data?.season;
  const link = data?.season_link;
  if (!season || !link || !state.principal) return "";
  const name = `«${season.name || "la Liga"}»`;
  const same =
    link.status === "BOUND" &&
    observation &&
    link.identity?.game === observation.game &&
    JSON.stringify(link.identity?.trainer) ===
      JSON.stringify(observation.trainer);
  if (link.status === "NOT_PARTICIPANT")
    return `No participas en la Liga ${name}: tu partida se guarda en tu perfil y en Mi PC.`;
  if (link.status === "CLOSED")
    return `La Liga ${name} no admite partidas ahora mismo. Tu perfil y Mi PC sí se actualizan.`;
  if (link.status === "SUPERSEDED")
    return `La Liga ${name} tiene una versión más reciente de esta partida enviada desde otro equipo.`;
  if (link.status === "OTHER_SAVE" || (link.status === "BOUND" && !same))
    return `La Liga ${name} usa tu partida de ${gameLabel(link.game)}, que queda vinculada durante la competición. Esta partida se muestra en tu perfil, Mi PC y Entrenadores.`;
  if (link.status === "REFUSED")
    return `La Liga ${name} no ha aceptado esta partida (${detailText[link.reason] || "motivo no disponible"}). Tu perfil y Mi PC sí se actualizan.`;
  if (link.status === "OPEN")
    return `Liga ${name}: esta partida quedará vinculada a la competición al sincronizarse.`;
  if (state.season_receipt?.is_current) return `Liga ${name}: sincronizada.`;
  return `Liga ${name}: se sincroniza con esta partida.`;
}
// The five owner-facing sync states, plus "no save" and "no account".
function syncStatus(state) {
  const pending = state.outbox?.pending || 0;
  if (!state.selected_save)
    return ["idle", "Sin partida", "Busca tu partida para empezar."];
  if (state.write?.status === "RECOVERY_REQUIRED")
    return [
      "error",
      "Error",
      "Sincronización en pausa: hay una recuperación pendiente. No abras el emulador.",
    ];
  if (!state.principal)
    return ["SESSION_REJECTED", "ACCOUNT_DISABLED"].includes(state.error)
      ? ["error", "Sesión cerrada", errorText[state.error]]
      : [
          "idle",
          "Sin cuenta",
          "Inicia sesión en PokeApp y esta partida se sincronizará sola.",
        ];
  // Shared PC: another trainer synced from this Launcher before.
  if (!state.cloud_sync)
    return [
      "pending",
      "Pendiente",
      "Inicia sesión en PokeApp y esta partida se sincronizará sola.",
    ];
  if (state.cloud_status === "OFFLINE")
    return [
      "offline",
      "Sin conexión",
      (state.error_cause === "TLS_UNTRUSTED" ? `${tlsText} ` : "") +
        (pending
          ? `${pending} cambio(s) en cola: se enviarán solos al volver la conexión.`
          : "Se sincronizará sola al volver la conexión."),
    ];
  if (state.error === "SAVE_READBACK_PENDING")
    return ["busy", "Comprobando", "PokeApp está comprobando tu partida…"];
  if (
    state.error &&
    !["SAVE_CHANGED_DURING_READ", "RATE_LIMITED"].includes(state.error)
  )
    return [
      "error",
      "Error",
      detailText[state.error_detail] ||
        errorText[state.error] ||
        "No se pudo sincronizar. Lo reintentamos solo.",
    ];
  if (
    !pending &&
    state.cloud_receipt?.status === "registered" &&
    state.cloud_receipt.is_current
  )
    return [
      "ok",
      "Sincronizado",
      state.last_synced
        ? `Última sincronización: ${when(state.last_synced)}`
        : "Tu partida está al día en PokeApp.",
    ];
  if (state.syncing || (pending && state.error === "RATE_LIMITED"))
    return ["busy", "Sincronizando", "Enviando tu partida a PokeApp…"];
  return [
    "pending",
    "Pendiente",
    state.local_status === "READY"
      ? "Se enviará en un momento."
      : "Esperando a que el archivo deje de cambiar.",
  ];
}
// Changes that toasts or the web must hear about once, not every second.
let seen = null;
function announce(state) {
  const now = {
    synced: state.last_synced,
    save: state.selected_save,
    trainer: state.principal?.trainer_id ?? null,
    writeError: state.write_error,
    quickSeq: state.quick_item_seq ?? 0,
    quickDone: state.quick_item_result?.at ?? null,
    deliverySeq: state.delivery_seq ?? 0,
    deliveryDone: state.delivery_result?.at ?? null,
    trainingSeq: state.training_seq ?? 0,
    trainingDone: state.training_result?.at ?? null,
    friendshipSeq: state.friendship_seq ?? 0,
    friendshipDone: state.friendship_result?.at ?? null,
    reviveDone: state.revive_result?.at ?? null,
    receipt: state.receipt_id,
    // Each copy PokeApp accepts (season first, then personal) refreshes the
    // web at once, without waiting for the rest of the sync.
    accepted: [
      state.season_receipt?.save_id,
      state.cloud_receipt?.save_id,
    ].join(),
  };
  const before = seen;
  seen = now;
  if (!before) return;
  const tell = (type) => void window.launcher.webEvent?.(type).catch(() => {});
  if (
    (now.synced && now.synced !== before.synced) ||
    (now.accepted !== before.accepted && now.accepted !== ",")
  )
    tell("save-synced");
  if (now.save !== before.save) tell("save-changed");
  if (now.trainer !== before.trainer) tell("account-changed");
  if (now.writeError && now.writeError !== before.writeError)
    toast(now.writeError);
  // Every finished attempt that failed says why, even the same reason twice.
  if (now.quickSeq !== before.quickSeq && state.quick_item_error)
    toast(state.quick_item_error);
  if (now.friendshipSeq !== before.friendshipSeq && state.friendship_error)
    toast(state.friendship_error);
  if (now.reviveDone && now.reviveDone !== before.reviveDone) {
    const r = state.revive_result;
    toast(r.message, r.completed ? "ok" : undefined);
    if (r.completed) tell("items-changed");
  }
  if (now.friendshipDone && now.friendshipDone !== before.friendshipDone) {
    const r = state.friendship_result;
    toast(
      r.readback_verified
        ? "Felicidad 255 aplicada y comprobada en tu partida. Se sincronizará sola."
        : "Cambio aplicado y verificado por el Launcher, pero no se pudo volver a leer el equipo. Pulsa «Volver a leer el equipo».",
      r.readback_verified ? "ok" : undefined,
    );
    tell("items-changed");
  }
  if (now.quickDone && now.quickDone !== before.quickDone) {
    const r = state.quick_item_result;
    toast(
      `${r.quantity} × ${r.item === "rare_candy" ? "Caramelo Raro" : "Escama Corazón"} añadidos a la bolsa y comprobados en tu partida. Se sincronizará sola.`,
      "ok",
    );
    tell("items-changed");
  }
  // 072: a delivery the trainer asked for says how it ended, once.
  if (
    now.deliverySeq !== before.deliverySeq &&
    state.delivery_error &&
    shopPending
  )
    toast(state.delivery_error);
  // Recovery can confirm an earlier write without producing a new local
  // result. Its server-side purchase state must refresh the web as well.
  if (now.deliverySeq !== before.deliverySeq && !state.delivery_error)
    tell("items-changed");
  if (now.deliveryDone && now.deliveryDone !== before.deliveryDone) {
    const r = state.delivery_result;
    toast(
      r.status === "DELIVERED"
        ? `${r.name} añadido a la bolsa y comprobado en tu partida${Number.isInteger(r.count) ? ` (ahora tienes ${r.count})` : ""}. Se sincronizará sola.`
        : `${r.name} ya está en tu bolsa. Falta avisarlo a PokeApp: se hará solo en cuanto haya conexión.`,
      "ok",
    );
    if (now.deliverySeq === before.deliverySeq) tell("items-changed");
  }
  if (now.trainingSeq !== before.trainingSeq && !state.training_error) {
    tell("items-changed");
    tell("save-changed");
  }
  if (now.trainingDone && now.trainingDone !== before.trainingDone) {
    if (
      state.training_result.status === "APPLIED" &&
      trainingWizard &&
      !trainingApplying
    )
      requestTraining();
    if (
      now.trainingSeq === before.trainingSeq &&
      state.training_result.status === "APPLIED"
    ) {
      tell("items-changed");
      tell("save-changed");
    }
    toast(
      state.training_result.status === "APPLIED"
        ? "Cambio comprobado en tu Pokémon. El inventario y la partida se actualizarán automáticamente."
        : "El cambio está pendiente de comprobar. Conserva las copias; la compra sigue reservada hasta resolverlo.",
      state.training_result.status === "APPLIED" ? "ok" : undefined,
    );
  }
}
function render(state) {
  const write = state.write;
  pendingWrite = write?.operation_id || null;
  text("write-state", write?.message || "No hay cambios pendientes.");
  // Nothing pending: no permanent box saying so.
  $("write-article").hidden = Boolean(write?.idle) && !state.write_error;
  text("write-description", write?.description || "");
  text("write-error", state.write_error || "");
  $("write-confirmation").hidden = !write?.can_confirm;
  $("confirm-write").disabled = !write?.can_confirm;
  selectedSave = state.selected_save;
  exportAvailable = Boolean(write?.can_export);
  backupBusy = Boolean(write?.busy);
  $("export-save").disabled = !exportAvailable;
  text("backup-notice", write?.backup_message || "");
  const key = JSON.stringify([write?.backups || [], write?.busy]);
  if (key !== backupKey) {
    backupKey = key;
    backupRows = write?.backups || [];
    renderBackups(Boolean(write?.busy));
  }
  $("reconcile-write").hidden = !write?.can_reconcile;
  const recovery = write?.status === "RECOVERY_REQUIRED";
  $("select-save").disabled = recovery;
  $("selector-manual").disabled = recovery;
  if ("observation" in state) {
    observation = state.observation;
    revision = state.receipt_id;
    text(
      "save-identity",
      observation
        ? `${observation.trainer.name} · ${gameNames[observation.game] || observation.game} · Gen ${observation.generation} · TID ${observation.trainer.tid}`
        : "",
    );
    slots("party", observation?.party || Array(6).fill(null), "Equipo");
  }
  const local = ["UNSUPPORTED_GAME", "UNSUPPORTED_VERSION"].includes(
    state.local_status,
  )
    ? "Save no compatible. Juegos admitidos: Gen3, Gen4, Gen5, Pokémon X/Y, Rubí Omega/Zafiro Alfa y Sol/Luna/Ultrasol/Ultraluna (save descifrado)."
    : ["CORRUPT_SAVE", "TRUNCATED_SAVE", "AMBIGUOUS_IDENTITY"].includes(
          state.local_status,
        )
      ? "Save incompleto o no válido. No se enviará a la nube; se conserva la última lectura local si existe."
      : state.local_status === "READY"
        ? "Save leído localmente."
        : state.local_status === "CACHED"
          ? "Última lectura guardada; comprobando el archivo…"
          : observation
            ? "No se ha podido actualizar el save. Mostrando la última lectura local."
            : state.selected_save
              ? "Esperando una lectura estable del save seleccionado."
              : "Selecciona tu archivo para empezar. Puedes explorar sin conexión.";
  text("save-state", local);
  // Connectivity only: syncing shows on the save card, never here.
  text(
    "connection",
    recovery
      ? "● Sincronización pausada"
      : state.cloud_status === "ONLINE"
        ? "● Online"
        : !state.last_online && !state.error
          ? "● Conectando…"
          : "● Sin conexión",
  );
  text(
    "identity",
    state.principal
      ? `${state.principal.display_name}${state.auth_status === "VERIFIED" ? " · Cuenta verificada" : " · Identidad guardada, pendiente de verificar"}`
      : "Inicia sesión para conectar tu Launcher.",
  );
  const cached = state.cloud?.data;
  const useLabels = {
    PREPARED: "Aplicación pendiente",
    PENDING_APPLICATION: "Aplicación pendiente",
    APPLIED_VERIFIED: "Aplicación verificada",
    FAILED_RECOVERABLE: "Error recuperable",
    RECOVERY_REQUIRED: "Recuperación necesaria",
    BLOCKED_UNCERTAIN: "Operación bloqueada",
  };
  text(
    "item-use-state",
    cached?.item_uses?.length
      ? cached.item_uses
          .map((use) => useLabels[use.status] || "Estado no disponible")
          .join(" · ")
      : "Aplicación de objetos deshabilitada. No se consume ningún objeto desde este Launcher.",
  );
  // The competitive decision and each save's physical sync are distinct.
  const transferLabels = {
    REQUESTED: "Robo solicitado · comprobando",
    ELIGIBILITY_VERIFIED: "Robo válido · adjudicando",
    COMPETITIVELY_ADJUDICATED: "Robo adjudicado · definitivo",
    RECONCILED: "Robo completado · ambas partidas verificadas",
    PREPARING: "Robo pendiente · preparando guardados",
    WAITING_OTHER: "Sincronización pendiente en la otra partida",
    PENDING_SOURCE: "Pendiente de la primera parte",
    VERIFYING_SOURCE: "Primera parte aplicada · verificando",
    PENDING_DESTINATION: "Entrega pendiente",
    VERIFYING_BOTH: "Segunda parte aplicada · verificando",
    BOTH_VERIFIED_PENDING_IDENTITY: "Verificación en curso",
    COMMITTED: "Robo completado",
    CANCELLED: "Robo cancelado",
    BLOCKED_UNCERTAIN: "Operación bloqueada",
  };
  const transfers = cached?.transfers || [];
  text(
    "transfer-state",
    transfers.length
      ? transfers
          .map(
            (t) =>
              `${t.side === "source" ? "Te roban" : "Robas"}: ${transferLabels[transferDisplayStatus(t)] || "Estado no disponible"}`,
          )
          .join(" · ") +
          (state.write?.transfer_application_enabled
            ? ""
            : " · Este Launcher no aplica robos todavía.")
      : "No hay robos en curso.",
  );

  text(
    "cloud-state",
    cached
      ? `${cached.season?.name || "Sin Liga activa"} · Monedas: ${cached.wallet ?? "Desconocidas"}`
      : "Todavía no hay datos guardados.",
  );
  text(
    "cloud-age",
    state.cloud
      ? `${state.cloud_stale ? "Último estado guardado · Puede estar desactualizado" : "Estado consultado"} · ${new Date(state.cloud.refreshed_at * 1000).toLocaleString()}`
      : "",
  );
  const [tone, label, detail] = syncStatus(state);
  text("receipt", `${label} · ${detail}`);
  $("login").querySelector("button").disabled =
    state.auth_status === "CHECKING";
  renderSaveCard(state, tone, label, detail);
  renderLauncher(state, label);
  announce(state);
}

// Saves y Launcher · Mis partidas: the active save at a glance.
function renderSaveCard(state, tone, label, detail) {
  const saves = state.emulator_saves || [];
  const current = saves.find((s) => s.path === state.selected_save);
  const game = observation?.game || current?.game;
  $("save-card").dataset.empty = String(!state.selected_save);
  $("save-card").dataset.game = game || "";
  text("save-card-badge", game || "?");
  text(
    "save-card-title",
    !state.selected_save
      ? "Aún no hay partida"
      : observation
        ? `${observation.trainer.name} · Pokémon ${gameNames[observation.game] || observation.game}`
        : game
          ? `Pokémon ${gameNames[game] || game} · leyendo…`
          : "Leyendo tu partida…",
  );
  text(
    "save-card-meta",
    !state.selected_save
      ? "Busca tu partida en el emulador y PokeApp la sincronizará sola, sin modificar el archivo."
      : [
          current?.emulator || "Archivo elegido a mano",
          observation ? `TID ${observation.trainer.tid}` : null,
          current?.modified ? `Modificada ${when(current.modified)}` : null,
        ]
          .filter(Boolean)
          .join(" · "),
  );
  $("sync-chip").dataset.tone = tone;
  text("sync-chip", label);
  text("sync-detail", detail);
  const season = seasonLine(state);
  $("season-line").hidden = !season;
  text("season-line", season);
  $("choose-save").hidden = !state.selected_save;
  $("choose-save").disabled = state.write?.status === "RECOVERY_REQUIRED";
  const choice = state.save_choice || {};
  if (choice.status === "MISSING") {
    $("other-saves").hidden = false;
    text(
      "other-saves",
      "No encontramos el archivo de tu partida activa: puede haberse movido o renombrado. Pulsa «Buscar partidas en un emulador» o «Cambiar partida».",
    );
    return;
  }
  const others = state.selected_save
    ? saves.filter((s) => s.path !== state.selected_save).length
    : 0;
  $("other-saves").hidden = !others;
  text(
    "other-saves",
    choice.new
      ? "Hay una partida nueva en este equipo. Tu partida activa no cambia: pulsa «Cambiar partida» si quieres usar la nueva."
      : `${others === 1 ? "Hay otra partida" : `Hay ${others} partidas más`} en este equipo. Puedes cambiar cuando quieras.`,
  );
}

// Saves y Launcher · Launcher: version, core, connection, account, sync.
function renderLauncher(state, label) {
  text(
    "launcher-connection",
    state.cloud_status === "ONLINE"
      ? "Conectado"
      : !state.last_online && !state.error
        ? "Conectando…"
        : state.error_cause === "TLS_UNTRUSTED"
          ? `Sin conexión · ${tlsText}`
          : "Sin conexión · lo reintentamos solo",
  );
  text(
    "launcher-account",
    state.principal
      ? `${state.principal.display_name} · ${state.auth_status === "VERIFIED" ? "verificada" : "guardada en este equipo, pendiente de verificar"}`
      : "Sin vincular: inicia sesión en PokeApp",
  );
  text(
    "launcher-sync",
    !state.principal
      ? "Se activa al iniciar sesión"
      : state.cloud_sync
        ? `Automática · ${label}`
        : "En pausa",
  );
  $("login").hidden = Boolean(state.principal);
  $("logout").hidden = !state.principal;
}

// Contextual notices above the web: choices and incidents, never silent.
const dismissed = new Set();
let noticeKey = "";
function renderNotices(state) {
  const notices = [];
  const choice = state.save_choice || {};
  if (choice.status === "CHOOSE" && !state.selected_save)
    notices.push([
      "choose",
      "info",
      "Hemos encontrado varias partidas. Elige cuál quieres sincronizar.",
      "Elegir partida",
      () => present("selector"),
    ]);
  if (choice.status === "MISSING")
    notices.push([
      "missing-save",
      "danger",
      "No encontramos el archivo de tu partida activa. Elige otra o vuelve a buscar.",
      "Elegir partida",
      () => present("selector"),
    ]);
  else if (choice.new && state.selected_save)
    notices.push([
      "new-save",
      "info",
      "Hay una partida nueva en este equipo. Tu partida activa no cambia.",
      "Ver partidas",
      () => present("selector"),
    ]);
  // A robbery in its normal course is a calm notice; «Recuperación
  // pendiente» is kept for a real uncertainty (2026-11-18: both showed for a
  // robbery that was already finished).
  const robberyWaiting = state.write?.robbery_waiting === true;
  if (robberyOpen(state.cloud?.data?.transfers) || robberyWaiting)
    notices.push([
      "robbery",
      "gold",
      state.transfer_auto === "EMULATOR_OPEN"
        ? "Robo pendiente: cierra el juego y PokeApp lo aplicará solo."
        : state.transfer_auto === "WRONG_SAVE"
          ? "Hay un robo sobre tu partida de la Liga: elígela en «Cambiar partida» y PokeApp lo aplicará solo."
          : robberyWaiting
            ? "PokeApp está terminando un robo en tu partida. La sincronización vuelve sola en cuanto lo compruebe."
            : "PokeApp está aplicando un robo en tu partida.",
      "Ver entrega",
      () => present("robos"),
    ]);
  if (state.write?.status === "RECOVERY_REQUIRED" && !robberyWaiting)
    notices.push([
      "recovery",
      "danger",
      "Recuperación pendiente: no abras el emulador hasta resolverla.",
      "Ver detalles",
      () => openHub("partidas"),
    ]);
  else if (
    !state.principal &&
    ["SESSION_REJECTED", "ACCOUNT_DISABLED"].includes(state.error)
  )
    notices.push([
      "session",
      "danger",
      errorText[state.error],
      "Ver detalles",
      () => openHub("launcher"),
    ]);
  else if (
    state.principal &&
    state.error &&
    ![
      "SAVE_CHANGED_DURING_READ",
      "SAVE_READBACK_PENDING",
      "RATE_LIMITED",
      "BACKEND_UNAVAILABLE",
    ].includes(state.error)
  )
    // The real cause, not a generic "we will retry".
    notices.push([
      "sync-error",
      "danger",
      `No se pudo sincronizar: ${(detailText[state.error_detail] || errorText[state.error] || "lo reintentamos solo.").replace(/^./, (c) => c.toLowerCase())}`,
      "Ver detalles",
      () => openHub("partidas"),
    ]);
  // Dismissing hides that exact notice; a different cause shows again.
  const shown = notices.filter(
    ([id, , message]) => !dismissed.has(`${id}:${message}`),
  );
  const key = JSON.stringify(shown.map(([id, , message]) => [id, message]));
  if (key === noticeKey) return;
  noticeKey = key;
  const box = $("notices");
  box.hidden = !shown.length;
  box.replaceChildren(
    ...shown.map(([id, tone, message, label, go]) => {
      const row = document.createElement("p"),
        span = document.createElement("span"),
        button = document.createElement("button"),
        close = document.createElement("button");
      row.className = "notice";
      row.dataset.tone = tone;
      row.dataset.id = id;
      span.textContent = message;
      button.type = close.type = "button";
      button.textContent = label;
      button.onclick = go;
      close.className = "icon-close";
      close.textContent = "×";
      close.setAttribute("aria-label", "Ocultar aviso");
      close.onclick = () => {
        dismissed.add(`${id}:${message}`);
        renderNotices(lastState || state);
      };
      row.append(span, button, close);
      return row;
    }),
  );
  reportStrip();
}

// Owner rule: several saves and none chosen → the selector opens by itself, once.
let autoPresented = false;
function autoChoose(state) {
  if (
    autoPresented ||
    state.save_choice?.status !== "CHOOSE" ||
    state.selected_save
  )
    return;
  autoPresented = true;
  present("selector");
}

function renderBackups(busy) {
  const list = $("backup-list");
  list.replaceChildren();
  if (!backupRows.length) {
    list.textContent = lastState?.selected_save
      ? "Todavía no hay copias: PokeApp guarda una completa y verificada justo antes de cada cambio que hace en tu partida (la primera de cada día se conserva 30 días). Sincronizar nunca modifica tu partida."
      : "Elige tu partida para ver sus copias.";
    return;
  }
  for (const backup of backupRows) {
    const row = document.createElement("p"),
      label = document.createElement("span"),
      title = document.createElement("strong"),
      meta = document.createElement("span"),
      actions = document.createElement("span"),
      copy = document.createElement("button");
    row.className = "backup-row";
    row.dataset.verified = String(Boolean(backup.verified));
    label.className = "backup-label";
    actions.className = "backup-actions";
    const daily = backup.role === "daily";
    title.textContent = daily
      ? `${backup.game} · Copia diaria del ${new Date(`${backup.date}T12:00:00`).toLocaleDateString("es-ES")}`
      : `${backup.game} · ${backup.created_at ? new Date(backup.created_at).toLocaleString("es-ES") : "Fecha no disponible"}`;
    meta.textContent = daily
      ? " · Estado antes de la primera modificación del día · Verificada · Se conserva 30 días "
      : ` · ${backup.role === "before_restore" ? "Antes de restaurar" : "Original"} · ${backup.verified ? "Verificada" : "Inválida o ilegible"} · ${["RECOVERY_REQUIRED", "PREPARED"].includes(backup.status) ? "Recuperación pendiente" : "Conservada"}${backup.beside_save === "REMOVED" ? " · Sin restos junto a la partida" : backup.beside_save === "KEPT_CHANGED" ? " · Copia junto a la partida conservada: cambió fuera de PokeApp" : backup.beside_save?.startsWith("KEPT_") || backup.beside_save === "REMOVAL_INTENT" ? " · Copia junto a la partida conservada por seguridad" : ""} `;
    label.append(title, meta);
    copy.textContent = "Exportar copia…";
    copy.disabled = !backup.verified || busy;
    copy.onclick = () =>
      action(() =>
        window.launcher.saveBackup(backup.operation_id, backup.role),
      );
    actions.append(copy);
    if (backup.can_restore) {
      const restore = document.createElement("button");
      restore.textContent = "Restaurar…";
      restore.className = "danger-soft";
      restore.disabled = busy;
      restore.onclick = () => openRestore(backup);
      actions.append(restore);
    }
    row.append(label, actions);
    list.append(row);
  }
}
// Short notices at the top: the real reason an action could not be done, or a
// confirmation that it was. Each lives a few seconds, the same text is never
// stacked twice, and the list is a popover so it also shows over dialogs.
const toastTimers = new Map();
function toast(message, tone = "error", ttl = 8000) {
  if (!message) return;
  const box = $("toasts");
  let row = [...box.children].find((el) => el.dataset.message === message);
  if (!row) {
    row = document.createElement("p");
    row.className = "toast";
    row.dataset.message = message;
    const span = document.createElement("span"),
      close = document.createElement("button");
    span.textContent = message;
    close.type = "button";
    close.className = "icon-close";
    close.textContent = "×";
    close.setAttribute("aria-label", "Cerrar aviso");
    close.onclick = () => dropToast(row);
    row.append(span, close);
    box.append(row);
    while (box.children.length > 3) dropToast(box.firstElementChild);
  }
  row.dataset.tone = tone;
  clearTimeout(toastTimers.get(row));
  toastTimers.set(
    row,
    setTimeout(() => dropToast(row), ttl),
  );
  showToasts();
}
function dropToast(row) {
  if (!row?.isConnected) return;
  clearTimeout(toastTimers.get(row));
  toastTimers.delete(row);
  row.remove();
  showToasts();
}
// Re-shown after a dialog opens so it stays above it.
function showToasts() {
  const box = $("toasts");
  try {
    if (box.matches(":popover-open")) box.hidePopover();
    if (box.children.length) box.showPopover();
  } catch {
    box.hidden = !box.children.length;
  }
  reportStrip();
}
async function action(fn) {
  try {
    const result = await fn();
    if (result?.status === "BUSY")
      toast(
        "Hay otra operación en curso en el Launcher. Espera a que termine y vuelve a intentarlo.",
        "warn",
      );
    return result;
  } catch (error) {
    // Main's own refusals are sentences meant for the trainer; codes are not.
    const reason = String(error?.message || "")
      .split("Error: ")
      .pop();
    toast(
      /^[A-ZÁÉÍÓÚ¿¡].* /.test(reason)
        ? reason
        : "No se pudo contactar con el núcleo local del Launcher.",
    );
  }
}

// Sections: the PokeApp web (classic window only) and the three hub tabs.
const sections = {
  partidas: ["save-view", "save-tab"],
  copias: ["backups-view", "backups-tab"],
  launcher: ["cloud-view", "cloud-tab"],
};
let hubTab = "partidas";
function showSection(name) {
  for (const [key, [view, button]] of Object.entries(sections)) {
    $(view).hidden = key !== name;
    $(button).setAttribute("aria-pressed", String(key === name));
  }
  $("web-tab").setAttribute("aria-pressed", String(name === "web"));
  if (name in sections) hubTab = name;
  if (name === "copias" && lastState?.selected_save)
    void action(() => window.launcher.backups());
}
function tab(name) {
  name = { save: "partidas", cloud: "launcher" }[name] || name;
  showSection(name);
  // Unified shell: the web stays beside the hub; it is never toggled here.
  if (document.body.dataset.mode === "panel") return;
  const web = name === "web";
  const top = Math.ceil(
    document.querySelector("nav").getBoundingClientRect().bottom,
  );
  void action(() => window.launcher.showWeb(web, web ? top : 0));
}
$("web-tab").onclick = () => tab("web");
$("save-tab").onclick = () => tab("partidas");
$("backups-tab").onclick = () => tab("copias");
$("cloud-tab").onclick = () => tab("launcher");
// Unified shell: loaded as the Launcher's tools view, this page is the
// «Saves y Launcher» hub beside the web's sidebar, a dialog over the web, or,
// between those, just the strip of notices. Opened on its own it keeps the
// classic tabs.
const unified = new URLSearchParams(location.search).get("shell") === "unified";
function mode(name) {
  document.body.dataset.mode = name;
  document.documentElement.dataset.mode = name;
  $("offline-note").hidden = name !== "offline";
  reportStrip();
}
let stripHeight = -1;
function reportStrip() {
  if (!unified || document.body.dataset.mode !== "strip") return;
  const shown = [$("update-banner"), $("notices"), $("toasts")].filter(
    (el) => !el.hidden && (el.id !== "toasts" || el.children.length),
  );
  const height = shown.length
    ? Math.min(
        160,
        Math.ceil(
          Math.max(...shown.map((el) => el.getBoundingClientRect().bottom)),
        ),
      )
    : 0;
  if (height === stripHeight) return;
  stripHeight = height;
  void action(() => window.launcher.layout(height));
}
function openHub(name) {
  const current = document.body.dataset.mode;
  if (unified && (current === "strip" || current === "modal"))
    return void action(() => window.launcher.openHub(name || hubTab));
  if (current === "panel") return showSection(name || hubTab);
  tab(name || hubTab);
}
function enterHub(name) {
  closeDialogs();
  mode("panel");
  text("panel-title", "Saves y Launcher");
  showSection(name || hubTab);
  window.scrollTo(0, 0);
  $("panel-title").focus();
}
$("panel-back").onclick = () => action(() => window.launcher.closePanel());

// Dialogs. Over the web (modal mode) the window is only the dialog: closing
// the last one hands the window back to the web.
const dialogIds = {
  selector: "selector-dialog",
  update: "update-dialog",
  restore: "restore-dialog",
  objetos: "sheet-dialog",
  robos: "sheet-dialog",
  felicidad: "sheet-dialog",
  revivir: "sheet-dialog",
  entrenamiento: "training-dialog",
  "recompensas-medallas": "badge-eggs-dialog",
};
const anyOpen = () => document.querySelector("dialog[open]") !== null;
// «Saves y Launcher»: each action tile opens its popup (2026-11-18).
for (const tile of document.querySelectorAll(".hub-tile[data-open]"))
  tile.onclick = () => present(tile.dataset.open);
// The update popup re-checks the feed when the trainer opens it; opened by
// the updater itself (or from the strip) it shows the offer already verified.
let updateCheckOnOpen = true;
function present(view, { check = true } = {}) {
  if (view === "update") updateCheckOnOpen = check;
  if (unified && document.body.dataset.mode === "strip")
    return void action(() => window.launcher.present(view));
  openDialog(view);
}
function openDialog(view, item) {
  if (view === "recompensas-medallas") requestBadgeEggReview();
  if (view === "entrenamiento") openTraining(item);
  if (
    view === "objetos" ||
    view === "robos" ||
    view === "felicidad" ||
    view === "revivir"
  )
    fillSheet(view, item);
  if (view === "selector") renderSelector(lastState, true);
  if (view === "update") {
    if (updateCheckOnOpen || !lastUpdate) void checkForUpdates();
    else fillUpdateDialog(lastUpdate);
    updateCheckOnOpen = true;
  }
  const dialog = $(dialogIds[view]);
  if (!dialog.open) dialog.showModal();
  if ($("toasts").children.length) showToasts(); // stay above the dialog
  if (view === "objetos") focusItem(item);
  if (view === "entrenamiento" && lastState) renderTraining(lastState);
  if (view === "recompensas-medallas" && lastState) renderBadgeEggRewards(lastState);
}
// Every close goes through here, synchronously: the dialog "close" event is
// queued and is not delivered while the window is not painting.
function shut(dialog, quiet = false) {
  if (!dialog.open) return;
  dialog.close();
  if (dialog.id === "sheet-dialog") returnSheet();
  if (dialog.id === "training-dialog") clearTraining();
  dialog.dispatchEvent(new Event("shut"));
  if (!quiet && document.body.dataset.mode === "modal" && !anyOpen())
    void action(() => window.launcher.closePanel());
}
function closeDialogs() {
  for (const dialog of document.querySelectorAll("dialog[open]"))
    shut(dialog, true);
}
for (const dialog of document.querySelectorAll("dialog")) {
  dialog.addEventListener("click", (event) => {
    if (event.target.closest("[data-close]")) shut(dialog);
  });
  // Escape closes like «Cerrar», through the same path.
  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    shut(dialog);
  });
}

// In-app confirmation (replaces native message boxes). Main writes the text
// from the core's state and issues a single-use ticket for this action only;
// the dialog hands that ticket back, or null when the trainer steps back.
async function confirmWith(kind, target) {
  const offer = await action(() => window.launcher.confirmBegin(kind, target));
  if (!offer?.ticket) return null;
  return (await confirmDialog(offer)) ? offer.ticket : null;
}
function confirmDialog({ title, message, detail, go, danger }) {
  const dialog = $("confirm-dialog");
  text("confirm-title", title);
  text("confirm-message", message);
  text("confirm-detail", detail || "");
  text("confirm-go", go);
  $("confirm-go").className = danger ? "danger" : "primary";
  return new Promise((resolve) => {
    let ok = false;
    $("confirm-go").onclick = () => {
      ok = true;
      shut(dialog);
    };
    dialog.addEventListener("shut", () => resolve(ok), { once: true });
    dialog.showModal();
    if ($("toasts").children.length) showToasts();
    $("confirm-go").focus();
  });
}

// Objetos ∞ and Robos y entregas open as sheets: the same native sections,
// moved into the dialog and returned when it closes.
const sheets = {
  objetos: ["Objetos", ["quick-article", "shop-article", "write-article"]],
  robos: ["Robos y entregas", ["transfer-article", "write-article"]],
  felicidad: ["Felicidad máxima", ["friendship-article", "write-article"]],
  revivir: ["Revivir Pokémon", ["revive-article", "write-article"]],
};
const homes = new Map();
function fillSheet(view) {
  returnSheet();
  const [title, ids] = sheets[view];
  text("sheet-title", title);
  $("sheet-dialog").dataset.sheet = view;
  for (const id of ids) {
    const section = $(id),
      mark = document.createComment(id);
    section.before(mark);
    homes.set(section, mark);
    $("sheet-body").append(section);
  }
  if (view === "objetos") {
    requestQuick(true);
    requestDeliveries();
  }
  if (view === "felicidad") requestFriendship(true);
  if (view === "revivir") requestRevive();
}
function returnSheet() {
  for (const [section, mark] of homes) mark.replaceWith(section);
  homes.clear();
}
function focusItem(item) {
  const input = item
    ? document.querySelector(`.quick-item[data-item="${item}"] .quick-input`)
    : null;
  if (input && !input.disabled) input.focus();
}

window.launcher.onNavigate(({ view, panel, item, tab: hub }) => {
  if (view === "panel") return enterHub(hub);
  if (view === "modal") {
    closeDialogs();
    mode("modal");
    return openDialog(panel, item);
  }
  if (view === "strip" || view === "offline") {
    closeDialogs();
    mode(view);
    if (view === "offline") tab("partidas");
    return;
  }
  // Classic tabs: "Añadir a mi partida" opens the native quick items.
  tab("partidas");
  $("quick-title").scrollIntoView();
  focusItem(item);
});
if (unified) mode("strip");
$("close-details").onclick = () => $("details").close();
async function chooseFile() {
  const result = await window.launcher.chooseSave();
  if (result?.status === "QUEUED")
    toast(
      "Partida elegida. Se leerá y sincronizará sola; todas las pantallas de PokeApp pasarán a mostrarla.",
      "ok",
    );
  return result;
}
$("select-save").onclick = () => action(chooseFile);
$("selector-manual").onclick = () =>
  action(async () => {
    const result = await chooseFile();
    if (result && result.status !== "CANCELLED") shut($("selector-dialog"));
    return result;
  });
// The core checks that no emulator runs before any physical change.
$("export-save").onclick = async () => {
  const ticket = await confirmWith("export", "current");
  if (ticket) void action(() => window.launcher.exportSave(true, ticket));
};
$("refresh-backups").onclick = () => action(() => window.launcher.backups());
$("retry").onclick = async () => {
  const result = await action(() => window.launcher.retry());
  if (result) toast("Reintentando la conexión con PokeApp…", "ok", 4000);
};
$("logout").onclick = () => action(() => window.launcher.logout());
$("confirm-write").onclick = async () => {
  const operation = pendingWrite;
  const ticket = await confirmWith("write", operation);
  if (ticket)
    void action(() => window.launcher.confirmWrite(operation, true, ticket));
};
$("reconcile-write").onclick = () =>
  action(() => window.launcher.reconcileWrite());
$("login").onsubmit = (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget),
    trainer = String(form.get("trainer")),
    pin = String(form.get("pin"));
  event.currentTarget.elements.pin.value = "";
  void action(() => window.launcher.login(trainer, pin));
};

// Save selector: every candidate with what is known before reading it.
function renderSelector(state, force) {
  const found = state?.emulator_saves || [];
  const list = $("selector-list");
  const key = JSON.stringify([
    found,
    state?.selected_save,
    observation?.game,
    state?.discovery?.at,
  ]);
  if (!force && list.dataset.key === key) return;
  list.dataset.key = key;
  $("selector-empty").hidden = found.length > 0;
  if (!found.length)
    text(
      "selector-empty",
      explainSearch(state?.discovery) ||
        "No hemos encontrado partidas compatibles. Abre tu juego una vez en el emulador y vuelve a buscar, o elige el archivo a mano.",
    );
  renderReport(state?.discovery);
  list.replaceChildren(
    ...found.map((save) => {
      const current = save.path === state.selected_save;
      const button = document.createElement("button"),
        badge = document.createElement("span"),
        body = document.createElement("span"),
        title = document.createElement("strong"),
        meta = document.createElement("span"),
        where = document.createElement("span"),
        status = document.createElement("span");
      button.type = "button";
      button.className = "save-option";
      button.dataset.current = String(current);
      badge.className = "save-option-badge";
      badge.textContent = save.game || "?";
      body.className = "save-option-body";
      title.textContent = `Pokémon ${gameNames[save.game] || "partida"}${current && observation ? ` · ${observation.trainer.name}` : ""}`;
      meta.textContent = [
        `${save.emulator || "Emulador"}${save.location && save.location !== "appdata" ? ` (${locationNames[save.location] || save.location})` : ""}`,
        save.modified
          ? `modificada ${when(save.modified)}`
          : "fecha no disponible",
      ].join(" · ");
      // Only the tail of the path: enough to tell saves apart, no user name.
      where.className = "save-option-path";
      where.textContent = `…/${save.path.split(/[\\/]/).slice(-6, -3).join("/")}`;
      status.className = "save-option-status";
      status.textContent = current
        ? state.local_status === "READY"
          ? "Elegida · validada"
          : "Elegida"
        : save.game
          ? "Compatible · se valida al elegirla"
          : "Juego sin identificar · se valida al elegirla";
      body.append(title, meta, where);
      button.append(badge, body, status);
      button.onclick = () =>
        action(async () => {
          if (!current) {
            await window.launcher.selectDiscovered(save.path);
            toast(
              `Partida activa: ${gameLabel(save.game)}. Se leerá y sincronizará sola; todas las pantallas de PokeApp pasarán a mostrarla.`,
              "ok",
            );
          }
          shut($("selector-dialog"));
        });
      return button;
    }),
  );
}
$("selector-rescan").onclick = () => action(discover);
$("choose-save").onclick = () => present("selector");
$("discover-primary").onclick = () => action(discover);
const locationNames = {
  appdata: "instalación normal",
  portable: "versión portable",
  custom: "carpeta personalizada",
};
// Why a search found what it found, in plain words.
function explainSearch(report) {
  const checked = report?.checked || [];
  if (!checked.length)
    return "No hemos encontrado Lime3DS, Azahar ni Citra en este equipo. Si usas una versión portable, ábrela y vuelve a buscar, o elige el archivo a mano con «Elegir archivo…».";
  const denied = checked.find((c) => c.error === "ACCESS_DENIED");
  if (denied)
    return `Windows no deja leer la carpeta de ${denied.emulator}. Revisa sus permisos o elige el archivo a mano.`;
  if (checked.every((c) => !c.saves && c.other_titles))
    return `${checked.map((c) => c.emulator).join(" y ")} tiene partidas, pero de juegos que PokeApp no admite. Juegos admitidos: X/Y, Rubí Omega/Zafiro Alfa y Sol/Luna/Ultrasol/Ultraluna.`;
  if (checked.every((c) => !c.saves))
    return `Hemos encontrado ${[...new Set(checked.map((c) => c.emulator))].join(" y ")}, pero todavía sin partidas guardadas. Abre tu juego, guarda una vez dentro del juego y vuelve a buscar.`;
  return "";
}
function renderReport(report) {
  const box = $("selector-report");
  const checked = report?.checked || [];
  box.hidden = !report;
  box.replaceChildren();
  if (!report) return;
  const title = document.createElement("strong");
  title.textContent = "Dónde hemos buscado";
  const list = document.createElement("ul");
  for (const c of checked) {
    const li = document.createElement("li");
    li.textContent = `${c.emulator} (${locationNames[c.location] || c.location}): ${
      c.error === "ACCESS_DENIED"
        ? "sin permiso de lectura"
        : c.error
          ? "no se pudo leer"
          : c.saves
            ? `${c.saves} partida${c.saves === 1 ? "" : "s"} compatible${c.saves === 1 ? "" : "s"}`
            : c.other_titles
              ? "solo juegos no admitidos"
              : "sin partidas guardadas"
    }`;
    list.append(li);
  }
  if (!checked.length) {
    const li = document.createElement("li");
    li.textContent =
      "Ninguna carpeta de Lime3DS, Azahar o Citra (instalada, portable abierta o personalizada).";
    list.append(li);
  }
  box.append(title, list);
}
let searching = false;
async function discover() {
  if (searching) return;
  searching = true;
  const buttons = ["discover-primary", "discover-saves", "selector-rescan"];
  for (const id of buttons) {
    $(id).disabled = true;
    $(id).dataset.label ??= $(id).textContent;
    $(id).textContent = "Buscando…";
  }
  try {
    const result = await window.launcher.discoverSaves();
    if (!result || result.status === "BUSY") return result;
    // The answer carries the list: the selector never shows an older poll.
    lastState = {
      ...(lastState || {}),
      emulator_saves: result.saves || [],
      discovery: result.discovery || null,
      save_choice: result.save_choice || lastState?.save_choice,
    };
    renderEmulator(lastState);
    if (result.auto_selected) {
      const [only] = result.saves;
      toast(
        `Hemos encontrado tu partida de ${gameLabel(only?.game)} y la hemos elegido. Se sincronizará sola.`,
        "ok",
      );
      return result;
    }
    if (!result.count) toast(explainSearch(result.discovery), "warn", 12000);
    else
      toast(
        result.count === 1
          ? "Hemos encontrado 1 partida compatible."
          : `Hemos encontrado ${result.count} partidas compatibles. Elige cuál usar.`,
        "ok",
      );
    present("selector");
    return result;
  } finally {
    searching = false;
    for (const id of buttons) {
      $(id).disabled = false;
      $(id).textContent = $(id).dataset.label;
    }
  }
}

// Restore: a summary, the safety checks and "Confirmo"; the core itself
// refuses while an emulator is running.
let restoreTarget = null;
function restoreChecks(state) {
  const write = state?.write || {};
  return [
    [Boolean(restoreTarget?.verified), "Copia verificada por su huella"],
    [
      !robberyOpen(state?.cloud?.data?.transfers) &&
        !state?.cloud?.data?.mandatory_sync,
      "Sin entregas de robo pendientes",
    ],
    [
      !write.busy && write.status !== "RECOVERY_REQUIRED",
      "Ninguna otra operación en curso",
    ],
  ];
}
let restoreTicket = null;
// Main describes this backup of this save and issues the ticket that the
// typed "Confirmo" is bound to; a stale or other backup is refused by main.
async function openRestore(backup) {
  const offer = await action(() =>
    window.launcher.confirmBegin("restore", backup.operation_id),
  );
  if (!offer?.ticket) return;
  restoreTarget = backup;
  restoreTicket = offer.ticket;
  $("restore-summary").replaceChildren();
  for (const [label, value] of offer.facts || []) {
    const dt = document.createElement("dt"),
      dd = document.createElement("dd");
    dt.textContent = label;
    dd.textContent = value;
    $("restore-summary").append(dt, dd);
  }
  $("restore-word").value = "";
  updateRestore();
  present("restore");
  $("restore-word").focus();
}
function updateRestore() {
  if (!restoreTarget) return;
  const checks = restoreChecks(lastState);
  $("restore-checks").replaceChildren(
    ...checks.map(([ok, label]) => {
      const li = document.createElement("li");
      li.dataset.ok = String(ok);
      li.textContent = `${ok ? "✓" : "✕"} ${label}`;
      return li;
    }),
  );
  $("restore-confirm").disabled = !(
    checks.every(([ok]) => ok) && $("restore-word").value === "Confirmo"
  );
}
$("restore-word").oninput = updateRestore;
// Enter never confirms: the button is the only way.
$("restore-word").onkeydown = (event) => {
  if (event.key === "Enter") event.preventDefault();
};
$("restore-confirm").onclick = () => {
  const operation = restoreTarget?.operation_id,
    typed = $("restore-word").value,
    ticket = restoreTicket;
  if (!operation || !ticket || $("restore-confirm").disabled) return;
  restoreTicket = null;
  shut($("restore-dialog"));
  void action(() =>
    window.launcher.restoreBackup(operation, true, typed, ticket),
  );
};

// Robbery actions: only this trainer's own leg; no peer data, no second logic.
const transferProgress = {
  REQUESTED: "Robo solicitado. PokeApp está comprobando que es válido.",
  ELIGIBILITY_VERIFIED: "Robo válido. PokeApp lo está adjudicando.",
  COMPETITIVELY_ADJUDICATED:
    "Robo adjudicado por PokeApp: es definitivo. Falta la entrega física en las partidas.",
  RECONCILED:
    "Robo completado: decisión y entrega física verificadas en las dos partidas.",
  PREPARING: "Ninguna copia preparada todavía.",
  WAITING_OTHER:
    "Sincronización pendiente en la otra partida. No requiere la aprobación del entrenador.",
  PENDING_SOURCE:
    "Las dos copias están preparadas; falta retirar el Pokémon de la partida de origen.",
  VERIFYING_SOURCE:
    "La partida de origen ya está modificada; PokeApp la está verificando.",
  PENDING_DESTINATION:
    "Origen verificado; falta añadir el Pokémon en la partida de destino.",
  VERIFYING_BOTH:
    "La partida de destino ya está modificada; PokeApp la está verificando.",
  BOTH_VERIFIED_PENDING_IDENTITY:
    "Las dos partidas están verificadas; PokeApp está registrando la propiedad.",
  COMMITTED: "Robo completado y registrado por PokeApp.",
  CANCELLED: "Robo cancelado antes de aplicar. No se ha consumido el objeto.",
  BLOCKED_UNCERTAIN: "Operación bloqueada.",
};
const obligationText = {
  DONOR_PHYSICAL_PENDING:
    "PokeApp retira este Pokémon automáticamente con tu partida de la Liga seleccionada y el juego y el emulador cerrados. No tienes que aceptar ni confirmar nada. Si llevaba un objeto, vuelve a tu mochila. Después se reanuda la sincronización de la Liga.",
  DONOR_RECOVERY_REQUIRED:
    "La retirada necesita revisión del administrador. Deja el juego y el emulador cerrados y conserva las copias. No tienes que aceptar el robo.",
  DONOR_VERIFIED: "Retirada verificada en tu partida.",
  DONOR_ABSENT_VERIFIED: "Tu partida ya no tenía ese Pokémon: verificado.",
  DONOR_BLOCKED_UNCERTAIN:
    "Retirada bloqueada: necesitas recuperación asistida.",
  RECIPIENT_PHYSICAL_PENDING:
    "PokeApp lo añade automáticamente con tu partida de la Liga seleccionada y el juego y el emulador cerrados. No tienes que aceptar ni confirmar nada. Llega sin objeto equipado.",
  RECIPIENT_RECOVERY_REQUIRED:
    "La entrega necesita revisión del administrador. Comprueba que tienes un hueco libre en las cajas; después deja el juego y el emulador cerrados y conserva las copias. No tienes que aceptar el robo.",
  RECIPIENT_VERIFIED: "Pokémon recibido y verificado en tu partida.",
  RECIPIENT_BLOCKED_UNCERTAIN:
    "Entrega bloqueada: necesitas recuperación asistida.",
};
function transferDisplayStatus(t) {
  return t.obligation &&
    !["COMMITTED", "CANCELLED", "RECONCILED"].includes(t.status)
    ? "COMPETITIVELY_ADJUDICATED"
    : t.status;
}
function transferActions(t) {
  if (
    t.obligation ||
    ["COMPETITIVELY_ADJUDICATED", "RECONCILED"].includes(t.status)
  )
    // The runtime owns the automatic sync; this screen never asks for consent.
    return { refresh: true };
  return {
    prepare:
      t.planned &&
      !t.claimed &&
      ["PREPARING", "WAITING_OTHER"].includes(t.status),
    apply:
      (t.side === "source" &&
        ["PENDING_SOURCE", "VERIFYING_SOURCE"].includes(t.status)) ||
      (t.side === "destination" &&
        ["PENDING_DESTINATION", "VERIFYING_BOTH"].includes(t.status)),
    cancel:
      t.side === "destination" &&
      !t.apply_started &&
      ["PREPARING", "WAITING_OTHER", "PENDING_SOURCE"].includes(t.status),
    refresh: true,
  };
}
function renderTransfers(state) {
  // Only robberies still in progress for this trainer: a side PokeApp has
  // proven, or a robbery that ended, is history (owner, 2026-11-18).
  const items = (state.cloud?.data?.transfers || []).filter((t) =>
    t.obligation
      ? !t.obligation.endsWith("_VERIFIED")
      : !["COMMITTED", "CANCELLED", "RECONCILED"].includes(t.status),
  );
  const write = state.write || {};
  const enabled = Boolean(write.transfer_application_enabled);
  text(
    "transfer-summary",
    !items.length
      ? "No hay robos en curso."
      : !enabled
        ? "Puedes consultar tus robos, pero este Launcher aún no aplica cambios: falta la certificación con Lime3DS."
        : items.some((t) =>
              /(?:RECOVERY_REQUIRED|BLOCKED_UNCERTAIN)$/.test(
                t.obligation || "",
              ),
            )
          ? "Hay un robo que necesita revisión del administrador. No tienes que aceptarlo; conserva las copias."
          : state.transfer_auto === "EMULATOR_OPEN"
            ? "Hay un robo listo para aplicarse en tu partida: cierra el juego y el emulador y PokeApp lo hará solo."
            : state.transfer_auto === "WRONG_SAVE"
              ? "Hay un robo sobre tu partida de la Liga: elígela en «Cambiar partida» y PokeApp lo aplicará solo."
              : state.transfer_auto === "APPLYING"
                ? "Aplicando el robo en tu partida…"
                : items.some((t) => t.mandatory)
                  ? "PokeApp ya ha decidido un robo sobre tu partida y lo aplica solo en cuanto el juego esté cerrado."
                  : "Los robos se aplican solos en cada partida en cuanto el juego está cerrado.",
  );
  // The hub tile says at a glance whether a robbery is under way.
  text(
    "hub-robos-state",
    items.length
      ? `${items.length === 1 ? "Hay 1 robo" : `Hay ${items.length} robos`} en curso`
      : "No hay robos en curso",
  );
  $("hub-actions")
    .querySelector('[data-open="robos"]')
    .classList.toggle("is-active", items.length > 0);
  const key = JSON.stringify([
    items,
    enabled,
    write.busy,
    write.status,
    state.selected_save,
    revision,
  ]);
  const list = $("transfer-list");
  if (list.dataset.key === key) return;
  list.dataset.key = key;
  list.replaceChildren(
    ...items.map((t) => {
      const card = document.createElement("div");
      card.className = "transfer-card";
      card.dataset.id = t.authorization_id;
      const line = (value, cls) => {
        const p = document.createElement("p");
        p.textContent = value;
        if (cls) p.className = cls;
        card.append(p);
      };
      line(
        t.side === "source"
          ? "Te van a robar un Pokémon: tu partida es la de origen."
          : "Has solicitado este robo: tu partida es la de destino.",
        "transfer-role",
      );
      const where = t.location;
      const pokemon =
        where && t.side === "source"
          ? where.party
            ? observation?.party?.[where.slot - 1]
            : observation?.boxes?.[where.box - 1]?.slots?.[where.slot - 1]
          : null;
      if (where)
        line(
          t.side === "source"
            ? `Pokémon: ${pokemon ? pokemon.nickname || `#${pokemon.species_id}` : "el indicado por PokeApp"} · ${where.party ? "Equipo" : `Caja ${where.box}`}, posición ${where.slot}.`
            : `Llegará a tu partida en la Caja ${where.box}, posición ${where.slot}.`,
        );
      line(`Partida: ${state.selected_save || "sin seleccionar"}`, "muted");
      line(
        transferProgress[transferDisplayStatus(t)] || "Estado no disponible.",
        "transfer-progress",
      );
      if (t.obligation)
        line(
          obligationText[t.obligation] || "Estado no disponible.",
          t.mandatory ? "transfer-help" : "transfer-progress",
        );
      else if (t.status === "COMPETITIVELY_ADJUDICATED")
        line(
          "La sincronización es automática: selecciona tu partida de la Liga y deja el juego y el emulador cerrados. No tienes que aceptar ni confirmar el robo.",
          "transfer-help",
        );
      if (t.apply_started && !t.obligation && t.status !== "COMMITTED")
        line(
          "Tu parte ya está aplicada en tu partida, pero el robo NO es definitivo hasta que PokeApp verifique las dos partidas.",
        );
      if (
        t.status === "BLOCKED_UNCERTAIN" ||
        write.status === "RECOVERY_REQUIRED"
      )
        line(
          "Necesitas asistencia: no abras el emulador, conserva las copias y contacta con el administrador. No restaures la partida por tu cuenta.",
          "transfer-help",
        );
      const actions = transferActions(t);
      if (enabled && (actions.prepare || actions.apply || actions.fulfil))
        line(
          "Antes de cada paso el Launcher comprueba que el emulador está cerrado; si no, no cambia nada y te lo dice.",
        );
      const labels = {
        prepare: "Preparar copia",
        apply: t.apply_started ? "Reanudar mi parte" : "Aplicar mi parte",
        fulfil: "Aplicar ahora",
        cancel: "Cancelar robo",
        refresh: "Comprobar estado",
      };
      for (const kind of ["prepare", "apply", "fulfil", "cancel", "refresh"]) {
        if (!actions[kind]) continue;
        const button = document.createElement("button");
        button.textContent = labels[kind];
        button.dataset.kind = kind;
        button.disabled = !enabled || write.busy;
        button.onclick = async () => {
          // Main says what this step does to the local file before it runs.
          const ticket =
            kind === "refresh"
              ? null
              : await confirmWith("transfer:" + kind, t.authorization_id);
          if (kind === "refresh" || ticket)
            void action(() =>
              window.launcher.transfer(kind, t.authorization_id, true, ticket),
            );
        };
        card.append(button);
      }
      return card;
    }),
  );
}

// Quick items: ONE text state per item, shared by keyboard, + and −.
const quantities = { rare_candy: "1", heart_scale: "1" };
let quickPending = false;
// One read at a time. It always ends: with the counts, with the core's reason,
// or — if the core never answers — with a message and «Volver a leer».
const quickRead = {
  pending: false,
  since: 0,
  seq: 0,
  tries: 0,
  stalled: false,
};
function requestQuick(manual = false) {
  if (quickRead.pending || !lastState?.selected_save) return;
  if (manual) quickRead.tries = 0;
  Object.assign(quickRead, {
    pending: true,
    stalled: false,
    since: Date.now(),
    seq: lastState.quick_item_seq ?? 0,
    tries: quickRead.tries + 1,
  });
  void action(() => window.launcher.quickItems()).then((result) => {
    if (result?.status !== "QUEUED") quickRead.pending = false;
    if (lastState) renderQuick(lastState);
  });
}
const objetosOpen = () =>
  $("sheet-dialog").open && $("sheet-dialog").dataset.sheet === "objetos";
function renderQuick(state) {
  const write = state.write || {};
  const view = state.quick_items;
  const enabled = Boolean(view?.application_enabled);
  const adding = (write.description || "").startsWith("Añadir");
  if (quickRead.pending && (state.quick_item_seq ?? 0) !== quickRead.seq)
    quickRead.pending = false;
  if (quickRead.pending && Date.now() - quickRead.since > 20000)
    Object.assign(quickRead, { pending: false, stalled: true });
  if (view) quickRead.tries = 0;
  // Saved in game meanwhile: the core dropped the old counts; read again.
  if (
    objetosOpen() &&
    state.selected_save &&
    !view &&
    !state.quick_item_error &&
    !quickRead.stalled &&
    quickRead.tries < 3
  )
    requestQuick();
  text(
    "quick-state",
    !state.selected_save
      ? "Elige tu partida en «Saves y Launcher»."
      : write.status === "RECOVERY_REQUIRED"
        ? "Hay una operación pendiente de comprobar en «Cambios en tu partida»."
        : write.busy || quickPending
          ? "Añadiendo… no abras el juego."
          : write.status === "AWAITING_CONFIRMATION" && adding
            ? "Hay un cambio preparado de antes en «Cambios en tu partida»."
            : quickRead.pending && !view
              ? "Leyendo las cantidades de tu partida…"
              : state.quick_item_error
                ? state.quick_item_error
                : !view
                  ? quickRead.stalled
                    ? "El Launcher no ha respondido. Pulsa «Volver a leer las cantidades»."
                    : "Pulsa «Volver a leer las cantidades»."
                  : !enabled
                    ? "Este Launcher no puede añadir objetos."
                    : state.quick_item_result
                      ? "Hecho: añadido y comprobado en tu partida."
                      : "",
  );
  for (const row of document.querySelectorAll(".quick-item")) {
    const item = row.dataset.item;
    const info = view?.items?.[item];
    const input = row.querySelector(".quick-input");
    if (document.activeElement !== input && input.value !== quantities[item])
      input.value = quantities[item];
    const parsed = PokeQuantity.parse(quantities[item], info?.addable ?? 0);
    row.querySelector(".quick-count").textContent = info
      ? `Tienes ${info.count} · máximo ${info.max}`
      : "";
    row.querySelector(".quick-error").textContent =
      info && parsed.error ? parsed.error : "";
    const blocked =
      !enabled ||
      !info ||
      write.busy ||
      quickPending ||
      ["RECOVERY_REQUIRED", "AWAITING_CONFIRMATION", "PREPARED"].includes(
        write.status,
      );
    for (const name of [".quick-minus", ".quick-plus", ".quick-input"])
      row.querySelector(name).disabled = blocked;
    row.querySelector(".quick-add").disabled = blocked || parsed.value === null;
  }
}
for (const row of document.querySelectorAll(".quick-item")) {
  const item = row.dataset.item;
  const input = row.querySelector(".quick-input");
  const max = () => lastState?.quick_items?.items?.[item]?.addable ?? 0;
  const update = (value) => {
    quantities[item] = value;
    if (input.value !== value) input.value = value;
    if (lastState) renderQuick(lastState);
  };
  input.oninput = () => update(PokeQuantity.clean(input.value));
  row.querySelector(".quick-minus").onclick = () =>
    update(PokeQuantity.step(quantities[item], -1, max()));
  row.querySelector(".quick-plus").onclick = () =>
    update(PokeQuantity.step(quantities[item], 1, max()));
  // One confirmation; the core checks the emulator and the file itself.
  row.querySelector(".quick-add").onclick = async () => {
    const parsed = PokeQuantity.parse(quantities[item], max());
    if (parsed.value === null) return update(quantities[item]);
    const target = `${item}:${parsed.value}`;
    const ticket = await confirmWith("quick-item", target);
    if (!ticket) return;
    quickPending = true;
    if (lastState) renderQuick(lastState);
    const before = lastState?.quick_item_seq ?? 0;
    try {
      const queued = await action(() =>
        window.launcher.addQuickItem(item, parsed.value, ticket),
      );
      // The core answers QUEUED; its outcome (done or the reason it was not)
      // arrives with the next completed quick step.
      for (let i = 0; queued && i < 120; i++) {
        await new Promise((resolve) => setTimeout(resolve, 500));
        if ((lastState?.quick_item_seq ?? 0) !== before) break;
      }
    } finally {
      quickPending = false;
      if (lastState) renderQuick(lastState);
    }
  };
}
$("quick-refresh").onclick = () => requestQuick(true);

// Badge rewards: an explicit review of the same automatic safe delivery.
// No species, file, claim or intent is ever supplied by this page.
const badgeEggReviewRead = { pending: false, since: 0, seq: 0 };
function requestBadgeEggReview() {
  if (badgeEggReviewRead.pending) return;
  Object.assign(badgeEggReviewRead, {
    pending: true,
    since: Date.now(),
    seq: lastState?.badge_eggs_seq ?? 0,
  });
  if (lastState) renderBadgeEggRewards(lastState);
  void action(() => window.launcher.badgeEggsReview()).then((result) => {
    if (result?.status !== "QUEUED") badgeEggReviewRead.pending = false;
    if (lastState) renderBadgeEggRewards(lastState);
  });
}
function renderBadgeEggRewards(state) {
  const view = state.badge_eggs;
  if (badgeEggReviewRead.pending && (
    (state.badge_eggs_seq ?? 0) !== badgeEggReviewRead.seq ||
    Date.now() - badgeEggReviewRead.since > 20000
  )) badgeEggReviewRead.pending = false;
  const items = Array.isArray(view?.items) ? view.items : [];
  const known = typeof view?.checked_at === "string";
  const delivered = items.filter((item) => item.status === "COMPLETED").length;
  text("badge-eggs-summary", known
    ? `${delivered} de ${items.length} huevos entregados`
    : "Revisa tus recompensas");
  text("badge-eggs-state", view?.message || (
    badgeEggReviewRead.pending ? "Comprobando tus recompensas…" :
      "Revisa tus medallas y las entregas pendientes de tu partida."
  ));
  const checked = known ? new Date(view.checked_at) : null;
  text("badge-eggs-checked", checked && Number.isFinite(checked.getTime())
    ? "Última revisión: " + checked.toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" })
    : "");
  $("badge-eggs-review").disabled = badgeEggReviewRead.pending || state.write?.busy === true;
  $("badge-eggs-dialog").dataset.status = typeof view?.status === "string" ? view.status : "CHECKING";
  const children = [2, 4, 6, 8].map((threshold) => {
    const item = items.find((entry) => entry.threshold === threshold);
    const status = ["COMPLETED", "RESERVED", "PENDING"].includes(item?.status) ? item.status : "UNKNOWN";
    const tile = document.createElement("div");
    tile.className = "badge-egg-milestone";
    tile.dataset.status = status;
    const number = document.createElement("strong");
    number.textContent = `${threshold} medallas`;
    const egg = document.createElement("span");
    egg.className = "badge-egg-mark";
    egg.setAttribute("aria-hidden", "true");
    const label = document.createElement("span");
    label.textContent = ({ COMPLETED: "Entregado", RESERVED: "En comprobación", PENDING: "Pendiente" })[status]
      || (known ? "Próximo" : "Sin comprobar");
    tile.append(egg, number, label);
    return tile;
  });
  $("badge-eggs-milestones").replaceChildren(...children);
}
$("badge-eggs-review").onclick = requestBadgeEggReview;

// «Felicidad máxima»: the party and every PC box as the core read them from
// the save, grouped by place and filterable; one confirmation per Pokémon. The
// core checks the emulator and the file itself and changes the Pokémon where
// it is (never moved).
const friendshipRead = { pending: false, since: 0, seq: 0 };
let friendshipPending = false;
const friendshipFilter = { place: "all", query: "", hideMax: false };
const fold = (value) =>
  String(value || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
const friendshipKey = (m) =>
  m.box_index == null ? "party" : `box:${m.box_index}`;
const friendshipGroup = (m) =>
  m.box_index == null ? "Equipo" : `Caja ${m.box_index + 1}`;
function friendshipMembers(view) {
  return [
    ...(view?.party || []).map((m) => ({ ...m, box_index: null })),
    ...(view?.boxes || []),
  ].filter((m) => m.eligible);
}
function requestFriendship(manual = false) {
  if (friendshipRead.pending || !lastState?.selected_save) return;
  Object.assign(friendshipRead, {
    pending: true,
    since: Date.now(),
    seq: lastState.friendship_seq ?? 0,
  });
  void action(() => window.launcher.friendship()).then((result) => {
    if (result?.status !== "QUEUED") friendshipRead.pending = false;
    if (lastState) renderFriendship(lastState);
  });
}
function renderFriendshipPlaces(members) {
  const select = $("friendship-place");
  const counts = new Map();
  for (const m of members)
    counts.set(friendshipKey(m), (counts.get(friendshipKey(m)) || 0) + 1);
  const options = [["all", `Equipo y cajas (${members.length})`]];
  if (counts.has("party"))
    options.push(["party", `Equipo (${counts.get("party")})`]);
  for (const [key, count] of counts)
    if (key !== "party")
      options.push([key, `Caja ${Number(key.slice(4)) + 1} (${count})`]);
  if (!options.some(([value]) => value === friendshipFilter.place))
    friendshipFilter.place = "all";
  const key = JSON.stringify(options);
  if (select.dataset.key !== key) {
    select.dataset.key = key;
    select.replaceChildren(
      ...options.map(([value, label]) => {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = label;
        return option;
      }),
    );
  }
  select.value = friendshipFilter.place;
}
function friendshipRow(m, blocked) {
  const species = PokeTraining.speciesName({ species: m.species });
  const row = document.createElement("div");
  row.className = "friendship-row";
  const sprite = PokeTraining.sprite({ species: m.species, form: m.form });
  const image = document.createElement("img");
  image.className = "friendship-sprite";
  image.alt = `Sprite de ${species}`;
  image.loading = "lazy";
  image.onerror = () => {
    image.style.visibility = "hidden";
  };
  if (sprite) image.src = sprite;
  const name = document.createElement("span");
  name.className = "friendship-name";
  const title = document.createElement("strong");
  title.textContent = m.nickname || species;
  const detail = document.createElement("span");
  detail.className = "muted";
  detail.textContent = `${species} · Nv. ${m.level}`;
  name.append(title, detail);
  const place = document.createElement("span");
  place.className = "friendship-place";
  place.textContent =
    m.box_index == null
      ? `Equipo · ${m.slot_index + 1}`
      : `Caja ${m.box_index + 1} · ${m.slot_index + 1}`;
  place.title =
    m.box_index == null
      ? `Equipo, posición ${m.slot_index + 1}`
      : `Caja ${m.box_index + 1}, posición ${m.slot_index + 1}`;
  const value = document.createElement("span");
  value.className = "friendship-value";
  const meter = document.createElement("meter");
  meter.min = 0;
  meter.max = 255;
  meter.low = 120;
  meter.high = 254;
  meter.optimum = 255;
  meter.value = m.friendship;
  meter.setAttribute("aria-hidden", "true");
  const amount = document.createElement("span");
  amount.textContent = `Felicidad ${m.friendship}`;
  value.append(amount, meter);
  const button = document.createElement("button");
  button.className = "quick-add";
  const full = m.friendship >= 255;
  button.textContent = full ? "Ya está al máximo" : "Subir a 255";
  button.disabled = blocked || full;
  button.setAttribute("aria-label", `${button.textContent}: ${title.textContent}, ${place.title}`);
  button.onclick = () => void raiseFriendship(m);
  row.append(image, name, place, value, button);
  return row;
}
function renderFriendship(state) {
  const write = state.write || {};
  const view = state.friendship;
  const enabled = Boolean(view?.application_enabled);
  if (
    friendshipRead.pending &&
    ((state.friendship_seq ?? 0) !== friendshipRead.seq ||
      Date.now() - friendshipRead.since > 20000)
  )
    friendshipRead.pending = false;
  text(
    "friendship-state",
    !state.selected_save
      ? "Elige tu partida en «Saves y Launcher»."
      : write.status === "RECOVERY_REQUIRED"
        ? "Hay una operación pendiente de comprobar en «Cambios en tu partida»."
        : write.busy || friendshipPending
          ? "Subiendo la felicidad… no abras el juego."
          : friendshipRead.pending && !view
            ? "Leyendo tu equipo y tus cajas…"
            : state.friendship_error
              ? state.friendship_error
              : !view
                ? "Pulsa «Volver a leer equipo y cajas»."
                : !enabled
                  ? "Subir la felicidad aún no está activado en este Launcher."
                  : state.friendship_result?.readback_verified
                    ? "Hecho: felicidad 255 comprobada en tu partida."
                    : "",
  );
  const blocked =
    !enabled ||
    write.busy ||
    friendshipPending ||
    ["RECOVERY_REQUIRED", "AWAITING_CONFIRMATION", "PREPARED"].includes(
      write.status,
    );
  const members = friendshipMembers(view);
  renderFriendshipPlaces(members);
  const query = fold(friendshipFilter.query.trim());
  const rows = members.filter(
    (m) =>
      (friendshipFilter.place === "all" ||
        friendshipKey(m) === friendshipFilter.place) &&
      !(friendshipFilter.hideMax && m.friendship >= 255) &&
      (!query ||
        fold(m.nickname).includes(query) ||
        fold(PokeTraining.speciesName({ species: m.species })).includes(query)),
  );
  text(
    "friendship-count",
    !view
      ? ""
      : rows.length === members.length
        ? `${members.length} Pokémon en tu equipo y tus cajas.`
        : `Mostrando ${rows.length} de ${members.length} Pokémon.`,
  );
  const list = $("friendship-party");
  const key = JSON.stringify([rows, blocked]);
  if (list.dataset.key === key) return;
  list.dataset.key = key;
  const children = [];
  let group = null;
  for (const m of rows) {
    if (friendshipGroup(m) !== group) {
      group = friendshipGroup(m);
      const heading = document.createElement("h3");
      heading.className = "friendship-group";
      const count = rows.filter((r) => friendshipGroup(r) === group).length;
      const label = document.createElement("span");
      label.textContent = group;
      const muted = document.createElement("span");
      muted.className = "muted";
      muted.textContent = `· ${count} Pokémon`;
      heading.append(label, muted);
      children.push(heading);
    }
    children.push(friendshipRow(m, blocked));
  }
  if (view && !rows.length) {
    const empty = document.createElement("p");
    empty.className = "empty-note";
    empty.textContent = members.length
      ? "Ningún Pokémon coincide con la búsqueda."
      : "No hay Pokémon en tu equipo ni en tus cajas.";
    children.push(empty);
  }
  list.replaceChildren(...children);
}
function onFriendshipFilter() {
  friendshipFilter.place = $("friendship-place").value;
  friendshipFilter.query = $("friendship-search").value;
  friendshipFilter.hideMax = $("friendship-hide-max").checked;
  if (lastState) renderFriendship(lastState);
}
$("friendship-place").onchange = onFriendshipFilter;
$("friendship-search").oninput = onFriendshipFilter;
$("friendship-hide-max").onchange = onFriendshipFilter;
async function raiseFriendship(member) {
  const boxed = member.box_index != null;
  // The exact place and that Pokémon's exact bytes: anything else is refused.
  const ticket = await confirmWith(
    "friendship",
    boxed
      ? `box:${member.box_index}:${member.slot_index}:${member.pokemon_sha256}`
      : `party:${member.slot_index}:${member.pokemon_sha256}`,
  );
  if (!ticket) return;
  friendshipPending = true;
  if (lastState) renderFriendship(lastState);
  const before = lastState?.friendship_seq ?? 0;
  try {
    const queued = await action(() =>
      window.launcher.applyFriendship(
        boxed ? "box" : "party",
        boxed ? member.box_index : null,
        member.slot_index,
        member.pokemon_sha256,
        ticket,
      ),
    );
    // QUEUED: the outcome (verified or the reason it was not) arrives with
    // the next completed friendship step.
    for (let i = 0; queued && i < 120; i++) {
      await new Promise((resolve) => setTimeout(resolve, 500));
      if ((lastState?.friendship_seq ?? 0) !== before) break;
    }
  } finally {
    friendshipPending = false;
    if (lastState) renderFriendship(lastState);
  }
}
$("friendship-refresh").onclick = () => requestFriendship(true);

// «Revivir Pokémon»: the dead box as the core read it from the save, one
// confirmation per Pokémon; the result is only announced once verified.
const reviveRead = { pending: false, since: 0, seq: 0 };
let revivePending = false;
function requestRevive() {
  if (reviveRead.pending || !lastState?.selected_save) return;
  Object.assign(reviveRead, {
    pending: true,
    since: Date.now(),
    seq: lastState.revive_seq ?? 0,
  });
  void action(() => window.launcher.revive()).then((result) => {
    if (result?.status !== "QUEUED") reviveRead.pending = false;
    if (lastState) renderRevive(lastState);
  });
}
function reviveMessage(state, view) {
  const write = state.write || {};
  if (!state.selected_save) return "Elige tu partida en «Saves y Launcher».";
  if (write.busy || revivePending)
    return "Reviviendo y verificando… no abras el juego (puede tardar hasta dos minutos).";
  if (reviveRead.pending && !view) return "Leyendo tu Caja de Muertos…";
  if (state.revive_error) return state.revive_error;
  if (state.revive_result?.completed) return state.revive_result.message;
  if (!view) return "Pulsa «Volver a leer».";
  if (!view.application_enabled)
    return "Este Launcher no puede aplicar Revivir. Actualízalo.";
  if (!view.official_save)
    return "Tu partida de la Liga todavía no está disponible. Sincronízala con el Launcher.";
  if (!view.voucher_count) return "No tienes comodines Revivir disponibles.";
  if (!view.candidates.length)
    return `No hay Pokémon muertos válidos en la Caja ${view.dead_box_number}.`;
  if (!view.in_sync)
    return "Tu partida tiene cambios sin sincronizar. Espera a que se sincronice y vuelve a leer.";
  if (!view.free_slot)
    return "No tienes ningún hueco libre en tus cajas. Libera uno y vuelve a leer.";
  return `Comodines disponibles: ${view.voucher_count}.`;
}
function renderRevive(state) {
  const write = state.write || {};
  const view = state.revive;
  if (
    reviveRead.pending &&
    ((state.revive_seq ?? 0) !== reviveRead.seq ||
      Date.now() - reviveRead.since > 20000)
  )
    reviveRead.pending = false;
  text("revive-state", reviveMessage(state, view));
  const blocked =
    !view?.application_enabled ||
    !view?.in_sync ||
    !view?.free_slot ||
    !view?.purchases?.length ||
    write.busy ||
    revivePending ||
    ["RECOVERY_REQUIRED", "AWAITING_CONFIRMATION", "PREPARED"].includes(
      write.status,
    );
  const list = $("revive-list");
  const rows = view?.candidates || [];
  const key = JSON.stringify([rows, blocked]);
  if (list.dataset.key === key) return;
  list.dataset.key = key;
  list.replaceChildren(
    ...rows.map((m) => {
      const species = PokeTraining.speciesName({ species: m.species });
      const row = document.createElement("div");
      row.className = "revive-card";
      const sprite = PokeTraining.sprite({ species: m.species, form: m.form });
      const image = document.createElement("img");
      image.className = "training-sprite";
      image.alt = `Sprite de ${species}`;
      image.onerror = () => {
        image.style.visibility = "hidden";
      };
      if (sprite) image.src = sprite;
      const name = document.createElement("strong");
      name.className = "revive-name";
      name.textContent =
        m.nickname && m.nickname !== species ? m.nickname : species;
      const info = document.createElement("span");
      info.className = "muted";
      info.textContent = `${species} · Nv. ${m.level}`;
      const place = document.createElement("span");
      place.className = "friendship-place";
      place.textContent = `Caja ${view.dead_box_number} · ${m.slot_number}`;
      const button = document.createElement("button");
      button.className = "primary";
      button.textContent = "Revivir";
      button.disabled = blocked;
      button.setAttribute("aria-label", `Revivir a ${name.textContent}`);
      button.onclick = () => void revivePokemon(m);
      row.append(image, name, info, place, button);
      return row;
    }),
  );
}
async function revivePokemon(member) {
  const purchase = lastState?.revive?.purchases?.[0];
  if (!purchase) return;
  const target = `${purchase}:${member.pokemon_entity_id}`;
  const ticket = await confirmWith("revive", target);
  if (!ticket) return;
  revivePending = true;
  if (lastState) renderRevive(lastState);
  const before = lastState?.revive_seq ?? 0;
  try {
    const queued = await action(() =>
      window.launcher.applyRevive(purchase, member.pokemon_entity_id, ticket),
    );
    // QUEUED: the outcome arrives with the next completed step (the wait for
    // the server's verification can take up to about three minutes).
    for (let i = 0; queued && i < 400; i++) {
      await new Promise((resolve) => setTimeout(resolve, 500));
      if ((lastState?.revive_seq ?? 0) !== before) break;
    }
  } finally {
    revivePending = false;
    if (lastState) renderRevive(lastState);
  }
}
$("revive-refresh").onclick = () => requestRevive();

// 072: paid Shop objects into the bag of the league save. The list is
// PokeApp's; one confirmation per object; the core reserves the purchase,
// writes, re-reads and only then spends it (never twice).
const shopRead = { pending: false, since: 0, seq: 0 };
let shopPending = false;
const shopChoice = {}; // purchase_id -> chosen object of a family
function requestDeliveries() {
  if (shopRead.pending || !lastState?.principal) return;
  Object.assign(shopRead, {
    pending: true,
    since: Date.now(),
    seq: lastState.delivery_seq ?? 0,
  });
  void action(() => window.launcher.deliveries()).then((result) => {
    if (result?.status !== "QUEUED") shopRead.pending = false;
    if (lastState) renderShop(lastState);
  });
}
function renderShop(state) {
  const write = state.write || {};
  const view = state.deliveries;
  if (shopRead.pending && (state.delivery_seq ?? 0) !== shopRead.seq)
    shopRead.pending = false;
  if (shopRead.pending && Date.now() - shopRead.since > 20000)
    shopRead.pending = false;
  const items = view?.items || [];
  text(
    "shop-state",
    !state.principal
      ? "Inicia sesión para ver tus compras."
      : !state.selected_save
        ? "Elige tu partida en «Saves y Launcher»."
        : shopPending || write.busy
          ? "Entregando… no abras el juego."
          : shopRead.pending && !view
            ? "Comprobando tus compras…"
            : state.delivery_error
              ? state.delivery_error
              : !view
                ? "Pulsa «Volver a comprobar»."
                : !items.length
                  ? "No tienes objetos de la Tienda pendientes de entregar."
                  : "Cada compra se entrega una sola vez, en la bolsa de tu partida de la Liga.",
  );
  const blocked =
    shopPending ||
    write.busy ||
    !view?.application_enabled ||
    ["RECOVERY_REQUIRED", "AWAITING_CONFIRMATION", "PREPARED"].includes(
      write.status,
    );
  const list = $("shop-list");
  const key = JSON.stringify([items, blocked]);
  if (list.dataset.key === key) return;
  list.dataset.key = key;
  list.replaceChildren(...items.map((entry) => shopRow(entry, blocked)));
}
function shopRow(entry, blocked) {
  const row = document.createElement("div");
  row.className = "shop-item";
  const name = document.createElement("span");
  name.className = "quick-name";
  name.textContent = entry.name;
  const note = document.createElement("span");
  note.className = "quick-count muted";
  row.append(name);
  const usable = entry.options.filter((o) => o.compatible !== false);
  if (entry.state !== "READY" || !usable.length) {
    note.textContent =
      entry.state === "ELSEWHERE"
        ? "Se está entregando en otro equipo: termina allí."
        : entry.state === "RECOVERING"
          ? "Comprobando una entrega anterior…"
          : "No existe en el juego de esta partida. Pide la devolución al administrador.";
    row.append(note);
    return row;
  }
  let chosen = shopChoice[entry.purchase_id];
  if (!usable.some((o) => o.code === chosen)) chosen = usable[0].code;
  if (usable.length > 1) {
    const select = document.createElement("select");
    select.setAttribute("aria-label", `Objeto de ${entry.name}`);
    for (const option of usable) {
      const choice = document.createElement("option");
      choice.value = option.code;
      choice.textContent = option.name;
      choice.selected = option.code === chosen;
      select.append(choice);
    }
    select.disabled = blocked;
    select.onchange = () => {
      shopChoice[entry.purchase_id] = select.value;
    };
    row.append(select);
  } else if (usable[0].name !== entry.name) {
    // Keep an explicit in-game name for historical purchases with old labels.
    note.textContent = usable[0].name;
    row.append(note);
  }
  const add = document.createElement("button");
  add.className = "quick-add";
  add.textContent = "Añadir a la bolsa";
  add.disabled = blocked;
  add.onclick = () => deliver(entry, shopChoice[entry.purchase_id] || chosen);
  row.append(add);
  return row;
}
async function deliver(entry, item) {
  const ticket = await confirmWith("delivery", `${entry.purchase_id}:${item}`);
  if (!ticket) return;
  shopPending = true;
  if (lastState) renderShop(lastState);
  const before = lastState?.delivery_seq ?? 0;
  try {
    const queued = await action(() =>
      window.launcher.addDelivery(entry.purchase_id, item, ticket),
    );
    // QUEUED: the outcome arrives with the next finished delivery step.
    for (let i = 0; queued && i < 240; i++) {
      await new Promise((resolve) => setTimeout(resolve, 500));
      if ((lastState?.delivery_seq ?? 0) !== before) break;
    }
  } finally {
    shopPending = false;
    if (lastState) renderShop(lastState);
  }
}
$("shop-refresh").onclick = () => requestDeliveries();

// Virtual Mints and Caps: selection and preview are local UI only. Main issues
// a single-use ticket for the final summary; only Confirmar sends training_apply.
let trainingWizard = null;
let trainingGeneration = 0;
let trainingApplying = false;
const trainingRead = { pending: false, seq: 0, since: 0 };
function clearTraining() {
  trainingGeneration += 1;
  trainingWizard = null;
}
function openTraining(code) {
  clearTraining();
  trainingWizard = {
    step: "items",
    code,
    purchase: null,
    target: null,
    change: null,
    ticket: null,
    offer: null,
    error: null,
    preparing: false,
    account: lastState?.principal?.trainer_id,
    save: lastState?.selected_save,
  };
  requestTraining();
}
function requestTraining() {
  if (trainingRead.pending || !lastState?.principal) return;
  Object.assign(trainingRead, {
    pending: true,
    seq: lastState.training_seq ?? 0,
    since: Date.now(),
  });
  void action(() => window.launcher.trainingList()).then((result) => {
    if (result?.status !== "QUEUED") trainingRead.pending = false;
    if (lastState) renderTraining(lastState);
  });
}
function trainingElement(tag, label, className) {
  const element = document.createElement(tag);
  if (label !== undefined) element.textContent = label;
  if (className) element.className = className;
  return element;
}
function trainingPokemon(target) {
  const p = target.pokemon;
  const card = trainingElement("div", undefined, "training-pokemon");
  const sprite = PokeTraining.sprite(p);
  if (sprite) {
    const image = document.createElement("img");
    image.className = "training-sprite";
    image.alt = `Sprite de ${PokeTraining.speciesName(p)}`;
    image.src = sprite;
    image.onerror = () => {
      image.hidden = true;
    };
    card.append(image);
  }
  const body = trainingElement("span");
  body.append(
    trainingElement("strong", PokeTraining.name(p)),
    trainingElement("span", `${PokeTraining.speciesName(p)} · Nv. ${p.level}`),
    trainingElement(
      "span",
      `Naturaleza actual: ${PokeTraining.natureName(p.nature_id)}`,
    ),
  );
  const location =
    typeof target.location === "string"
      ? target.location
      : target.source === "party"
        ? `Equipo · posición ${target.slot_number}`
        : target.box_number
          ? `Caja ${target.box_number} · posición ${target.slot_number}`
          : "Partida vinculada";
  body.append(trainingElement("span", location, "muted"));
  card.append(body);
  return card;
}
function trainingChoice(label, detail, select, disabled = false) {
  const button = trainingElement("button", undefined, "training-option");
  button.type = "button";
  button.append(
    trainingElement("strong", label),
    trainingElement("span", detail, "muted"),
  );
  button.disabled = disabled || trainingApplying;
  button.onclick = select;
  return button;
}
// 2026-11-18: Mints as a 5 × 5 table. Rows: the stat that goes up (+10 %);
// columns: the one that goes down (−10 %); the diagonal is neutral. PKHeX
// nature n raises stat floor(n / 5) and lowers stat n % 5 (Atk, Def, Spe,
// SpA, SpD), so row r, column c is nature r * 5 + c.
const natureShort = ["Atq", "Def", "Vel", "AtEsp", "DefEsp"];
function natureEffect(id) {
  const up = Math.floor(id / 5),
    down = id % 5;
  const effect = trainingElement("span", undefined, "nature-effect");
  if (up === down)
    effect.append(trainingElement("span", "Neutra", "nature-neutral"));
  else
    effect.append(
      trainingElement("span", `+${natureShort[up]}`, "nature-up"),
      trainingElement("span", `−${natureShort[down]}`, "nature-down"),
    );
  return effect;
}
function natureTable(current, locked) {
  const table = trainingElement("div", undefined, "nature-table");
  table.setAttribute("role", "group");
  table.setAttribute("aria-label", "Naturalezas: fila sube, columna baja");
  table.append(trainingElement("span", "Sube ↓ · Baja →", "nature-corner"));
  for (const label of natureShort)
    table.append(trainingElement("span", `−${label}`, "nature-head nature-down"));
  for (let up = 0; up < 5; up++) {
    table.append(
      trainingElement("span", `+${natureShort[up]}`, "nature-head nature-up"),
    );
    for (let down = 0; down < 5; down++) {
      const nature = PokeTraining.natures[up * 5 + down];
      const cell = trainingElement("button", undefined, "training-nature");
      cell.type = "button";
      cell.dataset.neutral = String(up === down);
      cell.title = `${nature.name}: ${nature.modifier}`;
      cell.append(trainingElement("strong", nature.name), natureEffect(nature.id));
      if (nature.id === current) {
        cell.dataset.current = "true";
        cell.append(trainingElement("span", "Actual", "nature-current"));
      }
      cell.disabled = locked || nature.id === current;
      cell.onclick = () =>
        void previewTraining({ kind: "nature", nature_id: nature.id });
      table.append(cell);
    }
  }
  return table;
}
function natureChip(id, label) {
  const chip = trainingElement("div", undefined, "nature-chip");
  chip.append(
    trainingElement("small", label),
    trainingElement("strong", PokeTraining.natureName(id)),
    natureEffect(id),
  );
  return chip;
}
function ivBar(value) {
  const bar = trainingElement("span", undefined, "iv-bar");
  bar.setAttribute("aria-hidden", "true");
  const fill = trainingElement("span", undefined, "iv-fill");
  fill.style.width = `${Math.round(((Number(value) || 0) / 31) * 100)}%`;
  bar.append(fill);
  return bar;
}
function trainingArgs() {
  const w = trainingWizard;
  return PokeTraining.input({
    purchase_id: w.purchase.purchase_id,
    pokemon_entity_id: w.target.pokemon_entity_id,
    source_sha256: w.target.source_sha256,
    change: w.change,
  });
}
function selectTrainingItem(item) {
  Object.assign(trainingWizard, {
    purchase: item,
    step: "pokemon",
    code: null,
    target: null,
    change: null,
    offer: null,
    ticket: null,
    error: null,
  });
  renderTraining(lastState);
}
async function previewTraining(change) {
  const w = trainingWizard;
  Object.assign(w, {
    change,
    step: "confirm",
    preparing: true,
    ticket: null,
    offer: null,
    error: null,
  });
  const generation = ++trainingGeneration;
  renderTraining(lastState);
  const offer = await action(() =>
    window.launcher.confirmBegin("training", PokeTraining.key(trainingArgs())),
  );
  if (generation !== trainingGeneration || trainingWizard !== w) return;
  w.preparing = false;
  if (offer?.ticket) {
    w.ticket = offer.ticket;
    w.offer = offer;
  } else
    w.error =
      "La selección ya no se puede confirmar. Vuelve atrás o comprueba la lista.";
  renderTraining(lastState);
}
function trainingIvTable(target, change) {
  const table = trainingElement("table", undefined, "training-ivs");
  table.setAttribute("aria-label", "IV actuales y resultado");
  const heading = trainingElement("tr");
  for (const label of ["Estadística", "IV actual", "Resultado"])
    heading.append(trainingElement("th", label));
  const head = trainingElement("thead");
  head.append(heading);
  table.append(head);
  const body = trainingElement("tbody");
  const ivs = PokeTraining.values(target.pokemon);
  for (const [stat, label] of PokeTraining.stats) {
    const row = trainingElement("tr");
    for (const value of [
      label,
      ivs[stat],
      change?.kind === "ivs" || change?.stat === stat ? 31 : ivs[stat],
    ])
      row.append(trainingElement("td", String(value)));
    body.append(row);
  }
  table.append(body);
  return table;
}
function renderTraining(state) {
  const w = trainingWizard;
  if (!w || !$("training-dialog").open) return;
  if (
    trainingRead.pending &&
    ((state.training_seq ?? 0) !== trainingRead.seq ||
      Date.now() - trainingRead.since > 25000)
  )
    trainingRead.pending = false;
  if (
    w.account !== state.principal?.trainer_id ||
    w.save !== state.selected_save
  ) {
    clearTraining();
    trainingWizard = {
      ...w,
      step: "items",
      purchase: null,
      target: null,
      change: null,
      ticket: null,
      offer: null,
      preparing: false,
      code: null,
      account: state.principal?.trainer_id,
      save: state.selected_save,
      error: "La cuenta o la partida ha cambiado. Vuelve a comprobar la lista.",
    };
    return renderTraining(state);
  }
  const view = state.training;
  const items = (view?.items || []).filter(
    (item) =>
      PokeTraining.effects[item.item_code] &&
      (!item.state || item.state === "READY"),
  );
  if (w.code && items.some((item) => item.item_code === w.code)) {
    const selected = items.find((item) => item.item_code === w.code);
    Object.assign(w, { code: null, purchase: selected, step: "pokemon" });
  }
  const busy = trainingApplying || state.write?.busy;
  const locked =
    busy ||
    !state.principal ||
    !state.selected_save ||
    trainingRead.pending ||
    !view?.application_enabled ||
    ["RECOVERY_REQUIRED", "AWAITING_CONFIRMATION", "PREPARED"].includes(
      state.write?.status,
    );
  const issue =
    w.error ||
    state.training_error ||
    (!state.principal
      ? "Inicia sesión para usar tus compras."
      : !state.selected_save
        ? "Selecciona tu partida vinculada en Saves y Launcher."
        : !view && !trainingRead.pending
          ? "No se pudo leer la lista. Pulsa «Volver a comprobar»."
          : null);
  text("training-error", issue || "");
  $("training-error").hidden = !issue;
  text(
    "training-title",
    w.purchase ? `Usar ${w.purchase.name}` : "Entrenamiento Pokémon",
  );
  text(
    "training-step",
    trainingApplying
      ? "Aplicando y comprobando… no abras el emulador."
      : trainingRead.pending && !view
        ? "Leyendo compras y Pokémon de tu partida vinculada…"
        : w.step === "items"
          ? "Elige un consumible virtual de tu inventario."
          : w.step === "pokemon"
            ? "1 · Elige un Pokémon"
            : w.step === "nature"
              ? "2 · Elige la nueva naturaleza"
              : w.step === "iv"
                ? "2 · Elige un IV para maximizar"
                : "Confirma el cambio antes de modificar tu partida",
  );
  const body = $("training-body");
  body.replaceChildren();
  if (w.step === "items") {
    const options = trainingElement("div", undefined, "training-options");
    for (const item of items)
      options.append(
        trainingChoice(
          item.name,
          "Consumible virtual · no va a la bolsa",
          () => selectTrainingItem(item),
          locked,
        ),
      );
    body.append(options);
    const pending = (view?.items || []).filter(
      (item) => item.state && item.state !== "READY",
    );
    for (const item of pending) {
      const note = trainingElement("div", undefined, "training-pokemon");
      note.append(
        trainingElement("strong", item.name),
        trainingElement(
          "span",
          item.state === "ELSEWHERE"
            ? "Aplicación iniciada en otro equipo: termínala allí."
            : "Comprobando una aplicación anterior. La compra sigue reservada.",
          "muted",
        ),
      );
      body.append(note);
    }
    if (view && !items.length && !pending.length)
      body.append(
        trainingElement(
          "p",
          "No tienes Mentas o Chapas disponibles para usar.",
          "empty-note",
        ),
      );
  } else if (w.step === "pokemon") {
    const targets = view?.targets || [];
    const grid = trainingElement("div", undefined, "training-grid");
    body.append(grid);
    for (const target of targets) {
      const effect =
        w.purchase.effect || PokeTraining.effects[w.purchase.item_code];
      const maxed =
        effect !== "nature" &&
        PokeTraining.stats.every(
          ([stat]) => PokeTraining.values(target.pokemon)[stat] === 31,
        );
      const choose = trainingElement("button", undefined, "training-pick");
      choose.type = "button";
      choose.append(trainingPokemon(target));
      choose.disabled = locked || maxed || target.eligible === false;
      if (maxed)
        choose.append(
          trainingElement("span", "Los seis IV ya están al máximo", "muted"),
        );
      choose.onclick = () => {
        Object.assign(w, { target, error: null, ticket: null, offer: null });
        if (effect === "ivs") void previewTraining({ kind: "ivs" });
        else {
          w.step = effect === "nature" ? "nature" : "iv";
          renderTraining(lastState);
        }
      };
      grid.append(choose);
    }
    if (!targets.length)
      body.append(
        trainingElement(
          "p",
          "No hay Pokémon elegibles en la partida vinculada. Comprueba la sincronización y las restricciones de la Liga.",
          "empty-note",
        ),
      );
  } else {
    body.append(trainingPokemon(w.target));
    if (w.step === "nature") {
      body.append(
        trainingElement(
          "p",
          "Verde: la estadística sube un 10 %. Rojo: baja un 10 %. En la diagonal, naturalezas neutras.",
          "muted nature-legend",
        ),
        natureTable(w.target.pokemon.nature_id, locked),
      );
    } else if (w.step === "iv") {
      const options = trainingElement(
        "div",
        undefined,
        "training-options iv-options",
      );
      const ivs = PokeTraining.values(w.target.pokemon);
      for (const [stat, label] of PokeTraining.stats) {
        const option = trainingChoice(
          label,
          `${ivs[stat]}${ivs[stat] === 31 ? " · Ya está al máximo" : " → 31"}`,
          () => void previewTraining({ kind: "iv", stat }),
          locked || !Number.isInteger(ivs[stat]) || ivs[stat] >= 31,
        );
        option.append(ivBar(ivs[stat]));
        options.append(option);
      }
      body.append(options);
    } else {
      if (w.change.kind === "nature") {
        const diff = trainingElement("div", undefined, "nature-diff");
        diff.append(
          natureChip(w.target.pokemon.nature_id, "Ahora"),
          trainingElement("span", "→", "nature-arrow"),
          natureChip(w.change.nature_id, "Después"),
        );
        body.append(diff);
      } else body.append(trainingIvTable(w.target, w.change));
      if (w.offer) {
        body.append(
          trainingElement("p", w.offer.message, "lead training-confirmation"),
          trainingElement("p", w.offer.detail, "muted training-confirmation"),
        );
      } else if (w.preparing)
        body.append(trainingElement("p", "Comprobando la selección…", "muted"));
    }
  }
  $("training-refresh").hidden = w.step !== "items" && w.step !== "pokemon";
  $("training-refresh").disabled = busy || trainingRead.pending;
  $("training-back").hidden = w.step === "items";
  $("training-back").disabled = busy;
  $("training-cancel").disabled = trainingApplying;
  $("training-confirm").hidden = w.step !== "confirm";
  $("training-confirm").disabled = locked || w.preparing || !w.ticket;
}
$("training-back").onclick = () => {
  if (!trainingWizard || trainingApplying) return;
  trainingGeneration += 1;
  const w = trainingWizard;
  w.step =
    w.step === "pokemon"
      ? "items"
      : w.step === "confirm"
        ? w.change.kind === "ivs"
          ? "pokemon"
          : w.change.kind === "nature"
            ? "nature"
            : "iv"
        : "pokemon";
  Object.assign(w, {
    ticket: null,
    offer: null,
    error: null,
    preparing: false,
    code: null,
  });
  renderTraining(lastState);
};
$("training-cancel").onclick = () => shut($("training-dialog"));
$("training-refresh").onclick = () => {
  if (!trainingWizard) return;
  Object.assign(trainingWizard, {
    step: "items",
    target: null,
    change: null,
    ticket: null,
    offer: null,
    error: null,
    code: null,
  });
  requestTraining();
  renderTraining(lastState);
};
$("training-confirm").onclick = async () => {
  const w = trainingWizard;
  if (!w?.ticket || trainingApplying) return;
  const args = trainingArgs(),
    ticket = w.ticket;
  w.ticket = null;
  trainingApplying = true;
  const before = lastState?.training_seq ?? 0;
  renderTraining(lastState);
  try {
    const queued = await action(() =>
      window.launcher.trainingApply(args, ticket),
    );
    for (let i = 0; queued && i < 240; i++) {
      if ((lastState?.training_seq ?? 0) !== before) break;
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
    if (trainingWizard === w) {
      Object.assign(w, {
        step: "items",
        target: null,
        change: null,
        ticket: null,
        offer: null,
        error:
          lastState?.training_error ||
          (queued
            ? null
            : "No se pudo confirmar. Vuelve a comprobar la lista."),
      });
    }
  } finally {
    trainingApplying = false;
    if (lastState) renderTraining(lastState);
  }
};

function renderEmulator(state) {
  text(
    "emulator-state",
    `Emulador principal: ${state.emulator?.primary_candidate || "Lime3DS"} · compatibilidad pendiente de certificar. Cierra siempre el juego y el emulador antes de un cambio.`,
  );
  const list = $("discovered-saves");
  const found = state.emulator_saves || [];
  const key = JSON.stringify([found, state.selected_save]);
  if (list.dataset.key === key) return;
  list.dataset.key = key;
  list.replaceChildren(
    ...found.map((save) => {
      const button = document.createElement("button");
      const current = save.path === state.selected_save;
      button.textContent = `${current ? "Activa · " : "Usar "}Pokémon ${gameNames[save.game] || "partida"} · ${save.emulator}`;
      button.dataset.current = String(current);
      button.disabled = current;
      button.onclick = () =>
        action(() => window.launcher.selectDiscovered(save.path));
      return button;
    }),
  );
}
$("discover-saves").onclick = () => action(discover);

// Updates. Main checks the signed feed at start and on «Buscar actualizaciones»;
// a newer version opens this popup by itself once (never again after «Más
// tarde» for that version). «Actualizar» downloads, verifies, installs and
// restarts; nothing is forced and nothing is shown done before it is.
const megabytes = (bytes) =>
  `${(bytes / 1024 / 1024).toLocaleString("es-ES", { maximumFractionDigits: 1 })} MB`;
const updateBusy = ["DOWNLOADING", "VERIFYING", "WAITING", "INSTALLING"];
const blockerText = {
  WRITE_IN_PROGRESS: "un cambio en tu partida",
  WRITE_PENDING: "un cambio pendiente de confirmar",
  RECOVERY_PENDING: "una recuperación pendiente",
  SYNC_IN_PROGRESS: "la sincronización",
  TRANSFER_IN_PROGRESS: "una entrega de robo",
  STATE_UNAVAILABLE: "el núcleo del Launcher",
};
const updateErrors = {
  SIGNATURE_INVALID:
    "La actualización no supera la verificación de firma. No se instalará.",
  SIGNATURE_MISSING: "La actualización no viene firmada. No se instalará.",
  INTEGRITY_FAILED:
    "El archivo descargado no coincide con el firmado. Se ha descartado.",
  DOWNLOAD_INTERRUPTED:
    "Se perdió la conexión durante la descarga. Puedes reintentarlo.",
  DOWNLOAD_FAILED: "No se pudo descargar ahora mismo. Puedes reintentarlo.",
  DOWNGRADE_REJECTED: "Se ha ignorado una versión anterior a la tuya.",
  INCOMPATIBLE_VERSION:
    "Esta versión no se instala sobre la tuya: descárgala desde la web de PokeApp.",
  CHANNEL_MISMATCH: "La versión ofrecida es de otro canal. Se ha ignorado.",
  INSECURE_URL: "La descarga no usa una conexión segura. Se ha ignorado.",
  MANIFEST_INVALID:
    "La información de la versión no es válida. Se ha ignorado.",
  UPDATE_CHECK_FAILED:
    "No se pudo comprobar ahora mismo. Tu Launcher sigue funcionando.",
  INSTALLER_BLOCKED:
    "Windows o el antivirus no han dejado abrir el instalador. Descárgalo desde la web de PokeApp («Descargar Launcher») y ábrelo tú; tu sesión, tu partida y tus copias se conservan.",
};
// After an install that did not finish on this PC, the installer opens with
// its window (main.cjs): the trainer sees its progress and any warning.
const assistedText = {
  INSTALL_INCOMPLETE:
    "La actualización anterior no terminó de instalarse en este equipo. «Instalar con asistente» abre el instalador de Windows para que veas su progreso y cualquier aviso; al terminar, abre PokeApp Launcher. Si tampoco termina, descárgalo desde la web de PokeApp («Descargar Launcher»).",
  INSTALLER_BLOCKED: updateErrors.INSTALLER_BLOCKED,
};
let updateAutoShown = new Set(),
  updateWatch = null;
async function renderUpdate() {
  const u = await window.launcher.updateState().catch(() => null);
  if (!u) return;
  lastUpdate = u;
  const version = `v${u.current}${u.channel === "private" ? " · canal privado" : ""}`;
  text("launcher-version", version);
  text("launcher-version-detail", version);
  const dialogOpen = $("update-dialog").open;
  // Discreet strip: an offer not postponed, or an update running unseen.
  const offer = ["AVAILABLE", "READY"].includes(u.status) && u.prompt;
  const running = updateBusy.includes(u.status);
  $("update-banner").hidden = dialogOpen || !(offer || running);
  text(
    "update-text",
    running
      ? `Actualizando PokeApp Launcher ${u.version}…${u.progress ? ` ${percent(u.progress)} %` : ""}`
      : offer
        ? u.assisted
          ? `La actualización ${u.version} de PokeApp Launcher no terminó de instalarse.`
          : `Nueva versión ${u.version} de PokeApp Launcher.`
        : "",
  );
  $("update-open").hidden = $("update-banner").hidden;
  if (dialogOpen) fillUpdateDialog(u);
  // Once per version, over the web only: never over another dialog, the hub
  // in use or the offline tools.
  if (
    offer &&
    !updateAutoShown.has(u.version) &&
    !anyOpen() &&
    document.body.dataset.mode === "strip"
  ) {
    updateAutoShown.add(u.version);
    present("update", { check: false });
  }
  reportStrip();
}
const percent = ({ received, total }) =>
  total ? Math.floor((received / total) * 100) : 0;
function fillUpdateDialog(u) {
  const busy = updateBusy.includes(u.status);
  const versions = u.version
    ? `Versión ${u.version} · tienes ${u.current}`
    : `PokeApp Launcher ${u.current}`;
  const message = {
    CHECKING: "Buscando actualizaciones…",
    IDLE: "Buscando actualizaciones…",
    UP_TO_DATE: "Estás utilizando la última versión.",
    AVAILABLE: "Hay una versión nueva de PokeApp Launcher.",
    READY: u.deferred
      ? `Lista para instalar. Esperando a que termine ${blockerText[u.deferred] || "una operación en curso"}.`
      : u.assisted
        ? assistedText[u.failure] || assistedText.INSTALL_INCOMPLETE
        : "La nueva versión está descargada y verificada.",
    DOWNLOADING: `Descargando la versión ${u.version}…`,
    VERIFYING: "Verificando la firma y la integridad…",
    WAITING: `Esperando a que termine ${blockerText[u.deferred] || "una operación en curso"}…`,
    INSTALLING: u.assisted
      ? "Se abre el instalador de Windows. Sigue sus pasos y, al terminar, abre PokeApp Launcher. Tu sesión, tu partida y tus copias se conservan."
      : "Instalando. Tarda uno o dos minutos y PokeApp Launcher se abrirá solo: no lo abras mientras tanto. Tu sesión, tu partida y tus copias se conservan.",
    ERROR:
      updateErrors[u.reason] ||
      "No se pudo completar la actualización. Tu Launcher sigue funcionando.",
    DISABLED:
      "Este Launcher no tiene activado un canal de actualizaciones automáticas. Cuando haya una versión nueva, descárgala desde la web de PokeApp («Descargar Launcher»).",
  }[u.status];
  $("update-hero").dataset.tone =
    u.status === "ERROR"
      ? "error"
      : ["AVAILABLE", "READY"].includes(u.status) || busy
        ? "new"
        : "idle";
  $("update-hero").querySelector(".update-badge").textContent =
    u.status === "ERROR"
      ? "!"
      : u.status === "UP_TO_DATE"
        ? "✓"
        : ["CHECKING", "IDLE"].includes(u.status)
          ? "↻"
          : "↑";
  text(
    "update-title",
    u.version && u.status !== "UP_TO_DATE"
      ? "Actualización disponible"
      : "Actualizaciones",
  );
  text("update-message", message || "Estado de actualización no disponible.");
  text("update-versions", versions);
  // Novedades: one line per change, as signed in the manifest.
  const notes =
    ["AVAILABLE", "READY"].includes(u.status) && u.notes
      ? u.notes.split(/\n+/).filter((line) => line.trim())
      : [];
  $("update-notes").replaceChildren(
    ...notes.map((line) => {
      const li = document.createElement("li");
      li.textContent = line.replace(/^[-•]\s*/, "");
      return li;
    }),
  );
  const facts = [];
  if (u.size && ["AVAILABLE", "READY", "DOWNLOADING"].includes(u.status))
    facts.push(["Tamaño", megabytes(u.size)]);
  if (["AVAILABLE", "READY"].includes(u.status) || busy)
    facts.push([
      "Seguridad",
      "Versión firmada; el instalador se comprueba (SHA-512 y tamaño) antes de ejecutarse",
    ]);
  if (["AVAILABLE", "READY"].includes(u.status))
    facts.push(["Se conserva", "Sesión, partida elegida, copias y ajustes"]);
  $("update-facts").hidden = !facts.length;
  $("update-facts").replaceChildren(
    ...facts.flatMap(([label, value]) => {
      const dt = document.createElement("dt"),
        dd = document.createElement("dd");
      dt.textContent = label;
      dd.textContent = value;
      return [dt, dd];
    }),
  );
  $("update-progress-box").hidden = !busy;
  const progress = u.progress || { received: 0, total: u.size || 0 };
  $("update-progress").value =
    u.status === "DOWNLOADING" ? percent(progress) : busy ? 100 : 0;
  text(
    "update-progress-text",
    u.status === "DOWNLOADING"
      ? `${megabytes(progress.received)} de ${megabytes(progress.total)} · ${percent(progress)} %`
      : u.status === "VERIFYING"
        ? "Comprobando…"
        : u.status === "INSTALLING"
          ? "Reiniciando…"
          : "",
  );
  const canApply =
    ["AVAILABLE", "READY"].includes(u.status) ||
    (u.status === "ERROR" && Boolean(u.version));
  $("update-go").hidden = !(canApply || u.status === "ERROR");
  text(
    "update-go",
    u.status === "READY"
      ? u.assisted
        ? "Instalar con asistente"
        : "Instalar ahora"
      : u.status === "ERROR"
        ? "Reintentar"
        : "Actualizar",
  );
  $("update-later").hidden = busy;
  text(
    "update-later",
    ["AVAILABLE", "READY"].includes(u.status) ? "Más tarde" : "Cerrar",
  );
}
// While something runs, follow it closely (progress), then stop.
function watchUpdate() {
  if (updateWatch) return;
  updateWatch = setInterval(async () => {
    const u = await window.launcher.updateState().catch(() => null);
    if (!u) return;
    lastUpdate = u;
    if ($("update-dialog").open) fillUpdateDialog(u);
    if (!updateBusy.includes(u.status)) {
      clearInterval(updateWatch);
      updateWatch = null;
    }
  }, 250);
}
async function checkForUpdates() {
  if (lastUpdate) fillUpdateDialog({ ...lastUpdate, status: "CHECKING" });
  const u = await window.launcher.checkUpdate().catch(() => null);
  if (u) {
    lastUpdate = u;
    fillUpdateDialog(u);
  } else
    text(
      "update-message",
      "No se pudo comprobar ahora mismo. Inténtalo más tarde.",
    );
}
async function applyUpdate() {
  const u = lastUpdate;
  if (!u) return;
  if (u.status === "ERROR" && !u.version) return checkForUpdates();
  // The popup is the confirmation; main binds it to this signed offer.
  const offer = await action(() =>
    window.launcher.confirmBegin("update", String(u.version)),
  );
  if (!offer?.ticket) return;
  const started = await action(() => window.launcher.applyUpdate(offer.ticket));
  if (started) {
    lastUpdate = { ...u, ...started };
    fillUpdateDialog(lastUpdate);
    watchUpdate();
  }
}
$("check-update").onclick = () => present("update");
$("update-go").onclick = () => void applyUpdate();
$("update-later").onclick = async () => {
  if (["AVAILABLE", "READY"].includes(lastUpdate?.status))
    await action(() => window.launcher.postponeUpdate());
  shut($("update-dialog"));
};
$("update-open").onclick = () => present("update", { check: false });

// The local core is one thing, the connection with PokeApp another and the
// account a third: a core that is starting or restarting never shows the
// trainer as signed out or offline. Its own status comes from main.
const coreLabels = {
  STARTING: "● Iniciando…",
  WAITING_PREVIOUS: "● Cerrando la sesión anterior…",
  RESTARTING: "● Reconectando con el núcleo…",
  FAILED: "● Núcleo local detenido",
  STOPPED: "● Cerrando…",
};
function renderCore(core, state) {
  const ready = core?.status === "READY";
  text(
    "launcher-core",
    !core
      ? "Comprobando…"
      : ready
        ? core.stalled
          ? core.message
          : "Disponible"
        : core.message +
          (core.next_attempt_in != null
            ? ` Próximo intento en ${core.next_attempt_in} s.`
            : ""),
  );
  $("core-restart").hidden = !["RESTARTING", "FAILED"].includes(core?.status);
  // Only while it cannot answer: the header and the message say why, and the
  // last account and save read stay on screen.
  text("message", ready && !core.stalled ? "" : core?.message || "");
  if (state || ready) return;
  text("connection", coreLabels[core?.status] || "● Comprobando…");
  if (lastState?.principal)
    text(
      "identity",
      `${lastState.principal.display_name} · Cuenta guardada en este equipo. El núcleo local se está recuperando; no hace falta volver a iniciar sesión.`,
    );
  else if (!lastState) text("identity", "Comprobando tu cuenta…");
}
async function poll() {
  if (polling) return;
  polling = true;
  try {
    const [state, core] = await Promise.all([
      window.launcher.state(revision).catch(() => null),
      (window.launcher.core
        ? window.launcher.core()
        : Promise.resolve({ status: "READY" })
      ).catch(() => null),
    ]);
    renderCore(core, state);
    if (!state) return;
    lastState = state;
    render(state);
    renderQuick(state);
    renderFriendship(state);
    renderRevive(state);
    renderShop(state);
    renderTraining(state);
    renderBadgeEggRewards(state);
    renderTransfers(state);
    renderEmulator(state);
    renderNotices(state);
    if ($("selector-dialog").open) renderSelector(state);
    if ($("restore-dialog").open) updateRestore();
    autoChoose(state);
  } finally {
    polling = false;
    // Update notices never depend on the core.
    void renderUpdate();
  }
}
$("core-restart").onclick = () => action(() => window.launcher.coreRestart());
$("copy-diagnostics").onclick = async () => {
  const result = await action(() => window.launcher.copyDiagnostics());
  if (result?.copied)
    toast(
      "Diagnóstico copiado. Pégalo en un mensaje a la administración: no incluye tu PIN, tus claves ni tu partida.",
      "ok",
      10000,
    );
};
slots("party", Array(6).fill(null), "Equipo");
void poll();
setInterval(poll, 1000);
