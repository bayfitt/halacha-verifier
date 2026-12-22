use halacha_source_discovery::{SourceKind, parse_config};
use scraper::{Html, Selector};

#[test]
fn zomet_volume_46_config_selects_only_public_article_links() {
    let config = parse_config(include_str!("../../../config/sources.toml"))
        .expect("the curated source list should parse");
    let source = config
        .sources
        .iter()
        .find(|source| source.id == "zomet-techumin-volume-46")
        .expect("the official Techumin volume 46 index should be configured");

    assert_eq!(source.kind, SourceKind::HtmlIndex);
    assert_eq!(source.url, "https://zomet.org.il/volume/%D7%9E%D7%95/");
    assert!(source.scope.contains("volume 46 (5786) only"));
    assert!(source.eligibility_rule.contains("human byline"));
    assert!(
        source
            .eligibility_rule
            .contains("never as the human author")
    );

    // This fixture models only the publisher's index links. It intentionally
    // contains no article body or copied publication text.
    let html = r#"
        <main>
          <nav>
            <a href="https://zomet.org.il/volume/%D7%9E%D7%94/">Previous volume</a>
            <a href="https://zomet.org.il/about-thumin/">About Techumin</a>
          </nav>
          <section aria-label="Articles in volume 46">
            <a href="https://www.books.zomet.org.il/item?id=4601">Article one</a>
            <a href="https://books.zomet.org.il/item?id=4602">Article two</a>
          </section>
          <footer>
            <a href="https://zomet.org.il/contact/">Contact</a>
          </footer>
        </main>
    "#;
    let document = Html::parse_document(html);
    let selector = Selector::parse(source.item_selector.as_deref().expect("index selector"))
        .expect("the configured selector should be valid CSS");
    let selected: Vec<_> = document
        .select(&selector)
        .map(|element| {
            (
                element.text().collect::<String>(),
                element.value().attr("href").expect("fixture link URL"),
            )
        })
        .collect();

    assert_eq!(
        selected,
        vec![
            (
                "Article one".to_owned(),
                "https://www.books.zomet.org.il/item?id=4601",
            ),
            (
                "Article two".to_owned(),
                "https://books.zomet.org.il/item?id=4602",
            ),
        ]
    );
}
