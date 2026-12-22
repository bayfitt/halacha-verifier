# Halacha publication discovery

This crate finds candidate metadata in a curated list of public RSS, Atom, and HTML issue-index sources.

It reports the title, direct HTTPS link, author and original publication date when a publisher supplies them. It stores the discovery page, source scope and eligibility rule. Stable candidate IDs and merged source provenance make repeated discovery idempotent.

Every result is marked for editorial review. The source eligibility rule and review flags state what still needs checking: whether the work is substantial and halakhic, whether its author and release date are established, and whether its full text and citations have been reviewed. Discovery does not verify any cited text, determine the author's argument, or establish a halakhic conclusion. The scanner never exports feed descriptions, article bodies, or downloaded book content.

An empty feed, an empty candidate set, an inaccessible endpoint, a response-format mismatch, an index selector that finds no links, a feed or index entry skipped for lacking a title or public HTTPS link, a recognized next/older index page, or a configured item cap that truncates results cannot be reported as a complete processing run. These cases remain visible in the report and cause the CLI to exit with status 1. The top-level `configured_responses_complete` field means that every configured endpoint response was parsed without an observed omission. The accompanying `coverage_scope` explicitly limits that result to the current configured responses; it does not guarantee full publisher archives or a census of new halachic publications. RSS/Atom feeds can roll older entries out between checks, and some catalogs may hide pagination without machine-readable links. A clean scan still produces candidate metadata only; it does not perform an audit or publish a verdict. The curated source list includes journal feeds, a publisher's new-arrivals feed, a retailer's newest halacha catalog listings, and current issue indexes. Retailer timestamps are not publication dates; the configuration tells the collector to leave those dates unset. Broad institutional and commercial catalogs still require editorial filtering under the recorded eligibility rule.

Run from the `halacha-verifier` workspace root.

```bash
cargo test -p halacha-source-discovery
cargo run -p halacha-source-discovery -- --help
cargo run -p halacha-source-discovery -- discover --config config/sources.toml --json
```

The network scanner accepts public HTTPS endpoints only. An HTML source can set its own legacy fallback encoding when its publisher does not identify one in the response headers.
