import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

MODULE_PATH = Path(__file__).resolve().parents[1] / "build_feeds.py"
SPEC = importlib.util.spec_from_file_location("build_feeds", MODULE_PATH)
build_feeds = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_feeds)

BASE = "https://human-slop-audit.example.site"
SOURCE_NOTICE = build_feeds.SOURCE_NOTICE
CLAIM_ID = "toy-if-a-then-b"
FIRST_ISSUE = {
    "id": "gap-link",
    "summary": {
        "en": "This step adds a premise that the previous link did not establish.",
        "he": "בשלב זה מתווספת הנחה שהחוליה הקודמת לא ביססה.",
    },
}


def audited_item(lang, package, *, status="supported", first_issue=None):
    finding = {
        "id": CLAIM_ID,
        "status": status,
        "claim_type": "interpretive",
        "summary": {"en": "The test conclusion follows from its stated premises.", "he": "מסקנת הבדיקה נובעת מהנחות היסוד הרשומות."},
    }
    if first_issue:
        finding["first_issue_link_id"] = first_issue["id"]
        finding["first_issue_summary"] = first_issue["summary"]
    return {
        "id": "fixture-only-logic",
        "published_at": "2026-12-21T12:00:00Z",
        "title": {"en": "Fixture only: conditional rule", "he": "נתוני בדיקה בלבד: כלל מותנה"}[lang],
        "author": "Fixture data",
        "work": "Non-halakhic test fixture",
        "topics": ["test-only"],
        "summary": {"en": "Synthetic input for feed tests only.", "he": "קלט סינתטי לבדיקת עדכונים בלבד."}[lang],
        "source_notice": SOURCE_NOTICE,
        "findings": [finding],
        "sources": [{"title": "Fixture citation", "url": "https://example.invalid/fixture"}],
        "package": package,
    }


def claim_document(finding, *, issue_link_id=None):
    status = finding["status"]
    first_issue_id = issue_link_id or (finding.get("first_issue_link_id") if status in build_feeds.ISSUE_STATUSES else None)
    claim_node_id = f"claim-{finding['id']}"
    step_reason = (
        finding["first_issue_summary"] if first_issue_id
        else {"en": "The listed premise supports this link.", "he": "ההנחה הרשומה תומכת בחוליה זו."}
    )
    if status in build_feeds.ISSUE_STATUSES:
        chain = [
            {"id": "source-link", "from": ["source-node"], "to": "step-node", "kind": "supports", "status": "supported", "reason": {"en": "The source statement is entered as a premise.", "he": "האמירה במקור נרשמת כהנחה."}},
            {"id": first_issue_id, "from": ["step-node"], "to": claim_node_id, "kind": "adds_premise", "status": status, "reason": step_reason},
        ]
    else:
        chain = [{"id": "final-link", "from": ["source-node"], "to": claim_node_id, "kind": "supports", "status": status, "reason": step_reason}]
    return {
        "schema_version": 1,
        "id": claim_node_id,
        "finding_id": finding["id"],
        "proposition": {"en": "A synthetic test proposition.", "he": "טענה סינתטית לצורכי בדיקה."},
        "conclusion": {"op": "truth"},
        "premises": [
            {"id": "source-node", "statement": {"en": "A listed fixture premise.", "he": "הנחת בדיקה רשומה."}, "formula": {"op": "truth"}},
            {"id": "step-node", "statement": {"en": "A derived fixture step.", "he": "שלב בדיקה נגזר."}, "formula": {"op": "truth"}},
        ],
        "argument_chain": chain,
        "lean_check": {"solution_source": f"claims/{finding['id']}.lean"},
    }


def dataset(items=None):
    return {"schema_version": 1, "generated_at": "2026-12-21T18:44:00Z", "items": items or []}


def prepare_dist(root, en, he, *, claim_files=None):
    dist = root / "dist"
    packages = dist / "packages"
    packages.mkdir(parents=True)
    claims = dist / "claims"
    claims.mkdir()
    archive = packages / "fixture-only-logic.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as package:
        if claim_files is None:
            written_claims = set()
            for records in (en, he):
                for item in records["items"]:
                    for finding in item["findings"]:
                        if finding["id"] in written_claims:
                            continue
                        written_claims.add(finding["id"])
                        package.writestr(f"claims/{finding['id']}.json", json.dumps(claim_document(finding), ensure_ascii=False))
                        package.writestr(f"claims/{finding['id']}.lean", "theorem fixture : True := by trivial\n")
        else:
            for name, content in claim_files.items():
                package.writestr(name, content)
    package_record = {
        "url": "/packages/fixture-only-logic.zip",
        "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "size_bytes": archive.stat().st_size,
    }
    for records, lang in ((en, "en"), (he, "he")):
        if records["items"]:
            records["items"][0]["package"] = dict(package_record)
            (dist / f"audits-{lang}.json").write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        else:
            (dist / f"audits-{lang}.json").write_text(json.dumps(records), encoding="utf-8")
    return dist


class FeedContractTests(unittest.TestCase):
    def test_site_links_to_proof_library_and_meqorist_guidance(self):
        index = (Path(__file__).resolve().parents[1] / "dist" / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="https://github.com/bayfitt/halacha-verifier" data-en>Proof library</a>', index)
        self.assertIn('href="https://github.com/bayfitt/halacha-verifier" data-he lang="he" hidden>ספריית ההוכחות</a>', index)
        self.assertIn('href="https://github.com/bayfitt/halacha" data-en>Meqorist research guide</a>', index)
        self.assertIn('href="https://github.com/bayfitt/halacha" data-he lang="he" hidden>הנחיות המחקר של Meqorist</a>', index)

    def test_empty_seed_renders_valid_empty_feeds(self):
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), dataset(), dataset())
            left, right = build_feeds.build(dist, BASE)
            self.assertEqual(len(ET.fromstring(left).findall("./channel/item")), 0)
            self.assertEqual(len(ET.fromstring(right).findall("./channel/item")), 0)

    def test_checked_record_has_same_claim_and_attachment_in_both_feeds(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            left, right = build_feeds.build(dist, BASE)
            expected_size = str((dist / "packages/fixture-only-logic.zip").stat().st_size)
            for feed, lang, type_label in ((left, "en", "Interpretive"), (right, "he", "פרשני")):
                item = ET.fromstring(feed).find("./channel/item")
                enclosure = item.find("enclosure")
                self.assertEqual(enclosure.attrib, {
                    "url": BASE + "/packages/fixture-only-logic.zip",
                    "length": expected_size,
                    "type": "application/zip",
                })
                self.assertIn(f"[{type_label} · {CLAIM_ID}]", item.findtext("description"))
                self.assertIn(SOURCE_NOTICE[lang], item.findtext("description"))
                self.assertEqual(item.findtext("{http://purl.org/dc/elements/1.1/}creator"), "Fixture data")

    def test_issue_label_id_and_summary_are_in_bilingual_feeds(self):
        en = dataset([audited_item("en", {}, status="logical_gap", first_issue=FIRST_ISSUE)])
        he = dataset([audited_item("he", {}, status="logical_gap", first_issue=FIRST_ISSUE)])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            left, right = build_feeds.build(dist, BASE)
        english = ET.fromstring(left).findtext("./channel/item/description")
        hebrew = ET.fromstring(right).findtext("./channel/item/description")
        self.assertIn("[First logical gap · gap-link] This step adds a premise", english)
        self.assertIn("[הפער הלוגי הראשון · gap-link] בשלב זה מתווספת הנחה", hebrew)

    def test_unresolved_finding_is_rejected(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        en["items"][0]["findings"][0]["status"] = "unresolved"
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            with self.assertRaisesRegex(ValueError, "unsupported finding status"):
                build_feeds.build(dist, BASE)

    def test_claim_type_is_required_and_restricted(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        en["items"][0]["findings"][0]["claim_type"] = "opinion"
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            with self.assertRaisesRegex(ValueError, "unsupported claim type"):
                build_feeds.build(dist, BASE)

    def test_issue_status_requires_link_id_and_bilingual_summary(self):
        en = dataset([audited_item("en", {}, status="contradiction", first_issue=FIRST_ISSUE)])
        he = dataset([audited_item("he", {}, status="contradiction", first_issue=FIRST_ISSUE)])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            path = dist / "audits-en.json"
            record = json.loads(path.read_text(encoding="utf-8"))
            del record["items"][0]["findings"][0]["first_issue_summary"]
            path.write_text(json.dumps(record), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "bilingual first_issue_summary"):
                build_feeds.build(dist, BASE)

    def test_first_issue_link_id_uses_link_slug_format(self):
        invalid_issue = {"id": "1not-a-link", "summary": FIRST_ISSUE["summary"]}
        en = dataset([audited_item("en", {}, status="logical_gap", first_issue=invalid_issue)])
        he = dataset([audited_item("he", {}, status="logical_gap", first_issue=invalid_issue)])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            with self.assertRaisesRegex(ValueError, "valid first_issue_link_id"):
                build_feeds.build(dist, BASE)

    def test_supported_or_conditional_finding_rejects_first_issue_fields(self):
        for status in ("supported", "conditional"):
            with self.subTest(status=status):
                en = dataset([audited_item("en", {}, status=status)])
                he = dataset([audited_item("he", {}, status=status)])
                en["items"][0]["findings"][0]["first_issue_link_id"] = "gap-link"
                with tempfile.TemporaryDirectory() as directory:
                    dist = prepare_dist(Path(directory), en, he)
                    with self.assertRaisesRegex(ValueError, "must not name a first issue"):
                        build_feeds.build(dist, BASE)

    def test_first_issue_must_match_earliest_package_link(self):
        en = dataset([audited_item("en", {}, status="logical_gap", first_issue=FIRST_ISSUE)])
        he = dataset([audited_item("he", {}, status="logical_gap", first_issue=FIRST_ISSUE)])
        finding = en["items"][0]["findings"][0]
        claim = claim_document(finding)
        claim["argument_chain"][1]["to"] = "later-step"
        claim["premises"].append({"id": "later-step", "statement": {"en": "A later test step.", "he": "שלב בדיקה מאוחר יותר."}, "formula": {"op": "truth"}})
        claim["argument_chain"].append({"id": "later-conflict", "from": ["later-step"], "to": claim["id"], "kind": "challenges", "status": "contradiction", "reason": {"en": "A later contradiction.", "he": "סתירה מאוחרת יותר."}})
        claim_files = {
            f"claims/{CLAIM_ID}.json": json.dumps(claim, ensure_ascii=False),
            f"claims/{CLAIM_ID}.lean": "theorem fixture : True := by trivial\n",
        }
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he, claim_files=claim_files)
            self.assertEqual(len(build_feeds.build(dist, BASE)), 2)
            for lang in ("en", "he"):
                path = dist / f"audits-{lang}.json"
                record = json.loads(path.read_text(encoding="utf-8"))
                record["items"][0]["findings"][0]["first_issue_link_id"] = "later-conflict"
                path.write_text(json.dumps(record), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "does not match the earliest issue"):
                build_feeds.build(dist, BASE)

    def test_package_requires_both_json_claim_and_lean_source(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he, claim_files={f"claims/{CLAIM_ID}.lean": "theorem fixture : True := by trivial"})
            with self.assertRaisesRegex(ValueError, "missing claims/toy-if-a-then-b.json"):
                build_feeds.build(dist, BASE)
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he, claim_files={f"claims/{CLAIM_ID}.json": json.dumps(claim_document(en["items"][0]["findings"][0]))})
            with self.assertRaisesRegex(ValueError, "missing claims/toy-if-a-then-b.lean"):
                build_feeds.build(dist, BASE)

    def test_archive_digest_and_size_are_checked_against_the_file(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            with (dist / "packages/fixture-only-logic.zip").open("ab") as archive:
                archive.write(b"changed after digest")
            with self.assertRaisesRegex(ValueError, "size or SHA-256"):
                build_feeds.build(dist, BASE)

    def test_localized_package_digests_must_match(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        he["items"][0]["package"] = {"url": "/packages/other.zip", "sha256": "1" * 64, "size_bytes": 123}
        with self.assertRaisesRegex(ValueError, "package differs"):
            build_feeds.parity(en, he)

    def test_site_origin_must_use_clean_https_origin(self):
        with self.assertRaisesRegex(ValueError, "site-root HTTPS"):
            build_feeds.build(Path("."), "http://not-https.example.site")


if __name__ == "__main__":
    unittest.main()
