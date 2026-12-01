"""Run robbery recovery regressions against the final frozen Launcher modules.

No account, production request or player file is used. The existing suite owns
its temporary files, synthetic journals and in-memory server/native doubles.
"""

import argparse
import json
from pathlib import Path
import sys
import unittest

from tools.validate_shop_delivery_package import PackagedApplication, portable_code

ROOT = Path(__file__).resolve().parents[1]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--build", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    output = args.out.resolve()
    if output.exists():
        raise ValueError("Use a new report path")
    core = args.build.resolve(strict=True) / "release/win-unpacked/resources/runtime/core/PokeApp.Core.exe"
    importer = PackagedApplication(core)
    modules = ("app.launcher.runtime", "app.launcher.transfer", "app.launcher.write_control",
               "app.launcher.save_activity", "app.launcher.write_engine")
    for module in modules:
        source = ROOT / (module.replace(".", "/") + ".py")
        if portable_code(importer.archive.extract(module)) != portable_code(compile(
                source.read_bytes(), str(source), "exec")):
            raise ValueError("Packaged bytecode differs: " + module)
    if any(name == "app" or name.startswith("app.") for name in sys.modules):
        raise ValueError("An application module was loaded outside the package")
    sys.meta_path.insert(0, importer)
    sys.path.insert(0, str(ROOT / "tests"))
    suite = unittest.defaultTestLoader.loadTestsFromName("test_robbery_auto_delivery.AutoDeliveryTests")
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    report = {"status": "PASS" if result.wasSuccessful() else "FAIL", "tests": result.testsRun,
              "failures": len(result.failures), "errors": len(result.errors), "skipped": len(result.skipped),
              "bytecode_equals_source": list(modules), "production_requests": 0,
              "files": "temporary synthetic files only"}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))
    if not result.wasSuccessful():
        raise SystemExit(1)


if __name__ == "__main__":
    main()
