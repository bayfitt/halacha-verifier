from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time
import uuid

import modal


REPO = Path(__file__).resolve().parents[1]
MM0_COMMIT = "d2ba6e7d019bdd6134dd89b477becb7fc6e71e43"
APP = modal.App("halacha-verifier-formal-and-mm0-validation")
VOLUME = modal.Volume.from_name("snixos-build-vol", create_if_missing=True)
IMAGE = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install(
        "apparmor",
        "bubblewrap",
        "build-essential",
        "ca-certificates",
        "cmake",
        "curl",
        "git",
        "nodejs",
        "pkg-config",
        "unzip",
        "zstd",
    )
    .run_commands(
        "curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs -o /tmp/rustup-init.sh",
        "sh /tmp/rustup-init.sh -y --default-toolchain 1.99.1 --profile minimal --component rustfmt",
    )
    .add_local_dir(
        REPO,
        remote_path="/src",
        copy=True,
        ignore=[".git", "target", "local", "__pycache__"],
    )
)


def tree_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    ignored = {".git", "target", "local", "__pycache__"}
    for current, directories, files in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        kept_directories = []
        for name in sorted(directories):
            if name in ignored:
                continue
            path = current_path / name
            if not stat.S_ISDIR(path.lstat().st_mode):
                raise RuntimeError(f"source tree contains a non-directory entry: {path.relative_to(root)}")
            kept_directories.append(name)
        directories[:] = kept_directories
        for name in sorted(files):
            path = current_path / name
            relative = path.relative_to(root)
            metadata = path.lstat()
            if not stat.S_ISREG(metadata.st_mode):
                raise RuntimeError(f"source tree contains a non-regular file: {relative}")
            digest.update(relative.as_posix().encode("utf-8"))
            digest.update(b"\0")
            digest.update(f"mode:{stat.S_IMODE(metadata.st_mode):04o}".encode("ascii"))
            digest.update(b"\0")
            digest.update(path.read_bytes())
            digest.update(b"\0")
    return digest.hexdigest()


def retrieve_failed_run(volume_path: str, destination: Path) -> None:
    """Retrieve command logs committed before a remote check failed."""
    destination.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["modal", "volume", "get", "snixos-build-vol", volume_path, str(destination)],
        check=True,
        text=True,
    )
    for path in sorted(destination.rglob("*")):
        if path.is_file():
            print(
                f"FAILED_RUN_EVIDENCE {path} sha256={hashlib.sha256(path.read_bytes()).hexdigest()} "
                f"size={path.stat().st_size}",
                file=sys.stderr,
            )


def run_checked(
    args: list[str],
    *,
    cwd: str,
    env: dict[str, str],
    evidence: list[dict],
    logs_dir: Path,
) -> str:
    started_at = time.monotonic()
    result = subprocess.run(
        args,
        cwd=cwd,
        env=env,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    print(result.stdout, end="", flush=True)
    output_bytes = result.stdout.encode("utf-8")
    log_name = f"{len(evidence):03d}.log"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / log_name
    max_saved_log_bytes = 8 * 1024 * 1024
    if len(output_bytes) <= max_saved_log_bytes:
        log_bytes = output_bytes
    else:
        half = max_saved_log_bytes // 2
        log_bytes = output_bytes[:half] + b"\n... middle of log omitted ...\n" + output_bytes[-half:]
    log_path.write_bytes(log_bytes)
    evidence.append(
        {
            "argv": args,
            "cwd": cwd,
            "return_code": result.returncode,
            "elapsed_seconds": round(time.monotonic() - started_at, 3),
            "output_bytes": len(output_bytes),
            "output_sha256": hashlib.sha256(output_bytes).hexdigest(),
            "saved_log": f"logs/{log_name}",
            "saved_log_sha256": hashlib.sha256(log_bytes).hexdigest(),
            "saved_log_truncated": len(log_bytes) != len(output_bytes),
        }
    )
    (logs_dir.parent / "command-results.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    if result.returncode:
        # Preserve failed-command evidence before the Modal container exits.
        VOLUME.commit()
        raise RuntimeError(f"command exited {result.returncode}: {args}")
    return result.stdout


@APP.function(
    image=IMAGE,
    volumes={"/vol": VOLUME},
    timeout=3600,
    cpu=4,
    memory=8192,
    name="verify-halacha-verifier-and-mm0-fixture",
)
def verify(expected_source_sha256: str, expected_runner_sha256: str, run_id: str) -> dict:
    try:
        valid_run_id = uuid.UUID(hex=run_id).hex == run_id
    except (AttributeError, TypeError, ValueError):
        valid_run_id = False
    if not valid_run_id:
        raise RuntimeError("Modal run ID must be a lowercase 32-character UUID hex string")
    VOLUME.reload()
    cache = Path("/vol/cargo/halacha-verifier")
    cache.mkdir(parents=True, exist_ok=True)
    artifacts = cache / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    tmp = cache / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    runtime = Path("/run/user")
    runtime.mkdir(parents=True, exist_ok=True)
    runtime.chmod(0o755)

    env = os.environ.copy()
    env.update(
        {
            "CARGO_HOME": str(cache),
            "CARGO_TARGET_DIR": str(cache / "target"),
            "XDG_DATA_HOME": str(cache / "xdg-data"),
            "TMPDIR": str(tmp),
            "PATH": "/root/.local/bin:/root/.cargo/bin:" + env.get("PATH", ""),
            "RUSTUP_HOME": "/root/.rustup",
            # Modal runs as root in an ephemeral container, so the Linux-only
            # test can place a disposable marker under /srv and prove that the
            # verifier's Bubblewrap wrapper hides it from the checked process.
            "HALACHA_VERIFIER_TEST_SRV_MASK": "1",
        }
    )
    for name in ("target", "xdg-data", "tmp"):
        (cache / name).mkdir(parents=True, exist_ok=True)

    actual_source_sha256 = tree_sha256(Path("/src"))
    if actual_source_sha256 != expected_source_sha256:
        raise RuntimeError(
            f"Modal source transfer digest mismatch: {actual_source_sha256} != {expected_source_sha256}"
        )
    runner_script = Path("/src/scripts/modal_verify.py")
    actual_runner_sha256 = hashlib.sha256(runner_script.read_bytes()).hexdigest()
    if actual_runner_sha256 != expected_runner_sha256:
        raise RuntimeError(
            f"Modal runner digest mismatch: {actual_runner_sha256} != {expected_runner_sha256}"
        )
    run_artifacts = artifacts / actual_source_sha256[:12] / run_id
    run_artifacts.mkdir(parents=True, exist_ok=False)
    command_results: list[dict] = []
    logs_dir = run_artifacts / "logs"

    def checked(args: list[str], *, cwd: str, env: dict[str, str]) -> str:
        return run_checked(
            args,
            cwd=cwd,
            env=env,
            evidence=command_results,
            logs_dir=logs_dir,
        )

    lock_sha256 = hashlib.sha256(Path("/src/Cargo.lock").read_bytes()).hexdigest()
    image_definition = {
        "base": "modal.Image.debian_slim",
        "python_version": "3.12",
        "apt_packages": [
            "apparmor", "bubblewrap", "build-essential", "ca-certificates", "cmake",
            "curl", "git", "nodejs", "pkg-config", "unzip", "zstd",
        ],
        "rust_toolchain": "1.99.1",
    }
    image_definition_sha256 = hashlib.sha256(
        json.dumps(image_definition, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    os_release = Path("/etc/os-release").read_text(encoding="utf-8")
    architecture = subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()
    installed_packages = subprocess.check_output(
        ["dpkg-query", "-W", "-f=${binary:Package}=${Version}\\n"], text=True
    )
    installed_packages_path = run_artifacts / "installed-system-packages.txt"
    installed_packages_path.write_text(installed_packages, encoding="utf-8")
    installed_packages_sha256 = hashlib.sha256(installed_packages.encode("utf-8")).hexdigest()
    print("BUILD_PROVENANCE")
    print(
        json.dumps(
            {
                "source_tree_sha256": actual_source_sha256,
                "runner_script_sha256": actual_runner_sha256,
                "cargo_lock_sha256": lock_sha256,
                "modal_image_definition": image_definition,
                "modal_image_definition_sha256": image_definition_sha256,
                "debian_release": os_release,
                "architecture": architecture,
                "installed_system_packages_sha256": installed_packages_sha256,
            },
            sort_keys=True,
        )
    )
    rustc_version = checked(["/root/.cargo/bin/rustc", "+1.99.1", "-Vv"], cwd="/src", env=env)
    cargo_version = checked(["/root/.cargo/bin/cargo", "+1.99.1", "-V"], cwd="/src", env=env)
    checked(["/root/.cargo/bin/cargo", "+1.99.1", "fmt", "--all", "--", "--check"], cwd="/src", env=env)
    checked(["/root/.cargo/bin/cargo", "+1.99.1", "test", "--workspace", "--locked"], cwd="/src", env=env)
    # `cargo test` writes hashed test executables; it does not refresh the plain
    # target/debug/halacha-verifier binary below. Build that exact CLI before
    # using it for the package and Site release-gate checks.
    checked(["/root/.cargo/bin/cargo", "+1.99.1", "build", "--workspace", "--locked"], cwd="/src", env=env)
    binary = cache / "target" / "debug" / "halacha-verifier"
    if not binary.is_file():
        raise RuntimeError(f"Cargo build produced no verifier binary at {binary}")
    verifier_digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    verifier_sidecar = binary.with_name(f"{binary.name}.sha256")
    verifier_sidecar.write_text(verifier_digest + "\n", encoding="ascii")
    repo_binary = Path("/src/target/debug/halacha-verifier")
    repo_binary.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(binary, repo_binary)
    repo_sidecar = repo_binary.with_name(f"{repo_binary.name}.sha256")
    repo_sidecar.write_text(verifier_digest + "\n", encoding="ascii")
    if hashlib.sha256(repo_binary.read_bytes()).hexdigest() != verifier_digest:
        raise RuntimeError("repo-local trusted verifier copy does not match the Modal Cargo binary")
    print(f"Trusted verifier SHA-256 sidecar: {repo_sidecar} {verifier_digest}")
    checked(["/src/scripts/install-checkers.sh"], cwd="/src", env=env)
    mm0_cache = Path("/vol/cargo/mm0")
    mm0_cache.mkdir(parents=True, exist_ok=True)
    mm0_env = dict(env)
    mm0_env.update(
        {
            "CARGO_HOME": str(mm0_cache),
            "CARGO_TARGET_DIR": str(mm0_cache / "target"),
            "XDG_DATA_HOME": str(mm0_cache / "xdg-data"),
            "TMPDIR": str(mm0_cache / "tmp"),
        }
    )
    for name in ("target", "xdg-data", "tmp"):
        (mm0_cache / name).mkdir(parents=True, exist_ok=True)
    checked(["/src/scripts/install-mm0-experimental.sh"], cwd="/src", env=mm0_env)
    mm0_bin = (
        mm0_cache
        / "xdg-data"
        / "halacha-verifier"
        / "mm0"
        / f"toolchain-{MM0_COMMIT}"
        / "bin"
    )
    env["PATH"] = str(mm0_bin) + ":" + env["PATH"]
    VOLUME.commit()

    doctor_output = checked([str(binary), "doctor", "--json"], cwd="/src", env=env)
    doctor_report = json.loads(doctor_output)
    (run_artifacts / "doctor-report.json").write_text(
        json.dumps(doctor_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    artifact = run_artifacts / f"library-gap-{actual_source_sha256[:12]}.zip"
    if artifact.exists():
        formal_verification_output = checked(
            [str(binary), "verify", str(artifact), "--json"], cwd="/src", env=env
        )
    else:
        checked(
            [
                "python3",
                "scripts/build_demo_attachment.py",
                "--output",
                str(artifact),
                "--report",
                str(run_artifacts / f"library-gap-{actual_source_sha256[:12]}.report.json"),
                "--verifier",
                str(binary),
            ],
            cwd="/src",
            env=env,
        )
        formal_verification_output = checked(
            [str(binary), "verify", str(artifact), "--json"], cwd="/src", env=env
        )
    formal_verification = json.loads(formal_verification_output)
    (run_artifacts / "formal-verification-report.json").write_text(
        json.dumps(formal_verification, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    artifact_sha256 = hashlib.sha256(artifact.read_bytes()).hexdigest()
    print(
        json.dumps(
            {
                "artifact": str(artifact),
                "artifact_sha256": artifact_sha256,
                "artifact_size_bytes": artifact.stat().st_size,
            },
            sort_keys=True,
        )
    )

    release_env = dict(env)
    release_env.pop("HALACHA_VERIFIER", None)
    checked(
        ["python3", "scripts/check_site_formal_gate.py", str(artifact)],
        cwd="/src",
        env=release_env,
    )
    checked(
        ["python3", "-m", "unittest", "discover", "-s", "scripts", "-p", "test_*.py", "-v"],
        cwd="/src",
        env=release_env,
    )
    checked(
        ["python3", "-m", "unittest", "discover", "-s", "sites/human-slop-audit/tests", "-v"],
        cwd="/src",
        env=release_env,
    )
    checked(["node", "--check", "sites/human-slop-audit/dist/app.js"], cwd="/src", env=release_env)
    checked(["python3", "-m", "json.tool", "schema/audit.schema.json"], cwd="/src", env=release_env)
    checked(["python3", "-m", "json.tool", "schema/claim.schema.json"], cwd="/src", env=release_env)
    checked(["python3", "-m", "json.tool", "schema/approved-analyzers.schema.json"], cwd="/src", env=release_env)
    checked(["python3", "-m", "json.tool", "config/approved-analyzers.json"], cwd="/src", env=release_env)
    checked(
        [
            "python3",
            "sites/human-slop-audit/build_feeds.py",
            "--base-url",
            "https://human-slop-audit.benfitty12.chatgpt.site",
            "--check",
        ],
        cwd="/src",
        env=release_env,
    )
    checked(["python3", "scripts/validate_review_queue.py"], cwd="/src", env=release_env)
    checked(["python3", "scripts/build_review_queue.py", "--check"], cwd="/src", env=release_env)

    checked(["lake", "build"], cwd="/src/lean", env=release_env)
    checked(["lake", "check", "--paranoid", "--json"], cwd="/src/lean", env=release_env)
    checked(
        ["lake", "comparator", "--config", "comparator.json", "--paranoid", "--json"],
        cwd="/src/lean",
        env=release_env,
    )
    checked(["/src/scripts/check_mm0_demo.sh"], cwd="/src", env=env)

    demo_attachment = run_artifacts / f"library-gap-demo-{actual_source_sha256[:12]}.zip"
    demo_report = run_artifacts / f"library-gap-demo-{actual_source_sha256[:12]}.report.json"
    if not demo_attachment.exists():
        checked(
            [
                "python3",
                "scripts/build_demo_attachment.py",
                "--output",
                str(demo_attachment),
                "--report",
                str(demo_report),
                "--verifier",
                str(binary),
            ],
            cwd="/src",
            env=env,
        )
    demo_verification_output = checked(
        [str(binary), "verify", str(demo_attachment), "--json"], cwd="/src", env=env
    )
    demo_verification = json.loads(demo_verification_output)
    (run_artifacts / "demo-verification-report.json").write_text(
        json.dumps(demo_verification, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    site_demo_path = Path(
        "/src/sites/human-slop-audit/dist/packages/library-gap-demo-synthetic-v1.zip"
    )
    site_demo_sha256 = None
    if site_demo_path.exists() or site_demo_path.is_symlink():
        if not site_demo_path.is_file() or site_demo_path.is_symlink():
            raise RuntimeError("the public synthetic demo package must be a regular non-symlink file")
        site_demo_sha256 = hashlib.sha256(site_demo_path.read_bytes()).hexdigest()
        if site_demo_path.read_bytes() != demo_attachment.read_bytes():
            raise RuntimeError(
                "the public Site demo package differs from the freshly generated Modal attachment"
            )
    mm0_provenance_path = mm0_bin / "provenance.json"
    mm0_provenance = json.loads(mm0_provenance_path.read_text(encoding="utf-8"))
    formal_artifact_sha256 = hashlib.sha256(artifact.read_bytes()).hexdigest()
    demo_artifact_sha256 = hashlib.sha256(demo_attachment.read_bytes()).hexdigest()
    provenance = {
        "schema_version": 1,
        "source_tree_sha256": actual_source_sha256,
        "runner_script_sha256": actual_runner_sha256,
        "cargo_lock_sha256": lock_sha256,
        "modal_image_definition": image_definition,
        "modal_image_definition_sha256": image_definition_sha256,
        "debian_release": os_release,
        "architecture": architecture,
        "installed_system_packages": {
            "path": installed_packages_path.relative_to(run_artifacts).as_posix(),
            "sha256": installed_packages_sha256,
        },
        "rustc": rustc_version.strip(),
        "cargo": cargo_version.strip(),
        "verifier_sha256": verifier_digest,
        "doctor_report": doctor_report,
        "formal_verification_report": formal_verification,
        "command_results": command_results,
        "formal_gate_package": {
            "path": artifact.relative_to(Path("/vol")).as_posix(),
            "sha256": formal_artifact_sha256,
            "size_bytes": artifact.stat().st_size,
        },
        "demo_attachment": {
            "path": demo_attachment.relative_to(Path("/vol")).as_posix(),
            "sha256": demo_artifact_sha256,
            "size_bytes": demo_attachment.stat().st_size,
        },
        "demo_report_path": demo_report.relative_to(Path("/vol")).as_posix() if demo_report.is_file() else None,
        "demo_verification": demo_verification,
        "site_demo_package": {
            "path": "sites/human-slop-audit/dist/packages/library-gap-demo-synthetic-v1.zip",
            "sha256": site_demo_sha256,
        } if site_demo_sha256 is not None else None,
        "mm0_upstream_commit": MM0_COMMIT,
        "mm0_provenance": mm0_provenance,
    }
    provenance_path = run_artifacts / f"build-provenance-{actual_source_sha256[:12]}.json"
    provenance_path.write_text(json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"FORMAL_GATE_ARTIFACT {artifact} sha256={formal_artifact_sha256}")
    print(f"DEMO_ATTACHMENT {demo_attachment} sha256={demo_artifact_sha256}")
    print(f"BUILD_PROVENANCE_FILE {provenance_path}")
    output_files = []
    for path in sorted(run_artifacts.rglob("*")):
        if not path.is_file():
            continue
        data = path.read_bytes()
        output_files.append(
            {
                "path": path.relative_to(run_artifacts).as_posix(),
                "sha256": hashlib.sha256(data).hexdigest(),
                "size_bytes": len(data),
            }
        )
    VOLUME.commit()
    return {
        "status": "passed",
        "source_tree_sha256": actual_source_sha256,
        "artifact_volume_path": run_artifacts.relative_to(Path("/vol")).as_posix(),
        "files": output_files,
    }


@APP.local_entrypoint()
def main() -> None:
    source_sha256 = tree_sha256(REPO)
    runner_sha256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    run_id = uuid.uuid4().hex
    print(f"MM0 upstream source pinned at {MM0_COMMIT}")
    print(f"Human Slop Audit source tree SHA-256: {source_sha256}")
    print(f"Modal runner SHA-256: {runner_sha256}")
    print(f"Modal invocation ID: {run_id}")
    artifact_volume_path = f"cargo/halacha-verifier/artifacts/{source_sha256[:12]}/{run_id}"
    download_root = REPO / "local" / "tmp" / "modal-artifacts" / source_sha256[:12]
    destination = download_root / run_id
    download_root.mkdir(parents=True, exist_ok=True)
    if destination.exists() or destination.is_symlink():
        raise RuntimeError(f"refusing to reuse a Modal download directory: {destination}")
    try:
        result = verify.remote(source_sha256, runner_sha256, run_id)
    except Exception:
        try:
            retrieve_failed_run(artifact_volume_path, download_root)
        except Exception as retrieval_error:
            print(f"Could not retrieve Modal failure evidence: {retrieval_error}", file=sys.stderr)
        raise
    if not isinstance(result, dict) or result.get("status") != "passed":
        raise RuntimeError(f"Modal verification returned an unexpected result: {result!r}")
    if result.get("source_tree_sha256") != source_sha256:
        raise RuntimeError("Modal result is bound to a different source tree")
    if result.get("artifact_volume_path") != artifact_volume_path:
        raise RuntimeError("Modal result returned an unexpected artifact volume path")
    records = result.get("files")
    if not isinstance(records, list) or not records:
        raise RuntimeError("Modal result contains no artifact digest records")
    subprocess.run(
        [
            "modal",
            "volume",
            "get",
            "snixos-build-vol",
            result["artifact_volume_path"],
            str(download_root),
        ],
        check=True,
        text=True,
    )
    if not destination.is_dir() or destination.is_symlink():
        raise RuntimeError(f"Modal download did not create the expected run directory: {destination}")
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("path"), str):
            raise RuntimeError(f"Modal returned an invalid artifact record: {record!r}")
        relative = Path(record["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise RuntimeError(f"Modal returned an unsafe artifact path: {relative}")
        path = destination / record["path"]
        data = path.read_bytes()
        if (
            len(data) != record.get("size_bytes")
            or hashlib.sha256(data).hexdigest() != record.get("sha256")
        ):
            raise RuntimeError(f"downloaded Modal artifact failed its digest check: {path}")
        print(f"DOWNLOADED_MODAL_ARTIFACT {path} sha256={record['sha256']} size={len(data)}")
    expected_demo = f"library-gap-demo-{source_sha256[:12]}.zip"
    if not (destination / expected_demo).is_file():
        raise RuntimeError(f"Modal result omitted the expected demo attachment: {expected_demo}")
