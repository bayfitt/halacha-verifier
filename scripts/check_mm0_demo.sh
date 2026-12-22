#!/usr/bin/env bash
set -euo pipefail

repo_dir="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
tmp_root="${TMPDIR:-$repo_dir/local/tmp}"
mkdir -p "$tmp_root"
out_dir="$(mktemp --directory "$tmp_root/mm0-demo.XXXXXXXX")"
trap 'rm -rf -- "$out_dir"' EXIT

if ! command -v mm0-rs >/dev/null 2>&1 || ! command -v mm0-c >/dev/null 2>&1; then
  printf '%s\n' 'mm0-rs and mm0-c from the pinned MM0 checkout must be on PATH.' >&2
  exit 2
fi

mm0-rs compile -W "$repo_dir/formal/mm0/identity.mm1" "$out_dir/identity.mmb"
mm0-c "$out_dir/identity.mmb" < "$repo_dir/formal/mm0/identity.mm0"
sha256sum "$repo_dir/formal/mm0/identity.mm0" "$repo_dir/formal/mm0/identity.mm1" "$out_dir/identity.mmb"
