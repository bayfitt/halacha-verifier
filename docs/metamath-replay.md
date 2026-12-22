# MM0 stack replay notes

This note describes the repository's current Metamath Zero supplement and gives commands an independent reader can run. It does not make MM0 the primary checker: Lean and cvc5 remain primary, and the MM0 path covers only a narrow set of positive links.

## What the names mean

| Name | Meaning here |
| --- | --- |
| MM0 (`.mm0`) | A readable specification: sorts, term constructors, axioms, and theorem statements. It contains no proof. Read the specification to see exactly what is being claimed. |
| MM1 (`.mm1`) | The proof-authoring language, with proof syntax and tactics. The `mm0-rs` frontend compiles it; that frontend is not the checker trusted to accept the theorem. |
| MMB (`.mmb`) | The binary proof artifact emitted by `mm0-rs` and checked by `mm0-c` against the `.mm0` specification. |
| `mm0-c` | The upstream C reference verifier. A successful check means that this proof follows from the statements and axioms in the supplied specification, assuming the checker and build are correct. |
| MMC | Metamath C, a separate systems-programming language/compiler intended to produce verified machine-code programs. It is not this repository's halachic argument checker and is not run for audit packages. |

The upstream project says the MM0 specification is not yet stable. This repository therefore pins a specific upstream commit instead of following a moving branch. Upstream also describes the MMC compiler correctness proof at that commit as in progress and still containing a `sorry` axiom. Neither the unfinished MMC proof nor MMC itself belongs in this project's proof trust path. See the pinned upstream [MM0 specification](https://github.com/digama0/mm0/blob/d2ba6e7d019bdd6134dd89b477becb7fc6e71e43/mm0.md), [project README](https://github.com/digama0/mm0/blob/d2ba6e7d019bdd6134dd89b477becb7fc6e71e43/README.md), and [Metamath C specification](https://github.com/digama0/mm0/blob/d2ba6e7d019bdd6134dd89b477becb7fc6e71e43/mm0-rs/mmc.md).

## Install and replay the smoke fixture

Run these commands from the repository root. The installer fetches the pinned MM0 source, builds `mm0-rs` and `mm0-c`, and records local build provenance. It requires Rust 1.99.1, a C compiler, and network access for the pinned checkout and Cargo dependencies.

```sh
rustup toolchain install 1.99.1 --profile minimal
./scripts/install-mm0-experimental.sh

mm0_bin_dir="${XDG_DATA_HOME:-$HOME/.local/share}/halacha-verifier/mm0/toolchain-d2ba6e7d019bdd6134dd89b477becb7fc6e71e43/bin"
PATH="$mm0_bin_dir:$PATH" ./scripts/check_mm0_demo.sh
```

The last command compiles `formal/mm0/identity.mm1` to a temporary MMB file and checks that file with `mm0-c` against `formal/mm0/identity.mm0`. It is a toolchain smoke test only. It is not a replay of a halachic audit package.

## Replay the synthetic package end to end

The checked-in CI workflow uses this sequence after installing the pinned toolchain. Full package verification also requires Bubblewrap, Lean 4.37.1, Lake 5.0.0, and cvc5 1.5.0; the MM0 installer alone does not install these tools. On Linux x86_64, install the required system packages and pinned primary checkers before replay:

```sh
sudo apt-get install build-essential bubblewrap curl git python3 tar unzip zstd
./scripts/install-checkers.sh
export PATH="$HOME/.local/bin:$PATH"
rustup toolchain install 1.99.1 --profile minimal
./scripts/install-mm0-experimental.sh
mm0_bin_dir="${XDG_DATA_HOME:-$HOME/.local/share}/halacha-verifier/mm0/toolchain-d2ba6e7d019bdd6134dd89b477becb7fc6e71e43/bin"
export PATH="$mm0_bin_dir:$PATH"
```

`bubblewrap` needs permission to create its sandbox namespace. On Ubuntu releases that restrict unprivileged user namespaces with AppArmor, use the [CI Bubblewrap profile setup](../.github/workflows/ci.yml) before running the package replay.

It packages and replays the synthetic library example; it does not constitute an audit of a real publication.

```sh
mm0_bin_dir="${XDG_DATA_HOME:-$HOME/.local/share}/halacha-verifier/mm0/toolchain-d2ba6e7d019bdd6134dd89b477becb7fc6e71e43/bin"
export PATH="$mm0_bin_dir:$PATH"

cargo +1.99.1 run --locked -- package examples/library-gap \
  --output target/library-gap-verified.zip --json
cargo +1.99.1 run --locked -- verify \
  target/library-gap-verified.zip --json
```

For an existing package, run the second command with the downloaded package path. If that package declares MM0 attachments, `verify` requires the pinned `mm0-rs` and `mm0-c` binaries and checks each attachment. The package replay regenerates the `.mm0` and `.mm1` files from the claim and link data, requires byte-for-byte equality with the attached files, compiles MM1 to a temporary MMB, and checks MMB against the generated MM0 specification inside Bubblewrap. The report records the claim/link binding, temporary MMB digest, upstream commit, local provenance-record digest, and tool hashes. See the implementation in [`src/mm0.rs`](../src/mm0.rs) and the package contract in [`audit-package.md`](audit-package.md).

The repository carries the readable `.mm0` and `.mm1` sources; replay creates MMB temporarily. The installer provenance record is local build evidence, not a signed attestation. An independent agent that needs stronger tool provenance should build from the pinned upstream source itself and record its toolchain and binary hashes. A hash match detects a change relative to the recorded values; it does not prove who built or approved those binaries.

## What this result covers

The package generator emits MM0 attachments only for eligible `supported` or `conditional` links whose target is exactly one input formula or a conjunction tree of the ordered input formulas. It declares each exact input as an axiom and uses the specified conjunction-introduction rule. The checker therefore establishes a narrow formal fact about those encoded inputs and target.

This attachment path does not check arbitrary propositional entailments, countermodels, gaps, contradictions, or inconsistent premises. Lean and cvc5 handle the repository's broader encoded classifications. No MM0, Lean, or cvc5 result establishes that a Hebrew or Aramaic passage was translated or formalized correctly, that the source citation is authentic, that the claim inventory is complete, or that the conclusion is a practical halachic ruling. A successful check is conditional on the supplied specification and its assumptions; a reader must inspect them.

At the time this note was written, `mm0-rs` and `mm0-c` were not available on the current shell's `PATH`, so these local replay commands were not executed in this environment. The CI workflow contains installation and replay steps; use the status of the specific workflow run to confirm that a given commit passed.
