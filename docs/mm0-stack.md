# MM0, MM1 and MMC

Human Slop Audit uses a bounded formula language to state argument steps. Lean checks proof obligations generated from that formula tree, while cvc5 independently checks satisfiability and countermodels. Metamath Zero adds another proof format and an external reference checker for selected positive entailments.

## Roles

| Component | Role in this project |
| --- | --- |
| `.mm0` | Declares the exact symbols, axiom schemas and theorem statement that the proof checker accepts. The spec is part of the trust boundary. |
| `.mm1` | Readable proof-authoring and tactic language. It is compiled by the untrusted `mm0-rs` frontend. |
| `.mmb` | Binary proof artifact emitted from MM1. This is the artifact checked by the MM0 reference checker. |
| `mm0-c` | Small C reference checker that checks MMB against the supplied MM0 spec. This repository does not formally prove the C checker's correctness. |
| MMC | A language/compiler for verified programs. It is not the current argument prover and is not required for a halachic claim proof. |

The fixture under `formal/mm0/` remains a toolchain smoke test. In addition, `halacha-verifier package` generates `.mm0` and `.mm1` source attachments for each eligible claim link. Eligibility is deliberately narrow: the target must be one of the ordered input formulas, or a conjunction tree assembled from those formulas. The generated spec gives one axiom to each exact input formula and declares a sound conjunction-introduction rule. Its header binds the source to the exact claim JSON digest and an ordered link/formula digest.

On replay, the verifier regenerates both attachment files and requires byte-for-byte equality before invoking the tools. It compiles MM1 to temporary MMB with `mm0-rs`, then checks MMB against the generated MM0 spec with `mm0-c` inside Bubblewrap. The installer writes a local provenance record containing the upstream commit, Cargo.lock digest, compiler versions and binary hashes; replay rejects a binary that differs from that record. The archive carries the readable `.mm0` and `.mm1` files; the report records the temporary MMB digest, link binding, provenance-record digest and checker binary hashes. This local manifest is not a signature. The Site gate checks that its MM0 result count matches the archive's exact attachment pairs.

This is supplementary coverage for positive entailments in that fragment. It does not prove a logical gap, contradiction or inconsistency; those results stay with Lean and cvc5. A passing MM0 check establishes only that the encoded inputs entail the encoded target under the displayed conjunction rule. It does not validate quotations, translation, attribution, the material-claim inventory or historical claims about Chazal.

## Reproduce the fixture

Install Rust 1.99.1, Git and a C compiler, then build `mm0-rs` and `mm0-c` from the pinned upstream commit. The installer needs network access to fetch the pinned source and Cargo dependencies.

```sh
rustup toolchain install 1.99.1 --profile minimal
./scripts/install-mm0-experimental.sh
mm0_bin_dir="${XDG_DATA_HOME:-$HOME/.local/share}/halacha-verifier/mm0/toolchain-d2ba6e7d019bdd6134dd89b477becb7fc6e71e43/bin"
PATH="$mm0_bin_dir:$PATH"
scripts/check_mm0_demo.sh
```

The script compiles `formal/mm0/identity.mm1` to MMB and immediately invokes `mm0-c` with `formal/mm0/identity.mm0`. A successful exit proves that the encoded identity theorem follows from the displayed K/S and modus ponens axioms under that checker. It does not establish that those axioms faithfully model a source text.

## Trust limits

MM1 is the readable proof-authoring language. The `mm0-rs` frontend compiles MM1 to MMB; it is not the final proof checker. The external `mm0-c` reference checker checks the proof against the `.mm0` specification. This project trusts the checker implementation and its build; it does not prove the C checker's correctness. Pin the MM0 source commit and preserve the `.mm0` specification with every proof. The upstream spec warns that it has not stabilized. MMC can later help verify code in the proof-generation pipeline, but its current compiler proof has an admitted axiom; it cannot currently strengthen the theorem-checking claim.
