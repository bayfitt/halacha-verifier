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
    coverage = dict(audit["coverage"])
    coverage["queue_ref"] = {
        "inventory_id": coverage["work_id"],
        "unit_id": coverage["current_unit_id"],
    }
    return {
        "id": audit["id"],
        "published_at": audit["published_at"],
        "title": audit["title"][lang],
        "author": audit["author"],
        "work": audit["work"],
        "material_claim_inventory_complete": audit["material_claim_inventory_complete"],
        "coverage": coverage,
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
    coverage = audit["coverage"]
    (dist / "review-queue.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "issues": [
                    {
                        "id": coverage["work_id"],
                        "units": [
                            {
                                "id": coverage["current_unit_id"],
                                "status": "audited",
                                "audit_id": audit["id"],
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return dist


def tamper_with_file(source: Path, destination: Path, suffix: str, replacement: bytes) -> None:
    with zipfile.ZipFile(source) as archive:
        files = {name: archive.read(name) for name in archive.namelist() if not name.endswith("/")}
    target = next(name for name in files if name.endswith(suffix))
    files[target] = replacement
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

        cases = [
            (".lean", b"this is deliberately invalid Lean syntax\n", "Lean"),
            (".mm0", b"tampered MM0 specification\n", "MM0"),
        ]
        for index, (suffix, replacement, label) in enumerate(cases):
            bad_package = root / f"tampered-{index}.zip"
            try:
                tamper_with_file(args.package, bad_package, suffix, replacement)
            except StopIteration as error:
                raise RuntimeError(f"valid package did not contain the expected {label} attachment") from error
            bad_dist = make_dist(root / f"invalid-{index}", audit, bad_package)
            try:
                build_feeds.build(bad_dist, BASE)
            except ValueError as error:
                if "formal proof checker rejected the package" not in str(error):
                    raise
            else:
                raise RuntimeError(f"the Site feed gate accepted a tampered {label} attachment")
        print("PASS: the real checker accepted the valid package and blocked tampered Lean and MM0 attachments")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
