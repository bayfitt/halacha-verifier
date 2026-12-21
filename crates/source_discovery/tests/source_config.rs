use halacha_source_discovery::{CONFIG_SCHEMA_VERSION, parse_config};

#[test]
fn curated_source_config_is_versioned_and_covers_feeds_and_public_indexes() {
    let config = parse_config(include_str!("../../../config/sources.toml"))
        .expect("the checked-in source list should remain valid");

    assert_eq!(config.schema_version, CONFIG_SCHEMA_VERSION);
    assert!(
        config
            .sources
            .iter()
            .any(|source| source.kind == halacha_source_discovery::SourceKind::Rss)
    );
    assert!(
        config
            .sources
            .iter()
            .any(|source| source.kind == halacha_source_discovery::SourceKind::Atom)
    );
    assert!(
        config
            .sources
            .iter()
            .any(|source| source.kind == halacha_source_discovery::SourceKind::HtmlIndex)
    );
    assert!(
        config
            .sources
            .iter()
            .all(|source| source.url.starts_with("https://"))
    );
    let catalog_sources: Vec<_> = config
        .sources
        .iter()
        .filter(|source| source.id.contains("kodeshpress") || source.id.contains("judaicaplaza"))
        .collect();
    assert_eq!(catalog_sources.len(), 2);
    assert!(
        catalog_sources
            .iter()
            .all(|source| !source.publication_date_from_feed)
    );
}

#[test]
fn synthetic_feed_fixture_is_valid_rss_metadata() {
    let feed = feed_rs::parser::parse(include_str!("fixtures/rss_fixture.xml").as_bytes())
        .expect("the local fixture should be valid RSS");

    assert_eq!(feed.entries.len(), 1);
    assert_eq!(
        feed.entries[0].title.as_ref().unwrap().content,
        "Example Responsum and Source Analysis"
    );
}
