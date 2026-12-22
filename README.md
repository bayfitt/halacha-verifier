# Human Slop Audit

Human Slop Audit publishes blunt, plain-language English and Hebrew reviews of serious new halachic writing. Eligible work includes a newly published book, a complete siman or teshuvah, a self-contained chapter, a substantial standalone responsum, or a researched essay by a named author or institution. A large book is queued one complete unit at a time; one chapter does not stand for the whole book.

Read the [live bilingual digest](https://human-slop-audit.benfitty12.chatgpt.site). It has no real audit entries yet; published findings must first carry a checked automated source-analysis trace and replayable formal results.

The companion `halacha-verifier` project makes each published argument chain downloadable and replayable. It identifies the earliest formally unsupported or conflicting step in the chain that the audit actually encoded. It does not establish a historical break from Chazal unless the source references, reading and translation supporting that chain have also been checked.

## What the checker proves

The first release uses classical propositional formulas. Lean checks a proof of each encoded link. cvc5 checks the matching formula and, for a logical gap, returns a model that the Rust verifier evaluates again. The toolchain is Lean 4.37.1, Lake 5.0.0 and cvc5 1.5.0, with Bubblewrap sandboxing.

The repository also includes an experimental Metamath Zero fixture. MM1 writes the proof, MM0 states its logic and theorem, and `mm0-c` rechecks the compiled proof. It currently demonstrates one identity theorem and is not yet generated for every audit claim. See [the MM0 stack notes](docs/mm0-stack.md).

This verifies relations among the propositions in the package. Each premise also has an automated source-mapping record with an excerpt, locator, fingerprint and plain-language rationale. The package gate checks that the record is complete, pinned and unchanged; it does not prove that a Hebrew or Aramaic reading is faithful to the cited edition. It also does not implement a complete deontic logic, choose a halachic priority rule or issue a practical ruling. The modality tags keep facts, obligations, permissions and related claims distinct; they do not supply those rules. The current challenge configuration permits only `propext`, `Classical.choice` and `Quot.sound`; the paranoid comparator checks transitive axioms against that list.

Every material claim in a published item must have a checked formal result. Every premise/source pair must also have a pinned automated mapping assessment and bilingual reason. Missing, unsupported, conflicting or ambiguous mappings block publication. The package checker recomputes the analysis input and output hashes, but does not authenticate the analyzer or prove the reading is correct. See the [verification model](docs/verification-model.md) for the exact meanings of the formal results and the [release review](docs/release-review.md) for the publication gates.

Audit package schema version 3 records each covered unit separately and carries the full work-unit map with queued, in-review, audited and excluded states. An editor marks the inventory complete and cites the public contents or original source used to build it; the checker verifies those fields and source references, not the completeness of the list or the unit statuses. A complete siman, teshuvah or self-contained chapter can therefore be identified without implying that the rest of its book was also audited.

## Install and replay

The supported local target is Linux x86_64 with Rust 1.99.1. The checker installer verifies the Lean and cvc5 release archives before installing them under user-owned directories.

```sh
./scripts/install-checkers.sh
cargo build --locked --release
./target/release/halacha-verifier doctor
./target/release/halacha-verifier verify AUDIT.zip
./target/release/halacha-verifier explain AUDIT.zip CLAIM_ID
```

To make and check an attachment from a reviewed source directory:

```sh
halacha-verifier package path/to/audit --output audit.zip --json
```

The command removes the output archive if a formal check fails. `verify` can also read a package directory. See [audit package format](docs/audit-package.md).

The Lean/cvc5 replay runs locally on Linux x86_64. Modal is the default place for builds that need clean space or additional compute; use the shared Cargo cache described in `docs/build-toolchain.md`.

## Find review candidates

```sh
halacha-verifier discover --config config/sources.toml --output candidates.json
```

Discovery reads metadata from a curated set of publisher and institution feeds. It is not a complete census of new halachic writing. Candidates require confirmation against the original publication and are never automatically treated as findings or endorsements. See [source discovery](docs/source-discovery.md).

GitHub Actions scans the configured sources weekly and attaches the metadata report to that run. Incomplete endpoints stay marked as incomplete; this scan does not create audit findings or update the public Site. A weekly digest is the editorial target. The feed builder invokes the package verifier for each linked archive and refuses to build a feed if any package, formal link, checker version or sandbox check fails.

Checked contents-page inventories and editorial queue decisions are versioned under [`queue/`](queue/) and described in the [review queue guide](docs/review-queue.md). Queue status means only that a unit was selected for review; it is not an audit result.

## Personal text library

Research can consult Ben's personal Private Reader database. Its files, paths and private notes stay out of this repository and downloadable packages. Public citations link to Sefaria when a suitable reference exists. The site and packages display this notice:

> Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.

This project links to Ben's [existing Meqorist research guidance](https://github.com/bayfitt/halacha). It is not an independent psak.

The library example is fictional and demonstrates only how an added premise can create a logical gap. It is not a halachic audit, does not name a real author or Rishon, and is not listed on the Site.

## Code and contribution

The original project code is dual licensed under [MIT](LICENSE-MIT) or [Apache-2.0](LICENSE-APACHE). Third-party texts and translations retain their own licensing and attribution.

GitHub Actions runs the Rust and Site checks, replays the synthetic package through the Site gate, checks the Lean core with its paranoid comparator, and builds the pinned experimental MM0 tools to recheck the MM1 fixture. The synthetic example is only a logic demonstration; no real halachic audit is currently included in the Site feed.
