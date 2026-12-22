# MM0, MM1 and MMC

Human Slop Audit uses a bounded formula language to state argument steps. Lean checks proof obligations generated from that formula tree, while cvc5 independently checks satisfiability and countermodels. Metamath Zero can add another proof format and a small independent kernel for selected positive entailments.

## Roles

| Component | Role in this project |
| --- | --- |
| `.mm0` | Declares the exact symbols, axiom schemas and theorem statement that the proof checker accepts. The spec is part of the trust boundary. |
| `.mm1` | Readable proof-authoring and tactic language. It is compiled by the untrusted `mm0-rs` frontend. |
| `.mmb` | Binary proof artifact emitted from MM1. This is the artifact rechecked by the MM0 kernel. |
| `mm0-c` | Small C reference checker that checks MMB against the supplied MM0 spec. |
| MMC | A language/compiler for verified programs. It is not the current argument prover and is not required for a halachic claim proof. |

The fixture under `formal/mm0/` proves the generic identity theorem from the K and S schemas plus modus ponens. Its MM1 helper is adapted from upstream `examples/demo.mm1` at the pinned commit. It is a real MM1 proof that the C kernel checks, but it is not an audit finding. A future claim exporter can generate one theorem per eligible argument link and attach the `.mm0`, `.mm1` and `.mmb` files plus checker provenance. Until an exporter is implemented and its translated theorem is tied to the exact claim formula, do not describe the fixture as a second proof of every claim.

## Reproduce the fixture

Use `mm0-rs` and `mm0-c` built from the pinned upstream commit:

```sh
scripts/check_mm0_demo.sh
```

The script compiles `formal/mm0/identity.mm1` to MMB and immediately invokes `mm0-c` with `formal/mm0/identity.mm0`. A successful exit proves that the encoded identity theorem follows from the displayed K/S and modus ponens axioms under that checker. It does not establish that those axioms faithfully model a source text.

## Trust limits

MM1 and `mm0-rs` are proof-authoring tools, not trusted proof checkers. The independent kernel check is the important step. Pin the MM0 source commit and preserve the `.mm0` specification with every proof. The upstream spec warns that it has not stabilized. MMC can later help verify code in the proof-generation pipeline, but its current compiler proof has an admitted axiom; it cannot currently strengthen the theorem-checking claim.
