"""«Caja 4»: the box where trainers level up (owner request 2026-12-14).

One click raises every Pokémon of Box 4 — that box and no other — to three
levels below the cap of the next leader, so each one still has room to evolve.
Free and unlimited, no dialog: the trainer reads the result beside the button.
Nothing is ever lowered; eggs are skipped. The badges and the box come from the
same exact save bytes that are then changed, and the write goes through the
same engine as the other operations: emulator closed, exact source, independent
verified backup, durable journal, native re-read and recovery/restore.
"""

from hashlib import sha256
from uuid import UUID, uuid4

from app.domain.league_levels import box_level_target
from app.launcher.write_engine import WriteIntent
from app.launcher.write_files import WriteSafetyError

KIND = "level_box"
BOX_NUMBER = 4
KEYS = {"kind", "box_index", "level", "slot_indexes", "attempt"}


class BoxLevelRefused(WriteSafetyError):
    """Nothing to change; `level` is the target, when it is known."""

    def __init__(self, code, level=None):
        super().__init__(code)
        self.level = level


def describe(change):
    try:
        slots = change["slot_indexes"]
        valid = (
            set(change) == KEYS
            and change["kind"] == KIND
            and change["box_index"] == BOX_NUMBER - 1
            and type(change["level"]) is int
            and 2 <= change["level"] <= 100
            and isinstance(slots, list)
            and 1 <= len(slots) <= 30
            and all(type(s) is int and 0 <= s < 30 for s in slots)
            and slots == sorted(set(slots))
            and str(UUID(change["attempt"])) == change["attempt"]
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        valid = False
    if not valid:
        raise WriteSafetyError("INVALID_WRITE_INTENT")
    return (
        f"Subir al nivel {change['level']} {len(slots)} Pokémon de la Caja {BOX_NUMBER}. "
        "Solo cambia su experiencia; se conserva una copia del archivo original."
    )


def box_level_intent(native, data):
    """The exact change for Box 4 of these bytes, or why there is none."""
    reading = native.inspect_box_level(data, BOX_NUMBER - 1)
    if reading["source_sha256"] != sha256(data).hexdigest():
        raise BoxLevelRefused("STALE_SOURCE")
    level = box_level_target(reading["game"], reading["badges"])
    if level is None:
        raise BoxLevelRefused("LEVEL_CAP_UNKNOWN")
    if not reading["slots"]:
        raise BoxLevelRefused("BOX_EMPTY")
    if all(slot["is_egg"] for slot in reading["slots"]):
        raise BoxLevelRefused("BOX_ONLY_EGGS")
    # Most of the party disagrees with the game's own levels: a randomized game
    # with other growth curves, where this experience could pass the cap.
    if reading["party_level_mismatches"] * 2 > reading["party_levels"]:
        raise BoxLevelRefused("LEVEL_CURVES_DIFFER")
    slots = [s["slot_index"] for s in reading["slots"] if s["eligible"] and s["level"] < level]
    if not slots:
        raise BoxLevelRefused("NOTHING_TO_RAISE", level)
    return WriteIntent.create(
        expected_sha256=reading["source_sha256"],
        game=reading["game"],
        trainer_key=reading["trainer_key"],
        mutation={
            "kind": KIND,
            "box_index": BOX_NUMBER - 1,
            "level": level,
            "slot_indexes": slots,
            # Every click is its own operation: a refused or restored one never
            # blocks the next on the same save.
            "attempt": str(uuid4()),
        },
    )
