#!/usr/bin/env python3
"""Exercise the real Site gate with one valid and one tampered proof ZIP."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import zipfile


REPO = Path(__file__).resolve().parents[1]
SITE_BUILDER = REPO / "sites" / "human-slop-audit" / "build_feeds.py"
SPEC = importlib.util.spec_from_file_location("build_feeds", SITE_BUILDER)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("could not load the Site feed builder")
build_feeds = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_feeds)

BASE = "https://formal-gate.example.test"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_item(audit: dict, lang: str, package: Path) -> dict:
    findings = []
    for finding in audit["findings"]:
        record = {key: value for key, value in finding.items() if key not in {"summary"}}
        record["summary"] = finding["summary"]
        findings.append(record)
    return {
        "id": audit["id"],
        "published_at": audit["published_at"],
        "title": audit["title"][lang],
        "author": audit["author"],
        "work": audit["work"],
        "coverage": audit["coverage"],
        "source_analysis": audit["source_analysis"],
        "topics": audit["topics"],
        "summary": audit["summary"][lang],
        "source_notice": audit["source_notice"],
        "findings": findings,
        "sources": audit["sources"],
        "package": {
            "url": "packages/library-gap.zip",
            "sha256": digest(package),
            "size_bytes": package.stat().st_size,
        },
    }


def make_dist(root: Path, audit: dict, package: Path) -> Path:
    dist = root / "dist"
    packages = dist / "packages"
    packages.mkdir(parents=True, exist_ok=True)
    copied_package = packages / "library-gap.zip"
    copied_package.write_bytes(package.read_bytes())
    for lang in ("en", "he"):
        dataset = {
            "schema_version": 2,
            "generated_at": audit["published_at"],
            "items": [make_item(audit, lang, copied_package)],
        }
        (dist / f"audits-{lang}.json").write_text(
            json.dumps(dataset, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return dist


def tamper_with_lean(source: Path, destination: Path) -> None:
    with zipfile.ZipFile(source) as archive:
        files = {name: archive.read(name) for name in archive.namelist() if not name.endswith("/")}
    lean_path = next(name for name in files if name.startswith("claims/") and name.endswith(".lean"))
    files[lean_path] = b"this is deliberately invalid Lean syntax\n"
    integrity = json.loads(files["integrity.json"])
    integrity["files"] = {
        name: hashlib.sha256(content).hexdigest()
        for name, content in files.items()
        if name != "integrity.json"
    }
    files["integrity.json"] = (json.dumps(integrity, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, help="valid synthetic ZIP created by halacha-verifier package")
    args = parser.parse_args()
    audit = json.loads((REPO / "examples" / "library-gap" / "audit.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="hsa-formal-gate-") as temp:
        root = Path(temp)
        dist = make_dist(root / "valid", audit, args.package)
        en_feed, he_feed = build_feeds.build(dist, BASE)
        if b"cvc5" not in en_feed or b"cvc5" not in he_feed:
            raise RuntimeError("valid synthetic package did not produce checked bilingual feeds")

        bad_package = root / "tampered.zip"
        tamper_with_lean(args.package, bad_package)
        bad_dist = make_dist(root / "invalid", audit, bad_package)
        try:
            build_feeds.build(bad_dist, BASE)
        except ValueError as error:
            if "formal proof checker rejected the package" not in str(error):
                raise
            print("PASS: the real checker accepted the valid package and blocked a tampered Lean proof")
            return 0
        raise RuntimeError("the Site feed gate accepted a tampered Lean proof")


if __name__ == "__main__":
    raise SystemExit(main())
