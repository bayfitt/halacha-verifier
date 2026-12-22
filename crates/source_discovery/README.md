# Halacha publication discovery

This crate finds candidate metadata in a curated list of public RSS, Atom, and HTML issue-index sources.

The JSON report uses schema version 4. Candidate IDs remain derived from the direct HTTPS publication URL. Separate publication URLs keep separate candidate IDs even if a feed repeats one GUID for both. Each discovery path and each feed-derived author/date observation preserve the exact feed response URL, the explicit source-scoped Atom entry ID or RSS GUID when present, and the selected publication URL. A parser-generated ID is never presented as an upstream ID.

Dates and contributors carry source and evidence links. A feed's author label is recorded as role `author`, kind `unknown`, and status `feed_observed`; the collector does not infer that it is a person, institution, or publisher. Feed `published` values are retained as `feed_observed` date observations, not as publisher-page verification. Each date observation keeps the source timestamp text in `raw_timestamp` and the parsed calendar date separately in `value`; invalid timestamp text remains visible with `value: null` and is not added to the candidate's publication-date summary. `publisher_page_verified` is available for a separately documented first-party review; the scanner never emits that status on its own.

Raw timestamp, explicit entry ID and source-link extraction are bound to the XML entry in source order. If raw XML extraction fails or its entry count differs from feed-rs, the scanner leaves raw timestamp and explicit ID unavailable instead of assigning evidence from a neighboring entry. The selected publication URL still provides a fallback `feed_entry_url` for a feed observation.

For compatibility, `authors`, `publication_date`, and `alternate_publication_dates` remain as convenience summaries. Their shared `legacy_summary_status` is always `feed_observed`; use the typed contributor and date-observation records for source-level attribution and verification state.

Every result is marked for editorial review. The source eligibility rule and review flags state what still needs checking: whether the item meets the relevant substantive halakhic or researched-essay scope, whether its authorship and release date are established against the original page, and whether its full text and citations have been reviewed. A feed-observed author or date does not clear the corresponding `AuthorNotEstablished` or `PublicationDateNotEstablished` review flag. Historical research can qualify as a researched essay; descriptive historical claims must remain distinct from halakhic arguments in any later audit. Discovery does not verify any cited text, determine the author's argument, or establish a halakhic conclusion. The scanner never exports feed descriptions, article bodies, or downloaded book content.

An empty feed, an empty candidate set, an inaccessible endpoint, a response-format mismatch, an index selector that finds no links, a feed or index entry skipped for lacking a title or public HTTPS link, a recognized next/older index page, or a configured item cap that truncates results cannot be reported as a complete processing run. These cases remain visible in the report and cause the CLI to exit with status 1. A `manual_review` source is also visible, but the collector makes no HTTP request and emits no candidates for it. `configured_responses_complete` describes only the automatically fetched endpoint responses; it is false for a manual-only list and does not imply that manual sources were checked. The accompanying `coverage_scope` limits a clean result to the current configured responses; it does not guarantee full publisher archives or a census of new halachic publications. RSS/Atom feeds can roll older entries out between checks, and some catalogs may hide pagination without machine-readable links. A clean automated scan still produces candidate metadata only; it does not perform an audit or publish a verdict. The curated source list includes journal feeds, a publisher's new-arrivals feed, a retailer's newest halacha catalog listings, current issue indexes, and bounded manual-review sources. Retailer timestamps are not publication dates; the configuration tells the collector to leave those dates unset. Broad institutional and commercial catalogs still require editorial filtering under the recorded eligibility rule.

Run from the `halacha-verifier` workspace root.

```bash
cargo test -p halacha-source-discovery
cargo run -p halacha-source-discovery -- --help
cargo run -p halacha-source-discovery -- discover --config config/sources.toml --json
```

The network scanner accepts public HTTPS endpoints only. An HTML source can set its own legacy fallback encoding when its publisher does not identify one in the response headers.
