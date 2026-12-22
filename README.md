# Human Slop Audit

Human Slop Audit publishes blunt, plain-language English and Hebrew reviews of serious new halachic writing. Eligible work includes a newly published book, a complete siman or teshuvah, a self-contained chapter, a substantial standalone responsum, or a researched essay by a named author or institution. A large book is queued one complete unit at a time; one chapter does not stand for the whole book.

Read the [live bilingual digest](https://human-slop-audit.benfitty12.chatgpt.site). It has no real audit entries yet; published findings must first clear source review and replayable formal checks.

The companion `halacha-verifier` project makes each published argument chain downloadable and replayable. It identifies the earliest formally unsupported or conflicting step in the chain that the audit actually encoded. It does not establish a historical break from Chazal unless the source references, reading and translation supporting that chain have also been checked.

## What the checker proves

The first release uses classical propositional formulas. Lean checks a proof of each encoded link. cvc5 checks the matching formula and, for a logical gap, returns a model that the Rust verifier evaluates again. The toolchain is Lean 4.37.1, Lake 5.0.0 and cvc5 1.5.0, with Bubblewrap sandboxing.

This verifies relations among the propositions in the package. It does not verify that a Hebrew or Aramaic quotation, translation, attribution, historical layer or interpretation is faithful to the cited text. It also does not implement a complete deontic logic, choose a halachic priority rule or issue a practical ruling. The modality tags keep facts, obligations, permissions and related claims distinct; they do not supply those rules. The current challenge configuration permits only `propext`, `Classical.choice` and `Quot.sound`; the paranoid comparator checks transitive axioms against that list.

Every material claim in a published item must have a checked formal result. The package records a named human reviewer, review date and every cited source checked. Any unresolved source or research question blocks publication and stays in the unpublished editorial notes. This source-review record is a human attestation, not a machine authentication of the cited text or its mapping to a premise. See the [verification model](docs/verification-model.md) for the exact meanings of the formal results and the [release review](docs/release-review.md) for the publication gates.

Audit package schema version 2 records each covered unit separately and carries the full work-unit map with queued, in-review, audited and excluded states. It requires the human reviewer to mark the inventory complete and cite the public contents or original source used to build it; the checker verifies those fields and source references, not the completeness of the human-authored list or the unit statuses. A complete siman, teshuvah or self-contained chapter can therefore be identified without implying that the rest of its book was also audited.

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

The local toolchain is enough for the current propositional proof workload. Modal is not required for published-package replay; it can be added for larger batch runs after measuring a real workload.

## Find review candidates

```sh
halacha-verifier discover --config config/sources.toml --output candidates.json
```

Discovery reads metadata from a curated set of publisher and institution feeds. It is not a complete census of new halachic writing. Candidates require confirmation against the original publication and are never automatically treated as findings or endorsements. See [source discovery](docs/source-discovery.md).

GitHub Actions scans the configured sources weekly and attaches the metadata report to that run. Incomplete endpoints stay marked as incomplete; this scan does not create audit findings or update the public Site. A weekly digest is the editorial target; Site updates require a checked package and a reviewed release.

Checked contents-page inventories and editorial queue decisions are versioned under [`queue/`](queue/) and described in the [review queue guide](docs/review-queue.md). Queue status means only that a unit was selected for review; it is not an audit result.

## Personal text library

Research can consult Ben's personal Private Reader database. Its files, paths and private notes stay out of this repository and downloadable packages. Public citations link to Sefaria when a suitable reference exists. The site and packages display this notice:

> Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.

This project links to Ben's [existing Meqorist research guidance](https://github.com/bayfitt/halacha). It is not an independent psak.

The library example is fictional and demonstrates only how an added premise can create a logical gap. It is not a halachic audit, does not name a real author or Rishon, and is not listed on the Site.

## Code and contribution

The original project code is dual licensed under [MIT](LICENSE-MIT) or [Apache-2.0](LICENSE-APACHE). Third-party texts and translations retain their own licensing and attribution.

GitHub Actions runs the Rust and Site checks, replays the synthetic package, and checks the Lean core with its paranoid comparator. The synthetic example is only a logic demonstration; no real halachic audit is currently included in the Site feed.
