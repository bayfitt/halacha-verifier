# Verification toolchain

## Primary package checks

The Linux x86_64 package verifier uses:

- Rust 1.99.1 for the repository CLI;
- Lean 4.37.1 and Lake 5.0.0 for proof obligations;
- cvc5 1.5.0 for independent SAT/UNSAT checks;
- Bubblewrap for the sandbox used to run package-provided Lean text.

`scripts/install-checkers.sh` verifies the pinned Lean and cvc5 release archive digests before installing them. `halacha-verifier doctor --json` checks the expected tool versions. The verification report records checker versions and binary digests. The Site feed builder runs `halacha-verifier verify --json` for every package it is about to include.

## Modal builds

Modal is the default build host when a clean Rust build or extra compute is useful. Use the existing shared Volume v2 `snixos-build-vol`, mounted at `/vol`, with stable repository cache paths:

```text
CARGO_HOME=/vol/cargo/halacha-verifier
CARGO_TARGET_DIR=/vol/cargo/halacha-verifier/target
TMPDIR=/vol/cargo/halacha-verifier/tmp
```

Transfer the source into the container separately from these caches. Reload the volume before using another job's output and commit after cache writes. Do not run concurrent Cargo writers in the same cache path. Record the source tree and Cargo.lock SHA-256 values, `rustc -Vv`, `cargo -V`, image/OS, architecture, exact commands and artifact digests. See the user-scope `$modal-build-cache` skill for the full lifecycle and retention rules.

## Experimental MM0 second checker

The repository has a small MM0/MM1 fixture under `formal/mm0/`. Its upstream is pinned to `digama0/mm0` commit `d2ba6e7d019bdd6134dd89b477becb7fc6e71e43`. MM1 authors the proof; `mm0-rs compile` emits MMB; the C `mm0-c` kernel rechecks MMB against the MM0 specification. Run `scripts/check_mm0_demo.sh` with those tools on `PATH`.

This is an experimental second proof path. The current MM0 specification describes itself as unstable, so Lean/cvc5 remain the package's primary checkers. MMC is for verified-program compilation; it is not a halachic argument prover, and the upstream compiler proof currently has an admitted axiom. MMC is not part of the package trust base.
