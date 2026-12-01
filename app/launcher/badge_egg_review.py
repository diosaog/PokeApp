"""Sanitized, explicit reward review; no draw, authorization or file mutation."""
from datetime import UTC, datetime

MESSAGES = {
    "CHECKING": "Comprobando tus medallas y las entregas de huevos…",
    "NO_SEASON": "No hay una Liga activa en la que revisar recompensas.",
    "NO_REWARDS": "Según tu última partida sincronizada, todavía no hay recompensas pendientes. Se concede un huevo cada dos medallas.",
    "ALL_DELIVERED": "Las recompensas de tu última partida sincronizada ya constan entregadas en la Caja 6. No se volverán a generar.",
    "WAITING_STABLE": "Esperando a que el último guardado deje de cambiar. La entrega continuará automáticamente.",
    "SYNCING": "Comprobando y sincronizando tu guardado actual antes de entregar los huevos.",
    "EMULATOR_OPEN": "Cierra el juego y el emulador. Los huevos pendientes se entregarán automáticamente en la Caja 6.",
    "BOX_FULL": "La Caja 6 está llena. Libera un hueco y vuelve a revisar; no se sustituirá ningún Pokémon.",
    "SAVE_REQUIRED": "Elige tu partida de la Liga en Saves y Launcher para revisar la entrega.",
    "SAVE_UNBOUND": "Selecciona y sincroniza tu partida de la Liga antes de entregar las recompensas.",
    "SAVE_NOT_CONFIRMED": "No se puede confirmar cuál es el guardado activo. Revisa la partida seleccionada en Saves y Launcher.",
    "TRANSFER_PENDING": "Hay un robo pendiente en tu partida. La entrega de huevos continuará cuando quede comprobado.",
    "BUSY": "Hay otra operación sobre tu partida. La revisión continuará en cuanto termine.",
    "VERIFYING": "Comprobando una entrega pendiente con PokeApp. Se conservará el mismo huevo y no se duplicará.",
    "DELIVERED": "Entrega comprobada. Revisando si queda otro huevo pendiente en la Caja 6.",
    "LOGIN_REQUIRED": "Inicia sesión en el Launcher para revisar tus recompensas.",
    "CONNECTING": "Esperando la conexión con PokeApp para comprobar las entregas.",
    "UNAVAILABLE": "No se pudo completar la comprobación ahora. Las recompensas se conservan; vuelve a revisar.",
    "BLOCKED": "Una recompensa necesita revisión antes de entregarse. Se conserva el huevo sorteado.",
}

ERROR_STATES = {
    "EMULATOR_RUNNING": ("EMULATOR_OPEN", None),
    "EGG_REWARD_BOX_FULL": ("BOX_FULL", None),
    "EGG_REWARD_DEAD_BOX": ("BLOCKED", "La Caja 6 está configurada como Caja de Muertos. Administración debe revisar esa configuración antes de entregar el huevo."),
    "EGG_REWARD_BOX6_IS_DEAD_BOX": ("BLOCKED", "La Caja 6 está configurada como Caja de Muertos. Administración debe revisar esa configuración antes de entregar el huevo."),
    "EGG_REWARD_SOURCE_CHANGED": ("SYNCING", None),
    "BADGE_EGGS_SOURCE_CHANGED": ("WAITING_STABLE", None),
    "BADGE_EGGS_DEFERRED": ("SAVE_NOT_CONFIRMED", None),
    "EGG_REWARD_POOL_EMPTY": ("BLOCKED", "No quedan familias elegibles para este huevo. Administración debe revisar la recompensa."),
    "EGG_REWARD_DRAW_FAMILY_OWNED": ("BLOCKED", "El huevo reservado coincide con una familia que ya has tenido. Se conserva sin volver a sortear; Administración debe revisarlo."),
    "EGG_REWARD_COMPETITIVE_LOCK": ("BLOCKED", "La entrega está bloqueada por la jornada. La recompensa sigue pendiente de revisión."),
    "EGG_REWARD_SAVE_BUSY": ("BUSY", None),
    "EGG_REWARD_IN_PROGRESS": ("BUSY", None),
    "EGG_REWARD_VERIFIER_BUSY": ("BUSY", None),
    "EGG_REWARD_CLAIMED": ("VERIFYING", None),
    "EGG_REWARD_SAVE_REQUIRED": ("SYNCING", None),
    "BADGE_EGGS_OTHER_SAVE": ("SAVE_NOT_CONFIRMED", None),
    "EGG_REWARD_RECONCILIATION_REQUIRED": ("VERIFYING", None),
    "BADGE_EGGS_RECOVERY_REQUIRED": ("VERIFYING", None),
    "SESSION_REJECTED": ("LOGIN_REQUIRED", None),
    "LOGIN_REQUIRED": ("LOGIN_REQUIRED", None),
}


def error_outcome(error):
    status, message = ERROR_STATES.get(getattr(error, "detail", None),
        ERROR_STATES.get(getattr(error, "code", None) or str(error), ("UNAVAILABLE", None)))
    return {"status": status, **({"message": message} if message else {})}


def review_view(listing, status, *, message=None):
    """Only authoritative completion counts as delivered; never expose seeds."""
    items = []
    for row in (listing or {}).get("items", ()):
        if (row.get("threshold") not in (2, 4, 6, 8)
            or row.get("status") not in ("PENDING", "RESERVED", "COMPLETED")):
            raise ValueError("invalid_badge_egg_review")
        items.append({"threshold": row["threshold"], "status": row["status"],
                      "completed_at": row.get("completed_at")})
    if len({row["threshold"] for row in items}) != len(items):
        raise ValueError("invalid_badge_egg_review")
    items.sort(key=lambda row: row["threshold"])
    delivered = sum(row["status"] == "COMPLETED" for row in items)
    if listing is not None:
        if not items:
            status, message = "NO_REWARDS", None
        elif delivered == len(items):
            status, message = "ALL_DELIVERED", None
        elif status == "IDLE":
            blocked = next((row.get("blocked_reason") for row in listing["items"] if row.get("blocked_reason")), None)
            status, message = ERROR_STATES.get(blocked, ("WAITING_STABLE", None)) if blocked else ("WAITING_STABLE", None)
    return {"status": status, "message": message or MESSAGES.get(status, MESSAGES["UNAVAILABLE"]),
            "items": items, "delivered": delivered, "earned": len(items),
            "checked_at": datetime.now(UTC).isoformat() if listing is not None else None}
