#!/usr/bin/env python3
"""Build the checked, fictional Monday/Tuesday proof attachment.

This intentionally wraps the Rust packager instead of making ZIP files itself:
the packager generates the integrity manifest and releases the archive only
after Lean and cvc5 replay the packaged claims.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_SOURCE = REPO_ROOT / "examples" / "library-gap"
LOCAL_TEMP = REPO_ROOT / "local" / "tmp"
EXPECTED_AUDIT_ID = "synthetic-library-tuesday"

FORMALIZATION_BOUNDARY = """
## What this proof checks

The proof checks only the propositions and logical relationships encoded in
this fictional Monday/Tuesday example. It does not establish a claim about a
Hebrew or Aramaic text, authenticate a source, validate a translation or
interpretation, or issue a practical halachic ruling.

The example contains no quotations from a real source. Its standard
personal-database notice is present because the audit format requires that
field; it does not describe the origin of these invented sentences.
""".strip()

REPLAY_INSTRUCTIONS = """
## Replaying a downloaded package

Run `halacha-verifier verify library-gap.zip --json` to replay the attached
checks. To build a new archive from the repository example, run
`halacha-verifier package examples/library-gap --output library-gap.zip --json`.
""".strip()

OLD_REPLAY_BLOCK = """Recreate and check the attachment with:

```sh
halacha-verifier package examples/library-gap --output /tmp/library-gap.zip --json
```"""


class DemoBuildError(RuntimeError):
    """The synthetic example could not be packaged and verified."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _locate_verifier(explicit: str | Path | None) -> Path:
    candidates: list[Path] = []
    if explicit is not None:
        supplied = Path(explicit).expanduser()
        if supplied.is_file():
            candidates.append(supplied)
        else:
            found = shutil.which(str(explicit))
            if found:
                candidates.append(Path(found))
    else:
        installed = shutil.which("halacha-verifier")
        if installed:
            candidates.append(Path(installed))
        candidates.extend(
            [
                REPO_ROOT / "target" / "release" / "halacha-verifier",
                REPO_ROOT / "target" / "debug" / "halacha-verifier",
            ]
        )

    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved.is_file() and os.access(resolved, os.X_OK):
            return resolved
    if explicit is not None:
        raise DemoBuildError(f"verifier is not an executable file: {explicit}")
    raise DemoBuildError(
        "halacha-verifier was not found; build it with the project's verified "
        "toolchain, then pass --verifier PATH"
    )


def _destination(path: Path) -> Path:
    """Resolve a destination's parent without following its final component."""
    expanded = path.expanduser()
    if not expanded.is_absolute():
        expanded = Path.cwd() / expanded
    parent = expanded.parent.resolve()
    return parent / expanded.name


def _stage_demo(temp_root: Path) -> Path:
    """Copy the fixed demo into private scratch and add replay boundaries."""
    audit_path = DEMO_SOURCE / "audit.json"
    try:
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise DemoBuildError(f"cannot read the shipped demo audit: {error}") from error
    if audit.get("id") != EXPECTED_AUDIT_ID:
        raise DemoBuildError("the shipped example is not the expected synthetic audit")

    stage = temp_root / "source"
    stage.mkdir()
    for source in sorted(DEMO_SOURCE.rglob("*")):
        relative = source.relative_to(DEMO_SOURCE)
        metadata = source.lstat()
        destination = stage / relative
        if stat.S_ISLNK(metadata.st_mode):
            raise DemoBuildError(f"symbolic link is not allowed in the demo: {relative}")
        if stat.S_ISDIR(metadata.st_mode):
            destination.mkdir(parents=True, exist_ok=True)
            continue
        if not stat.S_ISREG(metadata.st_mode):
            raise DemoBuildError(f"special file is not allowed in the demo: {relative}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(source.read_bytes())

    readme_path = stage / "README.md"
    try:
        readme = readme_path.read_text(encoding="utf-8")
    except OSError as error:
        raise DemoBuildError(f"the demo README is missing: {error}") from error
    if OLD_REPLAY_BLOCK not in readme:
        raise DemoBuildError("the demo README replay instructions changed unexpectedly")
    readme = readme.replace(OLD_REPLAY_BLOCK, REPLAY_INSTRUCTIONS, 1)
    readme = readme.rstrip() + "\n\n" + FORMALIZATION_BOUNDARY + "\n"
    readme_path.write_text(readme, encoding="utf-8", newline="\n")
    return stage


def _validate_report(report: Any, archive: Path) -> dict[str, Any]:
    if not isinstance(report, dict):
        raise DemoBuildError("verifier did not return a JSON report object")
    if report.get("audit_id") != EXPECTED_AUDIT_ID:
        raise DemoBuildError("verifier report is not bound to the synthetic library example")
    for field in ("claims_checked", "files_checked", "lean_checks", "solver_checks"):
        if type(report.get(field)) is not int or report[field] < 1:
            raise DemoBuildError(f"verifier report is missing a positive {field} count")
    if report.get("sandboxed") is not True:
        raise DemoBuildError("verifier did not report sandboxed formal checks")
    digest = report.get("audit_sha256")
    if not isinstance(digest, str) or len(digest) != 64:
        raise DemoBuildError("verifier report has no archive SHA-256")
    actual = _sha256(archive)
    if actual != digest:
        raise DemoBuildError("verifier report digest does not match the generated archive")
    findings = report.get("findings")
    if not isinstance(findings, list) or not any(
        isinstance(finding, dict) and finding.get("status") == "logical_gap"
        for finding in findings
    ):
        raise DemoBuildError("verified demo report does not contain its expected logical-gap finding")
    return report


def build_demo_attachment(
    output: Path,
    *,
    verifier: str | Path | None = None,
    report_path: Path | None = None,
    timeout_seconds: float = 300,
) -> dict[str, Any]:
    """Create a deterministic checked package and return its verifier report."""
    output = _destination(output)
    source = DEMO_SOURCE.resolve()
    if output.exists() or output.is_symlink():
        raise DemoBuildError(f"refusing to overwrite existing output: {output}")
    if output.is_relative_to(source):
        raise DemoBuildError("output archive cannot be placed inside the demo source")
    if timeout_seconds <= 0:
        raise DemoBuildError("timeout must be greater than zero")

    report_target: Path | None = None
    if report_path is not None:
        report_target = _destination(report_path)
        if report_target == output:
            raise DemoBuildError("report path and archive path must be different")
        if report_target.exists() or report_target.is_symlink():
            raise DemoBuildError(f"refusing to overwrite existing report: {report_target}")
        if report_target.is_relative_to(source):
            raise DemoBuildError("report cannot be placed inside the demo source")

    executable = _locate_verifier(verifier)
    LOCAL_TEMP.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix="hsa-demo-package-", dir=LOCAL_TEMP) as tmp:
            stage = _stage_demo(Path(tmp))
            command = [
                str(executable),
                "package",
                str(stage),
                "--output",
                str(output),
                "--json",
            ]
            try:
                completed = subprocess.run(
                    command,
                    cwd=REPO_ROOT,
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout_seconds,
                )
            except subprocess.TimeoutExpired as error:
                if output.is_file() and not output.is_symlink():
                    output.unlink()
                raise DemoBuildError(
                    f"formal package verification exceeded {timeout_seconds:g} seconds"
                ) from error
    except DemoBuildError:
        raise

    if completed.returncode != 0:
        if output.is_file() and not output.is_symlink():
            output.unlink()
        detail = completed.stderr.strip() or completed.stdout.strip() or "no verifier output"
        raise DemoBuildError(f"formal package verification failed: {detail}")
    if not output.is_file() or output.is_symlink():
        raise DemoBuildError("verifier succeeded without creating a regular archive")
    try:
        report = json.loads(completed.stdout)
        report = _validate_report(report, output)
    except (json.JSONDecodeError, DemoBuildError) as error:
        if output.is_file() and not output.is_symlink():
            output.unlink()
        if isinstance(error, DemoBuildError):
            raise
        raise DemoBuildError(f"verifier returned invalid JSON: {error}") from error

    if report_target is not None:
        report_target.parent.mkdir(parents=True, exist_ok=True)
        report_bytes = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        try:
            descriptor = os.open(
                report_target,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o644,
            )
        except FileExistsError as error:
            raise DemoBuildError(f"refusing to overwrite existing report: {report_target}") from error
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(report_bytes)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new ZIP output path")
    parser.add_argument("--report", type=Path, help="optional new JSON verifier report path")
    parser.add_argument("--verifier", help="verifier binary path or PATH command name")
    parser.add_argument("--timeout-seconds", type=float, default=300)
    args = parser.parse_args(argv)
    try:
        report = build_demo_attachment(
            args.output,
            verifier=args.verifier,
            report_path=args.report,
            timeout_seconds=args.timeout_seconds,
        )
    except DemoBuildError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    print(
        json.dumps(
            {
                "archive": str(args.output.expanduser().resolve()),
                "sha256": report["audit_sha256"],
                "audit_id": report["audit_id"],
                "claims_checked": report["claims_checked"],
                "lean_checks": report["lean_checks"],
                "solver_checks": report["solver_checks"],
                "sandboxed": report["sandboxed"],
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
