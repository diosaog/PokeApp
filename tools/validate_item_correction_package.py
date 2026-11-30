"""Prove automatic correction from final packaged bytecode and native runtime.

Only the newly generated Package Test fixture is admitted. Every file, journal,
backup and in-memory server receipt belongs to a fresh evidence directory.
"""

import argparse
import json
import os
import sys
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

from tools.validate_shop_delivery_package import PackagedApplication, portable_code


ROOT = Path(__file__).resolve().parents[1]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--build", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    build, out = args.build.resolve(strict=True), args.out.resolve()
    if out.exists():
        raise ValueError("Use a fresh evidence directory")
    out.mkdir(parents=True)
    report = {"status": "RUNNING", "checks": [], "server": "in-memory fixture only"}

    def check(value, label):
        if not value:
            raise AssertionError(label)
        report["checks"].append(label)
        print("PASS", label, flush=True)

    runtime = build / "release/win-unpacked/resources/runtime"
    importer = PackagedApplication(runtime / "core/PokeApp.Core.exe")
    for module in ("app.launcher.item_corrections", "app.launcher.runtime", "app.launcher.write_engine",
                   "app.launcher.write_control", "app.save_parser.writer"):
        source = ROOT / (module.replace(".", "/") + ".py")
        check(portable_code(importer.archive.extract(module)) == portable_code(compile(
            source.read_bytes(), str(source), "exec")), module + " packaged bytecode equals final source")
    with ZipFile(runtime / "licenses/parser-corresponding-source.zip") as source_zip:
        check(source_zip.read("adapter/NativeItemCorrection.cs") == (
            ROOT / "companion/parser/PokeApp.Parser/NativeItemCorrection.cs").read_bytes(),
            "native correction source accompanies the packaged parser")
    if any(n == "app" or n.startswith("app.") for n in sys.modules):
        raise RuntimeError("An application module was imported outside the package")
    sys.meta_path.insert(0, importer)

    from app.launcher.backend import BackendError
    from app.launcher.item_corrections import KIND, LauncherItemCorrections
    from app.launcher.save_activity import SaveActivityGate
    from app.launcher.write_control import LocalWriteController
    from app.launcher.write_engine import LocalWriteEngine, WriteIntent
    from app.launcher.write_files import WindowsWriteFiles, WriteSafetyError
    from app.save_parser.adapter import PkhexProcessParser
    from app.save_parser.writer import PkhexProcessWriter

    os.environ["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")
    os.environ["DOTNET_ROOT"] = str(out / "unavailable-dotnet")
    os.environ["DOTNET_MULTILEVEL_LOOKUP"] = "0"
    native_path = runtime / "parser/PokeApp.Parser.exe"
    native = PkhexProcessWriter(native_path)
    source = (build / "synthetic-fixture/main").read_bytes()
    observed = PkhexProcessParser(native_path).parse(source)
    check(observed.game == "X" and observed.trainer.name == "Package Test"
          and observed.trainer.tid == 54321 and observed.trainer.sid == 12345,
          "new synthetic fixture admitted; packaged native runtime needs no installed .NET")
    read = native.inventory(source, ("zoom_lens", "wide_lens"))
    seed = WriteIntent.create(game=read["game"], trainer_key=read["trainer_key"], expected_sha256=read["source_sha256"],
        mutation=dict(kind="deliver_item", item="zoom_lens", quantity=1,
                      expected_count=read["items"]["zoom_lens"]["count"], purchase_id=str(uuid4()), attempt=str(uuid4())))
    wrong = native.prepare(source, seed).output
    native.verify(source, wrong, seed, native.prepare(source, seed))
    initial = native.inventory(wrong, ("zoom_lens", "wide_lens"))
    target = out / "disposable-save"
    target.write_bytes(wrong)
    processes = []

    class Server:
        sid, tid, cid, purchase = (str(uuid4()) for _ in range(4))
        status, operation, source_hash, output_hash, drop, completions = "PENDING", None, None, None, True, 0

        def listing(self):
            return dict(id=self.cid, purchase_id=self.purchase, from_item="zoom_lens", to_item="wide_lens",
                game="X", authorized_trainer_key=initial["trainer_key"], status=self.status)

        def receipt(self):
            return dict(id=self.cid, purchase_id=self.purchase, status=self.status,
                operation_id=self.operation, source_sha256=self.source_hash, output_sha256=self.output_hash)

        def claim(self, cid, operation, digest, game):
            assert cid == self.cid and game == "X" and self.status in ("PENDING", "RESERVED")
            assert self.operation in (None, operation)
            self.status, self.operation, self.source_hash = "RESERVED", operation, digest
            return self.receipt()

        def release(self, cid, operation):
            assert self.status != "COMPLETED"
            self.status, self.operation = "PENDING", None
            return self.receipt()

        def complete(self, cid, operation, original, output):
            assert cid == self.cid and operation == self.operation
            assert sha256(original).hexdigest() == self.source_hash
            reading = native.inventory(original, ("zoom_lens", "wide_lens"))
            intent = WriteIntent.create(game="X", trainer_key=reading["trainer_key"],
                expected_sha256=self.source_hash, mutation=dict(kind=KIND, from_item="zoom_lens", to_item="wide_lens",
                expected_from_count=reading["items"]["zoom_lens"]["count"],
                expected_to_count=reading["items"]["wide_lens"]["count"],
                purchase_id=self.purchase, correction_id=self.cid))
            prepared = native.prepare(original, intent)
            native.verify(original, output, intent, prepared)
            digest = sha256(output).hexdigest()
            assert self.output_hash in (None, digest)
            self.status, self.output_hash = "COMPLETED", digest
            self.completions += 1
            if self.drop:
                self.drop = False
                raise BackendError("BACKEND_UNAVAILABLE")
            return self.receipt()

    server = Server()

    def flow():
        engine = LocalWriteEngine(out / "journal", native,
            files=WindowsWriteFiles(process_names=lambda: list(processes)))
        controller = LocalWriteController(SaveActivityGate(), lambda: str(target), engine)
        return LauncherItemCorrections(controller, server, trainer_id=server.tid), engine

    repair, engine = flow()
    check(engine.allows(KIND), "automatic correction is enabled in the production engine")
    processes.append("Lime3DS.exe")
    try:
        repair.apply(server.listing())
        raise AssertionError("Emulator-open correction admitted")
    except WriteSafetyError as error:
        check(error.code == "EMULATOR_RUNNING" and server.status == "PENDING" and target.read_bytes() == wrong,
              "running emulator defers without changing, claiming or pausing ordinary sync")
    processes.clear()
    result = repair.apply(server.listing())
    after = target.read_bytes()
    check(result["status"] == "WRITTEN" and server.status == "COMPLETED",
          "lost completion leaves the verified local write for receipt recovery")
    actual = native.inventory(after, ("zoom_lens", "wide_lens"))
    check(actual["items"]["zoom_lens"]["count"] == initial["items"]["zoom_lens"]["count"]-1
          and actual["items"]["wide_lens"]["count"] == initial["items"]["wide_lens"]["count"]+1,
          "real native bag loses one Telescopio and gains one Lupa")
    record = repair.records()[0]
    check(engine._backup_bytes(engine._load(record["operation_id"])) == wrong,
          "independent verified backup retains exact pre-correction bytes")
    check(bool(record["intent"]["mutation"]["attempt"]), "fresh attempt nonce is present in the shipped correction journal")
    check(repair.controller.gate.recovery_required, "lost server reply pauses sync until journal settles")
    repair, engine = flow()
    settled = repair.settle()
    check(settled == {"waiting": [], "completed": [server.cid]} and target.read_bytes() == after,
          "fresh packaged engine completes the same proof without a second physical swap")
    check(not repair.controller.gate.recovery_required, "completed receipt resumes ordinary sync")
    repair.apply(dict(server.listing(), status="PENDING"))
    check(target.read_bytes() == after and server.completions == 2,
          "stale pending listing cannot repeat a completed correction")
    report.update(status="PASS", checks_count=len(report["checks"]))
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
