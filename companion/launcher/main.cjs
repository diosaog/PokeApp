const {
  app,
  BrowserWindow,
  WebContentsView,
  ipcMain,
  dialog,
  shell,
  net,
  clipboard,
} = require("electron");
const webview = require("./webview.cjs");
const training = require("./training.js");
const {
  createConfirmations,
  describe,
  fingerprint,
  restorable,
  robberyOpen,
} = require("./confirmations.cjs");
const {
  createCoreSupervisor,
  createLog,
  tail,
  mask,
} = require("./core-supervisor.cjs");
const { spawn } = require("node:child_process");
const os = require("node:os");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const metadata = require("./package.json");
const updates = require("./updater.cjs");
const privateCandidate = metadata.pokeappPrivateCandidate === true;
// Update rehearsal builds (private only) keep their own profile and never see
// the real emulator folders.
const rehearsal = privateCandidate && metadata.pokeappVariant === "updatetest";

const root = path.resolve(__dirname, "../..");
const entry = pathToFileURL(path.join(__dirname, "index.html")).href;
// User data survives per-user installation upgrades and uninstallation.
const profile =
  process.env.POKEAPP_LAUNCHER_PROFILE ||
  path.join(
    process.env.LOCALAPPDATA || app.getPath("appData"),
    "PokeApp",
    rehearsal
      ? "Launcher-UpdateTest"
      : privateCandidate
        ? "Launcher-Private"
        : "Launcher",
  );
const updateDir = path.join(profile, "updates");
app.setPath("userData", path.join(profile, "shell"));
app.setAppUserModelId(
  privateCandidate ? "app.pokeapp.launcher.private" : "app.pokeapp.launcher",
);
// One Launcher per profile: a second window (a double click, the Start menu
// while it is still opening) would start a second core on the same data and
// that core could never start. The running one comes to the front instead.
if (!app.requestSingleInstanceLock()) {
  app.quit();
  return;
}
app.on("second-instance", () => {
  if (!win) return;
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
});
const launcherLog = createLog(path.join(profile, "logs", "launcher.log"));
// In-app confirmations: main writes the summary from the core's state and
// issues a single-use ticket bound to that action, target and state.
const confirmations = createConfirmations();
let core,
  win,
  tools,
  installing = false;
// Searching every emulator folder can take longer than a state read.
const TIMEOUTS = {
  state: 5000,
  discover_saves: 60000,
  select: 15000,
  select_discovered: 15000,
};
// The core's refusal codes, as sentences for the trainer. Unknown codes stay
// generic: no path, PIN or token ever travels in an error.
const CORE_ERRORS = {
  INVALID_SELECTION:
    "Esa partida ya no aparece en la búsqueda. Vuelve a buscar y elígela de nuevo.",
  INVALID_PATH:
    "Ese archivo no es una partida compatible (main de 3DS, .sav, .dsv o .srm).",
  SAVE_NOT_FOUND:
    "No se encuentra ese archivo. Puede haberse movido o borrado.",
  ACCESS_DENIED: "Windows no permite leer ese archivo. Revisa sus permisos.",
  FILE_LOCKED:
    "Otro programa está usando ese archivo. Ciérralo y vuelve a intentarlo.",
  INVALID_LOGIN: "Revisa el entrenador y el PIN.",
  INVALID_QUICK_ITEM_ARGUMENTS: "Revisa el objeto y la cantidad.",
  WRITE_CONFIRMATION_REQUIRED: "El cambio ya no está pendiente de confirmar.",
};
// `waitReady`: wait for a core that is still starting (internal callers).
function request(command, args = {}, { waitReady = 0 } = {}) {
  // Once an update install is confirmed, no new local operation may start.
  if (installing && command !== "state")
    return Promise.reject(new Error("Actualización en curso"));
  return core
    .request(command, args, {
      timeout: TIMEOUTS[command] ?? 10000,
      waitReady,
    })
    .catch((error) => {
      // The core's refusal codes become sentences for the trainer; unknown
      // codes stay generic: no path, PIN or token ever travels in an error.
      if (/^[A-Z][A-Z_]+$/.test(error.message))
        throw new Error(
          CORE_ERRORS[error.message] ||
            "No se pudo completar la acción en el Launcher. Vuelve a intentarlo.",
        );
      throw error;
    });
}
// Only the Launcher's own page (the native tools view) may call the core.
function authorize(event) {
  const from = event.senderFrame && new URL(event.senderFrame.url);
  if (from) from.search = "";
  if (
    !tools ||
    event.sender !== tools.webContents ||
    event.senderFrame !== tools.webContents.mainFrame ||
    from?.href !== entry
  )
    throw new Error("Solicitud no permitida");
}
app.whenReady().then(() => {
  // Opened while its own update is still installing (the installer has no
  // window): this copy would be closed by the installer and its core could
  // hold the files being replaced. Say so and step aside.
  let updateInstalling = null;
  try {
    updateInstalling = updates.installerRunning(updateDir);
  } catch {
    updateInstalling = null;
  }
  if (updateInstalling) {
    launcherLog.write(
      `Launcher opened while its update installs (${updateInstalling})`,
    );
    const choice = dialog.showMessageBoxSync({
      type: "info",
      title: "PokeApp Launcher",
      message: "Se está instalando la actualización de PokeApp Launcher.",
      detail:
        (updateInstalling === "assisted"
          ? "Termina la instalación en la ventana del instalador y después abre PokeApp Launcher."
          : "Tarda uno o dos minutos y el Launcher se abrirá solo al terminar.") +
        " Tu sesión, tu partida y tus copias se conservan.",
      buttons: ["Entendido", "Abrir igualmente"],
      defaultId: 0,
      cancelId: 0,
      noLink: true,
    });
    if (choice === 0) {
      app.quit();
      return;
    }
  }
  const python = app.isPackaged
    ? path.join(process.resourcesPath, "runtime/core/PokeApp.Core.exe")
    : process.env.POKEAPP_LAUNCHER_PYTHON ||
      path.join(root, ".venv-api/Scripts/python.exe");
  const parser = app.isPackaged
    ? path.join(process.resourcesPath, "runtime/parser/PokeApp.Parser.exe")
    : process.env.POKEAPP_LAUNCHER_PARSER ||
      path.join(
        root,
        "companion/parser/PokeApp.Parser/bin/Release/net8.0/PokeApp.Parser.exe",
      );
  const args = app.isPackaged ? [] : ["-m", "app.launcher.stdio"];
  args.push("--parser", parser, "--profile", profile);
  launcherLog.write(
    `Launcher ${app.getVersion()} start · Windows ${os.release()} ${os.arch()}`,
  );
  // Supervised: an exited or stuck core is started again by itself (see
  // core-supervisor.cjs); its stderr goes to the local log, masked.
  core = createCoreSupervisor({
    spawn,
    executable: python,
    args,
    options: {
      cwd: app.isPackaged ? process.resourcesPath : root,
      env: rehearsal
        ? { ...process.env, APPDATA: path.join(profile, "sandbox-appdata") }
        : process.env,
      windowsHide: true,
      stdio: ["pipe", "pipe", "pipe"],
    },
    log: launcherLog,
  });
  core.start();
  ipcMain.handle("launcher:core", (event) => {
    authorize(event);
    return core.snapshot();
  });
  ipcMain.handle("launcher:core-restart", (event) => {
    authorize(event);
    return core.restartNow();
  });
  // A diagnosis the trainer can paste to the administration: versions, the
  // states the hub shows and the last log lines. No token, PIN, save data or
  // user folder (masked); nothing is sent anywhere by the Launcher itself.
  ipcMain.handle("launcher:diagnostics", async (event) => {
    authorize(event);
    const state = await request("state").catch(() => null);
    const snap = core.snapshot();
    const lines = [
      `PokeApp Launcher ${app.getVersion()} · Windows ${os.release()} ${os.arch()} · ${new Date().toISOString()}`,
      `Núcleo: ${snap.status}${snap.reason ? ` (${snap.reason})` : ""} · arranques ${snap.starts} · inicio ${snap.startup_seconds ?? "?"} s`,
      ...snap.exits.map(
        (e) =>
          `  salida ${new Date(e.at).toISOString()} código ${e.code} motivo ${e.why}`,
      ),
      state
        ? `Conexión con PokeApp: ${state.cloud_status}${state.error ? ` · ${state.error}` : ""}${state.error_cause ? ` (${state.error_cause})` : ""}`
        : "Conexión con PokeApp: desconocida (núcleo no disponible)",
      state
        ? `Cuenta: ${state.principal ? `vinculada · ${state.auth_status}` : "sin sesión"}`
        : "Cuenta: desconocida",
      state
        ? `Partida: ${state.selected_save ? `elegida · ${state.observation?.game || "?"} · ${state.local_status}` : "ninguna"} · sincronización ${state.cloud_sync ? "automática" : "en pausa"} · pendientes ${state.outbox?.pending ?? 0}`
        : "Partida: desconocida",
      "--- launcher.log",
      ...tail(launcherLog.file, 40),
      "--- core.log",
      ...tail(path.join(profile, "logs", "core.log"), 40),
    ];
    const text = mask(lines.join("\n"));
    clipboard.writeText(text);
    return { copied: true, lines: lines.length };
  });
  ipcMain.handle("launcher:state", (event, revision) => {
    authorize(event);
    return request("state", {
      known_receipt: typeof revision === "string" ? revision : null,
    });
  });
  ipcMain.handle("launcher:select", async (event) => {
    authorize(event);
    const result = await dialog.showOpenDialog(win, {
      properties: ["openFile"],
      filters: [
        {
          name: "Save Pokémon (incluye main de X/Y, ORAS y Sol/Luna/Ultrasol/Ultraluna)",
          extensions: ["*"],
        },
        { name: "Save con extensión", extensions: ["sav", "dsv", "srm"] },
      ],
    });
    return result.canceled
      ? { status: "CANCELLED" }
      : request("select", { path: result.filePaths[0] });
  });
  ipcMain.handle("launcher:login", (event, trainer, pin) => {
    authorize(event);
    if (
      typeof trainer !== "string" ||
      typeof pin !== "string" ||
      trainer.length > 128 ||
      pin.length > 32
    )
      throw new Error("Datos no válidos");
    return request("login", { trainer, pin });
  });
  for (const name of ["logout", "retry", "sync"])
    ipcMain.handle("launcher:" + name, (event) => {
      authorize(event);
      return request(name);
    });
  // Every physical change below is checked by the core itself: no emulator
  // process may run and the file must be free, or it is refused with the
  // reason. The trainer never has to tick «he cerrado el emulador».
  ipcMain.handle(
    "launcher:write-confirm",
    async (event, operationId, _emulatorClosed, ticket) => {
      authorize(event);
      if (typeof operationId !== "string" || operationId.length > 128)
        throw new Error("La acción ya no está pendiente de confirmación.");
      const state = await request("state");
      describe("write", operationId, state);
      confirmations.redeem(
        ticket,
        "write",
        operationId,
        fingerprint("write", operationId, state),
      );
      return request("write_confirm", {
        operation_id: operationId,
        closed_emulator_confirmed: true,
      });
    },
  );
  ipcMain.handle("launcher:write-reconcile", (event) => {
    authorize(event);
    return request("write_reconcile");
  });
  ipcMain.handle("launcher:backups", (event) => {
    authorize(event);
    return request("backup_list");
  });
  ipcMain.handle("launcher:backup-copy", async (event, operationId, role) => {
    authorize(event);
    const state = await request("state");
    const backup = state.write?.backups?.find(
      (b) => b.operation_id === operationId && b.role === role && b.verified,
    );
    if (!backup || state.write.busy)
      throw new Error("La copia no está verificada. Actualiza el historial.");
    const chosen = await dialog.showSaveDialog(win, {
      title:
        role === "daily" ? "Guardar copia diaria" : "Guardar copia original",
      buttonLabel: "Guardar copia",
      defaultPath:
        role === "daily"
          ? `PokeApp-${backup.game}-diaria-${backup.date}.sav`
          : `PokeApp-${backup.game}-${operationId.slice(0, 8)}-${role}.sav`,
      filters: [{ name: "Copia de partida", extensions: ["sav"] }],
    });
    if (chosen.canceled || !chosen.filePath) return { status: "CANCELLED" };
    return request("backup_export", {
      operation_id: operationId,
      role,
      destination: chosen.filePath,
    });
  });
  ipcMain.handle(
    "launcher:backup-restore",
    async (event, operationId, _emulatorClosed, typed, ticket) => {
      authorize(event);
      if (typeof operationId !== "string" || operationId.length > 128)
        throw new Error("Restauración no disponible.");
      if (typed !== "Confirmo")
        throw new Error("Escribe Confirmo para restaurar.");
      const state = await request("state");
      // The ticket was issued for this backup of this save, in this state.
      confirmations.redeem(
        ticket,
        "restore",
        operationId,
        fingerprint("restore", operationId, state),
      );
      if (!restorable(state, operationId) || state.write.busy)
        throw new Error("Restauración no disponible.");
      // Pending robbery deliveries could duplicate or lose a Pokémon.
      if (
        state.cloud?.data?.mandatory_sync ||
        robberyOpen(state.cloud?.data?.transfers) ||
        state.write.status === "RECOVERY_REQUIRED"
      )
        throw new Error(
          "Hay operaciones pendientes: resuélvelas antes de restaurar.",
        );
      return request("backup_restore", {
        operation_id: operationId,
        closed_emulator_confirmed: true,
        restore_confirmed: true,
      });
    },
  );
  ipcMain.handle("launcher:export", async (event, _emulatorClosed, ticket) => {
    authorize(event);
    const state = await request("state");
    describe("export", "current", state);
    confirmations.redeem(
      ticket,
      "export",
      "current",
      fingerprint("export", "current", state),
    );
    const result = await dialog.showOpenDialog(win, {
      title: "Elegir carpeta para la copia del save",
      properties: ["openDirectory", "createDirectory"],
      buttonLabel: "Elegir carpeta",
    });
    if (result.canceled || !result.filePaths[0]) return { status: "CANCELLED" };
    return request("export_prepare", {
      destination: result.filePaths[0],
      intent: state.write.export_intent,
      closed_emulator_confirmed: true,
    });
  });
  // Window: an empty base; the web view and the native tools view stack on it.
  win = new BrowserWindow({
    show: process.env.POKEAPP_LAUNCHER_HEADLESS_TEST !== "1",
    width: 1120,
    height: 820,
    minWidth: 720,
    minHeight: 600,
    backgroundColor: "#0a0d22",
    icon: path.join(__dirname, "assets/icon.ico"),
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  win.webContents.on("will-navigate", (event) => event.preventDefault());
  void win.loadURL("about:blank");
  // Native tools: this Launcher's own page, the only holder of the preload.
  tools = new WebContentsView({
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  tools.setBackgroundColor("#00000000");
  tools.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  tools.webContents.on("will-navigate", (event) => event.preventDefault());
  tools.webContents.session.setPermissionRequestHandler(
    (_webContents, _permission, callback) => callback(false),
  );
  // One app (27C): the real PokeApp web fills the window and stays the base of
  // the experience. The Launcher's own page (tools) opens as a panel over the
  // web content, beside the web's sidebar, whenever the web navigates to one
  // of its /escritorio routes; otherwise only a strip of it shows, and only
  // while an update notice needs it. If the web cannot load, the tools take
  // the whole window so the local save tools keep working offline.
  const webAt = webview.webOrigin(
    app.isPackaged,
    process.env,
    require("./package.json"),
  );
  const web = new WebContentsView({
    webPreferences: webview.webPreferences(webAt),
  });
  let strip = 0,
    modal = false,
    panel = null,
    panelFromUrl = false,
    left = 0,
    offline = false,
    turn = 0; // the latest open/close wins; a slower earlier open is dropped
  const layout = () => {
    const [width, height] = win.getContentSize();
    web.setBounds({
      x: 0,
      y: strip,
      width,
      height: Math.max(0, height - strip),
    });
    // Dialogs cover the whole window; the hub sits beside the web's sidebar.
    const x = offline || modal ? 0 : left;
    tools.setBounds(
      offline || panel
        ? { x, y: 0, width: Math.max(0, width - x), height }
        : { x: 0, y: 0, width, height: strip },
    );
    tools.setVisible(Boolean(offline || panel || strip));
  };
  // The web's sidebar edge, read in an isolated world as a plain number.
  const sidebarEdge = () =>
    web.webContents
      .executeJavaScriptInIsolatedWorld(999, [
        {
          code: `(() => { const s = document.querySelector(".sidebar"); const r = s && s.getBoundingClientRect(); return r && r.left === 0 && r.width > 0 ? Math.round(r.right) : 0; })()`,
        },
      ])
      .then(
        (value) => webview.panelLeft(value, win.getContentSize()[0]),
        () => 0,
      );
  const openPanel = async (target, fromUrl) => {
    const mine = ++turn;
    panel = target.panel;
    panelFromUrl = fromUrl;
    const edge = target.modal ? 0 : await sidebarEdge();
    if (mine !== turn) return;
    modal = Boolean(target.modal);
    left = edge;
    layout();
    tools.webContents.focus();
    tools.webContents.send("launcher:navigate", {
      view: modal ? "modal" : "panel",
      panel: target.panel,
      item: target.item,
      tab: target.tab,
    });
  };
  const closePanel = () => {
    turn++;
    panel = null;
    modal = false;
    layout();
    tools.webContents.send("launcher:navigate", { view: "strip" });
  };
  const followWeb = (url) => {
    const target = webview.desktopPanel(url, webAt);
    if (target) void openPanel(target, true);
    else if (panel && panelFromUrl) closePanel();
  };
  web.webContents.on("did-navigate-in-page", (_event, url, isMainFrame) => {
    if (isMainFrame) followWeb(url);
  });
  web.webContents.on("did-navigate", (_event, url) => {
    if (offline) {
      offline = false;
      layout();
      tools.webContents.send("launcher:navigate", { view: "strip" });
    }
    followWeb(url);
  });
  web.webContents.on(
    "did-fail-load",
    (_event, code, _description, _url, isMainFrame) => {
      // -3 is a navigation this Launcher cancelled itself.
      if (!isMainFrame || code === -3) return;
      offline = true;
      layout();
      tools.webContents.send("launcher:navigate", { view: "offline" });
    },
  );
  win.on("resize", () => {
    if (!panel) return layout();
    void sidebarEdge().then((edge) => {
      left = edge;
      layout();
    });
  });
  // Session sharing starts once the web's API and the core's agree. 0.26.6
  // asked the core once: a core that needed more than 5 s to start (a slow
  // PC, an antivirus scan) left the web without the Launcher's session for
  // the whole run. Now each step is retried until both have answered.
  const shareApi = (async () => {
    for (let attempt = 0; ; attempt++) {
      try {
        const config = await (
          await net.fetch(webAt + "/build-config.json")
        ).json();
        const state = await request("state", {}, { waitReady: 120000 });
        const api = new URL(config.api_base_url).origin;
        return api === state.backend_origin ? api : null;
      } catch {
        if (installing || attempt >= 40) return null;
        await new Promise((resolve) =>
          setTimeout(resolve, Math.min(30000, 2000 * (attempt + 1))),
        );
      }
    }
  })();
  const onWebOrigin = () => {
    try {
      return new URL(web.webContents.getURL()).origin === webAt;
    } catch {
      return false;
    }
  };
  const toWeb = (name, value) =>
    web.webContents
      .executeJavaScript(
        `window.${name} && window.${name}(${JSON.stringify(value)})`,
      )
      .catch(() => {});
  // The core wakes its cloud step for a token request, so an answer normally
  // arrives in a second or two; a slow network gets up to ~30 s. Only a real
  // "no session" signs the web out — a slow answer never does.
  let pushing = null;
  const pushSession = () => {
    if (pushing) return pushing;
    pushing = (async () => {
      if (!(await shareApi)) return;
      for (let attempt = 0; attempt < 20; attempt++) {
        if (!onWebOrigin()) return;
        const reply = await request(
          "web_session",
          {},
          { waitReady: 30000 },
        ).catch(() => null);
        if (reply?.status === "LOGIN_REQUIRED")
          return toWeb("__pokeappLauncherSession", { signed_out: true });
        if (reply?.status === "OK")
          return toWeb("__pokeappLauncherSession", {
            access_token: reply.access_token,
            expires_at: reply.expires_at,
            trainer_id: reply.trainer_id,
          });
        await new Promise((resolve) => setTimeout(resolve, 1500));
      }
    })().finally(() => {
      pushing = null;
    });
    return pushing;
  };
  // Changes the Launcher confirmed (a synced save, another active save, an
  // account change, items added) refresh the web's screens without a reload.
  ipcMain.handle("launcher:web-event", (event, type) => {
    authorize(event);
    if (
      ![
        "save-synced",
        "save-changed",
        "account-changed",
        "items-changed",
      ].includes(type)
    )
      throw new Error("Evento no válido");
    if (onWebOrigin()) void toWeb("__pokeappLauncherEvent", { type });
    return { sent: true };
  });
  // «Caja 4»: one click on the web's button. The core checks the emulator and
  // the file, backs up, raises the box and re-reads it; the web gets only how
  // it ended, for the text beside the button. No dialog and no toast.
  let levelling = false;
  const levelBox = async () => {
    if (levelling) return;
    levelling = true;
    let answer = {
      ok: false,
      message:
        "El Launcher está ocupado con otra operación. Espera unos segundos y vuelve a pulsar.",
    };
    try {
      const before = await request("state", {}, { waitReady: 30000 });
      const reply = await request("box_level_apply");
      if (reply?.status === "QUEUED") {
        answer = {
          ok: false,
          message:
            "El Launcher tarda demasiado. Comprueba la Caja 4 antes de volver a pulsar.",
        };
        // A sync in progress and the verified write itself fit well within it.
        const limit = Date.now() + 150000;
        while (Date.now() < limit) {
          await new Promise((resolve) => setTimeout(resolve, 500));
          const state = await request("state").catch(() => null);
          if (!state || state.box_level_seq === before.box_level_seq) continue;
          answer = {
            ok: state.box_level_result?.ok === true,
            message: state.box_level_result?.message,
          };
          break;
        }
      }
    } catch (error) {
      answer = { ok: false, message: error.message };
    } finally {
      levelling = false;
    }
    if (onWebOrigin()) void toWeb("__pokeappLauncherBoxLevel", answer);
  };
  // One sign-in: when the web signs in successfully, the core signs in with
  // the same credentials, which pass through memory only (never stored).
  void shareApi.then((api) => {
    if (!api) return;
    const pending = new Map();
    const filter = { urls: [api + "/v1/auth/pin-login"] };
    const webRequest = web.webContents.session.webRequest;
    webRequest.onBeforeRequest(filter, (details, callback) => {
      try {
        if (details.method === "POST" && details.uploadData?.[0]?.bytes) {
          const body = JSON.parse(details.uploadData[0].bytes.toString("utf8"));
          if (
            typeof body.trainer_identifier === "string" &&
            typeof body.pin === "string"
          )
            pending.set(details.id, {
              trainer: body.trainer_identifier,
              pin: body.pin,
            });
        }
      } catch {
        // Not a login body this Launcher understands: nothing to forward.
      }
      callback({});
    });
    webRequest.onCompleted(filter, async (details) => {
      const login = pending.get(details.id);
      pending.delete(details.id);
      if (!login || details.statusCode !== 200) return;
      const state = await request("state", {}, { waitReady: 30000 }).catch(
        () => null,
      );
      const linked = state?.principal?.display_name;
      if (
        !linked ||
        linked.toLocaleLowerCase() !== login.trainer.toLocaleLowerCase()
      )
        await request("login", login, { waitReady: 30000 }).catch(() => {});
    });
    webRequest.onErrorOccurred(filter, (details) => pending.delete(details.id));
  });
  web.webContents.on("did-finish-load", () => void pushSession());
  void webview.attach(web, {
    origin: webAt,
    version: app.getVersion(),
    openExternal: (url) => shell.openExternal(url),
    onSession: () => void pushSession(),
    // Signing out of PokeApp also unlinks this Launcher and stops its sync.
    onLogout: () => void request("logout").catch(() => {}),
    onBoxLevel: () => void levelBox(),
    // Older webs link "Añadir a mi partida" to /__launcher/quick-items/<item>.
    onQuickItems: (item) => void openPanel({ panel: "objetos", item }, false),
  });
  ipcMain.handle("launcher:present", (event, view) => {
    authorize(event);
    if (
      ![
        "selector",
        "update",
        "robos",
        "objetos",
        "entrenamiento",
        "felicidad",
        "revivir",
        "recompensas-medallas",
        "restore",
      ].includes(view)
    )
      throw new Error("Vista no válida");
    void openPanel({ panel: view, modal: true }, false);
    return { shown: true };
  });
  ipcMain.handle("launcher:open-hub", (event, tab) => {
    authorize(event);
    if (!["partidas", "copias", "launcher"].includes(tab))
      throw new Error("Vista no válida");
    void openPanel({ panel: "saves", tab }, false);
    return { shown: true };
  });
  ipcMain.handle("launcher:layout", (event, height) => {
    authorize(event);
    if (!Number.isInteger(height) || height < 0 || height > 160)
      throw new Error("Vista no válida");
    strip = height;
    layout();
  });
  // "Volver a PokeApp": the web goes back to where it was before the panel.
  ipcMain.handle("launcher:panel-close", (event) => {
    authorize(event);
    if (offline) {
      web.webContents.reload();
      return { offline: true };
    }
    const history = web.webContents.navigationHistory;
    if (panelFromUrl && history.canGoBack()) history.goBack();
    closePanel();
    return { offline: false };
  });
  // Classic tab bar (used when the web is unreachable): "PokeApp" retries it.
  ipcMain.handle("launcher:show-web", (event, show, top) => {
    authorize(event);
    if (
      typeof show !== "boolean" ||
      !Number.isInteger(top) ||
      top < 0 ||
      top > 400
    )
      throw new Error("Vista no válida");
    if (show && offline) web.webContents.reload();
    else if (show) closePanel();
    return { shown: show, origin: webAt };
  });
  win.contentView.addChildView(web);
  win.contentView.addChildView(tools);
  layout();
  ipcMain.handle("launcher:quick-items", (event) => {
    authorize(event);
    return request("quick_items_refresh");
  });
  ipcMain.handle("launcher:badge-eggs-review", (event, ...args) => {
    authorize(event);
    if (args.length) throw new Error("Solicitud no permitida");
    // The core derives the signed-in trainer, selected save and exact claim.
    // A review wakes its existing safe delivery; no renderer supplies a plan.
    return request("badge_eggs_review");
  });
  // «Añadir a la bolsa»: one confirmation, then the core checks that no
  // emulator runs and the file is free, saves a verified copy, writes,
  // re-reads natively and only then reports the new count.
  ipcMain.handle(
    "launcher:quick-item-add",
    async (event, item, quantity, ticket) => {
      authorize(event);
      if (
        !["rare_candy", "heart_scale"].includes(item) ||
        !Number.isInteger(quantity) ||
        quantity < 1 ||
        quantity > 9999
      )
        throw new Error("Revisa el objeto y la cantidad.");
      const target = `${item}:${quantity}`;
      const state = await request("state");
      describe("quick-item", target, state);
      confirmations.redeem(
        ticket,
        "quick-item",
        target,
        fingerprint("quick-item", target, state),
      );
      return request("quick_item_apply", { item, quantity });
    },
  );
  // 072: paid Shop objects. The list comes from PokeApp; the core rechecks the
  // purchase, the league save and the bag, then reserves, writes and re-reads.
  // «Felicidad máxima»: the core reads the party and every PC box and, after
  // one confirmation, checks the emulator and the file, backs up, writes the
  // Pokémon where it is (never moved) and re-reads.
  ipcMain.handle("launcher:friendship", (event) => {
    authorize(event);
    return request("friendship_refresh");
  });
  ipcMain.handle(
    "launcher:friendship-apply",
    async (event, location, box, slot, hash, ticket) => {
      authorize(event);
      // One exact place: a party slot (no box) or a PC box and slot.
      const party =
        location === "party" &&
        box === null &&
        Number.isInteger(slot) &&
        slot >= 0 &&
        slot <= 5;
      const boxed =
        location === "box" &&
        Number.isInteger(box) &&
        box >= 0 &&
        box <= 31 &&
        Number.isInteger(slot) &&
        slot >= 0 &&
        slot <= 29;
      if (
        !(party || boxed) ||
        typeof hash !== "string" ||
        !/^[0-9a-f]{64}$/.test(hash)
      )
        throw new Error("Vuelve a leer equipo y cajas.");
      const target = party
        ? `party:${slot}:${hash}`
        : `box:${box}:${slot}:${hash}`;
      const state = await request("state");
      describe("friendship", target, state);
      confirmations.redeem(
        ticket,
        "friendship",
        target,
        fingerprint("friendship", target, state),
      );
      return request("friendship_apply", {
        location,
        box_index: party ? null : box,
        slot_index: slot,
        pokemon_sha256: hash,
      });
    },
  );
  // «Revivir Pokémon»: the core reads the dead box and, after one confirmation,
  // checks the save and the emulator, applies, and waits for the server's proof.
  ipcMain.handle("launcher:revive", (event) => {
    authorize(event);
    return request("revive_refresh");
  });
  ipcMain.handle(
    "launcher:revive-apply",
    async (event, purchaseId, entityId, ticket) => {
      authorize(event);
      const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
      if (
        typeof purchaseId !== "string" ||
        typeof entityId !== "string" ||
        !uuid.test(purchaseId) ||
        !uuid.test(entityId)
      )
        throw new Error("Vuelve a leer la Caja de Muertos.");
      const target = `${purchaseId}:${entityId}`;
      const state = await request("state");
      describe("revive", target, state);
      confirmations.redeem(
        ticket,
        "revive",
        target,
        fingerprint("revive", target, state),
      );
      return request("revive_apply", {
        purchase_id: purchaseId,
        pokemon_entity_id: entityId,
      });
    },
  );
  ipcMain.handle("launcher:deliveries", (event) => {
    authorize(event);
    return request("deliveries_refresh");
  });
  ipcMain.handle("launcher:training-list", (event) => {
    authorize(event);
    return request("training_list");
  });
  ipcMain.handle("launcher:training-apply", async (event, args, ticket) => {
    authorize(event);
    const clean = training.input(args);
    const target = training.key(clean);
    const state = await request("state");
    describe("training", target, state);
    confirmations.redeem(
      ticket,
      "training",
      target,
      fingerprint("training", target, state),
    );
    return request("training_apply", clean);
  });
  ipcMain.handle(
    "launcher:delivery-add",
    async (event, purchaseId, item, ticket) => {
      authorize(event);
      if (
        typeof purchaseId !== "string" ||
        !/^[0-9a-f-]{36}$/.test(purchaseId) ||
        typeof item !== "string" ||
        !/^[a-z0-9_]{1,40}$/.test(item)
      )
        throw new Error("Revisa la compra y el objeto.");
      const target = `${purchaseId}:${item}`;
      const state = await request("state");
      describe("delivery", target, state);
      confirmations.redeem(
        ticket,
        "delivery",
        target,
        fingerprint("delivery", target, state),
      );
      return request("delivery_apply", { purchase_id: purchaseId, item });
    },
  );
  // Robbery: only this trainer's listed leg; runtime and server recheck all.
  // The tools page explains the LOCAL effect in its own dialog and passes an
  // explicit confirmation; completion is the server's verdict.
  ipcMain.handle(
    "launcher:transfer",
    async (event, kind, authorizationId, _emulatorClosed, ticket) => {
      authorize(event);
      if (
        !["prepare", "apply", "fulfil", "cancel", "refresh"].includes(kind) ||
        typeof authorizationId !== "string" ||
        authorizationId.length !== 36
      )
        throw new Error("Operación de robo no válida");
      const state = await request("state");
      const transfer = (state.cloud?.data?.transfers || []).find(
        (t) => t.authorization_id === authorizationId,
      );
      if (!transfer) throw new Error("La operación ya no está pendiente.");
      const args = { authorization_id: authorizationId };
      if (kind === "refresh") return request("transfer_refresh", args);
      const step = "transfer:" + kind;
      describe(step, authorizationId, state);
      confirmations.redeem(
        ticket,
        step,
        authorizationId,
        fingerprint(step, authorizationId, state),
      );
      if (kind === "cancel") return request("transfer_cancel", args);
      if (kind === "fulfil") {
        return request("transfer_fulfil", {
          ...args,
          closed_emulator_confirmed: true,
        });
      }
      return request(
        kind === "prepare" ? "transfer_prepare" : "transfer_apply",
        {
          ...args,
          closed_emulator_confirmed: true,
        },
      );
    },
  );
  ipcMain.handle("launcher:discover", (event) => {
    authorize(event);
    return request("discover_saves");
  });
  ipcMain.handle("launcher:select-discovered", (event, savePath) => {
    authorize(event);
    if (typeof savePath !== "string" || savePath.length > 4096)
      throw new Error("Partida no válida");
    return request("select_discovered", { path: savePath });
  });

  const updateConfig = require("./package.json").pokeappUpdate || {};
  const channel = privateCandidate ? "private" : "stable";
  const feed = updateConfig.feed && updateConfig.feed[channel];
  // Rehearsal feeds on loopback exist only in private candidates.
  const allowLoopback = privateCandidate;
  const configured = Boolean(
    updateConfig.publicKey &&
    typeof feed === "string" &&
    updates.secureUrl(feed, allowLoopback),
  );
  const current = app.getVersion();
  // Never let the updater's own housekeeping stop the Launcher from starting.
  const reconcile = () => {
    try {
      return updates.reconcileStartup(updateDir, current);
    } catch {
      return { status: "IDLE" };
    }
  };
  const recovered = configured ? reconcile() : { status: "IDLE" };
  // The installer that restarted us may still hold its file: retry shortly.
  if (recovered.leftover) setTimeout(reconcile, 60000).unref();
  const incomplete = recovered.status === "INSTALL_INCOMPLETE";
  // An install already handed to Windows that left this version running did
  // not finish on this PC. Repeating it invisibly is a loop (the Launcher
  // closes, nothing changes, the offer comes back): from now on the installer
  // opens with its window, so its progress and any refusal are seen.
  const assisted = incomplete && recovered.attempts > 0;
  if (recovered.status === "INSTALLED")
    launcherLog.write(`update ${recovered.version} installed`);
  else if (incomplete)
    launcherLog.write(
      `update ${recovered.version} not installed yet` +
        (recovered.attempts
          ? ` · ${recovered.attempts} ${recovered.mode} install(s) did not finish` +
            (recovered.blocked ? " · the installer could not start" : "")
          : ""),
    );
  let update = configured
    ? {
        status: incomplete ? "READY" : "IDLE",
        current,
        channel,
        recovered,
        version: incomplete ? recovered.version : undefined,
        assisted,
        failure: assisted
          ? recovered.blocked
            ? "INSTALLER_BLOCKED"
            : "INSTALL_INCOMPLETE"
          : undefined,
      }
    : {
        status: "DISABLED",
        current,
        channel,
        reason: "UPDATES_NOT_CONFIGURED",
      };
  let offered = null,
    checking = null,
    applying = null;
  const busy = () =>
    ["DOWNLOADING", "VERIFYING", "WAITING", "INSTALLING"].includes(
      update.status,
    );
  // `prompt`: the popup opens by itself at most once per version, and never
  // for a version the trainer postponed (a manual check still shows it).
  const checkFeed = ({ manual = false } = {}) => {
    if (!configured || busy()) return Promise.resolve();
    if (checking) return checking;
    update = { ...update, status: "CHECKING", reason: undefined };
    checking = fetch(feed, { redirect: "error" })
      .then((response) =>
        response.ok ? response.json() : Promise.reject(new Error("feed")),
      )
      .then((envelope) => {
        offered = updates.verifyManifest(envelope, updateConfig.publicKey, {
          channel,
          currentVersion: current,
          allowLoopback,
        });
        update = offered
          ? {
              ...update,
              status: updates.readyInstaller(updateDir, offered)
                ? "READY"
                : "AVAILABLE",
              version: offered.version,
              notes: offered.notes,
              size: offered.installer.size,
              prompt:
                !manual && updates.postponed(updateDir) !== offered.version,
            }
          : {
              ...update,
              status: "UP_TO_DATE",
              version: undefined,
              prompt: false,
            };
      })
      .catch((error) => {
        offered = null;
        // A verified file left by an unfinished install can still be offered.
        const left = recovered.status === "INSTALL_INCOMPLETE";
        update = {
          ...update,
          status: left ? "READY" : "ERROR",
          reason: error.code || "UPDATE_CHECK_FAILED",
          prompt: false,
        };
      })
      .finally(() => {
        checking = null;
      });
    return checking;
  };
  void checkFeed();
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  // The core must be gone before the installer replaces its files.
  const stopCore = () => core.stop({ killAfter: 15000 });
  // Download (once) → verify → wait for critical work → stop the core →
  // run the verified installer silently → it restarts the Launcher.
  const applyUpdate = async () => {
    try {
      if (offered) {
        update = {
          ...update,
          status: "DOWNLOADING",
          progress: { received: 0, total: offered.installer.size },
          reason: undefined,
          deferred: undefined,
        };
        await updates.download(fetch, offered, updateDir, (received, total) => {
          update = { ...update, progress: { received, total } };
        });
      }
      update = { ...update, status: "VERIFYING" };
      const installer = updates.verifiedInstaller(updateDir);
      if (
        installer.version !== update.version ||
        updates.compareVersions(installer.version, current) <= 0
      )
        throw new updates.UpdateError("DOWNGRADE_REJECTED");
      // Sync settles by itself: wait for it. Other work defers the install.
      for (let wait = 0; ; wait++) {
        const blocker = updates.installBlocker(
          await request("state", {}, { waitReady: 15000 }).catch(() => null),
        );
        if (!blocker) break;
        if (blocker !== "SYNC_IN_PROGRESS" || wait >= 60) {
          update = { ...update, status: "READY", deferred: blocker };
          return;
        }
        update = { ...update, status: "WAITING", deferred: blocker };
        await sleep(1000);
      }
      update = { ...update, status: "INSTALLING", deferred: undefined };
      installing = true;
      await stopCore();
      // Re-hash at the last moment: the file run is the file signed.
      const final = updates.verifiedInstaller(updateDir);
      // Silent by default (it restarts the Launcher by itself); with its
      // window after an install that did not finish here.
      const mode = update.assisted ? "assisted" : "silent";
      updates.recordAttempt(updateDir, final.version, mode);
      const child = spawn(
        final.file,
        mode === "assisted"
          ? ["--updated"]
          : ["/S", "--updated", "--force-run"],
        { detached: true, stdio: "ignore", windowsHide: mode === "silent" },
      );
      // Quit only once Windows has really started it: a blocked installer
      // (antivirus, policy) must not leave the trainer with nothing open.
      await new Promise((resolve, reject) => {
        child.once("spawn", resolve);
        child.once("error", (error) => {
          launcherLog.write(
            `update ${final.version} installer could not start: ${error.code || error.name}`,
          );
          try {
            updates.markAttemptBlocked(updateDir);
          } catch {
            // the relaunch still reports an unfinished install
          }
          reject(new updates.UpdateError("INSTALLER_BLOCKED"));
        });
      });
      child.on("error", () => {});
      child.unref();
      launcherLog.write(`update ${final.version} installer started (${mode})`);
      app.quit();
    } catch (error) {
      update = {
        ...update,
        status: "ERROR",
        reason: error.code || "UPDATE_FAILED",
        progress: undefined,
      };
      if (installing) {
        // The core was stopped for an install that could not start: come
        // back as before rather than stay without it.
        app.relaunch();
        app.exit(0);
      }
    } finally {
      applying = null;
    }
  };
  ipcMain.handle("launcher:update-state", (event) => {
    authorize(event);
    return update;
  });
  ipcMain.handle("launcher:update-check", async (event) => {
    authorize(event);
    await checkFeed({ manual: true });
    return update;
  });
  ipcMain.handle("launcher:update-postpone", (event) => {
    authorize(event);
    if (
      update.version &&
      ["AVAILABLE", "READY", "ERROR"].includes(update.status)
    )
      updates.postpone(updateDir, update.version);
    update = { ...update, prompt: false };
    return update;
  });
  ipcMain.handle("launcher:update-apply", (event, ticket) => {
    authorize(event);
    if (
      !["AVAILABLE", "READY", "ERROR"].includes(update.status) ||
      !update.version
    )
      throw new Error("No hay ninguna actualización verificada.");
    confirmations.redeem(ticket, "update", update.version, [
      update.version,
      offered?.installer.sha512 ?? null,
    ]);
    if (!applying) applying = applyUpdate();
    return { ...update, status: offered ? "DOWNLOADING" : "VERIFYING" };
  });
  ipcMain.handle("launcher:confirm-begin", async (event, kind, target) => {
    authorize(event);
    if (
      typeof kind !== "string" ||
      typeof target !== "string" ||
      target.length > (kind === "training" ? 600 : 128)
    )
      throw new Error("Confirmación no válida");
    if (kind === "update") {
      // The popup is the confirmation; the ticket binds it to this signed offer.
      if (
        !["AVAILABLE", "READY", "ERROR"].includes(update.status) ||
        target !== update.version
      )
        throw new Error("No hay ninguna actualización verificada.");
      return {
        ticket: confirmations.issue("update", target, [
          target,
          offered?.installer.sha512 ?? null,
        ]),
      };
    }
    if (
      ![
        "write",
        "export",
        "restore",
        "quick-item",
        "friendship",
        "revive",
        "delivery",
        "training",
        "transfer:prepare",
        "transfer:apply",
        "transfer:fulfil",
        "transfer:cancel",
      ].includes(kind)
    )
      throw new Error("Confirmación no válida");
    const state = await request("state");
    const offer = describe(kind, target, state);
    return {
      ...offer,
      ticket: confirmations.issue(
        kind,
        target,
        fingerprint(kind, target, state),
      ),
    };
  });

  tools.webContents.loadFile(path.join(__dirname, "index.html"), {
    query: { shell: "unified" },
  });
});
app.on("window-all-closed", () => app.quit());
// The core gets its pipe closed: it finishes a running physical step, then
// exits within seconds (a core that is still starting is ended at once). A
// Launcher opened meanwhile waits for it instead of failing.
app.on("before-quit", () => {
  launcherLog.write("Launcher closing");
  void core?.stop();
});
