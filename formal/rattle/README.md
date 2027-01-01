# Rattle library-gap proof

This is a small contract example for the synthetic `examples/library-gap` case. The Rattle record fields are manually mapped to factual atom 0 (Monday) and atom 1 (Tuesday). `monday_only` is specified to return Monday true and Tuesday false; `both_days` is specified to return both true. The AnTT source imports the generated needs types and supplies all four return-clause answers. It also carries a separate local model witness for the Monday-premise/Tues-target underdetermination statement. The current source does not prove a typed equality between those local model valuations and the Rattle function-call results.

## Runner inputs

`formal/rattle/verify.sh` requires two environment variables:

- `RATTLE_ROOT`: the absolute path to the canonical Open Rattle module root, containing `bazel/BUILD.bazel`, `logic/`, and `antt/`.
- `RATTLE_LOGIC_HASHES`: the absolute, exact logical path `$RATTLE_ROOT/bazel-bin/bazel/linux_logic.hashes`. Bazel may make `bazel-bin` a symlink into its output tree, so the resolved target does not have to sit physically inside the source checkout.

There is no empty-list or guessed-path fallback. Before starting Rattle, the script validates that the manifest is the expected logical file under `RATTLE_ROOT`, has the exact 42 library names in the `linux_logic` order from `rattle/bazel/BUILD.bazel`, and that every row's files and hash match its mapped source root. It copies the manifest and every listed `.antt` source file into the run's private temporary directory, verifies each copied root against the manifest, and passes those 42 snapshot roots to every stage in manifest order. Every mapped source root and individual `.antt` symlink must resolve inside the containing Rattle workspace (`RATTLE_ROOT/..`); the runner copies allowed target bytes into regular snapshot files. Symlinked directories within a source root, non-module symlinks, and links escaping that checkout fail closed. It also copies the reviewed `library_gap.rt` and `Lib.antt` bytes into the run directory, checks their exact SHA-256 pins, and passes those copies to the contracts and theorem stages. A source or manifest change after snapshot verification cannot change the bytes Rattle receives. The snapshot is not an atomic view of the original checkout: if its bytes do not match the manifest or source pins, the run fails before Rattle starts. Read-only permissions reduce accidental changes but do not seal the files against another process with the same UID. The six AnTT logic roots (`std`, `native`, `collections`, `seplogic`, `reals`, and `text`) are under `RATTLE_ROOT/antt`; their `lib` and `port` directories resolve to the sibling AnTT source checkout. `RattleCallTable` is generated in `@call_table`. The runner resolves `RATTLE_ROOT/bazel-rattle` to the Bazel workspace and searches for generated call-table candidates without assuming Bazel's canonical repository name. It allows repository targets under that workspace's external root and, when Bazel maps them there, the canonical output-base external root. Each candidate and its `src` must stay inside one of those roots, and exactly one candidate must match the generated BUILD marker, `project.json`, source files, and manifest hash.

The reproducible synthetic runner regression is `python3 -m unittest discover -s scripts -p 'test_rattle_runner.py' -v`. It checks all 42 root snapshots, mutation of the live manifest/roots and HSA proof inputs between stages, rejection of wrong `.rt` and `.antt` pins, rejection of escaping file, mapped-root, external-tree, and generated call-table repository symlinks, stale root hashes, and reordered manifests before Rattle runs, tracked input-provenance mode, and fail-closed behavior when a Rattle stage exits unsuccessfully or exits successfully without producing its required artifact. It uses a fake Rattle executable to test runner plumbing; it is not Rattle compiler or proof evidence. The repository CI's existing Python test discovery includes this regression.

The manifest is the output group of the Rattle `//bazel:linux_logic` target. The runner requires Python 3 for manifest validation. The Rattle stages run with tracked inputs: each stage records checksums for the snapshot source files, options, and dependency interfaces, and later stages verify those records. A future setup job can produce the manifest and materialize the required generated external roots from the matching Rattle checkout with:

```sh
(cd "$RATTLE_ROOT" && bazel build --output_groups=hashes //bazel:linux_logic)
```

That preparation command was run for the pinned Rattle logic source commit `f9cd6f89d1423695806cc7320c71807d98fb471c`. The manifest exists at `$RATTLE_ROOT/bazel-bin/bazel/linux_logic.hashes` with 42 roots and SHA-256 `c233688dd1e65066cdc422a5fcb061338556c07df7b0d6111654b7adceb89e01`. The generated `@call_table` repository also exists and contains 27 `.antt` files.

The existing compiler used for this integration came from OpenRattle GitHub Actions run `51970960035`, whose workflow head is the f9cd logic source commit above. The compiler job's recorded source input was Rattle commit `6c8b12cadce3a7832ff24d2c8fde96c3cba342ab`; it restored bootstrap compiler cache key `compiler-Linux-d09ff40a4d610141e4b274219423dd2e7d169ad4fec5eb01447ea1bd13539956`, ran compiler stages 0–5, and uploaded the `compiler` artifact. The artifact archive SHA-256 is `57889ec55583e340f7d88878f917c48a6da8d028ab34e2b36894de1c9e7daf99`. The extracted 112,852,064-byte x86-64 executable SHA-256 is `1bb0df99196b8097108c8aef5fb6a3d83ae45270cb336a9be9ff5105d8d2e1f7`, with ELF BuildID `bb0ef37d9b7ee63fb39706b7deb121775bd13a13`. These workflow details come from public run logs and artifact hashes; no signed source-build attestation was supplied. No local compiler rebuild was performed.

The exact `formal/rattle/verify.sh` completed `logic`, `contracts`, `theorem`, `typing`, and `verdict` with that compiler against the 42-root f9cd manifest. It printed `RATTLE_RESULT=PASS`, `RATTLE_LOGIC_ROOT_COUNT=42`, and manifest SHA-256 `c233688dd1e65066cdc422a5fcb061338556c07df7b0d6111654b7adceb89e01`. The generated call-table source and the HSA-specific contract declarations were materialized and checked in that run. It establishes a pass for those pinned synthetic inputs; it does not establish the semantic bridge or a halachic ruling.

The pinned x86-64 compiler artifact is also installed unchanged at `/usr/local/bin/rattle` in an Ubuntu 24.04 WSL distribution. Its installed SHA-256 matches the pin above, and `rattle --print target-list` succeeds. Use `wsl -d Ubuntu-24.04` to select that distribution and `RATTLE_BIN=/usr/local/bin/rattle` when running the HSA verifier there. The older Debian WSL distribution remains stopped, and its previous copy has not been reverified. No compiler rebuild was performed for this installation.

The full five-stage HSA verifier was subsequently run inside Ubuntu 24.04 WSL with that existing compiler. The run used HSA source snapshot `b1a455e31c5092f92d56fcda1f886fcd5c0d0ae6`, the OpenRattle module source at `f9cd6f89d1423695806cc7320c71807d98fb471c`, and the already-generated 42-root manifest and call-table files copied from the prepared Debian checkout. The inputs were staged in a private WSL directory; no Rattle compiler or Bazel rebuild ran on Doran. The verifier exited successfully with `RATTLE_RESULT=PASS`, `RATTLE_LOGIC_ROOT_COUNT=42`, manifest SHA-256 `c233688dd1e65066cdc422a5fcb061338556c07df7b0d6111654b7adceb89e01`, and verdict SHA-256 `32654182a78a1fad42397a03de26eaa8b812fe8e6c3dc822851b702dd84e5c9d`. This is a repeat of the synthetic pipeline in WSL, not a production-authoritative proof or a halachic ruling.

The earlier x86-64 package from Rattle commit `a43b4aa87c1c0a1c4d4ce4b2f973978d974b2659` has binary SHA-256 `ec0d8a5a0a4ba8eb1da94ea90e641053d281af7064f38287f4d500dc3ace12ac` and transfer archive SHA-256 `5472708063d835ac8305c43268481ccab7f35bc78e77a7c4d474f02bf6dfdb63`. It remains at `$HOME/.local/share/open-rattle/compiler-3015191988/package`; `$HOME/.local/bin/rattle-a43` points to it. The current HSA runner rejects it at binary preflight because it is not the pinned executable.

The earlier f9cd `build/rattle-seed` is 112,156,832 bytes with SHA-256 `89e264cfa0d179ed95ee15bfb53bc57568316dff9ce1b6c25fd4c29a893498ef`. It remains at `$HOME/.local/share/open-rattle/compiler-f9cd6f89/build/rattle-seed` and is no longer the HSA compiler pin. A previous run with that seed passed input preflight but failed with `this compiler was built with another logic; std differs`.

## Run

After the matching manifest exists, run the full checked pipeline with:

```sh
RATTLE_ROOT=/absolute/path/to/open-rattle/rattle \
RATTLE_LOGIC_HASHES=/absolute/path/to/open-rattle/rattle/bazel-bin/bazel/linux_logic.hashes \
RATTLE_BIN=/absolute/path/to/pinned/rattle \
formal/rattle/verify.sh
```

`RATTLE_BIN` defaults to `rattle`, resolved through `PATH`. Before creating a run directory or invoking any Rattle stage, the shell runner checks that the selected executable's SHA-256 matches the same exact byte pin used by the receipt adapter and JSON schema. It also requires at least 512 MiB free under `${TMPDIR:-/tmp}` so a full temporary filesystem fails before the large logic output is written. The runner removes its private scratch tree on success or failure; set `RATTLE_KEEP_OUTPUT=1` only when the stage artifacts need inspection. The receipt adapter opts into retention until it verifies the verdict artifact and its SHA-256, then removes the outer private run directory. These checks identify the reviewed local bytes and bind the checked verdict; they do not establish signed compiler provenance or source reproducibility. The script prints `RATTLE_RESULT=PASS` only after `logic`, `contracts`, `theorem`, `typing`, and `verdict` all exit successfully and each stage's required nonempty regular output exists (`logic/libraries` for the logic stage). Missing or malformed root/hash inputs, an unpinned executable, insufficient temporary space, and missing stage outputs fail closed.

## Create a detached CLI receipt

From the evaluation workspace root, create the synthetic fixture package and ask the CLI to run the pinned pipeline:

```sh
cargo +stable run --locked -p halacha-verifier -- package examples/library-gap --output /tmp/library-gap.zip

export RATTLE_ROOT=/absolute/path/to/open-rattle/rattle
export RATTLE_LOGIC_HASHES="$RATTLE_ROOT/bazel-bin/bazel/linux_logic.hashes"
# Optional; defaults to `rattle` resolved through `PATH`.
export RATTLE_BIN=/absolute/path/to/pinned/rattle

cargo +stable run --locked -p halacha-verifier -- rattle-check /tmp/library-gap.zip \
  --output /tmp/library-gap-rattle-receipt.json
```

`rattle-check` requires an existing regular ZIP accepted by the v6 package validator and the exact synthetic Monday-to-Tuesday edge. The output path must not already exist. The receipt is detached from the normal package and verification results and reports `checker_passed_for_research_only`; it records only a synthetic, explicitly human-mapped encoding and is non-authoritative. It does not establish that any source reading or translation is correct, or support a halakhic conclusion. The Rattle checkout, generated 42-root manifest, and toolchain must match the reviewed pins above; missing or mismatched artifacts make the command fail closed.

To check a saved receipt against the exact ZIP and the pinned synthetic edge:

```sh
cargo +stable run --locked -p halacha-verifier -- \
  rattle-receipt-audit /tmp/library-gap.zip /tmp/library-gap-rattle-receipt.json
```

This command checks strict receipt structure, fixed pins, the receipt's self-consistent source inventory, and the exact ZIP digest and claim edge. It reports structural consistency only. It cannot authenticate that Rattle ran because the receipt is unsigned and the stdout, stderr, and verdict bytes are not retained.

The receipt producer also pins the local Debian system binaries `/usr/bin/bwrap` and `/usr/bin/git` by exact SHA-256 and never resolves either through `PATH`. Those pins are specific to the reviewed host package builds; other hosts fail closed until their binaries are separately reviewed and pinned. The hashes identify local bytes and are not signed distribution-package attestations.

`schema/rattle-receipt-v1.schema.json` describes the JSON shape and pinned identifiers. Schema validity alone is not evidence that Rattle ran. The structural audit command does not authenticate execution, and the normal `verify`, `package`, graph, and Site gates do not consume detached receipts.

## Limits

The successful full pipeline checks the two synthetic function contracts and the AnTT theorem, while the local model witness remains separate: the current theorem does not connect the witness valuations to Rattle function results with a typed equality. This demo does not parse or authenticate the JSON claim, prove that the atom mapping or formula translation is faithful, verify a source text's factual or linguistic meaning, or establish any halachic conclusion. Those mappings and the premise/target correspondence are assumptions supplied by this demo. The run is not a signed build attestation, a production-authoritative verification, or a halachic ruling.

## Typed bridge design from source review

The pinned Rattle source exposes a plausible path for a typed bridge, but this example does not implement or compile it yet. A generated `Rattle.<case>.crate.src.<function>` is a `Function` over quoted MIR, and `Function.result` is a MIR `Ty`; it is not a concrete runtime `Value`. The generated `needs.*-returns-goal` is proof evidence about implementation under a contract, not a returned value that can be projected into the local `Model`.

Rattle's contract layer links a function to a concrete result signature with `HasSignature`; its `Callable` and `Written` definitions express `Ensures` over `result.Value`. The pinned scalar proof example in `tests/programs/operations/proofs/Lib.antt` uses `implementing` and `Written.plain_result` to provide an explicit typed result. A future HSA bridge should follow that pattern: use the generated function and contract types, choose a contract-constrained Rattle `Value`, then prove that the reviewed atom-to-field mapping and formula evaluation agree with that same value. This would connect the contract result to the HSA witness instead of placing two unrelated proof records in one bundle.

The pinned final compiler builds against this manifest, and the full pipeline materializes and checks the generated contract declarations and AnTT theorem. The typed bridge is still absent: the theorem does not identify a contract-constrained Rattle return value with the local `Model` valuation, so changing the local witness is not currently tied to the Rattle function result. The next proof step is to construct a contract-constrained `Value` from the generated function/signature and prove the reviewed atom-to-field mapping and formula evaluation against that same value, then add mutation regressions for changes to the package mapping or Rattle contract. Until that bridge is compiled and tested, no typed semantic connection is claimed.
