# Human Slop Audit Site

This is a buildless static site. Its public feed starts empty. The page only renders an audit after both language editions pass their data checks. Its English and Hebrew RSS feeds are generated from the same paired records, and each published entry carries a downloadable ZIP enclosure.

## Audit data

The site reads dist/audits-en.json and dist/audits-he.json. Both use dataset schema version 2, an ISO 8601 generated_at timestamp with an explicit timezone, and items keyed by a stable lowercase id.

Each record carries a publication timestamp, a translated title and summary, an author, work, topics, and the exact bilingual `source_notice` shown on the page. The `coverage` object identifies a stable work, records a human-checked complete inventory and its source IDs, and lists every unit in reading order. The unit list, completeness statement and all unit statuses are human supplied; the logic checker cannot confirm that the list includes every part of the work or that a sibling marked `audited` has a linked package. Each unit has a precise kind and bilingual title plus one status: `queued`, `in_review`, `audited`, or `excluded`. The current unit must appear exactly once with `audited` status. This lets a complete siman, teshuvah, chapter or essay stand as one item while its siblings remain visible in the work queue. `source_review` names the human reviewer, date and every source ID in the audit, and requires an empty `open_questions` list. The review date cannot be later than publication. It records an editorial attestation; the checker does not authenticate the reviewer, source text or source-to-premise mapping. Sources contain stable IDs and publisher or public reference links as {id,title,url,author?,reference?}. Findings contain {id,status,claim_type,summary:{en,he}}. `claim_type` is exactly `descriptive`, `interpretive`, or `deontic`: a statement about what a text records, how it is read, or what is required/permitted/forbidden. Allowed result statuses are supported, conditional, logical_gap, contradiction and internal_inconsistency. A gap or conflict finding must also carry `first_issue_link_id` and bilingual `first_issue_summary`; supported and conditional findings carry neither. The ID must match the earliest affected link in the ordered `claims/<id>.json` argument chain. Each finding ID must match both `claims/<id>.json` and `claims/<id>.lean` in the downloadable package. Package records contain {url,sha256,size_bytes}.

English and Hebrew editions must agree on audit and finding IDs, finding statuses and types, first-issue link IDs and summaries, publication date, source-review record, source list, package URL, package digest and archive size. The site refuses unsupported statuses, including unresolved findings. The feed generator checks each archive's byte size and SHA-256, the exact approved file inventory and integrity manifest, each premise's source IDs, both claim files, ordered links and earliest-issue reference against the audit record. It rejects translation mismatches, open source questions, missing citations, incomplete findings and unpinned archives. The feed generator checks publication data and archive integrity; it does not prove the logic or source interpretation. The upstream verification pipeline must mark an item publishable only after every material claim has a checked formal result and a documented source trail.

## RSS

Generate both feeds from the checked JSON. Weekly is the editorial target; the scheduled metadata scan does not automatically publish or deploy a feed update. The check option compares generated feeds with the committed feeds without writing.

    python3 sites/human-slop-audit/build_feeds.py --base-url https://human-slop-audit.example.site
    python3 sites/human-slop-audit/build_feeds.py --base-url https://human-slop-audit.example.site --check

Use the actual published origin in place of the example origin. Feed generation is deterministic for a given pair of JSON files. Every entry includes an RSS enclosure pointing at the exact ZIP URL, its byte count, and the SHA-256 displayed by the site. A gap or conflict finding also includes its status-specific earliest-link label, link ID and localized explanation in the item description.

## Source text notice

The page displays: “Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.” It also shows a Hebrew translation. Do not copy private reader records, local database paths or copyrighted book text into this repository.
