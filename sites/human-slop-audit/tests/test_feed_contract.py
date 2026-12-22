import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
import zipfile

MODULE_PATH = Path(__file__).resolve().parents[1] / "build_feeds.py"
SPEC = importlib.util.spec_from_file_location("build_feeds", MODULE_PATH)
build_feeds = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_feeds)
real_run_formal_verifier = build_feeds.run_formal_verifier
REPO = Path(__file__).resolve().parents[3]
GATE_SPEC = importlib.util.spec_from_file_location(
    "check_site_formal_gate", REPO / "scripts" / "check_site_formal_gate.py"
)
formal_gate = importlib.util.module_from_spec(GATE_SPEC)
GATE_SPEC.loader.exec_module(formal_gate)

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
        "material_claim_inventory_complete": True,
        "coverage": {
            "work_id": "fixture-book",
            "work_title": {"en": "Fixture book", "he": "ספר בדיקה"},
            "inventory_complete": True,
            "inventory_source_ids": ["fixture-citation"],
            "current_unit_id": "chapter-two",
            "queue_ref": {"inventory_id": "fixture-book", "unit_id": "chapter-two"},
            "units": [
                {"id": "chapter-one", "kind": "self_contained_chapter", "title": {"en": "Chapter one", "he": "פרק ראשון"}, "status": "queued"},
                {"id": "chapter-two", "kind": "self_contained_chapter", "title": {"en": "Chapter two", "he": "פרק שני"}, "status": "audited"},
                {"id": "chapter-three", "kind": "self_contained_chapter", "title": {"en": "Chapter three", "he": "פרק שלישי"}, "status": "in_review"},
            ],
        },
        "source_analysis": {
            "engine_id": "synthetic-fixture",
            "engine_version": "1",
            "adapter_sha256": "a" * 64,
            "model_id": "synthetic-fixture-no-model",
            "model_sha256": "b" * 64,
            "prompt_sha256": "c" * 64,
            "input_sha256": "d" * 64,
            "output_sha256": "e" * 64,
            "deterministic_decode": True,
            "temperature_milli": 0,
            "seed": 0,
            "completed_at": "2026-12-21T11:44:00Z",
        },
        "topics": ["test-only"],
        "summary": {"en": "Synthetic input for feed tests only.", "he": "קלט סינתטי לבדיקת עדכונים בלבד."}[lang],
        "source_notice": SOURCE_NOTICE,
        "findings": [finding],
        "sources": [{"id": "fixture-citation", "title": "Fixture citation", "url": "https://example.invalid/fixture"}],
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
    premises = [
        {"id": "source-node", "statement": {"en": "A listed fixture premise.", "he": "הנחת בדיקה רשומה."}, "formula": {"op": "truth"}, "source_ids": ["fixture-citation"], "source_mappings": [{"source_id": "fixture-citation", "locator": "fixture paragraph 1", "language": "english", "quoted_text": "A listed fixture premise.", "quoted_text_sha256": hashlib.sha256(b"A listed fixture premise.").hexdigest(), "assessment": "supported", "rationale": {"en": "The excerpt states the fixture premise.", "he": "הקטע מציין את הנחת הבדיקה."}, "uncertainty": []}], "role": "explicit_source_statement", "layer": "auditor_assumption"},
        {"id": "step-node", "statement": {"en": "A derived fixture step.", "he": "שלב בדיקה נגזר."}, "formula": {"op": "truth"}, "source_ids": ["fixture-citation"], "source_mappings": [{"source_id": "fixture-citation", "locator": "fixture paragraph 2", "language": "english", "quoted_text": "A derived fixture step.", "quoted_text_sha256": hashlib.sha256(b"A derived fixture step.").hexdigest(), "assessment": "supported", "rationale": {"en": "The excerpt states the derived fixture step.", "he": "הקטע מציין את שלב הבדיקה הנגזר."}, "uncertainty": []}], "role": "inference", "layer": "auditor_assumption"},
    ]
    return {
        "schema_version": 6,
        "id": claim_node_id,
        "finding_id": finding["id"],
        "proposition": {"en": "A synthetic test proposition.", "he": "טענה סינתטית לצורכי בדיקה."},
        "conclusion": {"op": "truth"},
        "proposition_formalization": {
            "assessment": "supported",
            "rationale": {"en": "The proposition is represented by the truth formula in this fixture.", "he": "הטענה מיוצגת באמצעות נוסחת אמת בנתוני הבדיקה."},
            "uncertainty": [],
        },
        "atom_formalizations": [],
        "premises": premises,
        "argument_chain": chain,
        "lean_check": {"solution_source": f"claims/{finding['id']}.lean"},
    }


def dataset(items=None):
    return {"schema_version": 2, "generated_at": "2026-12-21T18:44:00Z", "items": items or []}


def prepare_dist(root, en, he, *, claim_files=None, archive_extra=None, omit_integrity=False):
    dist = root / "dist"
    packages = dist / "packages"
    packages.mkdir(parents=True)
    claims = dist / "claims"
    claims.mkdir()
    archive = packages / "fixture-only-logic.zip"
    files = {"README.md": b"Synthetic package for contract tests only.\n"}
    package_audit = None
    package_claims = []
    if en["items"] and he["items"]:
            en_item = en["items"][0]
            he_item = he["items"][0]
            findings = []
            for en_finding, he_finding in zip(en_item["findings"], he_item["findings"], strict=True):
                finding = {key: value for key, value in en_finding.items() if key not in {"summary"}}
                finding["summary"] = {"en": en_finding["summary"]["en"], "he": he_finding["summary"]["he"]}
                if "first_issue_summary" in en_finding:
                    finding["first_issue_summary"] = {"en": en_finding["first_issue_summary"]["en"], "he": he_finding["first_issue_summary"]["he"]}
                findings.append(finding)
            package_audit = {
                "schema_version": 4,
                "id": en_item["id"],
                "published_at": en_item["published_at"],
                "title": {"en": en_item["title"], "he": he_item["title"]},
                "author": en_item["author"],
                "work": en_item["work"],
                "material_claim_inventory_complete": en_item["material_claim_inventory_complete"],
                "coverage": en_item["coverage"],
                "source_analysis": dict(en_item["source_analysis"]),
                "topics": en_item["topics"],
                "summary": {"en": en_item["summary"], "he": he_item["summary"]},
                "findings": findings,
                "sources": en_item["sources"],
                "source_notice": en_item["source_notice"],
            }
    if claim_files is None:
        written_claims = set()
        for records in (en, he):
            for item in records["items"]:
                for finding in item["findings"]:
                    if finding["id"] in written_claims:
                        continue
                    written_claims.add(finding["id"])
                    claim = claim_document(finding)
                    package_claims.append(claim)
                    files[f"claims/{finding['id']}.json"] = json.dumps(claim, ensure_ascii=False).encode("utf-8")
                    files[f"claims/{finding['id']}.lean"] = b"theorem fixture : True := by trivial\n"
    else:
        files.update({name: content.encode("utf-8") if isinstance(content, str) else content for name, content in claim_files.items()})
        for name, content in claim_files.items():
            if name.startswith("claims/") and name.endswith(".json"):
                try:
                    package_claims.append(json.loads(content if isinstance(content, str) else content.decode("utf-8")))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    pass
    if package_audit is not None:
        if len(package_claims) == len(package_audit["findings"]):
            try:
                input_hash, output_hash = build_feeds.source_analysis_digests(package_audit, package_claims)
                package_audit["source_analysis"]["input_sha256"] = input_hash
                package_audit["source_analysis"]["output_sha256"] = output_hash
            except (KeyError, TypeError):
                pass
        for item in en["items"] + he["items"]:
            item["source_analysis"] = dict(package_audit["source_analysis"])
        files["audit.json"] = json.dumps(package_audit, ensure_ascii=False).encode("utf-8")
    files.update({name: content.encode("utf-8") if isinstance(content, str) else content for name, content in (archive_extra or {}).items()})
    integrity = {
        "schema_version": 4,
        "algorithm": "sha256",
        "files": {name: hashlib.sha256(content).hexdigest() for name, content in files.items()},
    }
    if not omit_integrity:
        files["integrity.json"] = json.dumps(integrity, sort_keys=True).encode("utf-8")
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as package:
        for name, content in files.items():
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
    queue_issues = {}
    audit_by_unit = {}
    for item in en["items"]:
        reference = item["coverage"]["queue_ref"]
        audit_by_unit[(reference["inventory_id"], reference["unit_id"])] = item["id"]
    for item in en["items"]:
        coverage = item["coverage"]
        reference = coverage["queue_ref"]
        issue = queue_issues.setdefault(reference["inventory_id"], {
            "id": reference["inventory_id"],
            "title": {"en": "Fixture publication", "he": "פרסום בדיקה"},
            "publisher": {"en": "Fixture publisher", "he": "מו״ל בדיקה"},
            "issue_date_label": {"en": "Fixture date", "he": "תאריך בדיקה"},
            "gregorian_publication_date": None,
            "contents_url": "https://example.invalid/fixture-contents",
            "inventory_basis": {"en": "Synthetic test inventory.", "he": "מלאי בדיקה סינתטי."},
            "inventory_complete": True,
            "queue_notice": {"en": "Synthetic queue fixture.", "he": "תור בדיקה סינתטי."},
            "units": [],
        })
        for index, unit in enumerate(coverage["units"], start=1):
            queued = {
                "id": unit["id"],
                "source_id": str(index),
                "kind": unit["kind"],
                "title": unit["title"],
                "author": item["author"],
                "source_url": f"https://example.invalid/fixture?id={index}",
                "status": unit["status"],
                "reason": {"en": "Synthetic test queue unit.", "he": "יחידת תור סינתטית לבדיקה."},
            }
            if unit["status"] == "audited":
                queued["audit_id"] = audit_by_unit.get((reference["inventory_id"], unit["id"]))
            existing = next((candidate for candidate in issue["units"] if candidate["id"] == queued["id"]), None)
            if existing is None:
                issue["units"].append(queued)
            elif existing != queued:
                raise AssertionError("test work coverage produces inconsistent queue unit data")
    queue_data = {"schema_version": 1, "issues": list(queue_issues.values())}
    (dist / "review-queue.json").write_text(json.dumps(queue_data, ensure_ascii=False), encoding="utf-8")
    return dist


class FeedContractTests(unittest.TestCase):
    def setUp(self):
        self.formal_checker = mock.patch.object(
            build_feeds,
            "run_formal_verifier",
            side_effect=self.accept_synthetic_report,
        )
        self.formal_checker.start()
        self.addCleanup(self.formal_checker.stop)

    @staticmethod
    def accept_synthetic_report(
        archive_path,
        archive_sha256,
        item,
        claims,
        report_cache=None,
        expected_mm0_checks=0,
        expected_mm0_paths=None,
    ):
        links = sum(len(claim.get("argument_chain", [])) for claim in claims)
        mappings = sum(
            len(premise.get("source_mappings", []))
            for claim in claims
            for premise in claim.get("premises", [])
        )
        atom_formalizations = sum(
            len(claim.get("atom_formalizations", [])) for claim in claims
        )
        return {
            "schema_version": 4,
            "material_claim_inventory_complete": True,
            "audit_sha256": archive_sha256,
            "claims_checked": len(item["findings"]),
            "proposition_formalizations_checked": len(claims),
            "atom_formalizations_checked": atom_formalizations,
            "source_mappings_checked": mappings,
            "lean_checks": links,
            "solver_checks": links,
            "mm0_checks": expected_mm0_checks,
            "sandboxed": True,
            "tool_versions": {
                "lean": "test fixture",
                "lake": "test fixture",
                "cvc5": "test fixture",
                "cvc5_binary_sha256": build_feeds.CVC5_BINARY_SHA256,
                "bubblewrap": "test fixture",
                **(
                    {
                        "mm0_upstream_commit": "d2ba6e7d019bdd6134dd89b477becb7fc6e71e43",
                        "mm0_rs_binary_sha256": "a" * 64,
                        "mm0_c_binary_sha256": "b" * 64,
                        "mm0_provenance_sha256": "c" * 64,
                        "mm0_cargo_lock_sha256": "d" * 64,
                    }
                    if expected_mm0_checks
                    else {}
                ),
            },
            "findings": item["findings"],
        }

    def test_complete_unit_and_sibling_queue_are_visible_in_bilingual_feeds(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        with tempfile.TemporaryDirectory() as tmp:
            dist = prepare_dist(Path(tmp), dataset([en_item]), dataset([he_item]))
            english, hebrew = build_feeds.build(dist, BASE)
        en_description = ET.fromstring(english).find("./channel/item/description").text
        he_description = ET.fromstring(hebrew).find("./channel/item/description").text
        self.assertIn("Fixture book · Self-contained chapter: Chapter two", en_description)
        self.assertIn("Editor-supplied work map and unit statuses; inventory completeness is an editorial decision, and formal checks cover only claims submitted in this package: 1/3 units marked audited; 1 queued; 1 in review; 0 excluded", en_description)
        self.assertIn("Material-claim inventory: editor attested complete. The verifier checks submitted claims only and cannot prove that none were omitted.", en_description)
        self.assertIn("ספר בדיקה · פרק עצמאי: פרק שני", he_description)
        self.assertIn("מפת החיבור ומצבי היחידות נמסרו בידי העורך; שלמות המלאי היא החלטה עריכתית, והבדיקה הפורמלית חלה רק על הטענות שנכללו בחבילה: 1/3 יחידות סומנו כנבדקות; 1 בתור; 1 בבדיקה; 0 הוחרגו", he_description)

    def test_rss_counts_excluded_work_units(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        en_item["coverage"]["units"][2]["status"] = "excluded"
        he_item["coverage"]["units"][2]["status"] = "excluded"
        with tempfile.TemporaryDirectory() as tmp:
            dist = prepare_dist(Path(tmp), dataset([en_item]), dataset([he_item]))
            english, _ = build_feeds.build(dist, BASE)
        description = ET.fromstring(english).find("./channel/item/description").text
        self.assertIn("1/3 units marked audited; 1 queued; 0 in review; 1 excluded", description)

    def test_repeated_work_id_requires_one_shared_unit_map(self):
        first = audited_item("en", {})
        first["coverage"]["units"][0]["status"] = "audited"
        second = audited_item("en", {})
        second["id"] = "fixture-second-unit"
        second["coverage"]["current_unit_id"] = "chapter-one"
        second["coverage"]["units"][0]["status"] = "audited"
        build_feeds.validate_work_coverage_consistency([first, second], "audits-en.json")
        second["coverage"]["units"][2]["title"]["en"] = "Renamed chapter"
        with self.assertRaisesRegex(ValueError, "coverage map differs between audit entries"):
            build_feeds.validate_work_coverage_consistency([first, second], "audits-en.json")

    def test_premise_requires_a_known_public_source(self):
        finding = audited_item("en", {})["findings"][0]
        claim = claim_document(finding)
        claim["premises"][0]["source_ids"] = ["missing-citation"]
        with self.assertRaisesRegex(ValueError, "premise without valid listed source references"):
            build_feeds.validate_claim_document(json.dumps(claim).encode(), finding, {"fixture-citation"})

    def test_publication_requires_pinned_deterministic_source_analysis(self):
        item = audited_item("en", {})
        analysis = item["source_analysis"]
        analysis["deterministic_decode"] = False
        with self.assertRaisesRegex(ValueError, "deterministic decoding"):
            build_feeds.validate_source_analysis(analysis, item["id"], build_feeds.parse_time(item["published_at"]))
        analysis["deterministic_decode"] = True
        analysis["temperature_milli"] = 1
        with self.assertRaisesRegex(ValueError, "zero temperature"):
            build_feeds.validate_source_analysis(analysis, item["id"], build_feeds.parse_time(item["published_at"]))
        analysis["temperature_milli"] = 0
        analysis["completed_at"] = "2026-12-21T12:00:01Z"
        with self.assertRaisesRegex(ValueError, "cannot complete after publication"):
            build_feeds.validate_source_analysis(analysis, item["id"], build_feeds.parse_time(item["published_at"]))

    def test_material_claim_inventory_requires_an_editor_attestation(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        en_item["material_claim_inventory_complete"] = False
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), dataset([en_item]), dataset([he_item]))
            with self.assertRaisesRegex(ValueError, "needs an explicit editor attestation"):
                build_feeds.build(dist, BASE)

    def test_source_analysis_must_match_downloadable_audit_record(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), dataset([en_item]), dataset([he_item]))
            for lang in ("en", "he"):
                path = dist / f"audits-{lang}.json"
                record = json.loads(path.read_text(encoding="utf-8"))
                record["items"][0]["source_analysis"]["model_id"] = "someone-else"
                path.write_text(json.dumps(record), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "audit.json source_analysis differs from the published record"):
                build_feeds.build(dist, BASE)

    def test_package_requires_integrity_manifest_and_rejects_unapproved_files(self):
        for options, error in (
            ({"omit_integrity": True}, "missing integrity.json"),
            ({"archive_extra": {"private-notes.txt": "not for publication"}}, "exactly the approved audit and claim files"),
        ):
            en_item = audited_item("en", {})
            he_item = audited_item("he", {})
            with self.subTest(options=options), tempfile.TemporaryDirectory() as tmp:
                dist = prepare_dist(Path(tmp), dataset([en_item]), dataset([he_item]), **options)
                with self.assertRaisesRegex(ValueError, error):
                    build_feeds.build(dist, BASE)

    def test_coverage_requires_unique_units_and_an_audited_current_unit(self):
        item = audited_item("en", {})
        coverage = item["coverage"]
        duplicate = dict(coverage["units"][0])
        coverage["units"].append(duplicate)
        with self.assertRaisesRegex(ValueError, "duplicate coverage unit"):
            build_feeds.validate_coverage(coverage, item["id"], {"fixture-citation"})
        coverage["units"].pop()
        coverage["units"][1]["status"] = "queued"
        with self.assertRaisesRegex(ValueError, "current coverage unit must have audited status"):
            build_feeds.validate_coverage(coverage, item["id"], {"fixture-citation"})

    def test_public_coverage_requires_exact_queue_unit_reference(self):
        item = audited_item("en", {})
        coverage = item["coverage"]
        coverage.pop("queue_ref")
        with self.assertRaisesRegex(ValueError, "needs a queue inventory reference"):
            build_feeds.validate_coverage(coverage, item["id"], {"fixture-citation"})

        coverage["queue_ref"] = {"inventory_id": "fixture-book", "unit_id": "chapter-three"}
        with self.assertRaisesRegex(ValueError, "must identify the current coverage unit"):
            build_feeds.validate_coverage(coverage, item["id"], {"fixture-citation"})

    def test_coverage_maps_must_match_across_languages(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        he_item["coverage"]["units"][0]["status"] = "excluded"
        with self.assertRaisesRegex(ValueError, "coverage differs across languages"):
            build_feeds.parity(dataset([en_item]), dataset([he_item]))

    def test_published_coverage_must_match_downloadable_audit_record(self):
        en_item = audited_item("en", {})
        he_item = audited_item("he", {})
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), dataset([en_item]), dataset([he_item]))
            for lang in ("en", "he"):
                path = dist / f"audits-{lang}.json"
                record = json.loads(path.read_text(encoding="utf-8"))
                record["items"][0]["coverage"]["units"][0]["status"] = "excluded"
                path.write_text(json.dumps(record), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "audit.json coverage differs from the published record"):
                build_feeds.build(dist, BASE)

    def test_site_links_to_proof_library_and_meqorist_guidance(self):
        index = (Path(__file__).resolve().parents[1] / "dist" / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="https://github.com/bayfitt/halacha-verifier" data-en>Proof library</a>', index)
        self.assertIn('href="https://github.com/bayfitt/halacha-verifier" data-he lang="he" hidden>ספריית ההוכחות</a>', index)
        self.assertIn('href="https://github.com/bayfitt/halacha" data-en>Meqorist research guide</a>', index)
        self.assertIn('href="https://github.com/bayfitt/halacha" data-he lang="he" hidden>הנחיות המחקר של Meqorist</a>', index)
        self.assertIn("A checked audit package comes first.", index)
        self.assertIn("This project checks arguments and evidence. It does not issue practical halachic rulings (psak).", index)
        self.assertIn("הפרויקט בודק טיעונים ומקורות, ואינו פוסק הלכה למעשה.", index)

    def test_formal_gate_fixture_preserves_bilingual_findings_and_notice(self):
        audit = json.loads((REPO / "examples" / "library-gap" / "audit.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory) / "fixture.zip"
            package.write_bytes(b"synthetic package digest input")
            item = formal_gate.make_item(audit, "en", package)
        self.assertEqual(item["findings"][0]["summary"], audit["findings"][0]["summary"])
        self.assertEqual(item["source_notice"], build_feeds.SOURCE_NOTICE)

    def test_empty_seed_renders_valid_empty_feeds(self):
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), dataset(), dataset())
            left, right = build_feeds.build(dist, BASE)
            self.assertEqual(len(ET.fromstring(left).findall("./channel/item")), 0)
            self.assertEqual(len(ET.fromstring(right).findall("./channel/item")), 0)

    def test_published_audit_must_match_an_audited_queue_unit(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            queue_path = dist / "review-queue.json"
            queue = json.loads(queue_path.read_text(encoding="utf-8"))
            queue["issues"][0]["units"][1]["audit_id"] = "another-audit"
            queue_path.write_text(json.dumps(queue), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "queue unit must be marked audited"):
                build_feeds.build(dist, BASE)

    def test_published_coverage_must_match_every_queue_unit(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            queue = json.loads((dist / "review-queue.json").read_text(encoding="utf-8"))
            build_feeds.validate_queue_reconciliation(en, queue)

            mutations = (
                lambda units: units[0].update(status="excluded"),
                lambda units: units[0]["title"].update(en="Renamed sibling chapter"),
                lambda units: units[0].update(kind="whole_work"),
                lambda units: units.pop(0),
                lambda units: units.reverse(),
            )
            for mutate in mutations:
                with self.subTest(mutate=mutate), self.assertRaisesRegex(ValueError, "coverage unit"):
                    changed = json.loads(json.dumps(queue))
                    mutate(changed["issues"][0]["units"])
                    build_feeds.validate_queue_reconciliation(en, changed)

    def test_audited_queue_unit_must_resolve_to_a_public_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), dataset(), dataset())
            queue = {
                "schema_version": 1,
                "issues": [{
                    "id": "fixture-book",
                    "units": [{"id": "chapter-two", "status": "audited", "audit_id": "missing-audit"}],
                }],
            }
            (dist / "review-queue.json").write_text(json.dumps(queue), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "has no published audit record"):
                build_feeds.build(dist, BASE)

    def test_formal_checker_failure_blocks_feed_publication(self):
        en = dataset([audited_item("en", {})])
        he = dataset([audited_item("he", {})])
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he)
            with mock.patch.object(
                build_feeds,
                "run_formal_verifier",
                side_effect=ValueError("formal proof checker rejected the package: Lean error"),
            ):
                with self.assertRaisesRegex(ValueError, "formal proof checker rejected the package"):
                    build_feeds.build(dist, BASE)

    def test_formal_report_rejects_duplicate_malformed_or_extra_findings(self):
        item = audited_item("en", {})
        claim = claim_document(item["findings"][0])
        expected_finding = {"id": CLAIM_ID, "status": "supported"}
        base_report = {
            "schema_version": 4,
            "material_claim_inventory_complete": True,
            "audit_sha256": "a" * 64,
            "claims_checked": 1,
            "proposition_formalizations_checked": 1,
            "atom_formalizations_checked": 0,
            "source_mappings_checked": 2,
            "lean_checks": 1,
            "solver_checks": 1,
            "mm0_checks": 0,
            "sandboxed": True,
            "tool_versions": {
                "lean": "Lean version 4.37.1",
                "lake": "Lake version 5.0.0",
                "cvc5": "cvc5 1.5.0",
                "cvc5_binary_sha256": build_feeds.CVC5_BINARY_SHA256,
                "bubblewrap": "bubblewrap 0.12.0",
            },
            "findings": [expected_finding],
        }
        invalid_rows = (
            [expected_finding, expected_finding],
            [expected_finding, None],
            [expected_finding, {"id": "unpublished-claim", "status": "supported"}],
        )
        for rows in invalid_rows:
            report = dict(base_report, findings=rows)
            completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
            with self.subTest(findings=rows), mock.patch.object(
                build_feeds.subprocess, "run", return_value=completed
            ):
                with self.assertRaisesRegex(
                    ValueError, "formal proof report findings do not match"
                ):
                    real_run_formal_verifier(
                        Path("package.zip"), "a" * 64, item, [claim]
                    )

    def test_formal_report_rejects_boolean_claim_count(self):
        item = audited_item("en", {})
        claim = claim_document(item["findings"][0])
        report = {
            "schema_version": 4,
            "material_claim_inventory_complete": True,
            "audit_sha256": "a" * 64,
            "claims_checked": True,
            "proposition_formalizations_checked": 1,
            "atom_formalizations_checked": 0,
            "source_mappings_checked": 2,
            "lean_checks": 1,
            "solver_checks": 1,
            "mm0_checks": 0,
            "sandboxed": True,
            "tool_versions": {
                "lean": "Lean version 4.37.1",
                "lake": "Lake version 5.0.0",
                "cvc5": "cvc5 1.5.0",
                "cvc5_binary_sha256": build_feeds.CVC5_BINARY_SHA256,
                "bubblewrap": "bubblewrap 0.12.0",
            },
            "findings": [{"id": CLAIM_ID, "status": "supported"}],
        }
        completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
        with mock.patch.object(build_feeds.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(ValueError, "does not cover every published claim"):
                real_run_formal_verifier(Path("package.zip"), "a" * 64, item, [claim])

    def test_formal_report_rejects_a_substituted_cvc5_binary(self):
        item = audited_item("en", {})
        claim = claim_document(item["findings"][0])
        report = self.accept_synthetic_report(
            Path("package.zip"), "a" * 64, item, [claim]
        )
        report["tool_versions"]["cvc5_binary_sha256"] = "0" * 64
        completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
        with mock.patch.object(build_feeds.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(ValueError, "does not identify the pinned cvc5 binary"):
                real_run_formal_verifier(Path("package.zip"), "a" * 64, item, [claim])

    def test_formal_report_must_count_every_proposition_mapping(self):
        item = audited_item("en", {})
        claim = claim_document(item["findings"][0])
        report = self.accept_synthetic_report(
            Path("package.zip"), "a" * 64, item, [claim]
        )
        report["proposition_formalizations_checked"] = 0
        completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
        with mock.patch.object(build_feeds.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(ValueError, "does not cover every proposition-to-formula mapping"):
                real_run_formal_verifier(Path("package.zip"), "a" * 64, item, [claim])

    def test_formal_report_must_count_every_atom_formalization(self):
        item = audited_item("en", {})
        claim = claim_document(item["findings"][0])
        claim["conclusion"] = {"op": "atom", "id": 4, "modality": "factual"}
        claim["atom_formalizations"] = [{
            "id": 4,
            "modality": "factual",
            "meaning": {"en": "The claim holds.", "he": "הטענה נכונה."},
            "assessment": "supported",
            "rationale": {"en": "This is the stated claim atom.", "he": "זהו האטום של הטענה הרשומה."},
            "uncertainty": [],
        }]
        report = self.accept_synthetic_report(Path("package.zip"), "a" * 64, item, [claim])
        report["atom_formalizations_checked"] = 0
        completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
        with mock.patch.object(build_feeds.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(ValueError, "does not cover every formal atom meaning"):
                real_run_formal_verifier(Path("package.zip"), "a" * 64, item, [claim])

    def test_proposition_formalization_is_required_and_cannot_be_unresolved(self):
        finding = audited_item("en", {})["findings"][0]
        claim = claim_document(finding)
        for bad_formalization in (
            None,
            {"assessment": "ambiguous", "rationale": {"en": "Unclear", "he": "לא ברור"}, "uncertainty": []},
            {"assessment": "supported", "rationale": {"en": "Reason", "he": "נימוק"}, "uncertainty": [{"en": "Unclear", "he": "לא ברור"}]},
        ):
            candidate = dict(claim)
            candidate["proposition_formalization"] = bad_formalization
            with self.subTest(formalization=bad_formalization), self.assertRaisesRegex(
                ValueError, "proposition-to-formula mapping"
            ):
                build_feeds.validate_claim_document(
                    json.dumps(candidate, ensure_ascii=False).encode("utf-8"),
                    finding,
                    {"fixture-citation"},
                )

    def test_source_analysis_digests_bind_proposition_and_mapping_reason(self):
        item = audited_item("en", {})
        claim = claim_document(item["findings"][0])
        audit = {"sources": item["sources"]}
        input_before, output_before = build_feeds.source_analysis_digests(audit, [claim])
        changed_proposition = dict(claim)
        changed_proposition["proposition"] = {"en": "Different claim.", "he": "טענה אחרת."}
        changed_input, changed_output = build_feeds.source_analysis_digests(audit, [changed_proposition])
        self.assertNotEqual(input_before, changed_input)
        self.assertEqual(output_before, changed_output)
        changed_reason = dict(claim)
        changed_reason["proposition_formalization"] = dict(claim["proposition_formalization"])
        changed_reason["proposition_formalization"]["rationale"] = {"en": "A different reason.", "he": "נימוק אחר."}
        reason_input, reason_output = build_feeds.source_analysis_digests(audit, [changed_reason])
        self.assertEqual(input_before, reason_input)
        self.assertNotEqual(output_before, reason_output)

    def test_atom_glosses_must_cover_and_bind_formula_occurrences(self):
        item = audited_item("en", {})
        finding = item["findings"][0]
        claim = claim_document(finding)
        atom = {"op": "atom", "id": 4, "modality": "factual"}
        claim["premises"][0]["formula"] = atom
        claim["conclusion"] = atom
        claim["atom_formalizations"] = [{
            "id": 4,
            "modality": "factual",
            "meaning": {"en": "The claim holds.", "he": "הטענה נכונה."},
            "assessment": "supported",
            "rationale": {"en": "The premise maps this symbol to the source statement.", "he": "ההנחה ממפה את הסמל לאמירה שבמקור."},
            "uncertainty": [],
        }]
        claim_bytes = json.dumps(claim, ensure_ascii=False).encode("utf-8")
        self.assertEqual(
            build_feeds.validate_claim_document(claim_bytes, finding, {"fixture-citation"}),
            claim,
        )
        audit = {"sources": item["sources"]}
        input_before, output_before = build_feeds.source_analysis_digests(audit, [claim])
        changed_meaning = json.loads(json.dumps(claim))
        changed_meaning["atom_formalizations"][0]["meaning"]["en"] = "The claim is false."
        changed_input, changed_output = build_feeds.source_analysis_digests(audit, [changed_meaning])
        self.assertNotEqual(input_before, changed_input)
        self.assertEqual(output_before, changed_output)
        missing = json.loads(json.dumps(claim))
        missing["atom_formalizations"] = []
        with self.assertRaisesRegex(ValueError, "do not cover exactly"):
            build_feeds.validate_claim_document(
                json.dumps(missing, ensure_ascii=False).encode("utf-8"),
                finding,
                {"fixture-citation"},
            )

    def test_mm0_report_rows_bind_the_exact_attachment_pair(self):
        claim = claim_document(audited_item("en", {})["findings"][0])
        claim_path = f"claims/{claim['finding_id']}.json"
        mm0_path = f"mm0/{claim['id']}/final-link.mm0"
        mm1_path = mm0_path[:-4] + ".mm1"
        files = {
            claim_path: json.dumps(claim, sort_keys=True).encode("utf-8"),
            mm0_path: b"synthetic MM0 source",
            mm1_path: b"synthetic MM1 proof",
        }
        row = {
            "claim_id": claim["id"],
            "step_id": "final-link",
            "checker": "mm0-c-pinned-kernel-sandboxed",
            "inputs": {
                claim_path: hashlib.sha256(files[claim_path]).hexdigest(),
                mm0_path: hashlib.sha256(files[mm0_path]).hexdigest(),
                mm1_path: hashlib.sha256(files[mm1_path]).hexdigest(),
                "ordered_link_binding_sha256": "a" * 64,
                "mm0_upstream_commit": "d2ba6e7d019bdd6134dd89b477becb7fc6e71e43",
                "generated/mmb_sha256": "b" * 64,
            },
            "result": "accepted",
            "output_sha256": "c" * 64,
            "sandboxed": True,
        }
        with tempfile.TemporaryDirectory() as directory:
            archive_path = Path(directory) / "fixture.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                for path, content in files.items():
                    archive.writestr(path, content)
            expected_paths = {mm0_path, mm1_path}
            build_feeds.validate_mm0_check_results(
                {"check_results": [row]}, archive_path, [claim], expected_paths, 1
            )
            changed = dict(row, step_id="unrelated-link")
            with self.assertRaisesRegex(ValueError, "exact claim/link pairs"):
                build_feeds.validate_mm0_check_results(
                    {"check_results": [changed]}, archive_path, [claim], expected_paths, 1
                )
            with self.assertRaisesRegex(ValueError, "inconsistent MM0 attachment inventory"):
                build_feeds.validate_mm0_check_results(
                    {"check_results": [row]}, archive_path, [claim], {mm0_path}, 1
                )

    def test_identical_package_digest_reuses_one_checker_run_across_languages(self):
        item = audited_item("en", {})
        claim = claim_document(item["findings"][0])
        report = {
            "schema_version": 4,
            "material_claim_inventory_complete": True,
            "audit_sha256": "a" * 64,
            "claims_checked": 1,
            "proposition_formalizations_checked": 1,
            "atom_formalizations_checked": 0,
            "source_mappings_checked": 2,
            "lean_checks": 1,
            "solver_checks": 1,
            "mm0_checks": 0,
            "sandboxed": True,
            "tool_versions": {
                "lean": "Lean version 4.37.1",
                "lake": "Lake version 5.0.0",
                "cvc5": "cvc5 1.5.0",
                "cvc5_binary_sha256": build_feeds.CVC5_BINARY_SHA256,
                "bubblewrap": "bubblewrap 0.12.0",
            },
            "findings": [{"id": CLAIM_ID, "status": "supported"}],
        }
        completed = mock.Mock(returncode=0, stdout=json.dumps(report), stderr="")
        cache = {}
        with mock.patch.object(
            build_feeds.subprocess, "run", return_value=completed
        ) as checker:
            first = real_run_formal_verifier(
                Path("package.zip"), "a" * 64, item, [claim], cache
            )
            second = real_run_formal_verifier(
                Path("package.zip"), "a" * 64, item, [claim], cache
            )
        self.assertEqual(first, report)
        self.assertEqual(second, report)
        checker.assert_called_once()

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
                self.assertIn(en["items"][0]["package"]["sha256"], item.findtext("description"))
                self.assertEqual(item.findtext("{http://purl.org/dc/elements/1.1/}creator"), "Fixture data")
                self.assertIn("cvc5", item.findtext("description"))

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
        claim["premises"].append({
            "id": "later-step",
            "statement": {"en": "A later test step.", "he": "שלב בדיקה מאוחר יותר."},
            "formula": {"op": "truth"},
            "source_ids": ["fixture-citation"],
            "source_mappings": [{
                "source_id": "fixture-citation",
                "locator": "fixture paragraph 3",
                "language": "english",
                "quoted_text": "A later test step.",
                "quoted_text_sha256": hashlib.sha256(b"A later test step.").hexdigest(),
                "assessment": "supported",
                "rationale": {"en": "The test excerpt states this step.", "he": "קטע הבדיקה מציין שלב זה."},
                "uncertainty": [],
            }],
            "role": "inference",
            "layer": "auditor_assumption",
        })
        claim["argument_chain"].append({"id": "later-conflict", "from": ["later-step"], "to": claim["id"], "kind": "challenges", "status": "contradiction", "reason": {"en": "A later contradiction.", "he": "סתירה מאוחרת יותר."}})
        claim_files = {
            f"claims/{CLAIM_ID}.json": json.dumps(claim, ensure_ascii=False),
            f"claims/{CLAIM_ID}.lean": "theorem fixture : True := by trivial\n",
        }
        for records in (en, he):
            records["items"][0]["findings"][0]["first_issue_link_id"] = "later-conflict"
        with tempfile.TemporaryDirectory() as directory:
            dist = prepare_dist(Path(directory), en, he, claim_files=claim_files)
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
