# New publications

Source discovery checks selected publisher new-release catalogs, serious Jewish law journals, established Torah institutions and publication series that expose complete essays or substantial responsa by named authors.

An item is a review candidate if it is a newly published sefer, responsa collection, article in a scholarly halachic journal, substantial standalone teshuvah, or researched essay from an identified author or institution. Discovery records the original page, publisher or institution, title, author where stated, date where stated and discovery route.

A discovery candidate is not a finding, endorsement, formalization or citation. Before a candidate is audited, the researcher confirms its publication, authorship, date and completeness against the original publication. If a title or author cannot be confirmed, keep it out of the public feed until checked.

For a book, audit complete simanim, teshuvot and self-contained chapters separately. Queue its remaining chapters as distinct coverage items. Do not assume that one chapter represents or settles the book.

When the original is inaccessible, record that limitation privately. A missing paper or absent source result is never converted into a public conclusion about what Chazal did or did not establish.

## What a complete scan means

The discovery report uses `configured_responses_complete` and `coverage_scope`. A true value means the collector processed the current response from each configured endpoint without detecting an omission. It does not mean every publication in a publisher's archive was found, or that the configured endpoint itself lists every new publication. The report states this limit in `coverage_scope`.

The collector flags common machine-readable next, older and Hebrew next-page links on HTML indexes. It does not follow those links. Hidden pagination can still go undetected. RSS and Atom feeds can also drop older items between weekly runs. Therefore the weekly scan is a bounded candidate-discovery aid, not a census or a guarantee that every new publication was captured. A missing candidate in the report is not evidence that the work was not published.

For a publisher index that lists its newest issue last, a source may set `select_last_items` with a small `max_items`. This only selects the final matching links in the page's document order; it does not establish that those links are newest. The source record must state what primary-page evidence supports the ordering, and a reviewer must verify the current issue/date against the original index before adding it to the queue. A publisher can change its ordering at any time.

An endpoint marked complete reports only a successful parse of its current response. It cannot confirm authorship, publication date, completeness of a siman or responsum, or whether an item meets the serious-work eligibility rule. The workflow attaches metadata for editorial review only; it does not create an audit or publish to the digest.

For each candidate, check the publisher's original page or document, record the named author and date only when the source supports them, and identify the exact complete work unit. For books, preserve a work-level inventory and queue each complete siman, teshuvah or self-contained chapter independently. Keep a source note when the original text cannot be reviewed. Public claims require the separate source-mapping, formal replay and release gates described in the [verification model](verification-model.md) and [release review](release-review.md).
