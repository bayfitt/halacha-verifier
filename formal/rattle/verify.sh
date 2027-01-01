#!/usr/bin/env bash
set -euo pipefail

repo_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)
proof_root="$repo_root/formal/rattle"
rattle_bin=${RATTLE_BIN:-rattle}
EXPECTED_RATTLE_BINARY_SHA256='1bb0df99196b8097108c8aef5fb6a3d83ae45270cb336a9be9ff5105d8d2e1f7'
: "${RATTLE_ROOT:?set RATTLE_ROOT to the canonical Open Rattle module root}"
: "${RATTLE_LOGIC_HASHES:?set RATTLE_LOGIC_HASHES to RATTLE_ROOT/bazel-bin/bazel/linux_logic.hashes}"

if [[ "$rattle_bin" != */* ]]; then
    resolved_rattle_bin=$(type -P -- "$rattle_bin" || true)
    if [[ -z "$resolved_rattle_bin" ]]; then
        printf 'RATTLE_INPUT_ERROR=Rattle executable is not on PATH: %s\n' "$rattle_bin" >&2
        exit 2
    fi
    rattle_bin=$resolved_rattle_bin
fi
if [[ ! -f "$rattle_bin" || ! -x "$rattle_bin" ]]; then
    printf 'RATTLE_INPUT_ERROR=Rattle executable is missing or not executable: %s\n' "$rattle_bin" >&2
    exit 2
fi
rattle_binary_sha256=$(python3 - "$rattle_bin" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

digest = sha256()
with Path(sys.argv[1]).open("rb") as source:
    for chunk in iter(lambda: source.read(1024 * 1024), b""):
        digest.update(chunk)
print(digest.hexdigest())
PY
)
if [[ "$rattle_binary_sha256" != "$EXPECTED_RATTLE_BINARY_SHA256" ]]; then
    printf 'RATTLE_INPUT_ERROR=Rattle executable SHA-256 mismatch: expected %s, got %s\n' \
        "$EXPECTED_RATTLE_BINARY_SHA256" "$rattle_binary_sha256" >&2
    exit 2
fi

keep_output=${RATTLE_KEEP_OUTPUT:-0}
if [[ "$keep_output" != 0 && "$keep_output" != 1 ]]; then
    printf 'RATTLE_INPUT_ERROR=RATTLE_KEEP_OUTPUT must be 0 or 1\n' >&2
    exit 2
fi

tmp_base=${TMPDIR:-/tmp}
RATTLE_MIN_TMP_FREE_BYTES=536870912
if ! tmp_free_bytes=$(python3 - "$tmp_base" "$RATTLE_MIN_TMP_FREE_BYTES" <<'PY'
from pathlib import Path
import shutil
import sys

directory = Path(sys.argv[1]).resolve(strict=True)
required = int(sys.argv[2])
if not directory.is_dir():
    print("temporary path is not a directory", file=sys.stderr)
    raise SystemExit(2)
available = shutil.disk_usage(directory).free
if available < required:
    print(
        f"temporary filesystem has {available} bytes free; "
        f"the full Rattle pipeline requires a {required}-byte safety reserve",
        file=sys.stderr,
    )
    raise SystemExit(2)
print(available)
PY
); then
    printf 'RATTLE_INPUT_ERROR=temporary space preflight failed; set TMPDIR to a filesystem with more free space\n' >&2
    exit 2
fi

out=$(mktemp -d "$tmp_base/hsa-rattle.XXXXXX")
cleanup_output() {
    local status=$?
    trap - EXIT
    if [[ "$keep_output" == 0 ]]; then
        if ! python3 - "$out" "$tmp_base" <<'PY'
from pathlib import Path
import os
import shutil
import sys

root = Path(sys.argv[1])
tmp_base = Path(sys.argv[2]).resolve(strict=True)
if not root.exists():
    raise SystemExit(0)
if root.is_symlink() or not root.is_dir() or not root.name.startswith("hsa-rattle."):
    print("refusing to remove an unexpected Rattle scratch path", file=sys.stderr)
    raise SystemExit(2)
if root.parent.resolve(strict=True) != tmp_base or root.stat().st_uid != os.getuid():
    print("refusing to remove a Rattle scratch path outside this run", file=sys.stderr)
    raise SystemExit(2)

def retry_after_permissions(function, name, _exc_info):
    candidate = Path(name)
    for directory in (candidate, candidate.parent):
        if not directory.is_symlink() and directory.is_dir():
            directory.chmod(0o700)
    function(name)

shutil.rmtree(root, onerror=retry_after_permissions)
PY
        then
            printf 'RATTLE_CLEANUP_ERROR=temporary Rattle output could not be removed\n' >&2
            if [[ $status -eq 0 ]]; then
                status=2
            fi
        fi
    fi
    exit "$status"
}
trap cleanup_output EXIT
logic_args_file="$out/logic-args.nul"
manifest_digest_file="$out/logic-manifest.sha256"
manifest_snapshot_path_file="$out/logic-manifest.snapshot.path"
logic_snapshot_root="$out/logic-roots"
hsa_snapshot_root="$out/hsa-inputs"

# Keep this order in sync with the linux_logic base chain in rattle/bazel/BUILD.bazel.
# The six AnTT logic roots are main-workspace paths under //antt (symlinks into sibling AnTT).
# RattleCallTable alone is generated externally, so identify its repository by content and hash.
# Every source root and the manifest are copied and checked before Rattle receives them.
python3 - "$RATTLE_ROOT" "$RATTLE_LOGIC_HASHES" "$logic_args_file" "$manifest_digest_file" "$manifest_snapshot_path_file" "$logic_snapshot_root" "$hsa_snapshot_root" "$proof_root" <<'PY'
from hashlib import sha256
from pathlib import Path, PurePosixPath
import re
import shutil
import sys


EXPECTED = [
    ("std", "antt/lib/src"),
    ("native", "antt/lib/native/src"),
    ("collections", "antt/port/collections/src"),
    ("seplogic", "antt/port/seplogic/src"),
    ("RattleIntegers", "logic/semantics/integers/src"),
    ("RattleTrees", "logic/semantics/trees/src"),
    ("RattleIeee", "logic/semantics/ieee/src"),
    ("RattleLanguage", "logic/semantics/language/src"),
    ("RattleTypeCheck", "logic/guarantees/typecheck/src"),
    ("RattleMemory", "logic/semantics/memory/src"),
    ("RattleDenotation", "logic/semantics/denotation/src"),
    ("RattleMachine", "logic/semantics/machine/src"),
    ("RattleGuarantees", "logic/guarantees/src"),
    ("RattleLinuxInputs", "logic/linux/inputs/src"),
    ("RattleAssembly", "logic/assembly/src"),
    ("RattleRoutines", "logic/routines/src"),
    ("RattleCallTable", "@call_table"),
    ("RattleLinux", "logic/linux/calls/src"),
    ("RattleAssertions", "logic/assertions/src"),
    ("RattleTriples", "logic/triples/src"),
    ("RattleOwnership", "logic/ownership/src"),
    ("RattleSpecs", "logic/specs/src"),
    ("RattleLinuxSignatures", "logic/linux/signatures/src"),
    ("RattleDescriptions", "logic/descriptions/src"),
    ("RattleGenerated", "logic/generated/src"),
    ("RattleSep", "logic/sep/src"),
    ("RattleTypes", "logic/types/src"),
    ("RattleContracts", "logic/contracts/src"),
    ("RattleStatements", "logic/statements/src"),
    ("RattleCoroutines", "logic/coroutines/src"),
    ("RattleTyping", "logic/typing/src"),
    ("RattleFutures", "logic/futures/src"),
    ("RattleGlue", "logic/glue/src"),
    ("reals", "antt/lib/reals/src"),
    ("RattleFloats", "logic/floats/src"),
    ("RattleForeign", "logic/foreign/src"),
    ("RattleSwapping", "logic/swapping/src"),
    ("text", "antt/lib/native-text/src"),
    ("RattleChecker", "logic/checker/src"),
    ("RattleLinuxDescriptors", "logic/linux/descriptors/src"),
    ("RattleReordering", "logic/reordering/src"),
    ("RattleLinuxHost", "logic/linux/host/src"),
]
EXPECTED_HSA_INPUTS = {
    "library_gap.rt": "f1a5d83ebcb94e8769f5544c777a627b71262dd942d973d9050084fe43c6a40c",
    "Lib.antt": "6fe899b13bd4be3082d8b4993a50e3540209de69e4124163ca02b0799254f6d7",
}


def fail(message: str) -> None:
    raise SystemExit(f"RATTLE_INPUT_ERROR={message}")


def canonical_directory(path: Path, label: str) -> Path:
    if not path.is_absolute():
        fail(f"{label} must be an absolute path")
    try:
        resolved = path.resolve(strict=True)
    except OSError as error:
        fail(f"{label} is unavailable: {error}")
    if not resolved.is_dir() or "\n" in str(resolved):
        fail(f"{label} must resolve to a directory without a newline")
    return resolved


def safe_relative_path(raw: str) -> str:
    path = PurePosixPath(raw)
    if (
        not raw
        or path.is_absolute()
        or "\\" in raw
        or any(part in ("", ".", "..") for part in raw.split("/"))
        or not all(re.fullmatch(r"[A-Za-z0-9_]+", part) for part in raw.split("/")[:-1])
        or not re.fullmatch(r"[A-Za-z0-9_]+\.antt", raw.split("/")[-1])
    ):
        fail(f"unsafe or non-module path in Linux logic manifest: {raw!r}")
    return raw


def resolved_source_file(root: Path, relative: str, allowed_symlink_root: Path | None) -> Path:
    source = root / relative
    try:
        resolved = source.resolve(strict=True)
    except OSError as error:
        fail(f"mapped source file is unavailable: {source}: {error}")
    if not resolved.is_file():
        fail(f"mapped source is not a regular file: {source}")
    if resolved != source:
        if allowed_symlink_root is None:
            fail(f"symlink inside mapped source root: {source}")
        try:
            boundary = allowed_symlink_root.resolve(strict=True)
        except OSError as error:
            fail(f"trusted Rattle workspace boundary is unavailable: {error}")
        if not resolved.is_relative_to(boundary):
            fail(f"logic source symlink escapes the Rattle workspace checkout: {source}")
    return resolved


def source_files(root: Path, allowed_symlink_root: Path | None = None) -> set[str]:
    if not root.is_dir():
        fail(f"mapped logic source root is missing: {root}")
    files: set[str] = set()
    for item in root.rglob("*"):
        if item.is_symlink():
            if item.is_dir():
                fail(f"symlinked directory inside mapped source root: {item}")
            if item.suffix != ".antt":
                fail(f"non-module symlink inside mapped source root: {item}")
            relative = item.relative_to(root).as_posix()
            resolved_source_file(root, relative, allowed_symlink_root)
            files.add(relative)
        elif item.is_file() and item.suffix == ".antt":
            files.add(item.relative_to(root).as_posix())
    if not files:
        fail(f"mapped logic source root contains no .antt files: {root}")
    return files


def verify_row(
    name: str,
    digest: str,
    paths: list[str],
    root: Path,
    allowed_symlink_root: Path | None = None,
) -> None:
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        fail(f"{name} has a malformed SHA-256")
    if not paths or len(paths) != len(set(paths)):
        fail(f"{name} has no source paths or duplicate source paths")
    for path in paths:
        safe_relative_path(path)
    listed = set(paths)
    actual = source_files(root, allowed_symlink_root)
    if listed != actual:
        missing = sorted(actual - listed)
        extra = sorted(listed - actual)
        fail(f"{name} manifest source set differs (missing={missing[:3]}, extra={extra[:3]})")

    length = len(paths)
    source_paths: list[Path] = []
    for relative in paths:
        source = resolved_source_file(root, relative, allowed_symlink_root)
        source_paths.append(source)
        length += source.stat().st_size
    calculated = sha256()
    calculated.update(length.to_bytes(8, "little"))
    for source in source_paths:
        calculated.update(source.read_bytes())
        calculated.update(b"\0")
    if calculated.hexdigest() != digest:
        fail(f"{name} manifest hash does not match the mapped source files")


def snapshot_row(
    name: str,
    digest: str,
    paths: list[str],
    source_root: Path,
    snapshot_root: Path,
    allowed_symlink_root: Path | None = None,
) -> Path:
    """Copy the manifest-listed sources, then verify the bytes Rattle will read."""
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        fail(f"{name} has a malformed SHA-256")
    if not paths or len(paths) != len(set(paths)):
        fail(f"{name} has no source paths or duplicate source paths")
    for path in paths:
        safe_relative_path(path)
    if snapshot_root.exists():
        fail(f"refusing to reuse logic snapshot path: {snapshot_root}")
    snapshot_root.mkdir(parents=True)

    # Check the live tree's source set before copying. A concurrent change after this
    # point cannot affect Rattle: the copied tree is verified below before it is used.
    if not source_root.is_dir():
        fail(f"mapped source root is missing: {source_root}")
    actual = source_files(source_root, allowed_symlink_root)
    if set(paths) != actual:
        missing = sorted(actual - set(paths))
        extra = sorted(set(paths) - actual)
        fail(f"{name} manifest source set differs (missing={missing[:3]}, extra={extra[:3]})")

    for relative in paths:
        safe_relative_path(relative)
        source = resolved_source_file(source_root, relative, allowed_symlink_root)
        destination = snapshot_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            data = source.read_bytes()
            with destination.open("xb") as target:
                target.write(data)
        except OSError as error:
            fail(f"cannot snapshot {name} source {relative}: {error}")

    # Validate the snapshot itself, not the live tree. This is the exact tree passed
    # to Rattle, so a mutation during source reads fails closed before any Rattle run.
    verify_row(name, digest, paths, snapshot_root)

    for item in sorted(snapshot_root.rglob("*"), key=lambda path: len(path.parts), reverse=True):
        if item.is_file():
            item.chmod(0o444)
        elif item.is_dir():
            item.chmod(0o555)
    snapshot_root.chmod(0o555)
    return snapshot_root.resolve(strict=True)


def snapshot_hsa_input(source: Path, destination: Path, expected_digest: str) -> None:
    if source.is_symlink() or not source.is_file():
        fail(f"HSA Rattle input is not a regular file: {source}")
    try:
        data = source.read_bytes()
    except OSError as error:
        fail(f"cannot read HSA Rattle input {source}: {error}")
    if sha256(data).hexdigest() != expected_digest:
        fail(f"HSA Rattle input does not match its reviewed SHA-256: {source.name}")
    try:
        with destination.open("xb") as target:
            target.write(data)
    except OSError as error:
        fail(f"cannot snapshot HSA Rattle input {source.name}: {error}")
    if sha256(destination.read_bytes()).hexdigest() != expected_digest:
        fail(f"HSA Rattle input snapshot failed its reviewed SHA-256: {source.name}")
    destination.chmod(0o444)


def generated_call_table_roots(rattle_root: Path) -> list[Path]:
    candidates: set[Path] = set()
    bazel_workspace_link = rattle_root / "bazel-rattle"
    try:
        # Bazel commonly makes bazel-rattle a symlink into its output tree, which
        # can live outside the source checkout. Anchor the external-root check to
        # that resolved Bazel workspace instead of the Rattle checkout directory.
        bazel_workspace = bazel_workspace_link.resolve(strict=True)
        if not bazel_workspace.is_dir():
            fail(f"Bazel workspace target is not a directory: {bazel_workspace_link}")
        external_root = (bazel_workspace / "external").resolve(strict=True)
        if not external_root.is_relative_to(bazel_workspace):
            fail("Bazel external repository tree escapes its Bazel workspace")
        canonical_external_root: Path | None = None
        if bazel_workspace.parent.name == "execroot":
            bazel_output_base = bazel_workspace.parent.parent
            candidate_external_path = bazel_output_base / "external"
            if candidate_external_path.exists() or candidate_external_path.is_symlink():
                candidate_external_root = candidate_external_path.resolve(strict=True)
                if candidate_external_root.is_relative_to(bazel_output_base):
                    canonical_external_root = candidate_external_root
                else:
                    fail("Bazel canonical external repository tree escapes its output base")
        for repository_root in external_root.iterdir():
            if not repository_root.is_dir():
                continue
            build_file = repository_root / "BUILD.bazel"
            if not build_file.is_file() or not (repository_root / "project.json").is_file():
                continue
            build_text = build_file.read_text(encoding="utf-8")
            if 'antt_library(name = "table", folder = ' not in build_text or 'project = "project.json"' not in build_text:
                continue
            resolved_repository = repository_root.resolve(strict=True)
            repository_is_confined = resolved_repository.is_relative_to(external_root)
            if canonical_external_root is not None:
                repository_is_confined = repository_is_confined or resolved_repository.is_relative_to(canonical_external_root)
            if not repository_is_confined:
                fail("generated @call_table repository escapes Bazel's external repository roots")
            source_root = repository_root / "src"
            if source_root.is_dir():
                resolved_source_root = source_root.resolve(strict=True)
                if not resolved_source_root.is_relative_to(resolved_repository):
                    fail("generated @call_table source root escapes its generated repository")
                candidates.add(resolved_source_root)
    except OSError as error:
        fail(f"cannot inspect generated call-table candidates under {bazel_workspace_link}: {error}")
    return sorted(candidates)


try:
    rattle_root = canonical_directory(Path(sys.argv[1]), "RATTLE_ROOT")
    manifest_input = Path(sys.argv[2])
    if not manifest_input.is_absolute():
        fail("RATTLE_LOGIC_HASHES must be an absolute path")
    expected_manifest = rattle_root / "bazel-bin/bazel/linux_logic.hashes"
    if manifest_input != expected_manifest:
        fail("RATTLE_LOGIC_HASHES must name RATTLE_ROOT/bazel-bin/bazel/linux_logic.hashes exactly")
    try:
        manifest_path = manifest_input.resolve(strict=True)
    except OSError as error:
        fail(f"RATTLE_LOGIC_HASHES is unavailable: {error}")
    if not manifest_path.is_file():
        fail("RATTLE_LOGIC_HASHES must resolve to the regular Bazel linux_logic.hashes artifact")
    if "\n" in str(manifest_input) or "\n" in str(manifest_path):
        fail("RATTLE_LOGIC_HASHES path must not contain a newline")
    for required in ("bazel/BUILD.bazel", "MODULE.bazel", "logic/linux/table/call_table.bzl"):
        if not (rattle_root / required).is_file():
            fail(f"RATTLE_ROOT is missing expected Open Rattle file {required}")

    manifest_bytes = manifest_path.read_bytes()
    try:
        manifest_text = manifest_bytes.decode("utf-8")
    except UnicodeDecodeError:
        fail("RATTLE_LOGIC_HASHES is not UTF-8")
    lines = manifest_text.splitlines()
    if len(lines) != len(EXPECTED) or any(not line for line in lines):
        fail(f"Linux logic manifest must contain exactly {len(EXPECTED)} non-empty rows")

    parsed: list[tuple[str, str, list[str]]] = []
    for index, line in enumerate(lines):
        fields = line.split(" ")
        if len(fields) < 3 or any(not field for field in fields) or " ".join(fields) != line:
            fail(f"manifest row {index + 1} is not canonical `NAME SHA256 PATH...` text")
        parsed.append((fields[0], fields[1], fields[2:]))
    observed_names = [row[0] for row in parsed]
    expected_names = [name for name, _ in EXPECTED]
    if observed_names != expected_names or len(set(observed_names)) != len(EXPECTED):
        fail("Linux logic manifest library names or order do not match the pinned 42-root mapping")

    roots: dict[str, Path] = {}
    snapshot_base = Path(sys.argv[6])
    snapshot_base.mkdir(parents=True, exist_ok=False)
    workspace_root = rattle_root.parent.resolve(strict=True)
    for name, root_spec in EXPECTED:
        if root_spec != "@call_table":
            try:
                source_root = (rattle_root / root_spec).resolve(strict=True)
            except OSError as error:
                fail(f"mapped root for {name} is unavailable: {error}")
            if not source_root.is_relative_to(workspace_root):
                fail(f"mapped root escapes the Rattle workspace checkout: {name}")
            _, digest, paths = next(row for row in parsed if row[0] == name)
            roots[name] = snapshot_row(
                name,
                digest,
                paths,
                source_root,
                snapshot_base / name,
                workspace_root,
            )
            continue

        candidates = generated_call_table_roots(rattle_root)
        matching: list[Path] = []
        _, digest, paths = next(row for row in parsed if row[0] == name)
        for index, candidate in enumerate(candidates):
            candidate_snapshot = snapshot_base / f"call-table-candidate-{index}"
            try:
                matching.append(snapshot_row(name, digest, paths, candidate, candidate_snapshot))
            except SystemExit:
                if candidate_snapshot.exists():
                    shutil.rmtree(candidate_snapshot, ignore_errors=True)
                continue
            except OSError:
                if candidate_snapshot.exists():
                    shutil.rmtree(candidate_snapshot, ignore_errors=True)
                continue
        if len(matching) != 1:
            fail(f"expected one Bazel-generated @call_table source root matching {name}, found {len(matching)}")
        roots[name] = matching[0]

    hsa_snapshot_base = Path(sys.argv[7])
    hsa_snapshot_base.mkdir(parents=True, exist_ok=False)
    proof_root = Path(sys.argv[8])
    for name, expected_digest in EXPECTED_HSA_INPUTS.items():
        source = proof_root / ("src" if name.endswith(".rt") else "proofs") / name
        snapshot_hsa_input(source, hsa_snapshot_base / name, expected_digest)
    hsa_snapshot_base.chmod(0o555)

    # Keep the exact manifest bytes already parsed above next to the verified root
    # snapshots. Rattle receives this private copy rather than reopening a mutable
    # Bazel output path after validation.
    manifest_snapshot = Path(sys.argv[5]).with_name("linux_logic.hashes.snapshot")
    manifest_snapshot.write_bytes(manifest_bytes)
    manifest_snapshot.chmod(0o444)

    args = bytearray()
    for name, _ in EXPECTED:
        root = roots[name]
        if "\n" in str(root):
            fail(f"mapped root for {name} contains a newline")
        args.extend(b"--logic\0")
        args.extend(f"{name}={root}".encode("utf-8"))
        args.append(0)
    Path(sys.argv[3]).write_bytes(args)
    Path(sys.argv[4]).write_text(sha256(manifest_bytes).hexdigest() + "\n", encoding="ascii")
    Path(sys.argv[5]).write_text(str(manifest_snapshot) + "\n", encoding="utf-8")
except SystemExit:
    raise
except Exception as error:
    fail(f"manifest validation failed: {error}")
PY

mapfile -d '' -t logic_args < "$logic_args_file"
if [[ ${#logic_args[@]} -ne 84 ]]; then
    printf 'RATTLE_INPUT_ERROR=validated manifest produced %d logic argv entries, expected 84\n' "${#logic_args[@]}" >&2
    exit 2
fi
read -r logic_hashes < "$manifest_snapshot_path_file"
read -r manifest_sha256 < "$manifest_digest_file"

require_nonempty_artifact() {
    local path=$1
    local stage=$2
    if [[ ! -f "$path" || -L "$path" || ! -s "$path" ]]; then
        printf 'RATTLE_OUTPUT_ERROR=%s did not produce a nonempty regular artifact: %s\n' "$stage" "$path" >&2
        exit 2
    fi
}

common=(--crate-name gap --library-crates gap --threads 1 --logic-hashes "$logic_hashes" "${logic_args[@]}")
checked=("${common[@]}" --checked-logic "$out/logic")

"$rattle_bin" logic "${common[@]}" --output "$out/logic"
require_nonempty_artifact "$out/logic/libraries" logic
"$rattle_bin" contracts "${checked[@]}" --output "$out/gap.contracts" "$hsa_snapshot_root/library_gap.rt"
require_nonempty_artifact "$out/gap.contracts" contracts
"$rattle_bin" theorem "${checked[@]}" --output "$out/gap.theorem" \
    --contracts "$out/gap.contracts" --antt "Lib.antt=$hsa_snapshot_root/Lib.antt" \
    "$hsa_snapshot_root/library_gap.rt"
require_nonempty_artifact "$out/gap.theorem" theorem
"$rattle_bin" typing "${checked[@]}" --output "$out/gap.typing" \
    --contracts "$out/gap.contracts" "$out/gap.theorem"
require_nonempty_artifact "$out/gap.typing" typing
"$rattle_bin" verdict "${checked[@]}" --output "$out/gap.verdict" "$out/gap.theorem"
require_nonempty_artifact "$out/gap.verdict" verdict

verdict_sha256=$(python3 - "$out/gap.verdict" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

digest = sha256()
with Path(sys.argv[1]).open("rb") as source:
    for chunk in iter(lambda: source.read(1024 * 1024), b""):
        digest.update(chunk)
print(digest.hexdigest())
PY
)

printf 'RATTLE_RESULT=PASS\nRATTLE_LOGIC_ROOT_COUNT=42\nRATTLE_LOGIC_MANIFEST_SHA256=%s\nRATTLE_VERDICT_SHA256=%s\n' \
    "$manifest_sha256" "$verdict_sha256"
if [[ "$keep_output" == 1 ]]; then
    printf 'RATTLE_VERDICT=%s\n' "$out/gap.verdict"
fi
