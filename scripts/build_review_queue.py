#!/usr/bin/env python3
"""Build the Site's bilingual, metadata-only review queue from checked inventories."""

import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
QUEUE_DIR = ROOT / "queue"
OUTPUT = ROOT / "sites" / "human-slop-audit" / "dist" / "review-queue.json"


def build_queue() -> dict:
    issues = []
    for path in sorted(QUEUE_DIR.glob("*.json")):
        inventory = json.loads(path.read_text(encoding="utf-8"))
        publication = inventory["publication"]
        issues.append(
            {
                "id": inventory["id"],
                "title": publication["title"],
                "publisher": publication["publisher"],
                "issue_date_label": publication["issue_date_label"],
                "gregorian_publication_date": publication["gregorian_publication_date"],
                "contents_url": publication["contents_url"],
                "inventory_basis": publication["inventory_basis"],
                "inventory_complete": publication["inventory_complete"],
                "queue_notice": inventory["queue_notice"],
                "units": [
                    {
                        key: value
                        for key, value in unit.items()
                        if key in {"id", "source_id", "parent_id", "kind", "title", "author", "authors", "source_url", "status", "reason"}
                        or key == "audit_id"
                    }
                    for unit in inventory["units"]
                ],
            }
        )
    return {"schema_version": 1, "issues": issues}


def render() -> str:
    return json.dumps(build_queue(), ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if the committed Site file is stale")
    args = parser.parse_args()
    expected = render()
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding="utf-8") != expected:
            parser.exit(1, f"{OUTPUT.relative_to(ROOT)} is stale; run python3 scripts/build_review_queue.py\n")
        print(f"review queue Site data is current: {OUTPUT.relative_to(ROOT)}")
        return 0
    OUTPUT.write_text(expected, encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
