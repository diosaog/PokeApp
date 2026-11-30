"""Prepare a separate corrected save for a proven Lupa -> Telescopio delivery.

Never edits a live save or a historical server receipt. The original delivery
must reproduce the supplied delivered bytes exactly, before substituting the
correct item in the same source. The native writer verifies both changes and
preserves every unrelated byte, Pokemon, and inventory entry.
"""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from app.save_parser.write_models import WriteIntent
from app.save_parser.writer import PkhexProcessWriter


def prepare_replacement(writer, source, delivered, receipt):
    if (
        receipt.get("status") != "DELIVERED"
        or receipt.get("kind") != "bag"
        or receipt.get("item_code") != "zoom_lens"
        or receipt.get("game_item_id") != 276
        or sha256(source).hexdigest() != receipt.get("source_sha256")
        or sha256(delivered).hexdigest() != receipt.get("output_sha256")
    ):
        raise ValueError("DELIVERY_EVIDENCE_MISMATCH")
    purchase_id = str(UUID(receipt["purchase_id"]))
    operation_id = str(UUID(receipt["operation_id"]))
    names = ("zoom_lens", "wide_lens")
    before = writer.inventory(source, names)
    if before["game"] != receipt["game"]:
        raise ValueError("DELIVERY_GAME_MISMATCH")

    def intent(item):
        return WriteIntent.create(
            expected_sha256=receipt["source_sha256"],
            game=before["game"],
            trainer_key=before["trainer_key"],
            mutation={
                "kind": "deliver_item",
                "item": item,
                "quantity": 1,
                "expected_count": before["items"][item]["count"],
                "purchase_id": purchase_id,
                "attempt": operation_id,
            },
        )

    mistaken = writer.prepare(source, intent("zoom_lens"))
    if mistaken.output != delivered:
        raise ValueError("DELIVERED_SAVE_HAS_OTHER_CHANGES")
    corrected = writer.prepare(source, intent("wide_lens"))
    actual = writer.inventory(delivered, names)
    after = writer.inventory(corrected.output, names)
    if (
        after["game"] != actual["game"]
        or after["trainer_key"] != actual["trainer_key"]
        or after["items"]["zoom_lens"]["count"]
        != actual["items"]["zoom_lens"]["count"] - 1
        or after["items"]["wide_lens"]["count"]
        != actual["items"]["wide_lens"]["count"] + 1
    ):
        raise ValueError("REPLACEMENT_VERIFICATION_FAILED")
    report = {
        "status": "PREPARED_AND_NATIVELY_VERIFIED",
        "applied_to_player": False,
        "purchase_id": purchase_id,
        "original_delivery_operation_id": operation_id,
        "game": before["game"],
        "source_sha256": receipt["source_sha256"],
        "delivered_sha256": receipt["output_sha256"],
        "corrected_sha256": sha256(corrected.output).hexdigest(),
        "before_counts": {name: actual["items"][name]["count"] for name in names},
        "after_counts": {name: after["items"][name]["count"] for name in names},
        "preserved_unrelated": True,
    }
    return corrected.output, report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--native", type=Path, required=True)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--delivered", type=Path, required=True)
    cli.add_argument("--receipt", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    report_path = args.output.with_name(args.output.name + ".repair.json")
    if args.output.exists() or report_path.exists():
        raise ValueError("OUTPUT_MUST_BE_NEW")
    output, report = prepare_replacement(
        PkhexProcessWriter(args.native),
        args.source.read_bytes(),
        args.delivered.read_bytes(),
        json.loads(args.receipt.read_text("utf-8")),
    )
    # An artifact only: exclusive creation cannot replace the player's save.
    with args.output.open("xb") as stream:
        stream.write(output)
    with report_path.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
