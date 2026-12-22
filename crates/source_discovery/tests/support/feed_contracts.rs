use super::*;

fn rss(entries: &[(&str, &str)], feed_links: &str) -> Feed {
    let items = entries
        .iter()
        .map(|(title, href)| {
            format!(
                "<item><title>{title}</title><link>https://journal.example.org{href}</link></item>"
            )
        })
        .collect::<String>();
    let xml = format!(
        "<?xml version=\"1.0\"?><rss version=\"2.0\" xmlns:atom=\"http://www.w3.org/2005/Atom\"><channel><title>Fixture</title><link>https://journal.example.org/</link><description>fixture</description>{feed_links}{items}</channel></rss>"
    );
    feed_rs::parser::parse(xml.as_bytes()).expect("the generated fixture is valid RSS")
}

fn source(id: &str, kind: SourceKind, url: &str) -> Source {
    Source {
        id: id.into(),
        name: format!("Fixture {id}"),
        kind,
        url: url.into(),
        language: "mixed".into(),
        scope: "test-only publication metadata".into(),
        eligibility_rule: "review the complete publication".into(),
        publication_date_from_feed: true,
        max_items: None,
        select_last_items: false,
        item_selector: (kind == SourceKind::HtmlIndex).then(|| "a.entry".into()),
        fallback_charset: None,
        pagination: None,
    }
}

fn candidates_from(drafts: BTreeMap<String, CandidateDraft>) -> Vec<Candidate> {
    drafts
        .into_iter()
        .map(|(url, draft)| candidate(url, draft))
        .collect()
}

#[test]
fn feed_next_relation_is_reported_as_an_incomplete_scan() {
    let source = source("feed", SourceKind::Rss, "https://journal.example.org/feed");
    let feed = rss(
        &[("Article one", "/article/one")],
        "<atom:link rel=\"next\" href=\"https://journal.example.org/feed?page=2\" type=\"application/rss+xml\"/>",
    );
    let mut drafts = BTreeMap::new();
    let run = add_feed(&source, &feed, &mut drafts);

    assert_eq!(run.items_seen, 1);
    assert_eq!(run.candidates_emitted, 1);
    assert!(
        run.warning
            .as_deref()
            .is_some_and(|text| text.contains("next page"))
    );

    let report = DiscoveryReport {
        schema_version: REPORT_SCHEMA_VERSION,
        candidate_count: drafts.len(),
        configured_responses_complete: false,
        coverage_scope: "current fixture response only",
        sources: vec![run],
        candidates: candidates_from(drafts),
    };
    assert!(!configured_responses_complete(&report));
}

#[test]
fn feed_item_cap_records_an_observed_omission() {
    let entries: Vec<_> = (0..=MAX_ITEMS_PER_SOURCE)
        .map(|index| (format!("Article {index}"), format!("/article/{index}")))
        .collect();
    let borrowed: Vec<_> = entries
        .iter()
        .map(|(title, href)| (title.as_str(), href.as_str()))
        .collect();
    let source = source("feed", SourceKind::Rss, "https://journal.example.org/feed");
    let feed = rss(&borrowed, "");
    let mut drafts = BTreeMap::new();
    let run = add_feed(&source, &feed, &mut drafts);

    assert_eq!(feed.entries.len(), MAX_ITEMS_PER_SOURCE + 1);
    assert_eq!(run.items_seen, MAX_ITEMS_PER_SOURCE);
    assert_eq!(run.candidates_emitted, MAX_ITEMS_PER_SOURCE);
    assert!(
        run.warning
            .as_deref()
            .is_some_and(|text| text.contains("older entries were not read"))
    );
}

#[test]
fn html_head_limit_keeps_the_first_item_and_warns_about_truncation() {
    let mut source = source(
        "index",
        SourceKind::HtmlIndex,
        "https://journal.example.org/issues/",
    );
    source.max_items = Some(1);
    let mut drafts = BTreeMap::new();
    let run = add_html_index(
        &source,
        "<a class='entry' href='/issue/1'>Issue one</a><a class='entry' href='/issue/2'>Issue two</a>",
        "utf-8".into(),
        &mut drafts,
    );

    assert_eq!(run.items_seen, 1);
    assert_eq!(run.candidates_emitted, 1);
    assert!(
        run.warning
            .as_deref()
            .is_some_and(|text| text.contains("item limit was applied"))
    );
    let candidates = candidates_from(drafts);
    assert_eq!(candidates[0].title, "Issue one");
    assert_eq!(candidates[0].url, "https://journal.example.org/issue/1");
}

#[test]
fn duplicate_feed_items_have_stable_sorted_output_independent_of_source_order() {
    let source_a = source("a", SourceKind::Rss, "https://one.example.org/feed");
    let source_b = source("b", SourceKind::Rss, "https://two.example.org/feed");
    let feed_a = rss(
        &[
            ("Zulu item", "/zulu"),
            ("Alpha item", "/alpha"),
            ("Alpha alternate title", "/alpha"),
        ],
        "",
    );
    let feed_b = rss(&[("Alpha item", "/alpha"), ("Beta item", "/beta")], "");

    let mut forward = BTreeMap::new();
    add_feed(&source_a, &feed_a, &mut forward);
    add_feed(&source_b, &feed_b, &mut forward);
    let mut reverse = BTreeMap::new();
    add_feed(&source_b, &feed_b, &mut reverse);
    add_feed(&source_a, &feed_a, &mut reverse);

    let forward = candidates_from(forward);
    let reverse = candidates_from(reverse);
    assert_eq!(
        serde_json::to_vec(&forward).expect("candidate output serializes"),
        serde_json::to_vec(&reverse).expect("candidate output serializes deterministically")
    );
    assert_eq!(
        forward
            .iter()
            .map(|item| item.url.as_str())
            .collect::<Vec<_>>(),
        [
            "https://journal.example.org/alpha",
            "https://journal.example.org/beta",
            "https://journal.example.org/zulu",
        ]
    );
    assert_eq!(forward[0].alternate_titles, ["Alpha alternate title"]);
    assert_eq!(forward[0].discoveries.len(), 2);
}

#[test]
fn fetch_rejects_a_response_above_the_byte_limit() {
    use std::io::{Read, Write};
    use std::net::TcpListener;
    use std::thread;

    let listener = TcpListener::bind("127.0.0.1:0").expect("bind local response fixture");
    let address = listener.local_addr().expect("read fixture address");
    let response_size = MAX_RESPONSE_BYTES as usize + 1;
    let server = thread::spawn(move || {
        let (mut stream, _) = listener.accept().expect("accept fetch request");
        let mut request = [0_u8; 2048];
        let _ = stream.read(&mut request);
        let headers = format!(
            "HTTP/1.1 200 OK\r\nContent-Type: application/rss+xml\r\nContent-Length: {response_size}\r\nConnection: close\r\n\r\n"
        );
        stream
            .write_all(headers.as_bytes())
            .expect("write response headers");
        // The client should stop at its configured cap, so tolerate the expected
        // broken pipe when it closes before consuming the final byte.
        let _ = stream.write_all(&vec![b'x'; response_size]);
    });
    let agent: ureq::Agent = ureq::Agent::config_builder()
        .timeout_global(Some(Duration::from_secs(5)))
        .max_redirects(0)
        .build()
        .into();
    let source = source(
        "oversized",
        SourceKind::Rss,
        &format!("http://{address}/feed"),
    );

    assert!(matches!(fetch(&agent, &source), Err(FetchError::Network)));
    server.join().expect("fixture server exits after response");
}
