from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = Path(__file__).with_name("build_demo_attachment.py")
SPEC = importlib.util.spec_from_file_location("build_demo_attachment", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
demo = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = demo
SPEC.loader.exec_module(demo)


FAKE_VERIFIER = """#!/usr/bin/env python3
import hashlib
import json
import sys
import zipfile
from pathlib import Path

assert sys.argv[1] == "package"
source = Path(sys.argv[2])
output = Path(sys.argv[4])
assert sys.argv[3] == "--output" and sys.argv[5] == "--json"
readme = (source / "README.md").read_text(encoding="utf-8")
assert "does not establish a claim about a" in readme
assert "Hebrew or Aramaic text" in readme
assert "halacha-verifier verify library-gap.zip --json" in readme
files = sorted(path for path in source.rglob("*") if path.is_file())
with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
    for path in files:
        name = path.relative_to(source).as_posix()
        info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.create_system = 3
        info.external_attr = 0o100644 << 16
        archive.writestr(info, path.read_bytes())
archive_digest = hashlib.sha256(output.read_bytes()).hexdigest()
report = {
    "audit_id": "synthetic-library-tuesday",
    "claims_checked": 1,
    "files_checked": len(files),
    "lean_checks": 2,
    "solver_checks": 3,
    "audit_sha256": archive_digest,
    "sandboxed": True,
    "findings": [{"status": "logical_gap"}],
    "check_results": [{"checker": "lean", "result": "accepted"}],
}
print(json.dumps(report))
"""


def write_executable(path: Path, contents: str) -> Path:
    path.write_text(contents, encoding="utf-8")
    path.chmod(0o755)
    return path


class DemoAttachmentTests(unittest.TestCase):
    def setUp(self) -> None:
        demo.LOCAL_TEMP.mkdir(parents=True, exist_ok=True)
        self._temp = tempfile.TemporaryDirectory(
            prefix="hsa-demo-test-", dir=demo.LOCAL_TEMP
        )
        self.root = Path(self._temp.name)
        self.verifier = write_executable(self.root / "fake-verifier", FAKE_VERIFIER)

    def tearDown(self) -> None:
        self._temp.cleanup()

    def test_builder_creates_repeatable_archive_and_report(self) -> None:
        first = self.root / "first.zip"
        second = self.root / "second.zip"
        first_report = self.root / "first-report.json"
        second_report = self.root / "second-report.json"

        one = demo.build_demo_attachment(
            first, verifier=self.verifier, report_path=first_report
        )
        two = demo.build_demo_attachment(
            second, verifier=self.verifier, report_path=second_report
        )

        self.assertEqual(hashlib.sha256(first.read_bytes()).hexdigest(), one["audit_sha256"])
        self.assertEqual(one["audit_sha256"], two["audit_sha256"])
        self.assertEqual(first.read_bytes(), second.read_bytes())
        self.assertEqual(json.loads(first_report.read_text()), one)
        self.assertEqual(json.loads(second_report.read_text()), two)

    def test_existing_output_is_never_overwritten(self) -> None:
        output = self.root / "existing.zip"
        output.write_bytes(b"keep this")

        with self.assertRaisesRegex(demo.DemoBuildError, "refusing to overwrite"):
            demo.build_demo_attachment(output, verifier=self.verifier)

        self.assertEqual(output.read_bytes(), b"keep this")

    def test_mismatched_verifier_report_removes_unverified_archive(self) -> None:
        verifier = write_executable(
            self.root / "bad-verifier",
            """#!/usr/bin/env python3
import json, sys
from pathlib import Path
Path(sys.argv[4]).write_bytes(b'not a verified archive')
print(json.dumps({
  'audit_id': 'synthetic-library-tuesday',
  'claims_checked': 1, 'files_checked': 1, 'lean_checks': 1,
  'solver_checks': 1, 'audit_sha256': '0' * 64,
  'sandboxed': True, 'findings': [{'status': 'logical_gap'}],
}))
""",
        )
        output = self.root / "mismatch.zip"

        with self.assertRaisesRegex(demo.DemoBuildError, "digest does not match"):
            demo.build_demo_attachment(output, verifier=verifier)

        self.assertFalse(output.exists())

    @unittest.skipUnless(
        (REPO_ROOT / "target" / "debug" / "halacha-verifier").is_file(),
        "local verifier binary is not available",
    )
    def test_real_packager_replays_and_is_byte_deterministic(self) -> None:
        first = self.root / "real-first.zip"
        second = self.root / "real-second.zip"

        verifier = REPO_ROOT / "target" / "debug" / "halacha-verifier"
        try:
            one = demo.build_demo_attachment(first, verifier=verifier)
        except demo.DemoBuildError as error:
            if "unknown field `material_claim_inventory_complete`" in str(error):
                self.skipTest(
                    "local verifier predates the current audit schema; rebuild via Modal"
                )
            raise
        two = demo.build_demo_attachment(second, verifier=verifier)

        self.assertEqual(one["audit_sha256"], two["audit_sha256"])
        self.assertEqual(first.read_bytes(), second.read_bytes())
        with zipfile.ZipFile(first) as archive:
            readme = archive.read("README.md").decode("utf-8")
        self.assertIn("Hebrew or Aramaic text", readme)
        self.assertIn("does not establish", readme)


if __name__ == "__main__":
    unittest.main()
