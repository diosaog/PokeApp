"""Prove this prepared feature changes neither public API nor shipped web assets.

Use the local pre-work baseline captured before implementation. This tool only
reads compiled files and creates an unconfigured FastAPI OpenAPI projection;
it never connects to a database or publishes/activates a feature.
"""

import argparse
import hashlib
import json
from pathlib import Path

from app.api.config import APIConfig
from app.api.dependencies import ApiContainer
from app.api.main import create_app
from tools.phase30_release_audit import DEPLOYED, PENDING

ROOT = Path(__file__).resolve().parents[1]


def compiled_assets():
    dist = ROOT / "web/dist"
    if not (dist / "index.html").is_file():
        raise ValueError("Build the production web before checking invisibility")
    return {
        path.relative_to(dist).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in dist.rglob("*")
        if path.is_file() and (
            path.suffix in (".js", ".css")
            or path.name in ("index.html", "build-config.json", "_headers")
        )
    }


def validate(baseline):
    before = json.loads(baseline.read_text(encoding="utf-8"))
    schema = create_app(container=ApiContainer(), config=APIConfig()).openapi()
    digest = hashlib.sha256(json.dumps(schema, sort_keys=True).encode()).hexdigest()
    current = compiled_assets()
    problems = []
    if digest != before["api_schema_sha256"]:
        problems.append("The public API contract changed")
    if any("roulette" in path or "ruleta" in path for path in schema["paths"]):
        problems.append("A roulette endpoint was mounted")
    if current != before["artifacts"]:
        problems.append("The shipped web contains a change from the published baseline")
    if PENDING or not DEPLOYED[-1].name.startswith("093_"):
        problems.append("The operational migration window changed")
    return {
        "status": "FAIL" if problems else "PASS",
        "public_api_paths": len(schema["paths"]),
        "public_web_artifacts": len(current),
        "public_api_unchanged": digest == before["api_schema_sha256"],
        "public_web_unchanged": current == before["artifacts"],
        "operational_migrations": DEPLOYED[-1].name,
        "problems": problems,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = validate(args.baseline)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))
    if report["problems"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
