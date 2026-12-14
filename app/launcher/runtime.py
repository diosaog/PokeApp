"""Local UI state never waits for cloud. Separate parse and network workers."""

import hashlib
import json
import logging
import os
import threading
import time
from copy import deepcopy
from pathlib import Path
from queue import Empty, Full, Queue

from app.launcher.backend import (
    SESSION_ENDED,
    BackendClient,
    BackendError,
    LauncherSession,
)
from app.domain.shop_item_uses import BAG_ITEMS
from app.launcher.core import LauncherCore
from app.launcher.diagnostics import failure
from app.launcher.emulator_qualification import qualification_status
from app.launcher.item_delivery import DeliveryRefused, DeliveryRemote, LauncherDeliveries
from app.launcher.item_corrections import CorrectionRemote, LauncherItemCorrections
from app.launcher.badge_eggs import (
    BadgeEggRemote, RewardEggRemote, LauncherBadgeEggs, pending_badge_eggs, qualified_emulator_path,
)
from app.launcher.badge_egg_review import error_outcome as badge_egg_error, review_view as badge_egg_view
from app.launcher.training import LauncherTraining, TrainingRemote, validate_arguments as valid_training_arguments
from app.launcher.journal import LocalConflict
# Imported here, not inside the quick step: a module missing from the packaged
# core then stops the build's own checks instead of every «Objetos ∞» read
# (0.26.5 shipped without app.domain.unlimited_items and failed silently).
from app.launcher.quick_items import inventory_view, quick_item_intent
from app.launcher.friendship import (
    KIND as FRIENDSHIP_KIND,
    MAX_FRIENDSHIP,
    find_member as friendship_member,
    friendship_intent,
    party_view,
    valid_place as friendship_place,
)
from app.launcher.box_level import BOX_NUMBER as LEVEL_BOX, KIND as BOX_LEVEL_KIND, box_level_intent, league_matchday
from app.launcher.save_activity import SaveActivityGate, SaveBusy, save_read
from app.launcher.secrets import TokenStore
from app.launcher.sync import SaveWatchService
from app.launcher.trusted_sync import (
    PERSONAL,
    TrustedStore,
    deliver_trusted,
    recover_blocked_readback,
    save_paths,
)
from app.launcher.write_control import LocalWriteController
from app.launcher.write_engine import EngineeringCapability, LocalWriteEngine
from app.launcher.write_files import WriteSafetyError
from app.save_parser.files import SaveSource, SnapshotReader
from app.save_parser.models import SaveError
from app.save_parser.registration import observation_digest
from app.save_parser.writer import NativeWriteError, PkhexProcessWriter

PRODUCTION_API = "https://pokeapp-api-production.up.railway.app"
QUICK_COMMANDS = ("quick_items_refresh", "quick_item_offer", "quick_item_apply")
QUICK_ERRORS = {
    "INVENTORY_LIMIT": "Esa cantidad supera el máximo de la bolsa en este juego.",
    "INVENTORY_FULL": "La bolsa está llena: no cabe un objeto nuevo.",
    "CORRUPT_SAVE": "No se pudo preparar un archivo verificable con esa cantidad. Prueba con otra; tu partida no se ha modificado.",
    "STALE_SOURCE": "La partida ha cambiado. Vuelve a leerla e inténtalo de nuevo.",
    "STALE_MUTATION": "La partida ha cambiado. Vuelve a leerla e inténtalo de nuevo.",
    "EMULATOR_RUNNING": "El emulador está abierto: ciérralo (y el juego) y vuelve a pulsar «Añadir a la bolsa». Tu partida no ha cambiado.",
    "PROCESS_CHECK_UNAVAILABLE": "No se pudo comprobar si el emulador está abierto. Vuelve a intentarlo; tu partida no ha cambiado.",
    "FILE_LOCKED_OR_ACCESS_DENIED": "No se puede añadir el objeto porque el archivo de la partida está siendo utilizado por otro programa. Tu partida no ha cambiado.",
    "TARGET_READ_ONLY": "El archivo de la partida es de solo lectura. Tu partida no ha cambiado.",
    "SOURCE_HASH_CHANGED": "La partida ha cambiado mientras se preparaba. Vuelve a intentarlo; tu partida no ha cambiado.",
    "BACKUP_INVALID": "No se pudo verificar la copia de seguridad. Tu partida no ha cambiado.",
    "ARTIFACT_VERIFICATION_FAILED": "No se pudo verificar la copia de seguridad. Tu partida no ha cambiado.",
    "QUICK_ITEMS_DISABLED": "Añadir objetos no está disponible en este Launcher. Ya puedes consultar tus cantidades.",
    "NATIVE_VERIFICATION_FAILED": "No se pudo preparar un archivo verificable con esa cantidad. Prueba con otra; tu partida no se ha modificado.",
    "NO_SELECTED_WRITE_TARGET": "Selecciona tu partida primero.",
    "UNSUPPORTED_FORMAT": "Esta partida no admite objetos rápidos. Juegos admitidos: X/Y, Rubí Omega/Zafiro Alfa y Sol/Luna/Ultrasol/Ultraluna.",
    "VERIFICATION_FAILED": "No se pudo leer la bolsa de tu partida. Pulsa «Volver a leer las cantidades»; si sigue fallando, guarda de nuevo en el juego.",
    "NATIVE_WRITER_FAILURE": "No se pudo leer la bolsa de tu partida. Pulsa «Volver a leer las cantidades»; si sigue fallando, reinicia el Launcher.",
    "SAVE_CHANGED_DURING_READ": "Tu partida estaba guardándose. Vuelve a leer las cantidades en unos segundos.",
    "WRITE_ALREADY_RUNNING": "Otra instancia de PokeApp Launcher está usando esta partida. Ciérrala y vuelve a intentarlo.",
}
QUICK_READ_FAILED = "No se pudieron leer las cantidades de tu partida. Pulsa «Volver a leer las cantidades»."
# «Felicidad máxima» (app/launcher/friendship.py): same engine and journal.
FRIENDSHIP_COMMANDS = ("friendship_refresh", "friendship_apply")
FRIENDSHIP_READ_FAILED = "No se pudieron leer tu equipo y tus cajas. Pulsa «Volver a leer equipo y cajas»."
FRIENDSHIP_ERRORS = QUICK_ERRORS | {
    "FRIENDSHIP_ALREADY_MAX": "Ese Pokémon ya tiene la felicidad máxima (255). Tu partida no ha cambiado.",
    "FRIENDSHIP_NOT_ELIGIBLE": "Ese Pokémon ya no está en ese sitio o no admite este cambio (por ejemplo, un huevo). Vuelve a leer equipo y cajas; tu partida no ha cambiado.",
    "UNSAFE_TARGET": "Ese Pokémon ya no está en ese sitio o no admite este cambio (por ejemplo, un huevo). Vuelve a leer equipo y cajas; tu partida no ha cambiado.",
    "STALE_MUTATION": "Ese Pokémon ya no está en ese sitio. Vuelve a leer equipo y cajas; tu partida no ha cambiado.",
    "FRIENDSHIP_DISABLED": "Subir la felicidad aún no está activado en este Launcher. Ya puedes ver la felicidad de tus Pokémon.",
    "PRODUCTION_WRITES_DISABLED": "Subir la felicidad aún no está activado en este Launcher. Tu partida no ha cambiado.",
    "EMULATOR_RUNNING": "El emulador está abierto: ciérralo (y el juego) y vuelve a confirmar. Tu partida no ha cambiado.",
    "CORRUPT_SAVE": "No se pudo preparar un archivo verificable. Tu partida no se ha modificado.",
    "NATIVE_VERIFICATION_FAILED": "No se pudo preparar un archivo verificable. Tu partida no se ha modificado.",
    "UNSUPPORTED_FORMAT": "Esta partida no admite este cambio. Juegos admitidos: X/Y, Rubí Omega/Zafiro Alfa y Sol/Luna/Ultrasol/Ultraluna.",
    "VERIFICATION_FAILED": "No se pudieron leer tu equipo y tus cajas. Pulsa «Volver a leer equipo y cajas»; si sigue fallando, guarda de nuevo en el juego.",
    "NATIVE_WRITER_FAILURE": "No se pudieron leer tu equipo y tus cajas. Pulsa «Volver a leer equipo y cajas»; si sigue fallando, reinicia el Launcher.",
    "SAVE_CHANGED_DURING_READ": "Tu partida estaba guardándose. Vuelve a leer equipo y cajas en unos segundos.",
}
# «Caja 4» (app/launcher/box_level.py): no dialog, so the web shows these texts
# beside its button. Each one says what to do; the save did not change.
BOX_LEVEL_ERRORS = {
    "NO_SELECTED_WRITE_TARGET": "No tienes ninguna partida elegida. Elígela en Saves y Launcher.",
    "EMULATOR_RUNNING": "El emulador está abierto. Guarda en el juego, cierra el emulador y vuelve a pulsar.",
    "PROCESS_CHECK_UNAVAILABLE": "No se pudo comprobar si el emulador está cerrado. Vuelve a pulsar.",
    "FILE_LOCKED_OR_ACCESS_DENIED": "Otro programa está usando el archivo de tu partida. Ciérralo y vuelve a pulsar.",
    "TARGET_READ_ONLY": "El archivo de tu partida es de solo lectura. Quítale esa protección y vuelve a pulsar.",
    "WRITE_ALREADY_RUNNING": "Hay otro PokeApp Launcher usando esta partida. Ciérralo y vuelve a pulsar.",
    "BACKUP_INVALID": "No se pudo guardar la copia de seguridad. Comprueba que tienes espacio en el disco y vuelve a pulsar.",
    "BOX_EMPTY": f"La Caja {LEVEL_BOX} está vacía en tu último guardado. Mete ahí tus Pokémon, guarda en el juego y vuelve a pulsar.",
    "BOX_ONLY_EGGS": f"En la Caja {LEVEL_BOX} solo hay huevos y no se pueden subir de nivel.",
    "LOGIN_REQUIRED": "Tu sesión no está iniciada en el Launcher. Sal de tu cuenta, vuelve a entrar y pulsa otra vez.",
    "MATCHDAY_UNKNOWN": "No se pudo saber en qué jornada está la Liga. Comprueba tu conexión a internet y vuelve a pulsar.",
    "LEVEL_CAP_UNKNOWN": "Solo funciona con Pokémon X e Y, los juegos que tienen límites de nivel en la Liga.",
    "LEVEL_CURVES_DIFFER": "Tu juego calcula los niveles de otra forma y podrías pasarte del límite. Avisa al administrador.",
    "CORRUPT_SAVE": "No se pudo leer tu partida. Guarda de nuevo en el juego, cierra el emulador y vuelve a pulsar.",
}
BOX_LEVEL_ERRORS |= dict.fromkeys(
    ("SOURCE_HASH_CHANGED", "STALE_SOURCE", "STALE_MUTATION", "SAVE_CHANGED_DURING_READ", "TARGET_IDENTITY_CHANGED"),
    "Tu partida cambió mientras se preparaba. Espera unos segundos y vuelve a pulsar.",
) | {"ARTIFACT_VERIFICATION_FAILED": BOX_LEVEL_ERRORS["BACKUP_INVALID"]}
# «Revivir Pokémon» (app/launcher/revive.py): server claim + independent proof.
REVIVE_COMMANDS = ("revive_refresh", "revive_apply")
REVIVE_READ_FAILED = "No se pudo leer tu partida. Pulsa «Volver a leer»."
REVIVE_ERRORS = {
    "EMULATOR_RUNNING": "Debes cerrar el juego antes de aplicar esta operación.",
    "NO_SELECTED_WRITE_TARGET": "Selecciona tu partida primero.",
    "REVIVE_CONTEXT_UNAVAILABLE": "Inicia sesión y espera a que se cargue tu temporada.",
    "REVIVE_UNAVAILABLE": "Revivir no está disponible ahora mismo. El comodín no se ha gastado.",
    "SOURCE_HASH_CHANGED": "La partida ha cambiado desde que seleccionaste este Pokémon.",
    "STALE_SOURCE": "La partida ha cambiado desde que seleccionaste este Pokémon.",
    "ITEM_APPLICATION_DISABLED": "Este Launcher no puede aplicar Revivir. Actualízalo.",
    "PRODUCTION_WRITES_DISABLED": "Este Launcher no puede aplicar Revivir. Actualízalo.",
    "ITEM_AUTHORIZATION_UNAVAILABLE": "Este comodín tiene una operación en otro equipo. Termínala allí.",
    "ITEM_BINDING_MISMATCH": "Hay una operación de Revivir para otra partida. Elige esa partida en «Cambiar partida».",
}
REVIVE_API_ERRORS = {
    "SAVE_CONTEXT_CHANGED": "La partida ha cambiado desde que seleccionaste este Pokémon.",
    "PURCHASE_NOT_REDEEMABLE": "No tienes comodines Revivir disponibles.",
    "PURCHASE_NOT_FOUND": "No tienes comodines Revivir disponibles.",
    "POKEMON_NOT_REVIVABLE": "Ese Pokémon ya no está en tu Caja de Muertos.",
    "POKEMON_IDENTITY_AMBIGUOUS": "PokeApp no puede identificar ese Pokémon con seguridad en tu partida.",
    "ITEM_USE_CONFLICT": "Ese Pokémon ya tiene una operación de Revivir en curso.",
    "ITEM_USE_IN_PROGRESS": "Este comodín tiene una operación en curso. Vuelve a abrir esta ventana para recuperarla.",
    "ITEM_USE_EXPIRED": "La autorización ha caducado. El comodín no se ha gastado.",
    "TRANSFER_RECONCILIATION_REQUIRED": "Tienes un robo pendiente de entregar. Complétalo antes de usar este comodín.",
    "ITEM_USE_UNAVAILABLE": "La verificación de Revivir no está disponible ahora mismo. El comodín no se ha gastado.",
}
# 072: paid Shop objects into the bag (app/launcher/item_delivery.py).
DELIVERY_COMMANDS = ("deliveries_refresh", "delivery_apply")
TRAINING_COMMANDS = ("training_list", "training_apply")
DELIVERY_ERRORS = {
    "ITEM_NOT_IN_GAME": "Ese objeto no existe en el juego de esta partida.",
    "ITEM_INCOMPATIBLE_WITH_GAME": "Ese objeto no existe en el juego de esta partida.",
    "INVENTORY_FULL": "No cabe en la bolsa: ya tienes el máximo de ese objeto o la bolsa está llena. Tu compra sigue disponible.",
    "INVENTORY_LIMIT": "No cabe en la bolsa: ya tienes el máximo de ese objeto. Tu compra sigue disponible.",
    "DELIVERY_OTHER_GAME": "La entrega es para tu partida de la Liga: elígela en «Cambiar partida» y vuelve a intentarlo. No se ha modificado nada.",
    "DELIVERY_IN_PROGRESS": "Esta compra se está entregando en otro equipo. Termina allí la entrega.",
    "DELIVERY_PENDING": "La entrega anterior de esta compra aún se está comprobando. Vuelve a intentarlo en unos segundos.",
    "PURCHASE_NOT_REDEEMABLE": "Esta compra ya se ha usado o devuelto.",
    "PURCHASE_NOT_FOUND": "Esta compra ya no está disponible.",
    "DELIVERY_ITEM_NOT_OFFERED": "Ese objeto no corresponde a esta compra.",
    "PARTICIPANT_INACTIVE": "No participas en esta temporada.",
    "DELIVERY_RECOVERY_REQUIRED": "No se pudo confirmar el cambio. La compra queda reservada hasta comprobarlo; conserva las copias.",
    "CORRUPT_SAVE": "No se pudo preparar un archivo verificable. Guarda otra vez en el juego y vuelve a intentarlo; tu partida no ha cambiado.",
    "DELIVERY_DISABLED": "Entregar objetos no está disponible en este Launcher.",
    "DELIVERY_CONTEXT_UNAVAILABLE": "Inicia sesión y espera a que se cargue tu temporada.",
    "DELIVERY_SAVE_NOT_BOUND": "Espera a que tu partida se sincronice con la Liga antes de entregar objetos.",
    "BACKEND_UNAVAILABLE": "No hay conexión con PokeApp: tu compra no se ha gastado. Vuelve a intentarlo.",
}
GAME_NAMES = {
    "X": "Pokémon X",
    "Y": "Pokémon Y",
    "OR": "Pokémon Rubí Omega",
    "AS": "Pokémon Zafiro Alfa",
    "SN": "Pokémon Sol",
    "MN": "Pokémon Luna",
    "US": "Pokémon Ultrasol",
    "UM": "Pokémon Ultraluna",
}


def save_identity(receipt):
    """What a season binds: game and in-game trainer, exactly as the server
    builds it from its own parse of the same bytes."""
    if receipt is None:
        return None
    return {
        "game": receipt.observation.game,
        "trainer": receipt.observation.trainer.model_dump(mode="json"),
    }
# 2026-11-17: sides a Launcher fulfils by itself, how often it looks, and how
# long a side that needs assistance waits before another automatic attempt.
AUTO_TRANSFER_OBLIGATIONS = ("DONOR_PHYSICAL_PENDING", "RECIPIENT_PHYSICAL_PENDING")
AUTO_TRANSFER_SECONDS = 30
AUTO_TRANSFER_HOLD_SECONDS = 600
TRANSIENT_TRANSFER_ERRORS = (
    "Hay una lectura o sincronización en curso. Espera y vuelve a intentarlo.",
    "Debes cerrar el juego antes de aplicar esta operación.",
)
TRANSFER_COMMANDS = (
    "transfer_prepare",
    "transfer_apply",
    "transfer_fulfil",
    "transfer_cancel",
    "transfer_refresh",
)


def _write_recovery_exists(directory):
    """Absent/empty infrastructure is not an uncertain physical operation."""
    try:
        if directory.is_symlink() or directory.is_junction():
            return True
        if not directory.exists():
            return False
        for child in directory.iterdir():
            if (
                child.name == "write-backups"
                and not child.is_symlink()
                and not child.is_junction()
                and child.is_dir()
                and not any(child.iterdir())
            ):
                continue
            return True
        return False
    except OSError:
        return True


class LauncherRuntime:
    def __init__(
        self,
        profile,
        inspector,
        *,
        client=None,
        token_store=None,
        start=True,
        discover=False,
        log=None,
    ):
        # Emulator discovery at start is for the real Launcher only (stdio).
        self.discover_on_start = discover
        self.log = log or logging.getLogger("pokeapp.core")
        self._logged_failure = None
        self.core = LauncherCore(profile, inspector)
        self.client = client or BackendClient(PRODUCTION_API)
        self.session = LauncherSession(self.client)
        self.tokens = token_store or TokenStore(self.core.profile)
        self.store = TrustedStore(self.core.journal)
        self.lock = threading.Lock()
        self.save_activity = SaveActivityGate()
        writer = None
        write_directory = self.core.profile / "writes"
        had_recovery_material = _write_recovery_exists(write_directory)
        executable = getattr(inspector.parser, "executable", None)
        try:
            # Listing/exporting verified backups never requires a native parser.
            writer = LocalWriteEngine(
                write_directory,
                PkhexProcessWriter(executable) if executable is not None else None,
            )
        except Exception:  # fail closed on unreadable local recovery state
            pass
        self.writes = LocalWriteController(
            self.save_activity,
            lambda: self.core.config.selected_save,
            writer,
            on_verified=self._invalidate_written_save,
        )
        if writer is None and had_recovery_material:
            self.save_activity.recovery_required = True
        if writer is not None:
            try:
                if pending_badge_eggs(writer):
                    self.save_activity.recovery_required = True
            except Exception:  # an unreadable reward journal never enables sync
                self.save_activity.recovery_required = True
        self.stop = threading.Event()
        # A new local change or a web token request runs the cloud step now
        # instead of at its next 30 s turn.
        self._cloud_wake = threading.Event()
        self.next_cloud_refresh = 0.0
        self.local_commands, self.cloud_commands = Queue(maxsize=1), Queue(maxsize=1)
        self.write_commands = Queue(maxsize=1)
        self._next_training_recovery = 0.0
        self._next_item_correction = 0.0
        self._next_badge_eggs = 0.0
        self._badge_egg_flows = {}
        self._badge_egg_review_principal = None
        self._badge_egg_review_listing = None
        self._badge_egg_review_sid = None
        self._badge_egg_review_until = self._badge_egg_review_next = 0.0
        # Owner rule 2026-11-17: a decided robbery is applied without asking.
        self._next_auto_transfer = 0.0
        self._next_session_keep = 0.0
        self._auto_transfer_hold: dict[str, float] = {}
        self.value = {
            "transfer_auto": None,
            "local_status": "NO_SAVE",
            "receipt_id": None,
            "observation": None,
            "selected_save": self.core.config.selected_save,
            "principal": None,
            "cloud": None,
            "cloud_status": "OFFLINE",
            "last_online": 0,
            # Last time PokeApp confirmed this save is the current one.
            "last_synced": None,
            "auth_status": "LOGIN_REQUIRED",
            "cloud_sync": False,
            # PokeApp's receipt for the selected save as the trainer's active
            # save (personal record), and for the active season when it uses it.
            "cloud_receipt": None,
            "season_receipt": None,
            # True only while bytes are actually being sent; connectivity is
            # cloud_status alone, so the UI never flickers every cycle.
            "syncing": False,
            "outbox": {"pending": 0, "paused": 0},
            "error": None,
            "error_detail": None,
            # The kind of network failure behind BACKEND_UNAVAILABLE
            # (TLS_UNTRUSTED, ConnectTimeout…), never its text.
            "error_cause": None,
            "write_error": None,
            "transfer_result": None,
            "quick_items": None,
            "quick_item_error": None,
            "quick_item_result": None,
            # Counts finished quick-item steps, so the same refusal twice is
            # still told twice.
            "quick_item_seq": 0,
            # 072: paid Shop objects waiting for the bag, the last delivery and
            # its refusal; the sequence counts finished steps like quick items.
            "deliveries": None,
            "delivery_error": None,
            "delivery_result": None,
            "delivery_seq": 0,
            "training": None,
            "training_error": None,
            "training_result": None,
            "training_seq": 0,
            # «Felicidad máxima»: the read party, the last verified change and
            # its refusal; the sequence counts finished steps like quick items.
            "friendship": None,
            "friendship_error": None,
            "friendship_result": None,
            "friendship_seq": 0,
            # «Caja 4»: how the last click ended ({ok, message, …}).
            "box_level_result": None,
            "box_level_seq": 0,
            # «Revivir Pokémon»: dead Pokémon read from the save, the last
            # finished operation and its refusal; sequence as in quick items.
            "revive": None,
            "revive_error": None,
            "revive_result": None,
            "revive_seq": 0,
            "badge_eggs": None,
            "badge_eggs_seq": 0,
            "emulator_saves": [],
            # What the last search checked, so «no saves» can say why.
            "discovery": None,
            # Automatic save choice: PENDING | NONE | AUTO_SELECTED | CHOOSE | KEPT.
            "save_choice": {"status": "PENDING", "count": 0},
            "backend_origin": self.client.origin,
        }
        # Short-lived access token for the Launcher's own web view. Kept out of
        # self.value: state() goes to the renderer, this goes to main only.
        self._web_token = None
        self._web_token_wanted = False
        # Set the moment a logout is requested, before the cloud loop runs it,
        # so the web can never be handed the session it just signed out of.
        self._web_signed_out = False
        self.receipt = None
        self.watch = None
        self._load_local()
        try:
            self.tokens.load(self.client.origin, self.session)
            if self.session._principal:
                tid = self.session._principal.trainer_id
                self.value.update(
                    principal=self.session._principal.model_dump(),
                    cloud=self.store.cache(self.client.origin, tid),
                    auth_status="STALE",
                    cloud_sync=self.store.enabled(self.client.origin, tid),
                )
        except (OSError, ValueError, KeyError):
            self.session.logout()
            self.value["error"] = "LOGIN_REQUIRED"
        self.threads = []
        if start:
            for target in (self._local_loop, self._cloud_loop):
                thread = threading.Thread(target=target, daemon=True)
                thread.start()
                self.threads.append(thread)

    def _patch(self, **fields):
        with self.lock:
            self.value.update(fields)

    def state(self, known_receipt=None):
        with self.lock:
            if self.session._principal is not self._badge_egg_review_principal:
                self.value["badge_eggs"] = None
                self._badge_egg_review_listing = None
                self._badge_egg_review_until = 0
            result = {k: v for k, v in self.value.items() if k != "observation"}
            if known_receipt != self.value["receipt_id"] or known_receipt is None:
                result["observation"] = self.value["observation"]
            result = deepcopy(result)
        result["cloud_stale"] = (
            result["auth_status"] != "VERIFIED"
            or time.time() - result["last_online"] > 90
            or result["cloud_status"] == "OFFLINE"
        )
        if time.time() - result["last_online"] > 90 and not result["syncing"]:
            result["cloud_status"] = "OFFLINE"
        result["write"] = self.writes.state()
        engine = getattr(self.writes, "engine", None)
        result["write"]["transfer_application_enabled"] = engine is not None and (
            type(getattr(engine, "capability", None)) is EngineeringCapability
            or (engine.allows("transfer_remove") and engine.allows("transfer_insert"))
        )
        result["emulator"] = qualification_status()
        return result

    def command(self, name, args=None):
        args = args or {}
        if not isinstance(args, dict):
            raise ValueError("invalid_command_arguments")
        if name == "state":
            return self.state(args.get("known_receipt"))
        if name in (
            "write_confirm",
            "write_reconcile",
            "export_prepare",
            "export_confirm",
            "export_reconcile",
            "backup_list",
            "backup_export",
            "backup_restore",
        ):
            if name in ("backup_export", "backup_restore"):
                expected = (
                    {"operation_id", "destination", "role"}
                    if name == "backup_export"
                    else {
                        "operation_id",
                        "closed_emulator_confirmed",
                        "restore_confirmed",
                    }
                )
                if (
                    set(args) != expected
                    or not isinstance(args.get("operation_id"), str)
                    or len(args["operation_id"]) != 36
                ):
                    raise ValueError("invalid_backup_arguments")
                if name == "backup_export" and (
                    args["role"] not in ("original", "before_restore", "daily")
                    or not isinstance(args["destination"], str)
                    or not 1 <= len(args["destination"]) <= 4096
                ):
                    raise ValueError("invalid_backup_destination")
                if name == "backup_restore" and (
                    args["closed_emulator_confirmed"] is not True
                    or args["restore_confirmed"] is not True
                ):
                    raise ValueError("restore_confirmation_required")
            elif name == "write_confirm":
                state = self.writes.state()
                if (
                    set(args) != {"operation_id", "closed_emulator_confirmed"}
                    or args["closed_emulator_confirmed"] is not True
                    or not state["can_confirm"]
                    or args["operation_id"] != state["operation_id"]
                ):
                    raise ValueError("write_confirmation_required")
            elif name == "export_prepare":
                if (
                    set(args) - {"destination", "intent", "closed_emulator_confirmed"}
                    or not isinstance(args.get("destination"), str)
                    or not args["destination"]
                    or len(args["destination"]) > 4096
                    or not isinstance(args.get("intent"), dict)
                    or args.get("closed_emulator_confirmed") is not True
                ):
                    raise ValueError("invalid_export_destination")
            elif name == "export_confirm":
                if (
                    set(args) != {"operation_id", "closed_emulator_confirmed"}
                    or not isinstance(args["operation_id"], str)
                    or args["closed_emulator_confirmed"] is not True
                ):
                    raise ValueError("invalid_export_operation")
            elif args:
                raise ValueError("unexpected_recovery_arguments")
            try:
                self.write_commands.put_nowait((name, dict(args)))
            except Full:
                return {"status": "BUSY"}
            return {"status": "QUEUED"}
        if name == "web_session":
            if args:
                raise ValueError("unexpected_web_session_arguments")
            with self.lock:
                token = self._web_token
                if self._web_signed_out:
                    return {"status": "LOGIN_REQUIRED"}
            if token and token["expires_at"] > time.time() + 300:
                return {"status": "OK", **token}
            # Ask the cloud loop for a fresh token now; main retries shortly.
            self._web_token_wanted = True
            self.next_cloud_refresh = 0
            self._cloud_wake.set()
            return {
                "status": "PENDING" if self.session._principal else "LOGIN_REQUIRED"
            }
        if name == "discover_saves":
            from app.launcher.discovery import discover_emulator_saves

            if args:
                raise ValueError("unexpected_discovery_arguments")
            found, report = discover_emulator_saves()
            self._patch(discovery=report)
            auto = self._choose_save(found)
            if auto:
                try:
                    self.local_commands.put_nowait(
                        ("select", {"path": found[0]["path"]})
                    )
                except Full:
                    return {"status": "BUSY"}
            # The list itself goes back with the answer: the selector never
            # opens on a state poll that predates this search.
            with self.lock:
                choice = deepcopy(self.value["save_choice"])
            return {
                "status": "DONE",
                "count": len(found),
                "auto_selected": auto,
                "saves": found,
                "discovery": report,
                "save_choice": choice,
            }
        if name == "select_discovered":
            with self.lock:
                known = {s["path"] for s in self.value["emulator_saves"]}
            if set(args) != {"path"} or args["path"] not in known:
                raise ValueError("invalid_selection")
            name = "select"
        if name in QUICK_COMMANDS:
            if name == "quick_items_refresh":
                valid = args == {}
            elif name == "quick_item_apply":
                # One click: the core itself checks that no emulator runs and
                # that the file is free, then backs up, writes and verifies.
                valid = (
                    set(args) == {"item", "quantity"}
                    and args["item"] in ("rare_candy", "heart_scale")
                    and type(args["quantity"]) is int
                    and 1 <= args["quantity"] <= 9999
                )
            else:
                valid = (
                    set(args) == {"item", "quantity", "closed_emulator_confirmed"}
                    and args["item"] in ("rare_candy", "heart_scale")
                    and type(args["quantity"]) is int
                    and 1 <= args["quantity"] <= 9999
                    and args["closed_emulator_confirmed"] is True
                )
            if not valid:
                raise ValueError("invalid_quick_item_arguments")
            try:
                self.write_commands.put_nowait((name, dict(args)))
            except Full:
                return {"status": "BUSY"}
            return {"status": "QUEUED"}
        if name == "badge_eggs_review":
            if args:
                raise ValueError("unexpected_badge_egg_review_arguments")
            try:
                self.write_commands.put_nowait((name, {}))
            except Full:
                return {"status": "BUSY"}
            self._patch(badge_eggs=badge_egg_view(None, "CHECKING"))
            return {"status": "QUEUED"}
        if name == "box_level_apply":
            # No argument: the box and the level are never the caller's choice.
            if args:
                raise ValueError("unexpected_box_level_arguments")
            try:
                self.write_commands.put_nowait((name, {}))
            except Full:
                return {"status": "BUSY"}
            return {"status": "QUEUED"}
        if name in FRIENDSHIP_COMMANDS:
            # One exact place: a party slot (no box) or a PC box and slot.
            valid = args == {} if name == "friendship_refresh" else (
                set(args) == {"location", "box_index", "slot_index", "pokemon_sha256"}
                and friendship_place(args["location"], args["box_index"], args["slot_index"])
                and isinstance(args["pokemon_sha256"], str)
                and len(args["pokemon_sha256"]) == 64
                and all(c in "0123456789abcdef" for c in args["pokemon_sha256"])
            )
            if not valid:
                raise ValueError("invalid_friendship_arguments")
            try:
                self.write_commands.put_nowait((name, dict(args)))
            except Full:
                return {"status": "BUSY"}
            return {"status": "QUEUED"}
        if name in REVIVE_COMMANDS:
            valid = args == {} if name == "revive_refresh" else (
                set(args) == {"purchase_id", "pokemon_entity_id"}
                and all(isinstance(v, str) and len(v) == 36 for v in args.values())
            )
            if not valid:
                raise ValueError("invalid_revive_arguments")
            try:
                self.write_commands.put_nowait((name, dict(args)))
            except Full:
                return {"status": "BUSY"}
            return {"status": "QUEUED"}
        if name in TRAINING_COMMANDS:
            if not (args == {} if name == "training_list" else valid_training_arguments(args)):
                raise ValueError("invalid_training_arguments")
            try:
                self.write_commands.put_nowait((name, dict(args)))
            except Full:
                return {"status": "BUSY"}
            return {"status": "QUEUED"}
        if name in DELIVERY_COMMANDS:
            if name == "deliveries_refresh":
                valid = args == {}
            else:
                valid = (
                    set(args) == {"purchase_id", "item"}
                    and isinstance(args["purchase_id"], str)
                    and len(args["purchase_id"]) == 36
                    and args["item"] in BAG_ITEMS
                )
            if not valid:
                raise ValueError("invalid_delivery_arguments")
            try:
                self.write_commands.put_nowait((name, dict(args)))
            except Full:
                return {"status": "BUSY"}
            return {"status": "QUEUED"}
        if name in TRANSFER_COMMANDS:
            expected = (
                {"authorization_id", "closed_emulator_confirmed"}
                if name in ("transfer_prepare", "transfer_apply", "transfer_fulfil")
                else {"authorization_id"}
            )
            if (
                set(args) != expected
                or not isinstance(args["authorization_id"], str)
                or len(args["authorization_id"]) != 36
                or args.get("closed_emulator_confirmed", True) is not True
            ):
                raise ValueError("invalid_transfer_arguments")
            try:
                self.write_commands.put_nowait((name, dict(args)))
            except Full:
                return {"status": "BUSY"}
            return {"status": "QUEUED"}
        if name not in ("select", "login", "logout", "retry", "sync"):
            raise ValueError("command_not_supported")
        if name == "select" and (
            not isinstance(args.get("path"), str) or len(args["path"]) > 4096
        ):
            raise ValueError("invalid_selection")
        if name == "select":
            # A file that cannot be a save is refused now, with its reason,
            # instead of failing silently in the background reader.
            try:
                SaveSource.enroll(Path(args["path"]))
            except SaveError as exc:
                raise ValueError(exc.code.value.lower()) from None
        if name == "login" and (
            not isinstance(args.get("trainer"), str)
            or not 1 <= len(args["trainer"]) <= 128
            or not isinstance(args.get("pin"), str)
            or not 4 <= len(args["pin"]) <= 32
        ):
            raise ValueError("invalid_login")
        queue = (
            self.local_commands if name in ("select", "sync") else self.cloud_commands
        )
        if name == "logout":
            with self.lock:
                self._web_token = None
                self._web_token_wanted = False
                self._web_signed_out = True
                self.value.update(training=None, training_error=None, training_result=None)
        try:
            queue.put_nowait((name, args))
        except Full:
            return {"status": "BUSY"}
        return {"status": "QUEUED"}

    def _load_local(self):
        # Cached local inspection remains useful when the configured file is missing.
        path = self.core.config.selected_save
        self.watch = None
        self.receipt = None
        if not path:
            return
        source = SaveSource(
            Path(path)
        )  # cache key only; reads still use enroll/verified_path
        self.receipt = self.core.journal.head(source)
        if self.receipt:
            self._patch(
                receipt_id=self.receipt.id,
                observation=self.receipt.observation.model_dump(mode="json"),
                local_status="CACHED",
            )
        self.watch = SaveWatchService(
            self.core.sync,
            source,
            # A metadata check is one stat (~0.3 ms), a full read 2-8 ms and a
            # parse ~0.2 s (measured 2026-10-29): a save is seen within 1 s and
            # read once it stays identical for 0.75 s, even on profiles that
            # still store the old 5 s / 1 s values.
            poll_seconds=min(1.0, self.core.config.poll_seconds),
            debounce_seconds=min(0.75, self.core.config.debounce_seconds),
        )

    def _auto_consent(self, trainer_id):
        """Owner decisions (2026-10-27, 2026-10-28): signing in is the consent
        to sync the selected save automatically — also on a shared PC; there
        is no manual sync. A save of another in-game trainer is still refused
        by the server for a season (SAVE_TRAINER_MISMATCH)."""
        self.store.enable(self.client.origin, trainer_id)
        return True

    def _new_saves(self, found):
        """Candidates this Launcher has not listed before (path hashes only).

        The first discovery sets the baseline, so nothing counts as new then."""
        path = self.core.profile / "known-saves.json"
        key = lambda f: hashlib.sha256(
            os.path.normcase(f["path"]).encode("utf-8")
        ).hexdigest()
        try:
            known = set(json.loads(path.read_text(encoding="utf-8"))[:64])
            baseline = False
        except (OSError, ValueError, TypeError):
            known, baseline = set(), True
        selected = self.core.config.selected_save
        new = [
            f
            for f in found
            if key(f) not in known and f["path"] != selected and not baseline
        ]
        try:
            path.write_text(
                json.dumps(sorted(known | {key(f) for f in found})[:64]),
                encoding="utf-8",
            )
        except OSError:
            pass
        return new

    def _choose_save(self, found):
        """Owner rule: one valid candidate is chosen automatically; several ask.

        A remembered save is never replaced: other or new candidates only raise
        a notice. Discovery lists and stats files; it never opens them."""
        new = self._new_saves(found)
        selected = self.core.config.selected_save
        if selected:
            others = [f for f in found if f["path"] != selected]
            # A remembered file that is gone (renamed, moved, emulator
            # reinstalled) is said plainly instead of failing every read.
            missing = not Path(selected).is_file()
            choice = {
                "status": "MISSING" if missing else "KEPT",
                "count": len(others),
                "new": len(new),
            }
        elif len(found) == 1:
            choice = {"status": "AUTO_SELECTED", "count": 1, "new": 0}
        else:
            choice = {
                "status": "CHOOSE" if found else "NONE",
                "count": len(found),
                "new": len(new),
            }
        self._patch(emulator_saves=found, save_choice=choice)
        return choice["status"] == "AUTO_SELECTED"

    def _discover_on_start(self):
        from app.launcher.discovery import discover_emulator_saves

        try:
            found, report = discover_emulator_saves()
        except OSError:
            found, report = [], None
        self._patch(discovery=report)
        if self._choose_save(found):
            self.local_commands.put_nowait(("select", {"path": found[0]["path"]}))

    def _local_loop(self):
        if self.discover_on_start:
            try:
                self._discover_on_start()
            except Exception:  # noqa: BLE001 - discovery is a convenience only
                self._patch(save_choice={"status": "NONE", "count": 0})
        while not self.stop.wait(0.1):
            # A failed write/quick command never marks the save itself as
            # unreadable: each step reports on its own line.
            try:
                self._write_step()
            except SaveBusy:
                pass
            except Exception:  # noqa: BLE001 - sanitized local boundary
                self._patch(write_error=self._unexpected_write_failure())
            try:
                self._auto_item_correction_step()
            except SaveBusy:
                pass
            except Exception:  # an automatic repair never stops local reads
                self._settle_recovery()
            try:
                self._auto_transfer_step()
            except SaveBusy:
                pass
            except Exception:  # noqa: BLE001 - automatic delivery never stops the loop
                self._patch(transfer_auto=None)
            try:
                self._auto_badge_egg_step()
            except SaveBusy:
                pass
            except Exception:  # silent rewards never stop reads or add UI alerts
                self._settle_recovery()
            if time.monotonic() >= self._next_training_recovery:
                self._next_training_recovery = time.monotonic() + 10
                try:
                    self._recover_training()
                except Exception:  # recovery uncertainty never enables sync
                    self._settle_recovery()
            try:
                self._local_step()
            except SaveBusy:
                continue  # a local physical write/recovery exclusively owns the save
            except Exception:  # noqa: BLE001 - sanitized local boundary
                self._patch(local_status="LOCAL_UNAVAILABLE")

    def _badge_egg_review_step(self):
        """Explicit review wakes the ordinary flow, without bypassing a guard."""
        self._badge_egg_review_principal = self.session._principal
        self._badge_egg_review_until = time.monotonic() + 120
        self._badge_egg_review_next = 0
        self._badge_egg_review_sid = self._badge_egg_review_listing = None
        self._badge_egg_review_checked_at = None
        if self.core.config.selected_save and not self.stop.is_set():
            # A newly earned badge may not be in the official head yet, even
            # when all previously known rewards are complete. Always ask the
            # ordinary read/upload path to check the current local bytes.
            self._enqueue_local()
            self.next_cloud_refresh = 0
            self._cloud_wake.set()
        if not self._session_usable():
            self._review_badge_egg_outcome({"status": "LOGIN_REQUIRED" if self.session._principal is None else "CONNECTING"})
            self.next_cloud_refresh = 0
            self._cloud_wake.set()
            return
        try:
            data = self._transfer_control()
            if self.session._principal is not self._badge_egg_review_principal:
                self._review_badge_egg_outcome({"status": "LOGIN_REQUIRED"})
                return
            if not data.get("season"):
                self._review_badge_egg_outcome({"status": "NO_SEASON"})
                return
            self._badge_egg_review_sid = data["season"]["id"]
            self._review_badge_egg_outcome({"status": "CHECKING"}, refresh=True)
            if self.session._principal is not self._badge_egg_review_principal:
                return
            if (self.value.get("badge_eggs") or {}).get("status") in ("ALL_DELIVERED", "NO_REWARDS"):
                return
            self._next_badge_eggs = 0
            self._auto_badge_egg_step()
        except (BackendError, WriteSafetyError, NativeWriteError, OSError) as error:
            self._review_badge_egg_outcome(badge_egg_error(error))
        except SaveBusy:
            self._review_badge_egg_outcome({"status": "BUSY"})
        except (ValueError, KeyError, TypeError):
            self._review_badge_egg_outcome({"status": "UNAVAILABLE"})

    def _review_badge_egg_outcome(self, outcome, *, refresh=False):
        """Review state exists only after a click, bound to that exact session."""
        principal = self._badge_egg_review_principal
        if self.session._principal is not principal:
            self._badge_egg_review_until = 0
            self._badge_egg_review_listing = None
            self._patch(badge_eggs=None)
            return
        if self._badge_egg_review_until <= 0 or time.monotonic() > self._badge_egg_review_until:
            return
        try:
            if (principal is not None and self._badge_egg_review_sid is not None
                and (refresh or time.monotonic() >= self._badge_egg_review_next)):
                listed = BadgeEggRemote(self.session, self._badge_egg_review_sid).list()
                if (self.session._principal is not principal
                    or listed.get("season_id") != self._badge_egg_review_sid
                    or listed.get("trainer_id") != principal.trainer_id):
                    raise ValueError("badge_egg_review_context_changed")
                # Validate/sanitize before retaining the own authoritative list.
                validated = badge_egg_view(listed, "CHECKING")
                self._badge_egg_review_listing = listed
                self._badge_egg_review_checked_at = validated["checked_at"]
                self._badge_egg_review_next = time.monotonic() + 5
            view = badge_egg_view(self._badge_egg_review_listing, outcome["status"], message=outcome.get("message"))
            view["checked_at"] = getattr(self, "_badge_egg_review_checked_at", None)
        except BackendError as error:
            view = badge_egg_view(None, **badge_egg_error(error))
        except (ValueError, KeyError, TypeError):
            view = badge_egg_view(None, "UNAVAILABLE")
        if self.session._principal is not principal:
            self._badge_egg_review_until = 0
            self._badge_egg_review_listing = None
            self._patch(badge_eggs=None)
            return
        with self.lock:
            self.value["badge_eggs"] = view
            self.value["badge_eggs_seq"] += 1

    def _auto_badge_egg_step(self):
        try:
            outcome = self._badge_egg_delivery_step()
        except (BackendError, WriteSafetyError, NativeWriteError, OSError) as error:
            outcome = badge_egg_error(error)
        except SaveBusy:
            outcome = {"status": "BUSY"}
        if outcome is not None:
            self._review_badge_egg_outcome(outcome, refresh=outcome.get("status") == "DELIVERED")

    def _badge_egg_delivery_step(self):
        """Owner-authorized badge eggs: closed/stable current save, no button.

        The normal trusted upload must accept these exact bytes before claim.
        Discovery only narrows the unattended path; native parsing and the
        server's current identity still determine the actual League save.
        """
        now = time.monotonic()
        if now < self._next_badge_eggs:
            return
        if not self.write_commands.empty() or self.stop.is_set():
            for flow in self._badge_egg_flows.values():
                flow.quiet.reset()
            return
        self._next_badge_eggs = now + 1
        engine = getattr(self.writes, "engine", None)
        if engine is None or not engine.allows("grant_badge_egg") or not self._session_usable():
            for flow in self._badge_egg_flows.values():
                flow.quiet.reset()
            return {"status": "UNAVAILABLE" if engine is None or not engine.allows("grant_badge_egg") else "LOGIN_REQUIRED" if self.session._principal is None else "CONNECTING"}
        principal = self.session._principal
        if principal is None:
            return {"status": "LOGIN_REQUIRED"}
        tid = principal.trainer_id

        def recovery_context_check():
            return bool(not self.stop.is_set() and self.session._principal is principal
                        and self.session._principal.trainer_id == tid)

        # Recovery is independent of cached season/UI state and also works
        # after a season ends. It only proves prior writes or releases unwritten
        # claims; it never restores or overwrites a progressed file.
        scopes = sorted({r["season_id"] for r in pending_badge_eggs(engine) if r["trainer_id"] == tid})
        for sid in scopes:
            recovering = LauncherBadgeEggs(self.writes, RewardEggRemote(self.session, sid), trainer_id=tid,
                stop=self.stop.is_set, recovery_context_check=recovery_context_check)
            settled = recovering.settle()
            if settled["completed"]:
                self._load_local()
                self.next_cloud_refresh = 0
                self._cloud_wake.set()
            if settled["waiting"]:
                self._next_badge_eggs = now + 10
                return {"status": "VERIFYING"}
        with self.lock:
            data = deepcopy((self.value.get("cloud") or {}).get("data")) or {}
        season, link, receipt = data.get("season"), data.get("season_link") or {}, self.receipt
        if (not season or not receipt or data.get("mandatory_sync") or link.get("status") != "BOUND"
            or link.get("identity") != save_identity(receipt)):
            for flow in self._badge_egg_flows.values():
                flow.quiet.reset()
            if not season:
                return {"status": "NO_SEASON"}
            if data.get("mandatory_sync"):
                return {"status": "TRANSFER_PENDING"}
            if not self.core.config.selected_save:
                return {"status": "SAVE_REQUIRED"}
            if link.get("status") != "BOUND":
                return {"status": "SAVE_UNBOUND"}
            if receipt is not None and link.get("identity") != save_identity(receipt):
                return {"status": "SAVE_NOT_CONFIRMED"}
            if 0 < self._badge_egg_review_until and time.monotonic() <= self._badge_egg_review_until:
                self._enqueue_local()
                self.next_cloud_refresh = 0
                self._cloud_wake.set()
            return {"status": "SYNCING"}
        sid, expected = season["id"], save_identity(receipt)
        game, trainer = expected["game"], expected["trainer"]
        trainer_key = hashlib.sha256("\0".join((game, trainer["name"], str(trainer["tid"]), str(trainer["sid"]),
            str(trainer["gender"]), str(trainer["language"]))).encode()).hexdigest()
        selected = self.core.config.selected_save

        def context_check():
            if (self.stop.is_set() or self.core.config.selected_save != selected
                or self.session._principal is not principal or self.session._principal.trainer_id != tid):
                return False
            from app.launcher.discovery import discover_emulator_saves
            found, _report = discover_emulator_saves()
            return qualified_emulator_path(selected, game, found)

        def canonical(source_hash):
            current = self.receipt
            if (current is None or current.fingerprint.sha256 != source_hash
                or save_identity(current) != expected or self.core.config.selected_save != selected):
                return False
            accepted = self.store.receipt(self.client.origin, tid, sid, source_hash)
            return bool(accepted and accepted.is_current and accepted.sha256 == source_hash
                and accepted.season_id == sid and accepted.trainer_id == tid)

        key = (sid, tid, selected, game, trainer_key)
        flow = self._badge_egg_flows.get(key)
        if flow is None:
            self._badge_egg_flows.clear()
            flow = LauncherBadgeEggs(self.writes, RewardEggRemote(self.session, sid), trainer_id=tid,
                stop=self.stop.is_set, context_check=context_check,
                recovery_context_check=recovery_context_check)
            self._badge_egg_flows[key] = flow
        else:
            flow.context_check = context_check
            flow.recovery_context_check = recovery_context_check
        try:
            if 0 < self._badge_egg_review_until and time.monotonic() <= self._badge_egg_review_until:
                engine.files.assert_closed(True)
                if not context_check():
                    flow.quiet.reset()
                    return {"status": "SAVE_NOT_CONFIRMED"}
            result = flow.poll(game=game, trainer_key=trainer_key, canonical_receipt=canonical)
            if result["status"] == "NEEDS_SYNC":
                # A refused upload stays refused. If the server already holds
                # these exact bytes as current, only recover its existing proof;
                # never renew the old CAS or upload that row again.
                current = self.receipt
                row = self.store.blocked_receipt_candidate(self.client.origin, tid, sid,
                    current.fingerprint.sha256) if current is not None else None
                if row is not None and row["digest"] == observation_digest(current.observation, current.parser_version):
                    snapshot = flow.quiet.capture()

                    def still_current():
                        local = self.receipt
                        with self.lock:
                            cloud = deepcopy((self.value.get("cloud") or {}).get("data")) or {}
                        bound = cloud.get("season_link") or {}
                        if (not context_check() or self.session._principal is not principal
                            or (cloud.get("season") or {}).get("id") != sid or cloud.get("mandatory_sync")
                            or bound.get("status") != "BOUND" or bound.get("identity") != expected
                            or local is None or local.fingerprint.sha256 != snapshot.sha256
                            or local.parser_version != current.parser_version or save_identity(local) != expected):
                            return False
                        flow.quiet.require_current(snapshot)
                        return True

                    recovered = recover_blocked_readback(self.session, self.store, row,
                        selected_hash=snapshot.sha256, parser_version=current.parser_version, still_current=still_current)
                    if recovered is not None:
                        flow.quiet.reset()
                    self._next_badge_eggs = now + 10
                # This queues only current local bytes through the established
                # source parser/CAS; no cloud snapshot is written onto the file.
                self._enqueue_local()
                self.next_cloud_refresh = 0
                self._cloud_wake.set()
            elif result["status"] in ("COMPLETED", "WRITTEN"):
                self._load_local()
                self.next_cloud_refresh = 0
                self._cloud_wake.set()
            elif result["status"] in ("IDLE", "BOX_FULL", "WAITING"):
                flow.quiet.reset()
                self._next_badge_eggs = now + 30
            return {"status": {"NEEDS_SYNC": "SYNCING", "QUIET_WAIT": "WAITING_STABLE",
                "COMPLETED": "DELIVERED", "WRITTEN": "VERIFYING", "WAITING": "BUSY"}.get(result["status"], result["status"])}
        except (BackendError, WriteSafetyError, NativeWriteError, OSError) as error:
            # Offline/full/changed/open/wrong save simply waits. Only a durable
            # outstanding claim or uncertain physical journal keeps sync paused.
            flow.quiet.reset()
            self._next_badge_eggs = now + 10
            return badge_egg_error(error)

    def _auto_item_correction_step(self):
        """Apply an owner-authorized Shop repair when its save is safely closed.

        Pending/unclaimed repairs never pause ordinary sync: a progressed local
        source first needs its normal trusted upload. Written repairs recover
        from their journal before any fresh attempt, even without a local read.
        """
        now = time.monotonic()
        if now < self._next_item_correction or not self.write_commands.empty():
            return
        self._next_item_correction = now + 10
        engine = getattr(self.writes, "engine", None)
        if engine is None or not engine.allows("correct_item_delivery") or not self._session_usable():
            return
        with self.lock:
            data = deepcopy((self.value.get("cloud") or {}).get("data")) or {}
        season = data.get("season")
        principal = self.session._principal
        if principal is None:
            return
        # A logout/login or missing cloud cache cannot strand a written repair:
        # sync is paused until its receipt settles, so recover its recorded scope
        # directly rather than waiting for the cloud read that the gate blocks.
        with engine._db() as db:
            recorded = []
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='correction_bindings'").fetchone():
                recorded = [json.loads(row[0]) for row in db.execute("SELECT record FROM correction_bindings")]
        scopes = {r["season_id"] for r in recorded if r["trainer_id"] == principal.trainer_id
                  and r["state"] not in ("COMPLETED", "RELEASED")}
        for sid in sorted(scopes):
            recovering = LauncherItemCorrections(self.writes, CorrectionRemote(self.session, sid),
                trainer_id=principal.trainer_id)
            result = recovering.settle()
            if result["completed"]:
                self._patch(quick_items=None)
                self._load_local()
                self.next_cloud_refresh = 0
                self._cloud_wake.set()
            if result["waiting"]:
                return
        if not season:
            return
        flow = LauncherItemCorrections(self.writes, CorrectionRemote(self.session, season["id"]),
            trainer_id=principal.trainer_id)
        try:
            settled = flow.settle()
            if settled["completed"]:
                self._patch(quick_items=None)
                self._load_local()
                self.next_cloud_refresh = 0
                self._cloud_wake.set()
            if settled["waiting"]:
                return
            link = data.get("season_link") or {}
            if (link.get("status") != "BOUND" or not self.receipt
                or link.get("identity") != save_identity(self.receipt)):
                return
            for correction in flow.remote.list().get("items") or []:
                if correction.get("status") != "PENDING":
                    continue
                result = flow.apply(correction)
                if result["status"] in ("COMPLETED", "WRITTEN"):
                    self._patch(quick_items=None)
                    self._load_local()
                    self.next_cloud_refresh = 0
                    self._cloud_wake.set()
                break  # one physical change per turn
        except BackendError as error:
            if error.detail == "CORRECTION_SOURCE_NOT_SYNCED":
                self.next_cloud_refresh = 0
                self._cloud_wake.set()
        except (SaveBusy, WriteSafetyError, NativeWriteError):
            # Busy emulators/locked files defer to the next turn. No restore,
            # UI approval, speculative replacement or loss of local progress.
            return

    def _auto_transfer_step(self):
        """Owner rule 2026-11-17: robbery delivery needs no request or button.

        As soon as PokeApp has decided a robbery, each Launcher fulfils its own
        side by itself (the robber receives, the victim's save gives it up),
        through exactly the same safe path as the manual button: closed
        emulator, verified backup, native verification and server proof. An
        open emulator or another write only postpones it; a side that needs
        assistance is not retried in a loop.
        """
        now = time.monotonic()
        if self.stop.is_set() or now < self._next_auto_transfer or not self.write_commands.empty():
            return
        self._next_auto_transfer = now + AUTO_TRANSFER_SECONDS
        engine = getattr(self.writes, "engine", None)
        if engine is None or not (
            engine.allows("transfer_remove") and engine.allows("transfer_insert")
        ):
            return
        if not self._session_usable():
            # The cloud loop renews it first; asking with an expired token
            # would only fail. Look again soon.
            self._next_auto_transfer = now + 5
            return
        with self.lock:
            cached = deepcopy((self.value.get("cloud") or {}).get("data")) or {}
        if ("transfers" in cached and not self.save_activity.recovery_required
            and not any(t.get("obligation") in AUTO_TRANSFER_OBLIGATIONS for t in cached["transfers"] or [])):
            return  # ordinary cloud refresh discovers new obligations
        # This is control metadata, not a save read/upload. A paused journal
        # must still discover its own pending obligations after restart, even
        # without an ordinary cloud cache or a cached local inspection.
        try:
            data = self._transfer_control()
        except BackendError:
            self._patch(transfer_auto=None)
            return
        if self.stop.is_set():
            return  # shutdown/update won while the control requests awaited
        if not data.get("season"):
            self._patch(transfer_auto=None)
            return
        # 1. A side this PC already applied only waits for PokeApp's proof: ask
        #    for it, and a proven side releases the pause by itself. The cloud
        #    read is paused meanwhile, so this never relies on the cached list.
        try:
            applied = [
                t["authorization_id"]
                for t in self.writes.open_transfers()
                if t["applied"]
            ]
        except Exception:  # noqa: BLE001 - an unreadable journal stays paused
            applied = []
        for aid in applied:
            if self._auto_transfer_hold.get(aid, 0.0) > now:
                continue
            self._transfer_step("transfer_refresh", {"authorization_id": aid}, context=data)
            with self.lock:
                result = self.value.get("transfer_result") or {}
            if result.get("status") in ("RECOVERY_REQUIRED", "BLOCKED_UNCERTAIN"):
                self._auto_transfer_hold[aid] = now + AUTO_TRANSFER_HOLD_SECONDS
            # Asking is silent: a pending proof is not an error for the trainer.
            self._patch(write_error=None)
        due = [
            t
            for t in data.get("transfers") or []
            if t.get("obligation") in AUTO_TRANSFER_OBLIGATIONS
            and t.get("authorization_id") not in applied
            and self._auto_transfer_hold.get(t.get("authorization_id"), 0.0) <= now
        ]
        if not due:
            self._patch(transfer_auto=None)
            return
        try:
            engine.files.assert_closed(True)
        except WriteSafetyError:
            self._patch(transfer_auto="EMULATOR_OPEN")
            return
        try:
            matches = self._transfer_selected_matches(data)
        except SaveBusy:
            return  # another read/write owns the file; retry next turn
        except (NativeWriteError, WriteSafetyError):
            self._patch(transfer_auto=None)
            return  # no verified current identity, so no change is attempted
        if not matches:
            self._patch(transfer_auto="WRONG_SAVE")
            return
        if self.stop.is_set():
            return  # never start a fresh delivery after shutdown was requested
        aid = due[0]["authorization_id"]
        self._patch(transfer_auto="APPLYING", write_error=None, transfer_result=None)
        self._transfer_step(
            "transfer_fulfil", {"authorization_id": aid, "closed_emulator_confirmed": True}, context=data
        )
        with self.lock:
            result = self.value.get("transfer_result") or {}
            error = self.value.get("write_error")
            wrong_save = self.value.get("transfer_auto") == "WRONG_SAVE"
        if wrong_save:
            return  # selecting the correct file can retry without a hold
        if error in TRANSIENT_TRANSFER_ERRORS:
            # A read in progress or a just-opened emulator: simply look again soon.
            self._patch(write_error=None)
        elif error is not None or result.get("status") in (
            "RECOVERY_REQUIRED",
            "BLOCKED_UNCERTAIN",
        ):
            # Needs a person (or the other side): try again much later, not in a loop.
            self._auto_transfer_hold[aid] = now + AUTO_TRANSFER_HOLD_SECONDS
        self._patch(transfer_auto=None)

    def _transfer_control(self):
        """Fresh authenticated metadata outside the ordinary save-read gate.

        No save, plan or proof is cached here. Native writes still fetch the
        exact own-side plan again through LauncherTransfers.
        """
        from uuid import UUID
        from pydantic import ValidationError
        from app.launcher.transfer import TransferAssignmentsWire

        principal = self.session._principal
        if principal is None:
            raise BackendError("LOGIN_REQUIRED")
        tid = principal.trainer_id
        seasons = self.session.request("GET", "/v1/read/seasons")
        if not isinstance(seasons, dict) or not isinstance(seasons.get("items"), list):
            raise BackendError("BACKEND_UNAVAILABLE")
        active = [s for s in seasons["items"] if isinstance(s, dict) and s.get("status") == "active"]
        if len(active) > 1 or (not active and seasons.get("next_offset") is not None):
            raise BackendError("BACKEND_UNAVAILABLE")
        data = {"_trainer_id": tid, "season": None, "season_link": None, "transfers": [], "mandatory_sync": False}
        if active:
            try:
                sid = str(UUID(active[0]["id"]))
            except (ValueError, KeyError, TypeError, AttributeError):
                raise BackendError("BACKEND_UNAVAILABLE") from None
            data["season"] = active[0]
            data["season_link"] = self._season_link(sid)
            if data["season_link"].get("status") not in ("NOT_PARTICIPANT", "CLOSED"):
                raw = self.session.request("GET", f"/v1/launcher/seasons/{sid}/transfers", missing=True)
                try:
                    listed = TransferAssignmentsWire.model_validate(raw) if raw is not None else None
                except ValidationError:
                    raise BackendError("BACKEND_UNAVAILABLE") from None
                if listed is not None and listed.transfer_enabled:
                    data["transfers"] = [dict(authorization_id=t.authorization_id, side=t.side,
                        status=t.status, obligation=t.obligation, mandatory=t.mandatory,
                        planned=t.intent is not None, claimed=t.claimed, apply_started=t.apply_started,
                        verified=t.verified, location=t.location()) for t in listed.items]
                    data["mandatory_sync"] = any(t["mandatory"] for t in data["transfers"])
        if self.session._principal is None or self.session._principal.trainer_id != tid:
            raise BackendError("LOGIN_REQUIRED")
        with self.lock:
            cloud = deepcopy(self.value.get("cloud")) or {}
            cached = cloud.get("data") or {}
            if ((cached.get("principal") or {}).get("trainer_id") not in (None, tid)
                or (cached.get("season") or {}).get("id") != (data["season"] or {}).get("id")):
                cached = {}
            cloud["data"] = {**cached, **{key: value for key, value in data.items() if not key.startswith("_")}}
            self.value["cloud"] = cloud
        return data

    def _transfer_selected_matches(self, data):
        """Read CURRENT bytes while paused; a missing cached receipt is not a
        different save. Identity is still bound by fresh server metadata and
        checked again by the native writer against the own-side plan.
        """
        from pydantic import ValidationError
        from app.save_parser.models import ParsedTrainer
        from app.save_parser.native_sizes import NATIVE_SIZES

        link = data.get("season_link") or {}
        identity = link.get("identity")
        if link.get("status") != "BOUND" or not isinstance(identity, dict):
            return False
        game = identity.get("game")
        if game not in NATIVE_SIZES:
            return False
        try:
            trainer = ParsedTrainer.model_validate(identity.get("trainer"))
        except ValidationError:
            return False
        expected_key = hashlib.sha256("\0".join((game, trainer.name, str(trainer.tid),
            str(trainer.sid), str(trainer.gender), str(trainer.language))).encode()).hexdigest()
        if not self.writes.selected():
            return False
        with self.writes._operation(recovery=True):
            engine = self.writes.engine
            engine.files.assert_closed(True)
            source = engine.files.read_path(Path(self.writes.selected()))
            read = engine.native.inventory(source)
            return (read["source_sha256"] == hashlib.sha256(source).hexdigest()
                and read["game"] == game and read["trainer_key"] == expected_key)

    def _transfer_step(self, name, args, *, context=None):
        from app.launcher.transfer import AuthenticatedTransferRemote, LauncherTransfers

        try:
            principal = self.session._principal
            with self.lock:
                data = deepcopy(context if context is not None else (self.value.get("cloud") or {}).get("data")) or {}
            season = data.get("season")
            if principal is None or not season:
                raise WriteSafetyError("TRANSFER_CONTEXT_UNAVAILABLE")
            if data.get("_trainer_id", principal.trainer_id) != principal.trainer_id:
                raise WriteSafetyError("TRANSFER_CONTEXT_UNAVAILABLE")
            if context is not None and self.stop.is_set():
                return
            # A robbery acts on the save this season uses, never on another
            # game the trainer happens to have selected.
            link = data.get("season_link") or {}
            wrong_save = (not self._transfer_selected_matches(data) if name == "transfer_fulfil"
                else name != "transfer_refresh" and link.get("status") == "BOUND"
                and link.get("identity") != save_identity(self.receipt))
            if context is not None and self.stop.is_set():
                return  # a native identity read can outlive the update request
            if wrong_save:
                self._patch(
                    transfer_auto="WRONG_SAVE",
                    write_error=(
                        "Este robo es sobre tu partida de la Liga ("
                        + GAME_NAMES.get(link.get("game"), "otra partida")
                        + "). Elígela en «Cambiar partida» y vuelve a intentarlo; "
                        "no se ha modificado nada."
                    )
                )
                return
            transfers = LauncherTransfers(
                self.writes,
                AuthenticatedTransferRemote(
                    self.session, season["id"], principal.trainer_id
                ),
                stopping=self.stop.is_set,
            )
            aid = args["authorization_id"]
            if name == "transfer_prepare":
                result = transfers.prepare(aid, closed_emulator_confirmed=True)
            elif name == "transfer_apply":
                result = transfers.apply(aid, closed_emulator_confirmed=True)
            elif name == "transfer_fulfil":
                result = transfers.fulfil(aid, closed_emulator_confirmed=True)
            elif name == "transfer_cancel":
                result = transfers.cancel(aid)
            else:
                result = transfers.refresh(aid)
            self._patch(write_error=None, transfer_result=result)
            if name == "transfer_fulfil" or result.get("completed"):
                self.next_cloud_refresh = 0  # the obligation state changes server-side
            if result["status"] == "COMMITTED":
                self.next_cloud_refresh = 0
                self._load_local()  # re-read the save the server now accepts
        except SaveBusy:
            self._patch(
                write_error="Hay una lectura o sincronización en curso. Espera y vuelve a intentarlo."
            )
        except BackendError:
            self._patch(
                write_error="PokeApp todavía no permite este paso: esperando al otro entrenador o a la verificación. Nada se ha confirmado."
            )
        except WriteSafetyError as error:
            if str(error) == "TRANSFER_STOPPING":
                self._patch(write_error=None)
                return
            if str(error) == "TRANSFER_NO_OPEN_OBLIGATION":
                # Already fulfilled (by this Launcher or proven meanwhile):
                # nothing to do and nothing to report; just look again.
                self._patch(write_error=None)
                self.next_cloud_refresh = 0
                return
            self._patch(
                write_error="La aplicación física de robos no está habilitada en este Launcher."
                if str(error) == "TRANSFER_APPLICATION_DISABLED"
                else "Debes cerrar el juego antes de aplicar esta operación."
                if str(error) == "EMULATOR_RUNNING"
                else "No se pudo continuar el robo. Mantén el emulador cerrado y conserva las copias."
            )
        except Exception:  # noqa: BLE001 - no native output, private path or journal data to UI
            self._patch(write_error=self._unexpected_write_failure())

    def _revive_unsettled(self):
        from app.launcher.item_use import SETTLED_STATES

        engine = getattr(self.writes, "engine", None)
        if engine is None:
            return False
        try:
            with engine._db() as db:
                if not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='item_use_bindings'"
                ).fetchone():
                    return False
                rows = db.execute("SELECT record FROM item_use_bindings").fetchall()
            return any(json.loads(r[0])["state"] not in SETTLED_STATES for r in rows)
        except Exception:  # noqa: BLE001 - an unreadable journal is handled by recovery
            return False

    def _deliveries_unsettled(self, trainer_id):
        engine = getattr(self.writes, "engine", None)
        if engine is None:
            return False
        try:
            with engine._db() as db:
                if not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='delivery_bindings'"
                ).fetchone():
                    return False
                rows = db.execute("SELECT record FROM delivery_bindings").fetchall()
            return any(
                (record := json.loads(row[0]))["trainer_id"] == trainer_id
                and record["state"] not in ("DELIVERED", "RELEASED")
                for row in rows
            )
        except Exception:  # noqa: BLE001 - a hint only; the panel still settles
            return False

    def _delivery_context(self):
        principal = self.session._principal
        with self.lock:
            data = (deepcopy(self.value.get("cloud")) or {}).get("data") or {}
        season = data.get("season")
        if principal is None or not season:
            raise WriteSafetyError("DELIVERY_CONTEXT_UNAVAILABLE")
        remote = DeliveryRemote(self.session, season["id"])
        flow = LauncherDeliveries(self.writes, remote, trainer_id=principal.trainer_id)
        return flow, remote, data.get("season_link") or {}

    def _training_context(self):
        principal = self.session._principal
        with self.lock:
            data = (deepcopy(self.value.get("cloud")) or {}).get("data") or {}
        season = data.get("season")
        if principal is None or not season:
            raise WriteSafetyError("TRAINING_CONTEXT_UNAVAILABLE")
        remote = TrainingRemote(self.session, season["id"])
        return LauncherTraining(self.writes, remote, trainer_id=principal.trainer_id), remote, data.get("season_link") or {}

    def _training_finished(self, result):
        self._patch(training_result={**result, "at": time.time_ns()})
        self.next_cloud_refresh = 0
        self._cloud_wake.set()
        self._load_local()

    def _recover_training(self):
        engine = self.writes.engine
        principal = self.session._principal
        if engine is None or principal is None:
            return
        with engine._db() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='training_bindings'").fetchone():
                return
            records = [json.loads(r[0]) for r in db.execute("SELECT record FROM training_bindings")]
        pending = [r for r in records if r["state"] not in ("APPLIED", "RELEASED") and r["trainer_id"] == principal.trainer_id]
        if not pending:
            return
        if any(r.status in ("PREPARED", "RECOVERY_REQUIRED") for r in engine.pending()):
            self.writes.reconcile()
        for sid in sorted({r["season_id"] for r in pending}):
            flow = LauncherTraining(self.writes, TrainingRemote(self.session, sid), trainer_id=principal.trainer_id)
            settled = flow.settle()
            for operation in settled["completed"]:
                record = next(r for r in pending if r["operation_id"] == operation)
                self._training_finished(dict(status="APPLIED", operation_id=operation, purchase_id=record["args"]["purchase_id"]))

    def _training_step(self, name, args):
        if name == "training_apply":
            self._patch(training_result=None)
        try:
            flow, remote, link = self._training_context()
            settled = flow.settle()
            if name == "training_apply":
                if link.get("status") != "BOUND" or link.get("identity") != save_identity(self.receipt):
                    raise WriteSafetyError("TRAINING_SAVE_NOT_BOUND")
                self._training_finished(flow.apply(args))
                settled = flow.settle()
            listing = remote.list()
            # Species IDs come from the same authorized server observation,
            # never from a nickname or an arbitrary image URL.
            import re
            for target in listing.get("targets") or []:
                pokemon = target.get("pokemon") or {}
                match = re.fullmatch(r"(?:Pokémon|PokÃ©mon|Pokemon|Species)\s*#?\s*(\d+)", str(pokemon.get("species", "")))
                if match:
                    pokemon["species_id"] = int(match[1])
            pending = {r["args"]["purchase_id"] for r in flow.pending()}
            reserved = {str(r.get("purchase_id")) for r in listing.get("operations", []) if r.get("status") == "RESERVED"}
            for item in listing.get("items") or []:
                item["state"] = "RECOVERING" if str(item["purchase_id"]) in pending else "ELSEWHERE" if str(item["purchase_id"]) in reserved else "READY"
            listing["application_enabled"] = flow.engine.allows("virtual_training") and link.get("status") == "BOUND"
            listing["waiting"] = settled["waiting"]
            self._patch(training=listing, training_error=None)
        except SaveBusy:
            self._patch(training_error="Otra operación está usando la partida. Espera unos segundos.")
        except (BackendError, WriteSafetyError, NativeWriteError) as error:
            code = getattr(error, "detail", None) or getattr(error, "code", None) or str(error)
            messages = {
                "TRAINING_NO_CHANGE": "Ese valor ya está al máximo o ya tiene esa naturaleza. La compra sigue disponible.",
                "TRAINING_LEGALITY_UNSUPPORTED": "Este cambio no es compatible con las restricciones de este Pokémon. No se ha modificado ni consumido nada.",
                "TRAINING_SAVE_NOT_BOUND": "Selecciona y sincroniza la partida vinculada a tu Liga antes de mejorar un Pokémon.",
                "TRAINING_RECOVERY_REQUIRED": "La mejora sigue pendiente de comprobar. La compra queda reservada; conserva las copias y vuelve a abrir el Launcher.",
                "TRAINING_CONTEXT_UNAVAILABLE": "Inicia sesión y espera a que se cargue tu Liga.",
                "STALE_SOURCE": "La partida ha cambiado. Sincronízala y selecciona de nuevo el Pokémon y la mejora.",
            }
            self._patch(training_error=messages.get(code) or QUICK_ERRORS.get(code) or "No se pudo confirmar la mejora. Conserva las copias; una operación pendiente mantiene su compra reservada.")
        except Exception:
            self._patch(training_error=self._unexpected_write_failure())
        finally:
            with self.lock:
                self.value["training_seq"] += 1

    def _delivery_view(self, flow, remote, waiting):
        """Paid objects still to deliver, from the server; each says whether
        it can be delivered here now (READY), is being recovered on this PC
        (RECOVERING) or was started on another one (ELSEWHERE)."""
        listing = remote.list()
        local = {r["purchase_id"] for r in flow.pending()} | set(waiting)
        game = self.receipt.observation.game if self.receipt else None
        items = []
        for item in listing.get("items") or []:
            reserved = item.get("reserved")
            state = "READY"
            if reserved:
                state = (
                    "RECOVERING"
                    if item["purchase_id"] in local
                    or reserved.get("operation_id") in local
                    else "ELSEWHERE"
                )
            items.append(
                {
                    "purchase_id": item["purchase_id"],
                    "name": item["name"],
                    "mode": item["mode"],
                    "state": state,
                    "options": [
                        {
                            "code": option["code"],
                            "name": option["name"],
                            "compatible": game in option["games"] if game else None,
                        }
                        for option in item.get("options") or []
                        if option.get("code") in BAG_ITEMS
                    ],
                }
            )
        return {
            "items": items,
            "league_game": listing.get("league_game"),
            "save_game": game,
            "application_enabled": flow.engine.allows("deliver_item"),
        }

    def _delivery_step(self, name, args):
        """Every finished step ends with the list or a reason, never neither."""
        if name == "delivery_apply":
            self._patch(delivery_result=None)
        try:
            flow, remote, link = self._delivery_context()
            waiting = flow.settle()
            if name == "delivery_apply":
                # The object goes to the save this season competes with.
                if link.get("status") != "BOUND":
                    raise WriteSafetyError("DELIVERY_SAVE_NOT_BOUND")
                if link.get("identity") != save_identity(self.receipt):
                    raise WriteSafetyError("DELIVERY_OTHER_GAME")
                result = flow.deliver(args["purchase_id"], args["item"])
                self._patch(quick_items=None)  # another version of the file now
                self._load_local()
                self.next_cloud_refresh = 0  # the new save syncs at once
                count = None
                try:
                    data = self.writes.engine.files.read_path(
                        Path(self.writes.selected())
                    )
                    reading = self.writes.engine.native.inventory(data, (args["item"],))
                    count = reading["items"][args["item"]]["count"]
                except Exception:  # noqa: BLE001 - the write itself is verified
                    pass
                self._patch(
                    delivery_result={
                        "purchase_id": args["purchase_id"],
                        "item": args["item"],
                        "name": BAG_ITEMS[args["item"]][1],
                        "status": result["status"],
                        "game": result["game"],
                        "count": count,
                        "at": int(time.time()),
                    }
                )
                waiting = flow.settle()
            self._patch(
                deliveries=self._delivery_view(flow, remote, waiting),
                delivery_error=None,
            )
        except SaveBusy:
            self._patch(
                delivery_error="Hay una lectura, sincronización u operación en curso. Espera unos segundos y vuelve a intentarlo."
            )
        except DeliveryRefused as error:
            self._patch(
                delivery_error=DELIVERY_ERRORS.get(
                    error.code, "PokeApp no permite entregar esta compra ahora."
                )
            )
        except BackendError as error:
            self._patch(
                delivery_error=DELIVERY_ERRORS["BACKEND_UNAVAILABLE"]
                if str(error) == "BACKEND_UNAVAILABLE"
                else DELIVERY_ERRORS.get(
                    error.detail or "", "PokeApp no permite entregar esta compra ahora."
                )
            )
        except (NativeWriteError, WriteSafetyError) as error:
            code = str(error) or getattr(error, "code", "")
            self._patch(
                delivery_error=DELIVERY_ERRORS.get(code)
                or QUICK_ERRORS.get(
                    code,
                    "No se pudo entregar el objeto. Tu partida no ha cambiado; vuelve a intentarlo.",
                )
            )
        except Exception:  # noqa: BLE001 - no native output, path or journal data to UI
            self._patch(delivery_error=self._unexpected_write_failure())
        finally:
            with self.lock:
                self.value["delivery_seq"] += 1

    def _settle_recovery(self):
        """After an unexpected failure, pause reads and sync only for a really
        uncertain physical write — the engine's journal or an open robbery
        binding says so — never for a preparation that left the save as it was."""
        engine = getattr(self.writes, "engine", None)
        try:
            pending = engine.pending() if engine is not None else ()
            self.save_activity.recovery_required = (
                any(r.status in ("RECOVERY_REQUIRED", "PREPARED") for r in pending)
                # The shared durable notice includes open badge-egg claims as
                # well as transfers/training/corrections, even after restart.
                or self.writes._transfer_notice() is not None
            )
        except Exception:  # noqa: BLE001 - an unreadable journal is uncertainty
            self.save_activity.recovery_required = True
        return self.save_activity.recovery_required

    def _unexpected_write_failure(self):
        if self._settle_recovery():
            return "No se pudo verificar la operación. La sincronización queda pausada hasta comprobarla."
        return "No se pudo completar la operación. Tu partida no ha cambiado; vuelve a intentarlo."

    def _quick_step(self, name, args):
        """Every finished step ends with counts or a reason, never neither:
        the panel's «Leyendo…» always resolves."""
        self._patch(quick_item_result=None)
        try:
            self._quick_attempt(name, args)
        except Exception:  # noqa: BLE001 - no native output, path or journal data to UI
            self._patch(quick_item_error=QUICK_READ_FAILED)
        finally:
            with self.lock:
                if (
                    self.value["quick_items"] is None
                    and self.value["quick_item_error"] is None
                    and self.value["quick_item_result"] is None
                ):
                    self.value["quick_item_error"] = QUICK_READ_FAILED
                self.value["quick_item_seq"] += 1

    def _quick_attempt(self, name, args):
        engine = self.writes.engine
        try:
            native = getattr(engine, "native", None)
            if native is None or not self.writes.selected():
                raise WriteSafetyError("NO_SELECTED_WRITE_TARGET")
            data = engine.files.read_path(Path(self.writes.selected()))
            enabled = engine.allows("add_item")
            if name == "quick_items_refresh":
                view = inventory_view(native, data)
                self._patch(
                    quick_items=view | {"application_enabled": enabled},
                    quick_item_error=None,
                )
                return
            if not enabled:
                raise WriteSafetyError("QUICK_ITEMS_DISABLED")
            intent = quick_item_intent(native, data, args["item"], args["quantity"])
            # Existing journal: verified backup, process check, readback, recovery.
            self.writes.offer(intent, closed_emulator_confirmed=True)
            if name == "quick_item_apply":
                self._apply_quick_item(intent, args)
            self._patch(quick_item_error=None, write_error=None)
        except SaveBusy:
            self._patch(
                quick_item_error="Hay una lectura o sincronización en curso. Espera unos segundos y vuelve a intentarlo."
            )
        except (NativeWriteError, WriteSafetyError) as error:
            self._patch(
                quick_item_error=QUICK_ERRORS.get(
                    str(error) or getattr(error, "code", ""),
                    "No se puede preparar el cambio. Revisa la partida seleccionada; no se ha modificado.",
                )
            )
        except Exception:  # noqa: BLE001 - no native output, path or journal data to UI
            # Reading the counts writes nothing: no recovery to settle.
            self._patch(
                quick_item_error=QUICK_READ_FAILED
                if name == "quick_items_refresh"
                else self._unexpected_write_failure()
            )

    def _apply_quick_item(self, intent, args):
        """The prepared change is applied at once: the engine re-checks that no
        emulator runs and that source, backup and staged bytes are exact, then
        re-reads the result natively. Anything else leaves the save as it was."""
        state = self.writes.state()
        if state["status"] != "AWAITING_CONFIRMATION" or not state["operation_id"]:
            raise WriteSafetyError("NATIVE_VERIFICATION_FAILED")
        operation = state["operation_id"]
        result = self.writes.confirm(operation, closed_emulator_confirmed=True)
        if result["status"] != "APPLIED_VERIFIED":
            error = None
            try:
                error = self.writes.engine.status(operation).error
            except Exception:  # noqa: BLE001 - the status below still decides
                pass
            if result["status"] == "RECOVERY_REQUIRED":
                raise RuntimeError("quick_item_recovery")
            raise WriteSafetyError(error or "NATIVE_VERIFICATION_FAILED")
        # Counts are re-read from the written file, never assumed.
        self._patch(quick_items=None)
        self._load_local()
        try:
            data = self.writes.engine.files.read_path(Path(self.writes.selected()))
            view = inventory_view(self.writes.engine.native, data)
        except Exception:  # noqa: BLE001 - the change itself is verified
            view = None
        if view is not None:
            self._patch(
                quick_items=view | {"application_enabled": True},
            )
        self._patch(
            quick_item_result={
                "item": args["item"],
                "quantity": args["quantity"],
                "game": intent.game,
                "at": int(time.time()),
            }
        )

    def _friendship_step(self, name, args):
        """Like quick items: every finished step ends with the party or a reason."""
        self._patch(friendship_result=None)
        try:
            self._friendship_attempt(name, args)
        except Exception:  # noqa: BLE001 - no native output, path or journal data to UI
            self._patch(friendship_error=FRIENDSHIP_READ_FAILED)
        finally:
            with self.lock:
                if (
                    self.value["friendship"] is None
                    and self.value["friendship_error"] is None
                    and self.value["friendship_result"] is None
                ):
                    self.value["friendship_error"] = FRIENDSHIP_READ_FAILED
                self.value["friendship_seq"] += 1

    def _friendship_attempt(self, name, args):
        engine = self.writes.engine
        try:
            native = getattr(engine, "native", None)
            if native is None or not self.writes.selected():
                raise WriteSafetyError("NO_SELECTED_WRITE_TARGET")
            data = engine.files.read_path(Path(self.writes.selected()))
            enabled = engine.allows(FRIENDSHIP_KIND)
            if name == "friendship_refresh":
                self._patch(
                    friendship=party_view(native, data) | {"application_enabled": enabled},
                    friendship_error=None,
                )
                return
            if not enabled:
                raise WriteSafetyError("FRIENDSHIP_DISABLED")
            intent = friendship_intent(
                native, data, args["slot_index"], args["pokemon_sha256"], box_index=args["box_index"]
            )
            # Existing journal: verified backup, process check, readback, recovery.
            self.writes.offer(intent, closed_emulator_confirmed=True)
            self._apply_friendship(intent)
            self._patch(friendship_error=None, write_error=None)
        except SaveBusy:
            self._patch(
                friendship_error="Hay una lectura o sincronización en curso. Espera unos segundos y vuelve a intentarlo."
            )
        except (NativeWriteError, WriteSafetyError) as error:
            self._patch(
                friendship_error=FRIENDSHIP_ERRORS.get(
                    str(error) or getattr(error, "code", ""),
                    "No se puede preparar el cambio. Revisa la partida seleccionada; no se ha modificado.",
                )
            )
        except Exception:  # noqa: BLE001 - no native output, path or journal data to UI
            self._patch(
                friendship_error=FRIENDSHIP_READ_FAILED
                if name == "friendship_refresh"
                else self._unexpected_write_failure()
            )

    def _apply_friendship(self, intent):
        """Applied at once after the engine re-checks the emulator, source,
        backup and staged bytes; the result is then re-read from the file."""
        state = self.writes.state()
        if state["status"] != "AWAITING_CONFIRMATION" or not state["operation_id"]:
            raise WriteSafetyError("NATIVE_VERIFICATION_FAILED")
        operation = state["operation_id"]
        result = self.writes.confirm(operation, closed_emulator_confirmed=True)
        if result["status"] != "APPLIED_VERIFIED":
            error = None
            try:
                error = self.writes.engine.status(operation).error
            except Exception:  # noqa: BLE001 - the status below still decides
                pass
            if result["status"] == "RECOVERY_REQUIRED":
                raise RuntimeError("friendship_recovery")
            raise WriteSafetyError(error or "NATIVE_VERIFICATION_FAILED")
        self._patch(friendship=None)
        self._load_local()
        location = intent.mutation["location"]
        box = intent.mutation.get("box_index")
        slot = intent.mutation["slot_index"]
        try:
            data = self.writes.engine.files.read_path(Path(self.writes.selected()))
            view = party_view(self.writes.engine.native, data)
            # Re-read in the same place: the Pokémon was changed where it is.
            member = friendship_member(view, location, box, slot)
        except Exception:  # noqa: BLE001 - the change itself is verified
            view = member = None
        if view is not None:
            self._patch(friendship=view | {"application_enabled": True})
        self._patch(
            friendship_result={
                "location": location,
                "box_index": box,
                "slot_index": slot,
                # Re-read from the written file, never assumed.
                "friendship": member["friendship"] if member else None,
                "readback_verified": bool(member) and member["friendship"] == MAX_FRIENDSHIP,
                "game": intent.game,
                "at": int(time.time()),
            }
        )

    def _box_level_step(self):
        """One click, one answer: the level reached or how to fix it."""
        raised = level = None
        try:
            raised, level = self._apply_box_level()
            message = (
                f"{raised} Pokémon de la Caja {LEVEL_BOX} {'subidos' if raised != 1 else 'subido'} al nivel {level}."
            )
        except SaveBusy:
            message = (
                "Tienes un cambio pendiente de comprobar en tu partida. Revísalo en Saves y Launcher y vuelve a pulsar."
                if self.save_activity.recovery_required
                else "El Launcher está leyendo o sincronizando tu partida. Espera unos segundos y vuelve a pulsar."
            )
        except (NativeWriteError, WriteSafetyError) as error:
            code = str(error) or getattr(error, "code", "")
            message = (
                f"Todos los Pokémon de la Caja {LEVEL_BOX} ya están al nivel {error.level} o por encima."
                if code == "NOTHING_TO_RAISE"
                else BOX_LEVEL_ERRORS.get(
                    code, "No se pudo preparar el cambio y tu partida sigue igual. Vuelve a pulsar."
                )
            )
        except Exception:  # noqa: BLE001 - no native output, path or journal data to UI
            message = self._unexpected_write_failure()
        with self.lock:
            self.value["box_level_result"] = {
                "ok": raised is not None,
                "message": message,
                "raised": raised,
                "level": level,
                "at": int(time.time()),
            }
            self.value["box_level_seq"] += 1

    def _apply_box_level(self):
        engine = self.writes.engine
        native = getattr(engine, "native", None)
        if native is None or not self.writes.selected():
            raise WriteSafetyError("NO_SELECTED_WRITE_TARGET")
        if not engine.allows(BOX_LEVEL_KIND):
            raise WriteSafetyError("PRODUCTION_WRITES_DISABLED")
        # Asked first: with the game open its box may not be saved yet, so
        # «close it» is the useful answer, not what the old file holds.
        engine.files.assert_closed(True)
        matchday = league_matchday(self.session)
        intent = box_level_intent(native, engine.files.read_path(Path(self.writes.selected())), matchday)
        # Existing journal: verified backup, process check, readback, recovery.
        self.writes.offer(intent, closed_emulator_confirmed=True)
        state = self.writes.state()
        if state["status"] != "AWAITING_CONFIRMATION" or not state["operation_id"]:
            raise WriteSafetyError("NATIVE_VERIFICATION_FAILED")
        operation = state["operation_id"]
        result = self.writes.confirm(operation, closed_emulator_confirmed=True)
        if result["status"] == "RECOVERY_REQUIRED":
            raise RuntimeError("box_level_recovery")
        if result["status"] != "APPLIED_VERIFIED":
            raise WriteSafetyError(engine.status(operation).error or "NATIVE_VERIFICATION_FAILED")
        # The engine re-read the written file natively before reporting it.
        try:
            self._load_local()
        except Exception:  # noqa: BLE001 - the change is done; the watcher reads it again
            pass
        return len(intent.mutation["slot_indexes"]), intent.mutation["level"]

    def _revive_flow(self):
        from app.launcher.revive import LauncherRevive, ReviveRemote

        principal = self.session._principal
        with self.lock:
            cloud = deepcopy(self.value.get("cloud")) or {}
        season = (cloud.get("data") or {}).get("season")
        if principal is None or not season:
            raise WriteSafetyError("REVIVE_CONTEXT_UNAVAILABLE")
        return LauncherRevive(
            self.writes,
            ReviveRemote(self.session, season["id"], principal.trainer_id),
            session=self.session,
        ), cloud

    def _revive_step(self, name, args):
        """Every finished step ends with the list, a result or the reason why not."""
        self._patch(revive_result=None)
        try:
            self._revive_attempt(name, args)
        except Exception:  # noqa: BLE001 - no native output, path or journal data to UI
            self._patch(revive_error=REVIVE_READ_FAILED)
        finally:
            with self.lock:
                self.value["revive_seq"] += 1

    def _revive_attempt(self, name, args):
        try:
            if not self.writes.selected() or self.writes.engine is None:
                raise WriteSafetyError("NO_SELECTED_WRITE_TARGET")
            flow, cloud = self._revive_flow()
            # An interrupted operation goes first, with or without a new request.
            resumed = flow.resume()
            if resumed:
                self._revive_finished(resumed[-1])
            if name == "revive_apply":
                link = (cloud.get("data") or {}).get("season_link") or {}
                if link.get("status") == "BOUND" and link.get("identity") != save_identity(self.receipt):
                    self._patch(
                        revive_error=(
                            "Revivir actúa sobre tu partida de la Liga ("
                            + GAME_NAMES.get(link.get("game"), "otra partida")
                            + "). Elígela en «Cambiar partida» y vuelve a intentarlo; "
                            "no se ha modificado nada."
                        )
                    )
                    return
                self._revive_finished(flow.apply(args["purchase_id"], args["pokemon_entity_id"]))
            self._patch(revive=flow.view(), revive_error=None if name == "revive_refresh" else self.value["revive_error"])
        except SaveBusy:
            self._patch(
                revive_error="Hay una lectura o sincronización en curso. Espera unos segundos y vuelve a intentarlo."
            )
        except BackendError as error:
            detail = getattr(error, "detail", None)
            self._patch(
                revive_error=REVIVE_API_ERRORS.get(
                    detail,
                    "No hay conexión con PokeApp o no se ha podido comprobar. El comodín no se ha gastado.",
                )
            )
        except (NativeWriteError, WriteSafetyError) as error:
            self._patch(
                revive_error=REVIVE_ERRORS.get(
                    str(error) or getattr(error, "code", ""),
                    "No se puede aplicar a esta partida. No se ha modificado nada y el comodín no se ha gastado.",
                )
            )

    def _revive_finished(self, result):
        self._patch(
            revive_result=result | {"at": int(time.time())},
            revive_error=None if result["completed"] else result["message"],
        )
        if result["completed"]:
            self._load_local()
            self.next_cloud_refresh = 0

    def _write_step(self):
        try:
            name, args = self.write_commands.get_nowait()
        except Empty:
            return
        if name == "badge_eggs_review":
            try:
                self._badge_egg_review_step()
            finally:
                self.write_commands.task_done()
            return
        if name in QUICK_COMMANDS:
            try:
                self._quick_step(name, args)
            finally:
                self.write_commands.task_done()
            return
        if name in REVIVE_COMMANDS:
            try:
                self._revive_step(name, args)
            finally:
                self.write_commands.task_done()
            return
        if name == "box_level_apply":
            try:
                self._box_level_step()
            finally:
                self.write_commands.task_done()
            return
        if name in FRIENDSHIP_COMMANDS:
            try:
                self._friendship_step(name, args)
            finally:
                self.write_commands.task_done()
            return
        if name in TRANSFER_COMMANDS:
            try:
                self._transfer_step(name, args)
            finally:
                self.write_commands.task_done()
            return
        if name in TRAINING_COMMANDS:
            try:
                self._training_step(name, args)
            finally:
                self.write_commands.task_done()
            return
        if name in DELIVERY_COMMANDS:
            try:
                self._delivery_step(name, args)
            finally:
                self.write_commands.task_done()
            return
        try:
            if name == "write_confirm":
                result = self.writes.confirm(**args)
            elif name == "backup_list":
                result = self.writes.refresh_backups()
            elif name == "backup_export":
                result = self.writes.export_backup(**args)
            elif name == "backup_restore":
                result = self.writes.restore_backup(**args)
            elif name == "export_prepare":
                result = self.writes.prepare_export(**args)
            elif name == "export_confirm":
                result = self.writes.confirm_export(**args)
            elif name == "export_reconcile":
                result = self.writes.reconcile()
            else:
                result = self.writes.reconcile()
            self._patch(write_error=None)
            if result["status"] in ("APPLIED_VERIFIED", "RESTORED_VERIFIED"):
                self._patch(quick_items=None)  # counts are re-read, never assumed
                self._load_local()
        except SaveBusy:
            self._patch(
                write_error="Hay una lectura o sincronización en curso. Espera y vuelve a confirmar."
            )
        except WriteSafetyError as error:
            self._patch(
                write_error="Otra instancia de PokeApp Launcher está trabajando con esta partida. Ciérrala y vuelve a intentarlo; no se ha modificado nada."
                if str(error) == "WRITE_ALREADY_RUNNING"
                else QUICK_ERRORS.get(
                    str(error),
                    "No se pudo confirmar el cambio. Revisa la partida seleccionada y conserva las copias.",
                )
            )
        except Exception:  # no native output, private path or journal data to UI
            self._patch(write_error=self._unexpected_write_failure())
        finally:
            self.write_commands.task_done()

    def _invalidate_written_save(self):
        # Called while the controller still holds the exclusive write lease.
        # A cloud worker can resume only after stale upload eligibility is gone.
        self.receipt = None
        self.watch = None
        self._patch(
            local_status="READING",
            receipt_id=None,
            observation=None,
            cloud_receipt=None,
        )

    @save_read
    def _local_step(self):
        try:
            name, args = self.local_commands.get_nowait()
            if name == "select":
                self.core.select(Path(args["path"]))
                self._patch(
                    selected_save=self.core.config.selected_save,
                    observation=None,
                    receipt_id=None,
                    cloud_receipt=None,
                    local_status="READING",
                    training=None,
                    training_error=None,
                    training_result=None,
                )
                self._load_local()
            elif name == "sync":
                principal = self.state()["principal"]
                if principal:
                    # Upgrading an old private-inbox opt-in must not silently
                    # authorize the new registration/economy effects.
                    self.store.enable(self.client.origin, principal["trainer_id"])
                    self._patch(cloud_sync=True, error=None)
                    self._enqueue_local()
            self.local_commands.task_done()
        except Empty:
            pass
        if self.watch is None and self.core.config.selected_save:
            # A write that ended in any other way than a verified apply/restore
            # used to leave the save unwatched until the Launcher restarted.
            self._load_local()
        if self.watch:
            result = self.watch.tick(time.monotonic())
            if result:
                if result.status in ("SYNCED", "NO_CHANGE"):
                    receipt = self.core.journal.head(self.watch.source)
                    if self.receipt is None or self.receipt.id != receipt.id:
                        self._patch(cloud_receipt=None)
                        with self.lock:
                            # Saved in game: counts of another version of the
                            # file are never shown as current; the panel re-reads.
                            view = self.value["quick_items"]
                            if view and view.get("source_sha256") != (
                                receipt.fingerprint.sha256
                            ):
                                self.value["quick_items"] = None
                    self.receipt = receipt
                    self._patch(
                        local_status="READY",
                        receipt_id=receipt.id,
                        observation=receipt.observation.model_dump(mode="json"),
                    )
                    self._enqueue_local()
                else:
                    self._patch(local_status=result.error or "LOCAL_UNAVAILABLE")

    @staticmethod
    def _sync_scopes(data, receipt):
        """Owner rule (2026-10-28): the selected save is the trainer's active
        save on every screen, so it always goes to the personal record. The
        active season also gets it while it is the save that season accepts:
        same game and in-game trainer, or none bound yet. A season never
        silently changes the save (and Pokémon) it competes with."""
        scopes = [PERSONAL]
        season = data.get("season")
        if not season or data.get("mandatory_sync"):
            return scopes
        link = data.get("season_link") or {"status": "UNKNOWN"}
        if link.get("status") in ("OPEN", "UNKNOWN") or (
            link.get("status") == "BOUND"
            and link.get("identity") == save_identity(receipt)
        ):
            scopes.append(season["id"])
        return scopes

    @save_read
    def _enqueue_local(self):
        state = self.state()
        principal = state["principal"]
        receipt = self.receipt
        if not (
            state["cloud_sync"]
            and principal
            and state["cloud"]
            and receipt
            and state["local_status"] == "READY"
        ):
            return
        origin, trainer = self.client.origin, principal["trainer_id"]
        raw_hash = receipt.fingerprint.sha256
        scopes = self._sync_scopes(state["cloud"].get("data") or {}, receipt)
        try:
            missing = [s for s in scopes if not self.store.has(origin, trainer, s, raw_hash)]
            if missing:
                snapshot = SnapshotReader().read(SaveSource.enroll(state["selected_save"]))
                # The season copy first: League deaths and the season «Mi PC»
                # come from it; the personal record follows in the same pass.
                for scope in sorted(missing, key=lambda s: s == PERSONAL):
                    self.store.enqueue_raw(origin, trainer, scope, receipt, snapshot.data)
                self._cloud_wake.set()
            accepted = self.store.receipt(origin, trainer, PERSONAL, raw_hash)
            in_season = next((s for s in scopes if s != PERSONAL), None)
            season_accepted = (
                self.store.receipt(origin, trainer, in_season, raw_hash)
                if in_season
                else None
            )
            self._patch(
                cloud_receipt=accepted.model_dump() if accepted else None,
                season_receipt=season_accepted.model_dump() if season_accepted else None,
                outbox=self.store.summary(origin, trainer),
            )
        except (LocalConflict, SaveError) as error:
            self._patch(cloud_receipt=None, local_status="READING", error=str(error))

    def _fast_delivery(self):
        """A new save version goes up at once. Measured on 0.26.5 (2026-10-29)
        a sync took ~29 s, mostly a health probe, /v1/me and five season reads
        before the uploads and two receipt re-reads after them, ~1.2 s each.
        While the cached cloud state is fresh (<120 s) and the access token
        valid, only the uploads run: the server re-checks each one against its
        own state, and the full refresh follows on the next turn."""
        principal = self.session._principal
        tokens = self.session._tokens
        if (
            principal is None
            or self._web_token_wanted
            or time.monotonic() >= self.next_cloud_refresh
            or not tokens
            or not isinstance(tokens.expires_at, (int, float))
            or tokens.expires_at <= time.time() + 120
        ):
            return False
        origin, trainer = self.client.origin, principal.trainer_id
        with self.lock:
            cached = self.value.get("cloud")
        if (
            not cached
            or not self.store.enabled(origin, trainer)
            or self.store.pending(origin, trainer) is None
        ):
            return False
        self._deliver_pending(trainer)
        accepted = self.state()["cloud_receipt"]
        self._patch(
            outbox=self.store.summary(origin, trainer),
            cloud_status="ONLINE",
            last_online=time.time(),
            error=None,
            error_detail=None,
            error_cause=None,
            **({"last_synced": time.time()} if accepted else {}),
        )
        self.next_cloud_refresh = 0  # wallet, robberies and receipts next turn
        return True

    @save_read
    def _cloud_step(self):
        if self._fast_delivery():
            return
        health = self.client.json("GET", "/health")
        if health.get("status") != "ok" or health.get("service") != "pokeapp-api":
            raise BackendError("BACKEND_UNAVAILABLE")
        self._patch(last_online=time.time(), cloud_status="ONLINE")
        if not self.session._principal:
            return
        if (
            time.monotonic() < self.next_cloud_refresh
            and self.store.pending(
                self.client.origin, self.session._principal.trainer_id
            )
            is None
        ):
            return  # lightweight /health only between cached cloud refreshes
        wanted, self._web_token_wanted = self._web_token_wanted, False
        principal = self.session.principal(min_validity=600 if wanted else 30)
        self.tokens.save(self.client.origin, self.session)
        tokens = self.session._tokens
        with self.lock:
            self._web_token = (
                None
                if self._web_signed_out
                else (
                    {
                        "access_token": tokens.access_token,
                        "expires_at": int(tokens.expires_at),
                        "trainer_id": principal.trainer_id,
                    }
                    if tokens and isinstance(tokens.expires_at, (int, float))
                    else None
                )
            )
        if not self.store.enabled(
            self.client.origin, principal.trainer_id
        ) and self._auto_consent(principal.trainer_id):
            self._patch(cloud_sync=True)
        self._patch(principal=principal.model_dump(), auth_status="VERIFIED")
        seasons = self.session.request("GET", "/v1/read/seasons")
        items = seasons.get("items")
        if not isinstance(items, list):
            raise BackendError("BACKEND_UNAVAILABLE")
        active = [s for s in items if s.get("status") == "active"]
        if len(active) > 1:
            raise BackendError("BACKEND_UNAVAILABLE")
        if not active and seasons.get("next_offset") is not None:
            # A partial listing cannot prove there is no current season.
            raise BackendError("BACKEND_UNAVAILABLE")
        season = active[0] if active else None
        wallet = None
        item_uses = None
        transfers = None
        link = None
        if season:
            from uuid import UUID

            sid = str(UUID(season["id"]))
            link = self._season_link(sid)
        if season and link["status"] != "NOT_PARTICIPANT":
            shop = self.session.request("GET", f"/v1/read/seasons/{sid}/shop")
            wallet = shop.get("balance")
            raw_uses = self.session.request(
                "GET", f"/v1/launcher/seasons/{sid}/item-uses", missing=True
            )
            if raw_uses is not None:
                from pydantic import ValidationError

                from app.launcher.item_use import ItemUseListWire

                try:
                    validated = ItemUseListWire.model_validate(raw_uses)
                    if any(
                        str(a.trainer_id) != principal.trainer_id
                        or str(a.season_id) != sid
                        for a in validated.items
                    ):
                        raise ValueError("item-use scope")
                    item_uses = [{"status": a.status} for a in validated.items]
                except (ValidationError, ValueError):
                    raise BackendError("BACKEND_UNAVAILABLE") from None
            raw_transfers = self.session.request(
                "GET", f"/v1/launcher/seasons/{sid}/transfers", missing=True
            )
            if raw_transfers is not None:
                from pydantic import ValidationError

                from app.launcher.transfer import TransferAssignmentsWire

                try:
                    listed = TransferAssignmentsWire.model_validate(raw_transfers)
                except ValidationError:
                    raise BackendError("BACKEND_UNAVAILABLE") from None
                # Status only: plans are fetched fresh at preparation, never cached.
                transfers = [
                    {
                        "authorization_id": t.authorization_id,
                        "side": t.side,
                        "status": t.status,
                        "obligation": t.obligation,
                        "mandatory": t.mandatory,
                        "planned": t.intent is not None,
                        "claimed": t.claimed,
                        "apply_started": t.apply_started,
                        "verified": t.verified,
                        "location": t.location(),
                    }
                    for t in listed.items
                ]
        data = {
            "principal": principal.model_dump(),
            "season": season,
            # Whether, and with which save, this trainer plays the active season.
            "season_link": link,
            "wallet": wallet,
            "item_uses": item_uses,
            "transfers": transfers,
            # 27A: a decided robbery's removal comes before any ordinary season
            # sync; the personal record (no competitive effect) still syncs.
            "mandatory_sync": any(t["mandatory"] for t in transfers or []),
        }
        self.store.save_cache(self.client.origin, principal.trainer_id, data)
        self._patch(
            cloud=self.store.cache(self.client.origin, principal.trainer_id),
            last_online=time.time(),
        )
        # While this trainer has a robbery side of its own in progress, look
        # again soon so it is delivered without waiting minutes.
        own_robbery = any(
            t["obligation"] in AUTO_TRANSFER_OBLIGATIONS
            or t["status"] in ("REQUESTED", "ELIGIBILITY_VERIFIED")
            for t in transfers or []
        )
        self.next_cloud_refresh = time.monotonic() + (20 if own_robbery else 120)
        # Only the locally ready selected save is eligible; never upload old/missing cache as new.
        self._enqueue_local()
        self._deliver_pending(principal.trainer_id)
        if season and self._deliveries_unsettled(principal.trainer_id):
            # An interrupted Shop delivery is finished without the trainer
            # having to open its panel (completed if written, else released).
            try:
                self.write_commands.put_nowait(("deliveries_refresh", {}))
            except Full:
                pass
        if season and self._revive_unsettled():
            # Same for an interrupted Revivir: the journal finishes or releases it.
            try:
                self.write_commands.put_nowait(("revive_refresh", {}))
            except Full:
                pass
        accepted = self.state()["cloud_receipt"]
        if accepted:
            # A different device may have registered a newer file since our last
            # success. Cached success must not claim that an old save is current.
            latest = self.session.request(
                "GET",
                f"{save_paths(accepted['season_id'])[0]}/receipt?sha256={accepted['sha256']}",
            )
            if (
                not latest.get("is_current")
                or latest.get("save_id") != accepted["save_id"]
            ):
                self._patch(cloud_receipt=None)
                raise BackendError("SAVE_SUPERSEDED")
        in_season = self.state()["season_receipt"]
        if in_season:
            # Same proof for the season copy; another device's newer season
            # save is reported on the season line, never as a sync failure.
            latest = self.session.request(
                "GET",
                f"{save_paths(in_season['season_id'])[0]}/receipt?sha256={in_season['sha256']}",
            )
            if (
                not latest.get("is_current")
                or latest.get("save_id") != in_season["save_id"]
            ):
                self._patch(season_receipt=None)
                self._season_refused(BackendError("SAVE_SUPERSEDED"))
        self._patch(
            outbox=self.store.summary(self.client.origin, principal.trainer_id),
            cloud_status="ONLINE",
            last_online=time.time(),
            error=None,
            error_detail=None,
            error_cause=None,
            **({"last_synced": time.time()} if accepted else {}),
        )

    def _season_link(self, sid):
        """Does this trainer play the active season, and with which save?
        Read from the season's own save context: 403 means not enrolled, 409
        means no longer playing (withdrawn, or the season stopped accepting)."""
        try:
            context = self.session.request("GET", f"/v1/seasons/{sid}/saves/context")
        except BackendError as exc:
            if str(exc) == "FORBIDDEN":
                return {"status": "NOT_PARTICIPANT"}
            if str(exc) == "OBSERVATION_REJECTED":
                return {"status": "CLOSED", "reason": exc.detail}
            raise
        if not isinstance(context, dict) or "save_identity" not in context:
            return {"status": "UNKNOWN"}  # an API that does not say it yet
        identity = context["save_identity"]
        if not isinstance(identity, dict):
            return {"status": "OPEN"}
        return {"status": "BOUND", "game": identity.get("game"), "identity": identity}

    def _season_refused(self, exc):
        """The season kept its own save: remember why, for the UI, until the
        next refresh reads its context again."""
        detail = getattr(exc, "detail", None)
        status = (
            "NOT_PARTICIPANT"
            if str(exc) == "FORBIDDEN"
            else "SUPERSEDED"
            if str(exc) == "SAVE_SUPERSEDED"
            else "OTHER_SAVE"
            if detail
            in ("SAVE_TRAINER_MISMATCH", "SAVE_IDENTITY_CHANGED", "SAVE_IDENTITY_OTHER_OWNER")
            else "REFUSED"
        )
        with self.lock:
            cloud = deepcopy(self.value.get("cloud"))
            if not cloud or not isinstance(cloud.get("data"), dict):
                return
            link = dict(cloud["data"].get("season_link") or {})
            link.update(status=status, reason=detail or str(exc))
            cloud["data"]["season_link"] = link
            self.value["cloud"] = cloud

    def _deliver_pending(self, trainer):
        """Every queued row, oldest first, in one pass (bounded). A season that
        refuses the save never stops the personal record from syncing."""
        origin = self.client.origin
        for _ in range(8):
            row = self.store.pending(origin, trainer)
            if row is None:
                break
            current, state = self.receipt, self.state()
            scopes = (
                self._sync_scopes((state["cloud"] or {}).get("data") or {}, current)
                if current
                else []
            )
            ready = (
                current is not None
                and state["local_status"] == "READY"
                and state["cloud_sync"]
            )
            self._patch(syncing=True)
            try:
                delivered = deliver_trusted(
                    self.session,
                    self.store,
                    row,
                    selected_hash=current.fingerprint.sha256
                    if ready and row["season"] in scopes
                    else None,
                )
            except BackendError as exc:
                code = str(exc)
                if row["season"] != PERSONAL and code in (
                    "FORBIDDEN",
                    "SAVE_REJECTED",
                    "OBSERVATION_REJECTED",
                    "SAVE_SUPERSEDED",
                ):
                    self.store.block(row)
                    self._season_refused(exc)
                    continue
                if code == "SAVE_SUPERSEDED":
                    continue  # that row is blocked; a newer one may follow
                if code in ("OBSERVATION_REJECTED", "SAVE_REJECTED", "SAVE_RECEIPT_MISMATCH"):
                    self.store.block(row)
                raise
            finally:
                self._patch(syncing=False)
            if delivered is not None and current is not None and (
                delivered.sha256 == current.fingerprint.sha256
            ):
                key = "cloud_receipt" if row["season"] == PERSONAL else "season_receipt"
                self._patch(**{key: delivered.model_dump()})
        self._enqueue_local()

    def _cloud_loop(self):
        next_attempt, failures, last_attempt = 0.0, 0, float("-inf")
        while not self.stop.wait(0.2):
            try:
                try:
                    name, args = self.cloud_commands.get_nowait()
                    if name == "logout":
                        self.session.logout()
                        self.tokens.clear()
                        with self.lock:
                            self._web_token = None
                        self._patch(
                            principal=None,
                            cloud=None,
                            cloud_receipt=None,
                            season_receipt=None,
                            last_synced=None,
                            auth_status="LOGIN_REQUIRED",
                            cloud_sync=False,
                            error=None,
                            error_detail=None,
                            error_cause=None,
                            training=None,
                            training_error=None,
                            training_result=None,
                        )
                    elif name == "login":
                        self._patch(
                            auth_status="CHECKING",
                            cloud=None,
                            principal=None,
                            cloud_receipt=None,
                            season_receipt=None,
                            training=None,
                            training_error=None,
                            training_result=None,
                        )
                        self.tokens.clear()
                        try:
                            principal = self.session.login(args["trainer"], args["pin"])
                        finally:
                            args.clear()
                        self.tokens.save(self.client.origin, self.session)
                        with self.lock:
                            self._web_signed_out = False
                        self._patch(
                            principal=principal.model_dump(),
                            auth_status="VERIFIED",
                            cloud_sync=self._auto_consent(principal.trainer_id),
                        )
                    elif name == "retry" and self.session._principal:
                        self.store.retry(
                            self.client.origin, self.session._principal.trainer_id
                        )
                    args.clear()  # no credentials in journal/logs/UI replies
                    self.cloud_commands.task_done()
                    failures, next_attempt = 0, 0
                    self.next_cloud_refresh = 0
                except Empty:
                    pass
                if self._cloud_wake.is_set():
                    self._cloud_wake.clear()
                    # A local change or a web token request runs the next step
                    # now; a failure backoff is never shortened below 5 s.
                    now = time.monotonic()
                    next_attempt = min(
                        next_attempt, max(now, last_attempt + 5) if failures else now
                    )
                if time.monotonic() < next_attempt:
                    continue
                last_attempt = time.monotonic()
                self._cloud_step()
                failures, next_attempt = 0, time.monotonic() + 30
            except SaveBusy:
                # No upload/reimport overlaps a physical write/recovery, but the
                # session stays alive: a robbery side is settled with it.
                self._keep_session()
                continue
            except BackendError as exc:
                code = str(exc)
                if code in SESSION_ENDED:
                    # Only a rejected session or a disabled account signs out:
                    # a refused resource (403) or a slow answer never does.
                    self.session.logout()
                    self.tokens.clear()
                    with self.lock:
                        self._web_token = None
                    self._patch(auth_status="LOGIN_REQUIRED", principal=None)
                failures += 1
                # Recover unattended after an outage. Each upload still reconciles
                # its exact receipt/CAS before retry; semantic rejection stays blocked.
                next_attempt = time.monotonic() + min(60, 5 * 3 ** min(failures - 1, 3))
                if not self.session._principal:
                    self._patch(auth_status="LOGIN_REQUIRED")
                # One slow or failed answer is not "offline": two in a row are.
                offline = code == "BACKEND_UNAVAILABLE" and failures >= 2
                cause = getattr(exc, "cause", None)
                self._note_failure(code, getattr(exc, "detail", None), cause)
                self._patch(
                    error=code,
                    error_detail=getattr(exc, "detail", None),
                    error_cause=cause,
                    **({"cloud_status": "OFFLINE"} if offline else {}),
                )
            except Exception as exc:  # noqa: BLE001 - isolate cloud/storage failures from local browsing
                failures += 1
                next_attempt = time.monotonic() + 60
                self._note_failure("SYNC_UNAVAILABLE", None, failure(exc))
                self._patch(
                    error="SYNC_UNAVAILABLE",
                    error_cause=None,
                    **({"cloud_status": "OFFLINE"} if failures >= 2 else {}),
                )

    def _keep_session(self):
        """Renew the session while the save is paused (cloud loop only).

        Until 0.26.16 only the cloud step renewed it, and that step never runs
        while a robbery side keeps the save paused: the Launcher could then no
        longer ask PokeApp whether that side was proven (2026-11-18). Cheap
        when the token is still valid; at most one attempt every 30 s.
        """
        tokens = self.session._tokens
        if (
            not tokens
            or not self.session._principal
            or (
                isinstance(tokens.expires_at, (int, float))
                and tokens.expires_at > time.time() + 300
            )
            or time.monotonic() < self._next_session_keep
        ):
            return
        self._next_session_keep = time.monotonic() + 30
        try:
            self.session.principal(min_validity=600)
            self.tokens.save(self.client.origin, self.session)
        except BackendError as exc:
            if str(exc) in SESSION_ENDED:
                self.session.logout()
                self.tokens.clear()
                with self.lock:
                    self._web_token = None
                self._patch(auth_status="LOGIN_REQUIRED", principal=None)
        except Exception:  # noqa: BLE001 - a network failure is retried later
            return

    def _session_usable(self):
        tokens = self.session._tokens
        return bool(
            tokens
            and self.session._principal
            and isinstance(tokens.expires_at, (int, float))
            and tokens.expires_at > time.time() + 30
        )

    def _note_failure(self, code, detail, cause):
        """One log line per new kind of cloud failure, not one every retry."""
        key = (code, detail, cause)
        if key != self._logged_failure:
            self._logged_failure = key
            self.log.warning("CLOUD %s detail=%s cause=%s", code, detail, cause)

    def close(self):
        """The pipe closed (the window closed or an update stops the core).
        A physical write or recovery step finishes first: the local loop owns
        them. The cloud step only talks to the network: an upload cut here is
        reconciled by its receipt at the next start, so the profile is
        released within seconds instead of after the slowest request."""
        self.stop.set()
        for thread, wait in zip(self.threads, (90, 3)):
            thread.join(timeout=wait)
        if not any(thread.is_alive() for thread in self.threads):
            self.client.close()
