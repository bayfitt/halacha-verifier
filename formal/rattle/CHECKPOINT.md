# Rattle integration checkpoint — 2027-01-01

## Scope and trust boundary

- This remains a detached synthetic research demonstration. It is not a production analyzer, authoritative HSA verdict, or halachic ruling.
- The typed bridge is incomplete: the local underdetermination witness is not tied by a typed equality to Rattle's generated function results. A successful compiler run does not establish source correctness, Hebrew/Aramaic readings, authorship, or halachic truth.

## Pinned implementation

- `formal/rattle/verify.sh` resolves `RATTLE_BIN` from an explicit path or `PATH`, verifies the selected executable's SHA-256 before any Rattle stage, snapshots all logic and HSA source inputs, then runs `logic`, `contracts`, `theorem`, `typing`, and `verdict` fail-closed.
- Reviewed Rattle logic source commit: `f9cd6f89d1423695806cc7320c71807d98fb471c`.
- Pinned final compiler SHA-256: `1bb0df99196b8097108c8aef5fb6a3d83ae45270cb336a9be9ff5105d8d2e1f7`. The same value is in the shell runner, Rust receipt adapter, and JSON schema.
- OpenRattle GitHub Actions run `51970960035` has workflow head `f9cd6f89d1423695806cc7320c71807d98fb471c`. Its compiler job recorded source input commit `6c8b12cadce3a7832ff24d2c8fde96c3cba342ab`, restored bootstrap cache key `compiler-Linux-d09ff40a4d610141e4b274219423dd2e7d169ad4fec5eb01447ea1bd13539956`, ran compiler stages 0–5, and uploaded artifact `compiler`.
- The recorded Actions archive SHA-256 is `57889ec55583e340f7d88878f917c48a6da8d028ab34e2b36894de1c9e7daf99`. The extracted executable is 112,852,064 bytes and has ELF BuildID `bb0ef37d9b7ee63fb39706b7deb121775bd13a13`. Provenance is based on public workflow logs and artifact hashes; no signed source-build attestation was supplied. No local compiler rebuild was performed.
- Rattle logic manifest SHA-256: `c233688dd1e65066cdc422a5fcb061338556c07df7b0d6111654b7adceb89e01`, with 42 roots. The generated `@call_table` repository contains 27 `.antt` files.
- HSA input pins: `library_gap.rt` SHA-256 `f1a5d83ebcb94e8769f5544c777a627b71262dd942d973d9050084fe43c6a40c`; `Lib.antt` SHA-256 `6fe899b13bd4be3082d8b4993a50e3540209de69e4124163ca02b0799254f6d7`.
- Reviewed runner SHA-256: `bfc7e7e6d15ee17ec911601e86c6915bc6d85c9bf3152013811bf494434c0ca9`, synchronized across the Rust adapter and schema. The runner now checks for a 512 MiB temporary-space reserve, removes its scratch tree by default, and can retain artifacts when the receipt adapter explicitly sets `RATTLE_KEEP_OUTPUT=1`.

## WSL installation

- The pinned compiler artifact is installed unchanged in an x86-64 Ubuntu 24.04 WSL distribution at `/usr/local/bin/rattle`. Its installed SHA-256 matches the pin above, and `rattle --print target-list` exited successfully with `x86_64-linux`, `x86_64-windows`, and `wasm32-unknown-unknown`. No compiler rebuild was performed.
- Select that distribution explicitly with `wsl -d Ubuntu-24.04`; the Windows default WSL distribution was not changed.
- The complete five-stage HSA verifier also ran successfully in this WSL distribution, using HSA source snapshot `b1a455e31c5092f92d56fcda1f886fcd5c0d0ae6`, OpenRattle source commit `f9cd6f89d1423695806cc7320c71807d98fb471c`, and the copied, already-generated 42-root manifest and call table. It printed `RATTLE_RESULT=PASS`, root count 42, manifest SHA-256 `c233688dd1e65066cdc422a5fcb061338556c07df7b0d6111654b7adceb89e01`, and verdict SHA-256 `32654182a78a1fad42397a03de26eaa8b812fe8e6c3dc822851b702dd84e5c9d`. Inputs were staged in a private WSL directory; neither Rattle nor Bazel was rebuilt on Doran.
- The earlier Debian WSL distribution remains stopped, and its older copy has not been reverified. No recovery or restart was attempted.

## Verification evidence

- The updated shell runner completed the full pipeline with the pinned final compiler and matching manifest, printing `RATTLE_RESULT=PASS`, `RATTLE_LOGIC_ROOT_COUNT=42`, manifest SHA-256 `c233688dd1e65066cdc422a5fcb061338556c07df7b0d6111654b7adceb89e01`, and verdict SHA-256 `32654182a78a1fad42397a03de26eaa8b812fe8e6c3dc822851b702dd84e5c9d`. A 100%-used system `/tmp` first produced a no-space stage error; rerunning with `TMPDIR` on the mounted Netac filesystem passed and confirmed zero leftover Rattle scratch directories.
- `python3 -m unittest discover -s scripts -p test_rattle_runner.py -v`: 19 tests passed, including insufficient-space rejection, default cleanup, and explicit output retention.
- `bash -n formal/rattle/verify.sh`, Rust formatting, JSON parsing of `schema/rattle-receipt-v1.schema.json`, and `git diff --check` passed.
- The first local `test_rattle_receipt_audit.py` attempt used a stale pre-change `target/release/halacha-verifier` and rejected the new runner pin. CI on the prior head then found that the Python synthetic receipt fixture omitted the required `--setenv RATTLE_KEEP_OUTPUT 1` sandbox argument. The fixture was corrected in commit `7b5e9789c2215c9fe1c48f2ba81fe4234d78a298`.
- Before this compiler promotion, the f9cd seed failed with `std differs`; the separate a43 package is rejected by binary preflight. Those earlier results do not apply to the final compiler artifact.
- The runner/receipt changes at code head `7b5e9789c2215c9fe1c48f2ba81fe4234d78a298` passed both exact-head Verifier CI runs: push run `53122540658` and pull-request run `53122543676`. A signed docs-only follow-up records the verified Ubuntu WSL installation; it does not change verifier code.

## Remaining work

- Preserve the synthetic-only, non-authoritative boundary. Do not describe this as a halachic proof or production approval.
- Complete the typed bridge between Rattle function results and the local HSA model witness before claiming the two pieces form one proof. The current full pass checks the generated return contracts and the local model witness independently; it does not execute the generated program or identify those outputs with the witness.
- Continue the separate HSA source-provenance, rights, evaluation, approved-analyzer, and release gates. The full Rattle pipeline pass does not close those product gates.
