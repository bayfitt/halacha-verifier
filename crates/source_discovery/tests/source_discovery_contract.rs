use halacha_source_discovery::{SourceConfig, parse_config};

fn rss_source_config(url: &str) -> String {
    format!(
        "schema_version = 1\n\n[[sources]]\nid = \"fixture\"\nname = \"Fixture\"\nkind = \"rss\"\nurl = {url:?}\nlanguage = \"mixed\"\nscope = \"test fixture\"\neligibility_rule = \"review metadata\"\n"
    )
}

fn html_source_config(max_items: usize) -> String {
    format!(
        "schema_version = 1\n\n[[sources]]\nid = \"fixture\"\nname = \"Fixture\"\nkind = \"html_index\"\nurl = \"https://journal.example.org/issues\"\nlanguage = \"mixed\"\nscope = \"test fixture\"\neligibility_rule = \"review metadata\"\nitem_selector = \"a.entry\"\nmax_items = {max_items}\n"
    )
}

fn paginated_rss_source_config(url: &str, max_pages: usize) -> String {
    format!(
        "schema_version = 1\n\n[[sources]]\nid = \"fixture\"\nname = \"Fixture\"\nkind = \"rss\"\nurl = {url:?}\nlanguage = \"mixed\"\nscope = \"test fixture\"\neligibility_rule = \"review metadata\"\npagination = {{ query_parameter = \"paged\", page_size = 10, max_pages = {max_pages} }}\n"
    )
}

#[test]
fn parsing_the_curated_inventory_is_stable() {
    let contents = include_str!("../../../config/sources.toml");
    let first: SourceConfig = parse_config(contents).expect("checked-in source inventory parses");
    let second: SourceConfig = parse_config(contents).expect("same source inventory parses again");

    assert_eq!(
        serde_json::to_vec(&first).expect("source config serializes"),
        serde_json::to_vec(&second).expect("source config serializes deterministically")
    );
}

#[test]
fn public_https_validation_rejects_bracketed_local_ipv6_addresses() {
    for url in [
        "https://[::1]/feed.xml",
        "https://[fc00::1]/feed.xml",
        "https://[fe80::1]/feed.xml",
        "https://[::ffff:127.0.0.1]/feed.xml",
        "https://[::ffff:169.254.1.1]/feed.xml",
    ] {
        let config = rss_source_config(url);
        assert!(
            parse_config(&config).is_err(),
            "private IPv6 source URL was accepted: {url}"
        );
    }
}

#[test]
fn configured_html_item_limits_must_be_within_the_supported_range() {
    for max_items in [0, 501] {
        let config = html_source_config(max_items);
        assert!(
            parse_config(&config).is_err(),
            "out-of-range max_items was accepted: {max_items}"
        );
    }

    let config = parse_config(&html_source_config(1)).expect("one-item index limits are valid");
    assert_eq!(config.sources[0].max_items, Some(1));
}

#[test]
fn configured_feed_pagination_is_bounded_and_cannot_override_the_start_url() {
    let config = parse_config(&paginated_rss_source_config(
        "https://journal.example.org/feed?lang=he",
        3,
    ))
    .expect("bounded feed pagination settings are valid");
    let pagination = config.sources[0]
        .pagination
        .as_ref()
        .expect("pagination settings are present");
    assert_eq!(pagination.query_parameter, "paged");
    assert_eq!(pagination.page_size, 10);
    assert_eq!(pagination.max_pages, 3);

    for max_pages in [0, 21] {
        assert!(
            parse_config(&paginated_rss_source_config(
                "https://journal.example.org/feed",
                max_pages,
            ))
            .is_err()
        );
    }
    assert!(
        parse_config(&paginated_rss_source_config(
            "https://journal.example.org/feed?paged=2",
            3,
        ))
        .is_err()
    );
}
