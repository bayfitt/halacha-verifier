# Verification toolchain

## Primary package checks

The Linux x86_64 package verifier uses:

- Rust 1.99.1 for the repository CLI;
- Lean 4.37.1 and Lake 5.0.0 for proof obligations;
- cvc5 1.5.0 for independent SAT/UNSAT checks;
- Bubblewrap for the sandbox used to run package-provided Lean text.

`scripts/install-checkers.sh` verifies the pinned Lean and cvc5 release archive digests before installing them. The verifier also checks the installed cvc5 binary against SHA-256 `f8ddc08a292b0d21ff0ec68371c742c14abe09df3a118ba913ec7e47459b602c`, so a replacement binary cannot pass by printing the expected version alone. `halacha-verifier doctor --json` checks the expected tool versions. The verification report records checker versions and binary digests. The Site feed builder runs `halacha-verifier verify --json` for every package it is about to include.

## Optimized release CLI

CI builds the `halacha-verifier` release profile and runs `scripts/test_release_cli.py` against the exact `target/release/halacha-verifier` executable. The smoke checks `doctor`, creates and replays the synthetic package, exports the same graph twice, validates its schema and package/report bindings, compares every graph byte, and checks the CLI's authority boundary. Reproduce it from the repository root after installing the pinned checkers and Python dependencies used by the Site review gate:

```sh
cargo +1.99.1 build --release --locked -p halacha-verifier
release_deps=$(mktemp -d)
trap 'rm -rf "$release_deps"' EXIT
python3 -m pip install --disable-pip-version-check --target "$release_deps" \
  attrs==25.3.0 \
  cryptography==51.0.1 \
  jsonschema-specifications==2023.12.1 \
  referencing==0.36.2 \
  rpds-py==0.21.0 \
  jsonschema==4.19.2
PYTHONPATH="$release_deps" python3 scripts/test_release_cli.py target/release/halacha-verifier
```

The release smoke uses the fictional `examples/library-gap` package. It verifies optimized CLI behavior and deterministic derived output; it is not evidence of a real halachic audit or a Rattle proof.

## Modal builds

Modal is an optional build host when a clean Rust build or extra compute is useful. Use the existing shared Volume v2 `snixos-build-vol`, mounted at `/vol`, with stable repository cache paths when Modal is selected for a task:

```text
CARGO_HOME=/vol/cargo/halacha-verifier
CARGO_TARGET_DIR=/vol/cargo/halacha-verifier/target
TMPDIR=/vol/cargo/halacha-verifier/tmp
```

Transfer the source into the container separately from these caches. Reload the volume before using another job's output and commit after cache writes. Do not run concurrent Cargo writers in the same cache path. Record the source tree and Cargo.lock SHA-256 values, `rustc -Vv`, `cargo -V`, image/OS, architecture, exact commands and artifact digests. See the user-scope `$modal-build-cache` skill for the full lifecycle and retention rules.

From the repository root, run the checked build and replay pipeline with:

```sh
modal run scripts/modal_verify.py
```

The `modal` CLI must already be installed and authenticated to the workspace that owns `snixos-build-vol`.

The script verifies that the transferred source tree and runner match their local SHA-256 values, then records the verifier, MM0, checker, test, feed, queue, Lean and package replay results, plus the actual installed Debian package versions, under the shared Volume's `cargo/halacha-verifier/artifacts/<source-hash>/<run-id>/` directory. Each invocation gets a fresh evidence directory and regenerates its archives; only Cargo and tool caches are reused. Its source-tree digest covers relative paths, file modes and contents, and refuses non-regular source files. It downloads the artifacts to the ignored local path `local/tmp/modal-artifacts/<source-hash>/<run-id>/` and checks every downloaded file against the returned digest and size. The Modal base image and Debian package repository are mutable; the run records their observed release and installed versions, but does not claim an immutable image snapshot. This local folder is generated output and is not part of the public source tree.

## Experimental MM0 second checker

The repository has a small MM0/MM1 fixture under `formal/mm0/` and emits claim-bound MM0/MM1 sources for a bounded positive-link fragment. The upstream is pinned to `digama0/mm0` commit `d2ba6e7d019bdd6134dd89b477becb7fc6e71e43`. MM1 authors each proof; `mm0-rs compile` emits MMB; the C `mm0-c` reference checker checks MMB against the generated MM0 specification. `scripts/install-mm0-experimental.sh` builds this separate toolchain and writes a local provenance record. Replay checks the binary hashes against that record. This project does not formally prove the correctness of `mm0-c`. Run `scripts/check_mm0_demo.sh` with those tools on `PATH` to check the standalone smoke fixture.

This is an experimental second proof path. The current MM0 specification describes itself as unstable, so Lean/cvc5 remain the package's primary checkers. MMC is for verified-program compilation; it is not a halachic argument prover, and the upstream compiler proof currently has an admitted axiom. MMC is not part of the package trust base.
