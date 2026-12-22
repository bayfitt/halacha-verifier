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
    let lehrhaus = config
        .sources
        .iter()
        .find(|source| source.id == "lehrhaus-publications")
        .expect("the public named-author essay source should remain watched");
    assert_eq!(lehrhaus.kind, halacha_source_discovery::SourceKind::Rss);
    assert_eq!(lehrhaus.url, "https://thelehrhaus.com/feed/");
    let hamaayan = config
        .sources
        .iter()
        .find(|source| source.id == "hamaayan-current-issue")
        .expect("the HaMaayan issue index should remain watched");
    assert!(
        hamaayan
            .eligibility_rule
            .contains("substantial researched essay")
    );
    assert!(
        hamaayan
            .eligibility_rule
            .contains("descriptive historical claims")
    );
    let emunat_itecha = config
        .sources
        .iter()
        .find(|source| source.id == "emunat-itecha-latest-issue")
        .expect("the latest journal issue should remain watched");
    assert_eq!(emunat_itecha.max_items, Some(1));
    assert!(emunat_itecha.select_last_items);
    let hakirah = config
        .sources
        .iter()
        .find(|source| source.id == "hakirah-current-issue")
        .expect("the current journal index should remain watched");
    assert_eq!(hakirah.fallback_charset.as_deref(), Some("windows-1252"));
    assert_eq!(
        hakirah.item_selector.as_deref(),
        Some("a[href*='Volume%2039.htm']")
    );
    let chabad = config
        .sources
        .iter()
        .find(|source| source.id == "chabad-halachah-for-life-archive")
        .expect("the Chabad.org Halachah for Life archive should be listed for manual review");
    assert_eq!(
        chabad.kind,
        halacha_source_discovery::SourceKind::ManualReview
    );
    assert_eq!(
        chabad.url,
        "https://www.chabad.org/library/article_cdo/aid/6016915/jewish/Halachah-for-Life.htm"
    );
    assert!(chabad.item_selector.is_none());
    assert!(chabad.max_items.is_none());
    assert!(
        chabad
            .eligibility_rule
            .contains("No items are discovered automatically")
    );
    assert!(
        chabad
            .eligibility_rule
            .contains("substantial source-based halakhic reasoning")
    );
    assert!(
        chabad
            .eligibility_rule
            .contains("routine practical guidance")
    );
    assert!(chabad.scope.contains("HTTP 403"));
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
