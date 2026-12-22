use halacha_source_discovery::{SourceKind, parse_config};

#[test]
fn ou_kol_echad_uses_the_official_rolling_feed_with_a_byline_review_gate() {
    let config = parse_config(include_str!("../../../config/sources.toml"))
        .expect("the curated source list should parse");
    let source = config
        .sources
        .iter()
        .find(|source| source.id == "ou-kol-echad-latest-articles")
        .expect("the official rolling Kol Echad feed should be configured");

    assert_eq!(source.kind, SourceKind::Rss);
    assert_eq!(source.url, "https://www.ou.org/kol-echad/feed/");
    assert!(source.publication_date_from_feed);
    assert!(source.scope.contains("9 entries on 2026-12-22"));
    assert!(source.scope.contains("not the complete Kol Echad archive"));
    assert!(
        source
            .eligibility_rule
            .contains("feed creator value 'motzeny'")
    );
    assert!(source.eligibility_rule.contains("CMS account"));
    assert!(
        source
            .eligibility_rule
            .contains("named human or institutional byline")
    );
    assert!(
        source
            .eligibility_rule
            .contains("complete first-party page")
    );
}

#[test]
fn synthetic_ou_feed_has_stable_article_url_date_and_full_body_but_cms_creator() {
    let xml = r#"<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
      <channel>
        <title>Kol Echad</title>
        <item>
          <title>Synthetic Halachic Essay</title>
          <link>https://www.ou.org/kol-echad/synthetic-halakhic-essay/</link>
          <guid>https://www.ou.org/kol-echad/?p=999</guid>
          <pubDate>Tue, 22 Dec 2026 12:00:00 +0000</pubDate>
          <author>motzeny</author>
          <content:encoded><![CDATA[<p>Synthetic opening argument.</p><p>Synthetic source analysis and conclusion.</p>]]></content:encoded>
        </item>
      </channel>
    </rss>"#;
    let feed = feed_rs::parser::parse(xml.as_bytes()).expect("the synthetic RSS fixture is valid");
    let item = feed.entries.first().expect("one synthetic feed entry");

    assert_eq!(
        item.title.as_ref().map(|title| title.content.as_str()),
        Some("Synthetic Halachic Essay")
    );
    assert!(
        item.links
            .iter()
            .any(|link| { link.href == "https://www.ou.org/kol-echad/synthetic-halakhic-essay/" })
    );
    assert_eq!(
        item.published
            .as_ref()
            .map(|published| published.date().to_string())
            .as_deref(),
        Some("2026-12-22")
    );
    assert_eq!(
        item.authors
            .first()
            .and_then(|author| author.name.as_deref()),
        Some("motzeny")
    );
    let body = item
        .content
        .as_ref()
        .and_then(|content| content.body.as_deref())
        .expect("the synthetic item models content:encoded");
    assert!(body.contains("Synthetic opening argument"));
    assert!(body.contains("Synthetic source analysis and conclusion"));
}
