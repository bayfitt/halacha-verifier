#!/usr/bin/env bash
set -euo pipefail

commit="d2ba6e7d019bdd6134dd89b477becb7fc6e71e43"
source_url="https://github.com/digama0/mm0.git"
data_root="${XDG_DATA_HOME:-$HOME/.local/share}/halacha-verifier"
source_dir="$data_root/mm0/source-$commit"
install_dir="$data_root/mm0/toolchain-$commit"
target_dir="${CARGO_TARGET_DIR:-$data_root/mm0/target-$commit}"

if [[ ! -d "$source_dir/.git" ]]; then
  mkdir -p "$(dirname -- "$source_dir")"
  git clone --filter=blob:none --no-checkout "$source_url" "$source_dir"
  git -C "$source_dir" fetch --depth 1 origin "$commit"
  git -C "$source_dir" checkout --detach "$commit"
fi

actual_commit="$(git -C "$source_dir" rev-parse HEAD)"
if [[ "$actual_commit" != "$commit" ]] || [[ -n "$(git -C "$source_dir" status --porcelain)" ]]; then
  printf 'MM0 source must be clean at pinned commit %s\n' "$commit" >&2
  exit 1
fi

mkdir -p "$install_dir/bin" "$target_dir"
CARGO_TARGET_DIR="$target_dir" cargo +1.99.1 build --release --locked \
  --manifest-path "$source_dir/mm0-rs/Cargo.toml" --bin mm0-rs
cc -O2 "$source_dir/mm0-c/main.c" -o "$install_dir/bin/mm0-c"
install -m 0755 "$target_dir/release/mm0-rs" "$install_dir/bin/mm0-rs"

printf 'MM0 source commit: %s\n' "$actual_commit"
lock_sha256="$(sha256sum "$source_dir/mm0-rs/Cargo.lock" | cut -d ' ' -f 1)"
mm0_rs_sha256="$(sha256sum "$install_dir/bin/mm0-rs" | cut -d ' ' -f 1)"
mm0_c_sha256="$(sha256sum "$install_dir/bin/mm0-c" | cut -d ' ' -f 1)"
export MM0_SOURCE_COMMIT="$actual_commit"
export MM0_CARGO_LOCK_SHA256="$lock_sha256"
export MM0_RS_SHA256="$mm0_rs_sha256"
export MM0_C_SHA256="$mm0_c_sha256"
python3 - "$install_dir/bin/provenance.json" <<'PY'
import json
import os
from pathlib import Path
import subprocess
import sys

target = Path(sys.argv[1])
record = {
    "schema_version": 1,
    "source_commit": os.environ["MM0_SOURCE_COMMIT"],
    "cargo_lock_sha256": os.environ["MM0_CARGO_LOCK_SHA256"],
    "rustc_version": subprocess.check_output(["rustc", "+1.99.1", "-V"], text=True).strip(),
    "cargo_version": subprocess.check_output(["cargo", "+1.99.1", "-V"], text=True).strip(),
    "c_compiler_version": subprocess.check_output(["cc", "--version"], text=True).splitlines()[0],
    "mm0_rs_sha256": os.environ["MM0_RS_SHA256"],
    "mm0_c_sha256": os.environ["MM0_C_SHA256"],
}
target.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
PY
printf 'MM0 Cargo.lock SHA-256: '
printf '%s\n' "$lock_sha256"
rustc +1.99.1 -Vv
cargo +1.99.1 -V
cc --version | head -n 1
sha256sum "$install_dir/bin/mm0-rs" "$install_dir/bin/mm0-c" "$install_dir/bin/provenance.json"
printf 'Add this directory to PATH to run the experimental MM0 fixture:\n%s\n' "$install_dir/bin"
