# Human Slop Audit

Human Slop Audit publishes blunt, plain-language English and Hebrew reviews of serious new halachic writing. Eligible work includes a newly published book, a complete siman or teshuvah, a self-contained chapter, a substantial standalone responsum, or a researched essay by a named author or institution. A large book is queued one complete unit at a time; one chapter does not stand for the whole book.

Read the [live bilingual digest](https://human-slop-audit.benfitty12.chatgpt.site). It has no real audit entries yet; published findings must first carry a checked automated source-analysis trace and replayable formal results.

The companion `halacha-verifier` project makes each published argument chain downloadable and replayable. It identifies the earliest checked issue in the submitted chain: a missing logical link, a contradiction, or an internal inconsistency. This does not establish where an author historically diverged from Chazal or a Rishon; it describes only the chain that was encoded and checked.

## What the checker proves

The first release uses classical propositional formulas. Lean checks a proof of each encoded link. cvc5 checks the matching formula and, for a logical gap, returns a model that the Rust verifier evaluates again. The toolchain is Lean 4.37.1, Lake 5.0.0 and cvc5 1.5.0, with Bubblewrap sandboxing.

The package builder also emits claim-bound MM0/MM1 attachments for positive links in a bounded fragment: a target already present among the inputs, or a conjunction assembled from them. The verifier regenerates the exact files from the claim JSON, compiles MM1 to MMB with the pinned `mm0-rs`, and rechecks MMB with the pinned C reference checker `mm0-c`. The report records this coverage separately. Gaps, contradictions and other formulas outside the fragment stay on the Lean/cvc5 path. See [the MM0 stack notes](docs/mm0-stack.md).

This verifies relations among the propositions in the package. Each premise has an automated source-mapping record with an excerpt, locator, fingerprint and plain-language rationale. Claim schema version 6 also requires a bilingual meaning and assessed rationale for every formula atom, tied to its conclusion and premise occurrences. These automated assessments remain reviewable evidence, not theorems about translation or interpretation. Audit schema version 6 requires `material_claim_inventory_complete: true` as an editor's attestation that the submitted findings include every material claim. The checker verifies the field but cannot prove that no claim was omitted. It also does not prove that a Hebrew or Aramaic reading is faithful to the cited edition, implement a complete deontic logic, choose a halachic priority rule or issue a practical ruling. The modality tags keep facts, obligations, permissions and related claims distinct; they do not supply those rules. The current challenge configuration permits only `propext`, `Classical.choice` and `Quot.sound`; the paranoid comparator checks transitive axioms against that list.

The repository also has a separate Rattle/AnTT check for the synthetic library-gap example. The pinned x86-64 compiler now passes the full five-stage pipeline against its exact 42-root logic manifest. This remains an experimental, detached proof lane: it does not gate package verification or public publishing, and the local model witness still has no typed connection to Rattle's function results. See the [Rattle check and its current gate](formal/rattle/README.md).

Every material claim in a published item must have a checked formal result. Every premise/source pair and every formula atom must also have a pinned automated mapping assessment and bilingual reason. Missing, unsupported, conflicting or ambiguous mappings block publication. The package checker recomputes the analysis input and output hashes, but does not authenticate the analyzer or prove the reading is correct. See the [verification model](docs/verification-model.md) for the exact meanings of the formal results and the [release review](docs/release-review.md) for the publication gates.

There is not yet a production Hebrew/Aramaic semantic analyzer. The current HSA workflow uses Luna Max agents only for scoped review assistance; it does not run self-hosted model inference on Debian, Doran, Modal or another host. Luna Max drafts remain supporting material and cannot serve as benchmark gold or production analyzer output. The required benchmark and approval gate are documented in the [semantic analyzer evaluation](docs/semantic-analyzer-evaluation.md).

The repository includes a separately versioned, nonpublishing [source-candidate extraction format](docs/source-candidate-extraction.md) and artifacts from a historical one-passage Modal pilot using a public Sefaria source. The adapter binds proposed claims to exact passage offsets and exposes suggested attribution, source layer and uncertainty for human review. Its validator cannot certify source meaning or completeness, and output is always marked publication-ineligible. The pilot is not part of the current workflow, a benchmark or an approved analyzer.

Audit package schema version 6 records each covered unit separately, including its stable queue source ID, optional parent ID and bilingual boundary evidence. Every citation carries typed contributor roles, entity kinds and public byline evidence, distinguishing a human or institutional author from an editor, publisher, translator, commentator or source-text author. These fields are editorial records that are bound into the package and analyzer input; they are not machine proofs of authorship or completeness. The package binds the automated run to its approval ID, runtime-toolchain digest and evaluation-record digest, and carries the full work-unit map with queued, in-review, audited and excluded states. The public Site gate checks every analyzer binding against `config/approved-analyzers.json`; the checked-in registry is empty, so it currently approves no analyzer and allows no public audit entry. A future approval must be added to that checked-in registry; an analyzer cannot approve itself. An editor attests that the material-claim inventory is complete and separately cites the public contents or original source used to build the work-unit map. The checker requires both declarations and checks their source references; it cannot prove either inventory is complete or that unit statuses are accurate. A complete siman, teshuvah, standalone essay or self-contained chapter can therefore be identified without implying that the rest of its book was also audited.

## Install and replay

The supported local target is Linux x86_64 with Rust 1.99.1. On Debian or Ubuntu, install the system prerequisites first:

```sh
sudo apt-get update
sudo apt-get install --yes build-essential bubblewrap curl git python3 tar unzip zstd
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs -o /tmp/rustup-init.sh
sh /tmp/rustup-init.sh -y --default-toolchain 1.99.1 --profile minimal
. "$HOME/.cargo/env"
```

The checker installer verifies the Lean and cvc5 release archives before installing them under user-owned directories. The MM0 installer builds the pinned compiler and C reference checker from source and needs `cc`, Git, Rust 1.99.1 and Bubblewrap.

```sh
./scripts/install-checkers.sh
./scripts/install-mm0-experimental.sh
export PATH="$HOME/.local/bin:${XDG_DATA_HOME:-$HOME/.local/share}/halacha-verifier/mm0/toolchain-d2ba6e7d019bdd6134dd89b477becb7fc6e71e43/bin:$PATH"
cargo build --locked --release
export PATH="$PWD/target/release:$PATH"
./target/release/halacha-verifier doctor
printf '%s  %s\n' 'SITE_DISPLAYED_SHA256' 'AUDIT.zip' | sha256sum --check
./target/release/halacha-verifier verify AUDIT.zip --json
./target/release/halacha-verifier explain AUDIT.zip CLAIM_ID
```

Replace `SITE_DISPLAYED_SHA256` with the digest shown beside the attachment and `AUDIT.zip` with the downloaded filename. The exports make the installed checker directories and built CLI visible to commands in the current shell. `doctor` checks Lean, Lake, cvc5 and Bubblewrap; it does not check the experimental MM0 tools.

To make and check an attachment from a reviewed source directory:

```sh
halacha-verifier package path/to/audit --output audit.zip --json
```

The command adds deterministic MM0 source attachments for eligible positive links and removes the output archive if any Lean, cvc5 or attached MM0 check fails. A package with eligible MM0 links requires the pinned MM0 tools on `PATH`; `verify` replays every attached MM0 file and refuses an incomplete attachment set. `verify` can also read an extracted package directory, which must contain its generated MM0 attachments. See [audit package format](docs/audit-package.md).

`verify` replays every Lean proof and formula-derived cvc5 check, plus every attached MM0 reference-checker check that the package declares. MM0 is conditional: it covers only eligible positive links in the bounded fragment above. The report and JSON output identify which checks ran. A passing replay proves the packaged propositions and encoded relations pass these checkers; it does not prove the source reading or that the editor included every material claim.

The Lean/cvc5 replay runs locally on Linux x86_64. Modal remains an optional route for full builds that need clean space or additional compute. When a task selects Modal, run the repository-tracked pipeline from the repository root with `modal run scripts/modal_verify.py`; it uses the shared Cargo cache, saves command and checker provenance, and retrieves digest-checked artifacts. See `docs/build-toolchain.md`.

## Export a claim graph

```sh
halacha-verifier graph-export AUDIT.zip CLAIM_ID --output-dir graph/CLAIM_ID
halacha-verifier graph-export-all AUDIT.zip --output-dir graph/AUDIT
```

Both commands require an exact ZIP and rerun its full verifier. The batch command verifies once, then writes one `graph.json` and deterministic Mermaid source `graph.mmd` per claim. Outputs are detached derived views and never rulings. During a Site build, the feed builder runs the batch command once per accepted package, checks each graph against the package and verifier report, and writes `visualizations.json` plus digest-qualified graph files. The bilingual Site lazily checks and displays those graphs as accessible text and browser-created SVG; Mermaid is available as a source download and is never executed in the page. The checked-in analyzer registry currently approves no production analyzer, so the public audit list and graph manifest are empty. See the [claim review and visualization design](docs/claim-review-and-visualization-design.md).

## Authenticated public review

Every nonempty public audit feed requires one signed review bundle at `dist/reviews/<audit_id>.json` per audit and a reviewer registry stored outside `dist`. Set `HSA_REVIEWER_REGISTRY` to that external registry and `HSA_REVIEWER_REGISTRY_SHA256` to its canonical JSON SHA-256 from protected deployment configuration. The bundle is bound to the exact ZIP, finding inventory, package issue links, signed assignment manifest, and reviewer registry. V1 requires distinct source, adversarial, and adjudication reviewers for every finding; unresolved or escalated issues block release. Signature checks authenticate key use, while identity, qualifications, role scope, conflicts, and revocation still require an external enrollment process. The current checkout has no production analyzer approval or configured human registry, so only synthetic fixtures exercise the nonempty review path and the checked-in public feed remains empty. See the [review protocol](docs/claim-review-protocol-v1.md).

The builder also emits `dist/review-manifest.json`, a deterministic index sorted by audit ID that binds each public audit to its package SHA-256, protected reviewer-registry SHA-256, same-origin bundle URL, and exact sidecar-byte SHA-256. The UI checks that the index covers exactly the loaded public audits and that package digests match before exposing a bundle link. The index itself is unsigned; its digest is a download consistency check, while cryptographic signatures live in each review bundle. `build_feeds.py --check` rejects a stale index or review-bundle set.

## Find review candidates

```sh
halacha-verifier discover --config config/sources.toml --output candidates.json
```

Discovery reads metadata from a curated set of publisher and institution feeds. It is not a complete census of new halachic writing. Candidates require confirmation against the original publication and are never automatically treated as findings or endorsements. Chabad.org remains manual pending publisher permission for application feed use; see the [latest Chabad intake and source check](docs/chabad-intake-and-source-check-2026-12-22.md) and [source discovery](docs/source-discovery.md).

GitHub Actions scans the configured sources weekly and attaches the metadata report to that run. Incomplete endpoints stay marked as incomplete; this scan does not create audit findings or update the public Site. A weekly digest is the editorial target. The feed builder invokes the package verifier for each linked archive and refuses to build a feed if any package, formal link, checker version or sandbox check fails.

Checked contents-page inventories and editorial queue decisions are versioned under [`queue/`](queue/) and described in the [review queue guide](docs/review-queue.md). A public audit links to one exact inventory and unit. The feed builder requires the queue unit to name that audit as `audited`, and rejects either a published audit that still appears queued or an audited queue unit with no matching package-backed record.

## Personal text library

Research can consult Ben's personal Private Reader database. Its files, paths and private notes stay out of this repository and downloadable packages. Public citations link to Sefaria when a suitable reference exists. The site and packages display this notice:

> Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.

Audit records distinguish human and institutional authors from publishers, editors, translators, commentators, source-text authors and source-text providers. They retain byline evidence and its review state, but these are editorial records rather than formal proofs of identity. Public eligibility still requires checked evidence for a named human or institutional author.

This project links to Ben's [existing Meqorist research guidance](https://github.com/bayfitt/halacha). It is not an independent psak.

The library example is fictional and demonstrates only how an added premise can create a logical gap. Its downloadable package is a proof-replay demonstration, not a halachic audit, and it does not name a real author or Rishon.

## Code and contribution

The original project code is dual licensed under [MIT](LICENSE-MIT) or [Apache-2.0](LICENSE-APACHE). Third-party texts and translations retain their own licensing and attribution.

The planned business model keeps published audit evidence and replayable results free, with possible paid institutional workflow, hosting, integration, and support. See the [monetization and editorial independence policy](docs/monetization-and-editorial-independence.md) and its [unpriced pilot quote template](docs/paid-pilot-brief.md); paid access cannot change a finding or bypass a review gate.

GitHub Actions runs the Rust and Site checks, replays the synthetic package through the Site gate, checks the Lean core with its paranoid comparator, and replays both the standalone MM0 smoke fixture and the claim-bound package proof. The synthetic example is only a logic demonstration; no real halachic audit is currently included in the Site feed.
