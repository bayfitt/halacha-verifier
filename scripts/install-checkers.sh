#!/usr/bin/env bash
set -euo pipefail

case "$(uname -s)/$(uname -m)" in
  Linux/x86_64) ;;
  *) printf '%s\n' 'This installer currently supports Linux x86_64.' >&2; exit 2 ;;
esac

script_dir="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
repo_dir="$(dirname -- "$script_dir")"
data_root="${XDG_DATA_HOME:-$HOME/.local/share}/halacha-verifier"
download_dir="$data_root/downloads"
bin_dir="$HOME/.local/bin"
tmp_root="${TMPDIR:-$repo_dir/local/tmp}"
lean_dir="$data_root/toolchains/lean-4.37.1"
cvc5_dir="$data_root/toolchains/cvc5-1.5.0"
lean_archive="$download_dir/lean-4.37.1-linux.tar.zst"
cvc5_archive="$download_dir/cvc5-Linux-x86_64-static.zip"
lean_sha="dd354d8f12414de3ca9c53290c70c38f4272bd6d6c9b659da24fd3438873bea1"
cvc5_sha="1627d6a1debbb64d1f7ae3659233d8e14e1ac53db22c1f4e5663da8972ddd6a6"
cvc5_binary_sha="f8ddc08a292b0d21ff0ec68371c742c14abe09df3a118ba913ec7e47459b602c"
stage_dir=""
notice_stage=""

install -d "$download_dir" "$tmp_root" "$bin_dir" "$(dirname -- "$lean_dir")"
export TMPDIR="$tmp_root"

cleanup() {
  for temporary_dir in "$stage_dir" "$notice_stage"; do
    if [[ -n "$temporary_dir" && -d "$temporary_dir" ]]; then
      rm -rf -- "$temporary_dir"
    fi
  done
}
trap cleanup EXIT

download_verified() {
  local destination="$1"
  local url="$2"
  local expected="$3"
  if [[ ! -f "$destination" ]] || ! printf '%s  %s\n' "$expected" "$destination" | sha256sum --check --status; then
    rm -f -- "$destination"
    curl --fail --location --retry 3 --output "$destination" "$url"
  fi
  printf '%s  %s\n' "$expected" "$destination" | sha256sum --check
}

install_cvc5_notices() {
  local solver_root="$1"
  if [[ ! -d "$solver_root/licenses" ]]; then
    printf '%s\n' 'The verified cvc5 release did not contain its bundled license notices.' >&2
    exit 1
  fi
  install -d "$cvc5_dir/release/licenses"
  cp -a -- "$solver_root/licenses/." "$cvc5_dir/release/licenses/"
  for license_file in "$solver_root"/*LICENSE* "$solver_root"/*COPYING*; do
    if [[ -f "$license_file" ]]; then
      install -m 0644 "$license_file" "$cvc5_dir/release/"
    fi
  done
  (
    cd "$cvc5_dir/release"
    find . -type f ! -name '.notices.sha256' ! -name '.notices.sha256.tmp' -print0 \
      | sort -z \
      | xargs -0 -r sha256sum > .notices.sha256.tmp
  )
  mv -f -- "$cvc5_dir/release/.notices.sha256.tmp" "$cvc5_dir/release/.notices.sha256"
}

cvc5_notices_are_complete() {
  [[ -f "$cvc5_dir/release/.notices.sha256" ]] \
    && (cd "$cvc5_dir/release" && sha256sum --check --status .notices.sha256)
}

if [[ ! -x "$lean_dir/bin/lake" ]]; then
  download_verified "$lean_archive" \
    "https://github.com/leanprover/lean4/releases/download/v4.37.1/lean-4.37.1-linux.tar.zst" \
    "$lean_sha"
  stage_dir="$(mktemp --directory "$tmp_root/lean.XXXXXXXX")"
  tar --extract --zstd --file "$lean_archive" --directory "$stage_dir" --strip-components=1
  "$stage_dir/bin/lean" --version | grep -F '4.37.1' >/dev/null
  if [[ -e "$lean_dir" ]]; then
    printf 'Refusing to replace the incomplete toolchain at %s\n' "$lean_dir" >&2
    exit 1
  fi
  mv -- "$stage_dir" "$lean_dir"
fi

"$lean_dir/bin/lean" --version | grep -F '4.37.1'
"$lean_dir/bin/lake" --version
for checker in leanchecker-paranoid lean4lean nanoda_bin con-leche con-ron; do
  if [[ ! -x "$lean_dir/bin/$checker" ]]; then
    printf 'Pinned Lean distribution is missing checker %s\n' "$checker" >&2
    exit 1
  fi
done

if [[ ! -x "$cvc5_dir/bin/cvc5" ]]; then
  download_verified "$cvc5_archive" \
    "https://github.com/cvc5/cvc5/releases/download/cvc5-1.5.0/cvc5-Linux-x86_64-static.zip" \
    "$cvc5_sha"
  stage_dir="$(mktemp --directory "$tmp_root/cvc5.XXXXXXXX")"
  unzip -q "$cvc5_archive" -d "$stage_dir"
  solver_bin="$(find "$stage_dir" -type f -name cvc5 -print -quit)"
  if [[ -z "$solver_bin" ]]; then
    printf '%s\n' 'The verified cvc5 release did not contain its executable.' >&2
    exit 1
  fi
  solver_root="$(dirname -- "$(dirname -- "$solver_bin")")"
  install -d "$cvc5_dir/bin" "$cvc5_dir/release"
  install -m 0755 "$solver_bin" "$cvc5_dir/bin/cvc5"
  install_cvc5_notices "$solver_root"
fi

if ! cvc5_notices_are_complete; then
  download_verified "$cvc5_archive" \
    "https://github.com/cvc5/cvc5/releases/download/cvc5-1.5.0/cvc5-Linux-x86_64-static.zip" \
    "$cvc5_sha"
  notice_stage="$(mktemp --directory "$tmp_root/cvc5-notices.XXXXXXXX")"
  unzip -q "$cvc5_archive" -d "$notice_stage"
  solver_bin="$(find "$notice_stage" -type f -name cvc5 -print -quit)"
  if [[ -z "$solver_bin" ]]; then
    printf '%s\n' 'The verified cvc5 release did not contain its executable.' >&2
    exit 1
  fi
  solver_root="$(dirname -- "$(dirname -- "$solver_bin")")"
  install_cvc5_notices "$solver_root"
fi

"$cvc5_dir/bin/cvc5" --version | grep -F '1.5.0'
printf '%s  %s\n' "$cvc5_binary_sha" "$cvc5_dir/bin/cvc5" | sha256sum --check
for utility in lean lake leanchecker-paranoid lean4lean nanoda_bin con-leche con-ron; do
  ln -sfn "$lean_dir/bin/$utility" "$bin_dir/$utility"
done
ln -sfn "$cvc5_dir/bin/cvc5" "$bin_dir/cvc5"

printf 'Installed Lean and Lake 4.37.1, five external checkers, and cvc5 1.5.0 in %s\n' "$data_root"
printf 'Add %s to PATH if it is not already present.\n' "$bin_dir"
