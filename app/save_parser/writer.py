"""Bounded bytes-only bridge to the pinned native writer; never opens a save."""

from __future__ import annotations

import base64
import binascii
import json
import re
import subprocess
import threading
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from app.save_parser.write_models import PreparedNative, WriteIntent
from app.save_parser.native_sizes import NATIVE_SIZES

WRITER_VERSION = "pokeapp-writer/1;pkhex/24.11.11"
MAX_REQUEST = 2 * 1024 * 1024
MAX_RESPONSE = 1024 * 1024
MAX_STDERR = 16384
ERRORS = frozenset(
    {
        "INVALID_REQUEST",
        "UNSUPPORTED_FORMAT",
        "CORRUPT_SAVE",
        "STALE_SOURCE",
        "WRONG_GAME",
        "WRONG_TRAINER",
        "UNSAFE_TARGET",
        "STALE_MUTATION",
        "UNEXPECTED_DIFF",
        "VERIFICATION_FAILED",
        "WRITE_PREPARATION_FAILED",
        "INVENTORY_LIMIT",
        "INVENTORY_FULL",
        "LAST_PARTY_MEMBER",
        "TRAINING_NO_CHANGE",
        "TRAINING_LEGALITY_UNSUPPORTED",
        "CORRECTION_ITEM_MISSING",
        "EGG_REWARD_BOX_FULL",
        "EGG_REWARD_COLLISION",
    }
)
QUICK_ITEMS = ("rare_candy", "heart_scale")
RESPONSE_KEYS = frozenset(
    {
        "schema_version",
        "writer_version",
        "status",
        "error",
        "game",
        "trainer_key",
        "source_sha256",
        "output_sha256",
        "output_base64",
        "semantic_diff",
    }
)


class NativeWriteError(Exception):
    """Sanitized failure only; child output and private bytes never escape."""

    def __init__(self, code="NATIVE_WRITER_FAILURE"):
        self.code = code if code in ERRORS else "NATIVE_WRITER_FAILURE"
        super().__init__(self.code)


def _strict_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate_native_key")
        value[key] = item
    return value


def _digest(data: bytes) -> str:
    return sha256(data).hexdigest()


class PkhexProcessWriter:
    """Local fixed executable, no shell, bounded pipes and hard child timeout."""

    version = WRITER_VERSION

    def validate_original(self, source: bytes, intent: WriteIntent) -> None:
        # Reuse the native read boundary; restore never runs a new mutation.
        from app.save_parser.adapter import PkhexProcessParser

        observed = PkhexProcessParser(self.executable).parse(source)
        trainer = observed.trainer
        key = _digest(
            "\0".join(
                (
                    observed.game,
                    trainer.name,
                    str(trainer.tid),
                    str(trainer.sid),
                    str(trainer.gender),
                    str(trainer.language),
                )
            ).encode()
        )
        if (
            _digest(source) != intent.expected_sha256
            or observed.game != intent.game
            or key != intent.trainer_key
        ):
            raise NativeWriteError("WRONG_TRAINER")

    def __init__(self, executable: Path, *, timeout: float = 30):
        self.executable = executable.resolve(strict=True)
        if not self.executable.is_file() or not 0 < timeout <= 120:
            raise ValueError("native_writer_executable_or_timeout_invalid")
        self.timeout = timeout

    def _run(self, mode: str, request: dict) -> dict:
        raw = json.dumps(request, ensure_ascii=True, separators=(",", ":")).encode()
        if len(raw) > MAX_REQUEST:
            raise NativeWriteError("INVALID_REQUEST")
        process = None
        threads = []
        output = bytearray()
        errors = []

        def abort():
            errors.append(True)
            if process is not None:
                try:
                    process.kill()
                except OSError:
                    pass

        def drain(stream, limit, destination=None):
            size = 0
            try:
                while chunk := stream.read(8192):
                    size += len(chunk)
                    if size > limit:
                        abort()
                        return
                    if destination is not None:
                        destination.extend(chunk)
            except OSError:
                abort()
            finally:
                stream.close()

        def send():
            try:
                process.stdin.write(raw)
                process.stdin.flush()
            except (OSError, ValueError):
                abort()
            finally:
                try:
                    process.stdin.close()
                except OSError:
                    pass

        try:
            process = subprocess.Popen(
                [str(self.executable), mode],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            for target, arguments in (
                (drain, (process.stdout, MAX_RESPONSE, output)),
                (drain, (process.stderr, MAX_STDERR)),
                (send, ()),
            ):
                thread = threading.Thread(target=target, args=arguments, daemon=True)
                threads.append(thread)
                thread.start()
            process.wait(timeout=self.timeout)
            for thread in threads:
                thread.join(timeout=1)
            if errors or any(thread.is_alive() for thread in threads):
                raise NativeWriteError()
            # Rejections may use a nonzero exit; only an exact, sanitized failure
            # envelope is accepted below. Successful replies require exit zero.
            response = json.loads(output, object_pairs_hook=_strict_object)
            if (
                not isinstance(response, dict)
                or set(response) != RESPONSE_KEYS
                or type(response["schema_version"]) is not int
                or response["schema_version"] != 1
                or response["writer_version"] != self.version
            ):
                raise NativeWriteError()
            if response["status"] == "rejected":
                code = response["error"]
                if code not in ERRORS or any(
                    response[key] is not None
                    for key in RESPONSE_KEYS
                    - {"schema_version", "writer_version", "status", "error"}
                ):
                    raise NativeWriteError()
                raise NativeWriteError(code)
            if process.returncode != 0 or response["error"] is not None:
                raise NativeWriteError()
            return response
        except NativeWriteError:
            raise
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError):
            raise NativeWriteError() from None
        finally:
            if process is not None:
                if process.poll() is None:
                    try:
                        process.kill()
                    except OSError:
                        pass
                try:
                    process.wait(timeout=2)
                except (OSError, subprocess.SubprocessError):
                    pass
                for thread in threads:
                    thread.join(timeout=1)

    @staticmethod
    def _input(source: bytes, intent: WriteIntent) -> dict:
        if type(source) is not bytes or not isinstance(intent, WriteIntent):
            raise NativeWriteError("INVALID_REQUEST")
        payload = intent.to_payload()
        if payload["mutation"].get("kind") == "correct_item_delivery":
            PkhexProcessWriter._validate_correction(payload["mutation"])
        if len(source) != NATIVE_SIZES.get(payload["game"]):
            raise NativeWriteError("UNSUPPORTED_FORMAT")
        if _digest(source) != payload["expected_sha256"]:
            raise NativeWriteError("STALE_SOURCE")
        return {
            "schema_version": 1,
            "source_base64": base64.b64encode(source).decode("ascii"),
            "intent": payload,
        }

    @staticmethod
    def _validate_correction(mutation):
        fields = {"kind", "from_item", "to_item", "expected_from_count", "expected_to_count", "purchase_id", "correction_id"}
        if (set(mutation) not in (fields, fields | {"attempt"}) or mutation["kind"] != "correct_item_delivery"
            or mutation["from_item"] != "zoom_lens" or mutation["to_item"] != "wide_lens"
            or any(type(mutation[key]) is not int or mutation[key] < 0
                   for key in ("expected_from_count", "expected_to_count"))):
            raise NativeWriteError("INVALID_REQUEST")
        try:
            if any(type(mutation[key]) is not str or str(UUID(mutation[key])) != mutation[key]
                   for key in ("purchase_id", "correction_id", *(('attempt',) if 'attempt' in mutation else ()))):
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            raise NativeWriteError("INVALID_REQUEST") from None

    @staticmethod
    def _validate(response, source, output, intent, status):
        payload = intent.to_payload()
        expected_diff = payload["mutation"] | {
            "preserved_unrelated": True,
            "checksums_valid": True,
            "signature_valid": True,
        }
        actual_diff = response["semantic_diff"]
        if payload["mutation"].get("kind") == "virtual_training":
            expected_diff = PkhexProcessWriter._training_diff(payload["mutation"], actual_diff)
        if payload["mutation"].get("kind") == "grant_badge_egg":
            expected_diff = PkhexProcessWriter._egg_diff(payload["mutation"], actual_diff)
        if (
            response["status"] != status
            or response["game"] != payload["game"]
            or response["trainer_key"] != payload["trainer_key"]
            or response["source_sha256"] != _digest(source)
            or response["output_sha256"] != _digest(output)
            or len(output) != len(source)
            or output == source
            or not isinstance(actual_diff, dict)
            or actual_diff != expected_diff
            or any(
                type(actual_diff.get(key)) is not type(value)
                for key, value in expected_diff.items()
            )
        ):
            raise NativeWriteError("VERIFICATION_FAILED")

    @staticmethod
    def _egg_diff(mutation, diff):
        extra = {"box_index", "slot_index", "pokemon_sha256", "ability_id", "hatch_counter"}
        flags = {"preserved_unrelated": True, "checksums_valid": True, "signature_valid": True}
        if (not isinstance(diff, dict) or set(diff) != set(mutation) | extra | set(flags)
            or type(diff.get("box_index")) is not int or diff["box_index"] != 5
            or type(diff.get("slot_index")) is not int or not 0 <= diff["slot_index"] < 30
            or type(diff.get("ability_id")) is not int or diff["ability_id"] != 54
            or type(diff.get("hatch_counter")) is not int or diff["hatch_counter"] != 0
            or not isinstance(diff.get("pokemon_sha256"), str)
            or not re.fullmatch("[0-9a-f]{64}", diff["pokemon_sha256"])):
            raise NativeWriteError("VERIFICATION_FAILED")
        return mutation | {key: diff[key] for key in extra} | flags

    @staticmethod
    def _training_diff(mutation, diff):
        extra = {"before_nature", "after_nature", "before_ivs", "after_ivs",
                 "target_pid", "target_ec", "before_pokemon_sha256", "after_pokemon_sha256",
                 "legality_warnings_before", "legality_warnings_after",
                 "hidden_power_before", "hidden_power_after"}
        flags = {"preserved_unrelated": True, "checksums_valid": True, "signature_valid": True}
        if not isinstance(diff, dict) or set(diff) != set(mutation) | extra | set(flags):
            raise NativeWriteError("VERIFICATION_FAILED")
        before, after = mutation.get("expected_ivs"), diff["after_ivs"]
        if (not isinstance(before, list) or len(before) != 6
            or any(type(v) is not int or not 0 <= v <= 31 for v in before)):
            raise NativeWriteError("VERIFICATION_FAILED")
        expected_ivs = before.copy()
        expected_nature = mutation.get("expected_nature")
        if mutation.get("item_code") == "menta_naturaleza":
            expected_nature = mutation.get("nature_id")
        elif mutation.get("item_code") == "chapa_plateada":
            stats = ("hp", "atk", "defense", "spa", "spd", "spe")
            if mutation.get("stat") not in stats:
                raise NativeWriteError("VERIFICATION_FAILED")
            expected_ivs[stats.index(mutation["stat"])] = 31
        elif mutation.get("item_code") == "chapa_dorada":
            expected_ivs = [31] * 6
        else:
            raise NativeWriteError("VERIFICATION_FAILED")
        if (type(expected_nature) is not int or not 0 <= expected_nature <= 24
            or type(diff["before_nature"]) is not int or type(diff["after_nature"]) is not int
            or diff["before_nature"] != mutation.get("expected_nature")
            or diff["after_nature"] != expected_nature
            or not isinstance(diff["before_ivs"], list) or not isinstance(after, list)
            or diff["before_ivs"] != before or after != expected_ivs
            or any(type(v) is not int for v in diff["before_ivs"] + after)
            or diff["before_pokemon_sha256"] != mutation.get("expected_pokemon_sha256")
            or not re.fullmatch(r"[a-f0-9]{64}", str(diff["after_pokemon_sha256"]))
            or diff["after_pokemon_sha256"] == diff["before_pokemon_sha256"]
            or any(type(diff[k]) is not int or not 0 <= diff[k] <= 0xffffffff for k in ("target_pid", "target_ec"))
            or any(type(diff[k]) is not int or not 0 <= diff[k] <= 15 for k in ("hidden_power_before", "hidden_power_after"))
            or any(not isinstance(diff[k], list) or len(diff[k]) > 200 or
                   any(not isinstance(v, str) or len(v) > 2048 for v in diff[k])
                   for k in ("legality_warnings_before", "legality_warnings_after"))):
            raise NativeWriteError("VERIFICATION_FAILED")
        return mutation | flags | {k: diff[k] for k in extra}

    def inspect_training(self, source, location, box_index, slot_index):
        """Read-only target fingerprint and actual values, from these exact bytes."""
        if (type(source) is not bytes or len(source) not in NATIVE_SIZES.values()
            or location not in ("party", "box") or type(slot_index) is not int
            or not 0 <= slot_index < (6 if location == "party" else 30)
            or (box_index is not None if location == "party" else
                type(box_index) is not int or not 0 <= box_index < 32)):
            raise NativeWriteError("INVALID_REQUEST")
        response = self._run("--inspect-training", dict(schema_version=1,
            source_base64=base64.b64encode(source).decode("ascii"), location=location,
            box_index=box_index, slot_index=slot_index))
        info = response["semantic_diff"]
        keys = {"location", "box_index", "slot_index", "pokemon_sha256", "nature", "ivs",
                "target_pid", "target_ec", "is_egg", "legality_warnings", "hidden_power_type"}
        if (response["status"] != "inspected" or response["source_sha256"] != _digest(source)
            or response["game"] not in NATIVE_SIZES or not re.fullmatch(r"[a-f0-9]{64}", str(response["trainer_key"]))
            or response["output_base64"] is not None or response["output_sha256"] is not None
            or not isinstance(info, dict) or set(info) != keys
            or (info["location"], info["box_index"], info["slot_index"]) != (location, box_index, slot_index)
            or type(info["box_index"]) is not type(box_index) or type(info["slot_index"]) is not int
            or not re.fullmatch(r"[a-f0-9]{64}", str(info["pokemon_sha256"]))
            or type(info["nature"]) is not int or not 0 <= info["nature"] <= 24
            or not isinstance(info["ivs"], list) or len(info["ivs"]) != 6
            or any(type(v) is not int or not 0 <= v <= 31 for v in info["ivs"])
            or type(info["is_egg"]) is not bool
            or any(type(info[k]) is not int or not 0 <= info[k] <= 0xffffffff for k in ("target_pid", "target_ec"))
            or type(info["hidden_power_type"]) is not int or not 0 <= info["hidden_power_type"] <= 15
            or not isinstance(info["legality_warnings"], list) or len(info["legality_warnings"]) > 200
            or any(not isinstance(v, str) or len(v) > 2048 for v in info["legality_warnings"])):
            raise NativeWriteError("VERIFICATION_FAILED")
        return {"game": response["game"], "trainer_key": response["trainer_key"],
                "source_sha256": response["source_sha256"], **info}

    def inspect_friendship(self, source):
        """Read-only current party and every occupied PC box slot, each with its
        real (game) friendship, from these exact bytes. Eggs, locked slots and
        unsupported Pokémon are not eligible; empty box slots are not listed."""
        if type(source) is not bytes or len(source) not in NATIVE_SIZES.values():
            raise NativeWriteError("UNSUPPORTED_FORMAT")
        response = self._run("--inspect-friendship", dict(schema_version=1,
            source_base64=base64.b64encode(source).decode("ascii")))
        info = response["semantic_diff"]
        keys = {"slot_index", "species", "form", "nickname", "level", "friendship", "eligible", "pokemon_sha256"}
        valid = isinstance(info, dict) and set(info) == {"party", "boxes"}
        party = info["party"] if valid else None
        boxes = info["boxes"] if valid else None

        def bad(m, extra):
            return (not isinstance(m, dict) or set(m) != keys | extra
                    or any(type(m[k]) is not int for k in ("slot_index", "species", "form", "level", "friendship"))
                    or not 0 <= m["species"] <= 1023 or not 0 <= m["form"] <= 255 or not 0 <= m["level"] <= 100
                    or not 0 <= m["friendship"] <= 255 or type(m["eligible"]) is not bool
                    or not isinstance(m["nickname"], str) or len(m["nickname"]) > 24
                    or not re.fullmatch(r"[a-f0-9]{64}", str(m["pokemon_sha256"])))

        if (response["status"] != "inspected" or response["source_sha256"] != _digest(source)
            or response["game"] not in NATIVE_SIZES or not re.fullmatch(r"[a-f0-9]{64}", str(response["trainer_key"]))
            or response["output_base64"] is not None or response["output_sha256"] is not None
            or not isinstance(party, list) or len(party) > 6
            or any(bad(m, set()) or m["slot_index"] != i for i, m in enumerate(party))
            or not isinstance(boxes, list) or len(boxes) > 32 * 30
            or any(bad(m, {"box_index"}) or type(m["box_index"]) is not int or not 0 <= m["box_index"] < 32
                   or not 0 <= m["slot_index"] < 30 or m["species"] == 0 for m in boxes)):
            raise NativeWriteError("VERIFICATION_FAILED")
        # Strictly increasing box/slot order: each place is listed at most once.
        places = [m["box_index"] * 30 + m["slot_index"] for m in boxes]
        if any(a >= b for a, b in zip(places, places[1:])):
            raise NativeWriteError("VERIFICATION_FAILED")
        return {"game": response["game"], "trainer_key": response["trainer_key"],
                "source_sha256": response["source_sha256"], "party": party, "boxes": boxes}

    def inspect_box_level(self, source, box_index):
        """Read-only badges and one PC box with each Pokémon's level, from these
        exact bytes; empty slots are not listed. The party counts tell whether
        the game's own levels match the growth curves used here."""
        if type(source) is not bytes or len(source) not in NATIVE_SIZES.values():
            raise NativeWriteError("UNSUPPORTED_FORMAT")
        response = self._run("--inspect-box-level", dict(schema_version=1,
            source_base64=base64.b64encode(source).decode("ascii"), box_index=box_index))
        info = response["semantic_diff"]

        def bad(slot):
            return (not isinstance(slot, dict)
                    or set(slot) != {"slot_index", "species", "is_egg", "eligible", "level"}
                    or any(type(slot[k]) is not int for k in ("slot_index", "species", "level"))
                    or any(type(slot[k]) is not bool for k in ("is_egg", "eligible"))
                    or not 0 <= slot["slot_index"] < 30 or not 1 <= slot["species"] <= 1023
                    or not (slot["level"] == 0 if slot["is_egg"] else 1 <= slot["level"] <= 100)
                    or (slot["is_egg"] and slot["eligible"]))

        if (response["status"] != "inspected" or response["source_sha256"] != _digest(source)
            or response["game"] not in NATIVE_SIZES or not re.fullmatch(r"[a-f0-9]{64}", str(response["trainer_key"]))
            or response["output_base64"] is not None or response["output_sha256"] is not None
            or not isinstance(info, dict)
            or set(info) != {"box_index", "badges", "party_levels", "party_level_mismatches", "slots"}
            or type(info["box_index"]) is not int or info["box_index"] != box_index
            or not (info["badges"] is None or type(info["badges"]) is int and 0 <= info["badges"] <= 8)
            or any(type(info[k]) is not int for k in ("party_levels", "party_level_mismatches"))
            or not 0 <= info["party_level_mismatches"] <= info["party_levels"] <= 6
            or not isinstance(info["slots"], list) or any(bad(slot) for slot in info["slots"])
            or any(a["slot_index"] >= b["slot_index"] for a, b in zip(info["slots"], info["slots"][1:]))):
            raise NativeWriteError("VERIFICATION_FAILED")
        return {key: response[key] for key in ("game", "trainer_key", "source_sha256")} | info

    def egg_reward_capacity(self, source):
        """Read Box 6 only from these exact, native-validated source bytes."""
        if type(source) is not bytes or len(source) not in NATIVE_SIZES.values():
            raise NativeWriteError("UNSUPPORTED_FORMAT")
        response = self._run("--egg-reward-capacity", dict(schema_version=1,
            source_base64=base64.b64encode(source).decode("ascii")))
        info = response["semantic_diff"]
        if (response["status"] != "inspected" or response["source_sha256"] != _digest(source)
            or response["game"] not in NATIVE_SIZES
            or not isinstance(response["trainer_key"], str)
            or not re.fullmatch("[0-9a-f]{64}", response["trainer_key"])
            or response["output_base64"] is not None or response["output_sha256"] is not None
            or not isinstance(info, dict) or set(info) != {"box_index", "slot_index", "can_insert"}
            or type(info["box_index"]) is not int or info["box_index"] != 5
            or type(info["can_insert"]) is not bool
            or (info["can_insert"] and (type(info["slot_index"]) is not int or not 0 <= info["slot_index"] < 30))
            or (not info["can_insert"] and info["slot_index"] is not None)):
            raise NativeWriteError("VERIFICATION_FAILED")
        return {key: response[key] for key in ("game", "trainer_key", "source_sha256")} | info

    def audit_snapshot(self, source):
        """Read-only bag and friendship of these exact bytes, for the admin audit."""
        if type(source) is not bytes or len(source) not in NATIVE_SIZES.values():
            raise NativeWriteError("UNSUPPORTED_FORMAT")
        response = self._run("--audit-snapshot", dict(schema_version=1,
            source_base64=base64.b64encode(source).decode("ascii")))
        info = response["semantic_diff"]
        if (response["status"] != "inspected" or response["source_sha256"] != _digest(source)
            or response["game"] not in NATIVE_SIZES or response["output_base64"] is not None
            or response["output_sha256"] is not None or not isinstance(info, dict)
            or set(info) != {"pouches", "pokemon"} or not isinstance(info["pouches"], list)
            or not isinstance(info["pokemon"], list)):
            raise NativeWriteError("VERIFICATION_FAILED")
        for pouch in info["pouches"]:
            if (not isinstance(pouch, dict) or set(pouch) != {"type", "items"}
                or not isinstance(pouch["type"], str) or not isinstance(pouch["items"], list)
                or any(not isinstance(i, dict) or set(i) != {"id", "count"}
                       or type(i["id"]) is not int or type(i["count"]) is not int
                       or i["id"] < 1 or i["count"] < 1 for i in pouch["items"])):
                raise NativeWriteError("VERIFICATION_FAILED")
        if any(not isinstance(p, dict) or set(p) != {"pid", "ec", "friendship"}
               or type(p["pid"]) is not int or type(p["ec"]) is not int
               or type(p["friendship"]) is not int or not 0 <= p["friendship"] <= 255
               for p in info["pokemon"]):
            raise NativeWriteError("VERIFICATION_FAILED")
        return {"game": response["game"], "source_sha256": response["source_sha256"],
                "pouches": info["pouches"], "pokemon": info["pokemon"]}

    def plan_transfer(
        self,
        source,
        destination,
        *,
        pair_id,
        box_index,
        slot_index,
        target_pid,
        target_ec,
        location="box",
    ):
        """Private planner seam; never expose peer bytes or this plan as authority."""
        request = {
            "schema_version": 1,
            "source_base64": base64.b64encode(source).decode("ascii"),
            "destination_base64": base64.b64encode(destination).decode("ascii"),
            "pair_id": pair_id,
            "location": location,
            "box_index": box_index,
            "slot_index": slot_index,
            "target_pid": target_pid,
            "target_ec": target_ec,
        }
        response = self._run("--plan-transfer", request)
        if response["status"] != "planned" or response["source_sha256"] != _digest(
            source
        ):
            raise NativeWriteError("VERIFICATION_FAILED")
        plans = {
            side: WriteIntent.create(**response["semantic_diff"][side])
            for side in ("source", "destination")
        }
        if plans["source"].expected_sha256 != _digest(source) or plans[
            "destination"
        ].expected_sha256 != _digest(destination):
            raise NativeWriteError("VERIFICATION_FAILED")
        return plans

    def inventory(self, source: bytes, items: tuple[str, ...] | None = None) -> dict:
        """Read-only counts and per-title limits for this exact file: the quick
        items, or up to 8 named objects (072: Shop objects; `max` 0 = this
        game's bag cannot hold it)."""
        if type(source) is not bytes or len(source) not in NATIVE_SIZES.values():
            raise NativeWriteError("UNSUPPORTED_FORMAT")
        request = {
            "schema_version": 1,
            "source_base64": base64.b64encode(source).decode("ascii"),
        }
        if items is not None:
            if not 1 <= len(items) <= 8 or len(set(items)) != len(items):
                raise NativeWriteError("INVALID_REQUEST")
            request["items"] = list(items)
        response = self._run("--inventory-items", request)
        names = set(QUICK_ITEMS if items is None else items)
        items = response["semantic_diff"]
        if (
            response["status"] != "inspected"
            or response["source_sha256"] != _digest(source)
            or response["output_base64"] is not None
            or not isinstance(items, dict)
            or set(items) != names
            or any(
                set(v) != {"count", "max", "addable"}
                or any(type(v[k]) is not int or v[k] < 0 for k in v)
                or v["count"] > v["max"]
                or v["addable"] > v["max"] - v["count"]
                for v in items.values()
            )
        ):
            raise NativeWriteError("VERIFICATION_FAILED")
        return {
            "game": response["game"],
            "trainer_key": response["trainer_key"],
            "source_sha256": response["source_sha256"],
            "items": items,
        }

    def prepare(self, source: bytes, intent: WriteIntent) -> PreparedNative:
        request = self._input(source, intent)
        response = self._run("--prepare-write", request)
        try:
            encoded = response["output_base64"]
            if not isinstance(encoded, str):
                raise ValueError("invalid_native_output")
            output = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError, binascii.Error):
            raise NativeWriteError("VERIFICATION_FAILED") from None
        self._validate(response, source, output, intent, "prepared")
        prepared = PreparedNative(
            output=output,
            game=response["game"],
            trainer_key=response["trainer_key"],
            source_hash=response["source_sha256"],
            output_hash=response["output_sha256"],
            semantic_diff=response["semantic_diff"],
            contract={"schema_version": 1, "writer_version": self.version},
        )
        self.verify(source, output, intent, prepared)
        return prepared

    def verify(
        self,
        original: bytes,
        persisted: bytes,
        intent: WriteIntent,
        prepared: PreparedNative,
    ) -> None:
        request = self._input(original, intent)
        if (
            type(persisted) is not bytes
            or not isinstance(prepared, PreparedNative)
            # Recovery reconstructs the receipt without duplicating candidate
            # bytes in the journal. The native verifier independently derives
            # and checks the mutation from the original backup in either case.
            or (prepared.output and prepared.output != persisted)
            or len(persisted) != len(original)
            or prepared.source_hash != _digest(original)
            or prepared.output_hash != _digest(persisted)
            or prepared.game != intent.game
            or prepared.trainer_key != intent.trainer_key
            or prepared.contract
            != {"schema_version": 1, "writer_version": self.version}
        ):
            raise NativeWriteError("VERIFICATION_FAILED")
        request["output_base64"] = base64.b64encode(persisted).decode("ascii")
        response = self._run("--verify-write", request)
        if response["output_base64"] is not None:
            raise NativeWriteError("VERIFICATION_FAILED")
        self._validate(response, original, persisted, intent, "verified")
        actual_diff, recorded_diff = response["semantic_diff"], prepared.semantic_diff
        if intent.mutation.get("kind") == "virtual_training":
            # Historical journals contain official-game legality diagnostics.
            # These are not authority for PokeApp randomized saves. Validate
            # the recorded proof schema, then exclude only these two lists;
            # native byte regeneration and every integrity/identity field stay
            # mandatory. Canonical JSON also distinguishes bool from int.
            self._training_diff(intent.mutation, recorded_diff)
            informational = {"legality_warnings_before", "legality_warnings_after"}
            try:
                actual_diff = json.dumps({k: v for k, v in actual_diff.items() if k not in informational},
                                         sort_keys=True, allow_nan=False)
                recorded_diff = json.dumps({k: v for k, v in recorded_diff.items() if k not in informational},
                                           sort_keys=True, allow_nan=False)
            except (TypeError, ValueError):
                raise NativeWriteError("VERIFICATION_FAILED") from None
        if actual_diff != recorded_diff:
            raise NativeWriteError("VERIFICATION_FAILED")
