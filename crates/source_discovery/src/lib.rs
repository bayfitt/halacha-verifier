//! Public metadata discovery for serious halakhic publications.
//!
//! This crate extracts titles, dates, author labels when a publisher provides them,
//! and direct links. It never returns feed descriptions or article bodies. A
//! discovered item remains an editorial candidate until its source and substance
//! are reviewed.

use std::collections::{BTreeMap, BTreeSet};
use std::net::IpAddr;
use std::time::Duration;

use encoding_rs::{Encoding, UTF_8};
use feed_rs::model::{Entry, Feed};
use scraper::{Html, Selector};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use url::Url;

pub const CONFIG_SCHEMA_VERSION: u32 = 1;
pub const REPORT_SCHEMA_VERSION: u32 = 2;
const MAX_SOURCES: usize = 20;
const MAX_ITEMS_PER_SOURCE: usize = 500;
const MAX_CANDIDATES: usize = MAX_SOURCES * MAX_ITEMS_PER_SOURCE;
const MAX_RESPONSE_BYTES: u64 = 4 * 1024 * 1024;
const REQUEST_TIMEOUT: Duration = Duration::from_secs(20);
const USER_AGENT: &str =
    "HalachaVerifierSourceDiscovery/0.1 (+https://github.com/bayfitt/halacha-verifier)";

/// A versioned list of manually curated publication discovery endpoints.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SourceConfig {
    pub schema_version: u32,
    pub sources: Vec<Source>,
}

/// One public publisher, journal index, RSS feed, or Atom feed.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Source {
    pub id: String,
    pub name: String,
    pub kind: SourceKind,
    pub url: String,
    pub language: String,
    pub scope: String,
    pub eligibility_rule: String,
    /// Whether the feed's entry-level published value is the work's date of publication.
    /// Retail catalog timestamps must set this to false.
    #[serde(default = "default_true")]
    pub publication_date_from_feed: bool,
    #[serde(default)]
    pub max_items: Option<usize>,
    /// For an index whose current-publication link appears last, select the
    /// last `max_items` matches as the declared current-publication scope.
    #[serde(default)]
    pub select_last_items: bool,
    #[serde(default)]
    pub item_selector: Option<String>,
    #[serde(default)]
    pub fallback_charset: Option<String>,
}

/// Supported discovery formats. They expose publication metadata only.
#[derive(Debug, Clone, Copy, Eq, PartialEq, Ord, PartialOrd, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceKind {
    Rss,
    Atom,
    HtmlIndex,
}

/// The reproducible output from one scan.
#[derive(Debug, Clone, Serialize)]
pub struct DiscoveryReport {
    pub schema_version: u32,
    pub candidate_count: usize,
    /// Whether every configured response was parsed without observed omissions.
    /// This does not mean the publisher's full catalog or the whole field is covered.
    pub configured_responses_complete: bool,
    /// Limits what a clean run can establish about upstream coverage.
    pub coverage_scope: &'static str,
    pub sources: Vec<SourceRun>,
    pub candidates: Vec<Candidate>,
}

/// Outcome and coverage for one configured endpoint.
#[derive(Debug, Clone, Serialize)]
pub struct SourceRun {
    pub source_id: String,
    pub source_url: String,
    pub kind: SourceKind,
    pub status: SourceStatus,
    pub items_seen: usize,
    pub candidates_emitted: usize,
    pub skipped_without_title_or_https_link: usize,
    pub charset_used: Option<String>,
    pub warning: Option<String>,
}

/// The scanner states whether an endpoint yielded usable metadata.
#[derive(Debug, Clone, Eq, PartialEq, Serialize)]
#[serde(tag = "status", rename_all = "snake_case")]
pub enum SourceStatus {
    Complete,
    Empty,
    HttpError { status_code: u16 },
    NetworkError { reason: String },
    ParseError { reason: String },
}

/// A candidate retains exact publication and discovery URLs with their provenance.
#[derive(Debug, Clone, Serialize)]
pub struct Candidate {
    pub candidate_id: String,
    pub title: String,
    pub alternate_titles: Vec<String>,
    pub url: String,
    pub authors: Vec<String>,
    pub languages: Vec<String>,
    pub publication_date: Option<String>,
    pub alternate_publication_dates: Vec<String>,
    pub discoveries: Vec<DiscoveryProvenance>,
    pub editorial_review_required: bool,
    pub review_flags: Vec<ReviewFlag>,
}

/// One auditable discovery path. It never implies the publication is halakhically relevant.
#[derive(Debug, Clone, Eq, PartialEq, Ord, PartialOrd, Serialize)]
pub struct DiscoveryProvenance {
    pub source_id: String,
    pub source_name: String,
    pub source_url: String,
    pub kind: SourceKind,
    pub scope: String,
    pub eligibility_rule: String,
    pub publication_date_from_feed: bool,
}

/// Review flags that the automated collector cannot answer from feed metadata.
#[derive(Debug, Clone, Eq, PartialEq, Ord, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ReviewFlag {
    HalakhicSubstanceAndScopeUnconfirmed,
    FullTextAndCitationsNotReviewed,
    AuthorNotEstablished,
    PublicationDateNotEstablished,
    ConflictingPublicationDates,
}

#[derive(Debug, Default)]
struct CandidateDraft {
    title: String,
    alternate_titles: BTreeSet<String>,
    url: String,
    authors: BTreeSet<String>,
    languages: BTreeSet<String>,
    dates: BTreeSet<String>,
    discoveries: BTreeSet<DiscoveryProvenance>,
}

/// Parse and validate a TOML source list.
pub fn parse_config(contents: &str) -> Result<SourceConfig, String> {
    let config: SourceConfig = toml::from_str(contents)
        .map_err(|error| format!("source configuration is invalid TOML: {error}"))?;
    validate_config(&config)?;
    Ok(config)
}

/// Fetch every configured public metadata endpoint. An endpoint failure is recorded
/// in the report and does not conceal the successful coverage of other endpoints.
pub fn discover(config: &SourceConfig) -> Result<DiscoveryReport, String> {
    validate_config(config)?;
    let agent: ureq::Agent = ureq::Agent::config_builder()
        .user_agent(USER_AGENT)
        .timeout_global(Some(REQUEST_TIMEOUT))
        .max_redirects(5)
        .build()
        .into();
    let mut source_runs = Vec::with_capacity(config.sources.len());
    let mut drafts = BTreeMap::<String, CandidateDraft>::new();

    for source in &config.sources {
        let (body, content_type) = match fetch(&agent, source) {
            Ok(result) => result,
            Err(FetchError::Http(code)) => {
                source_runs.push(SourceRun {
                    source_id: source.id.clone(),
                    source_url: source.url.clone(),
                    kind: source.kind,
                    status: SourceStatus::HttpError { status_code: code },
                    items_seen: 0,
                    candidates_emitted: 0,
                    skipped_without_title_or_https_link: 0,
                    charset_used: None,
                    warning: Some("The publisher rejected the metadata request.".into()),
                });
                continue;
            }
            Err(FetchError::Network) => {
                source_runs.push(SourceRun {
                    source_id: source.id.clone(),
                    source_url: source.url.clone(),
                    kind: source.kind,
                    status: SourceStatus::NetworkError {
                        reason: "the request failed, timed out, or exceeded its size limit".into(),
                    },
                    items_seen: 0,
                    candidates_emitted: 0,
                    skipped_without_title_or_https_link: 0,
                    charset_used: None,
                    warning: Some("Publication coverage from this endpoint is incomplete.".into()),
                });
                continue;
            }
        };
        match source.kind {
            SourceKind::Rss | SourceKind::Atom => {
                let feed = match feed_rs::parser::parse(body.as_slice()) {
                    Ok(feed) => feed,
                    Err(_) => {
                        source_runs.push(SourceRun {
                            source_id: source.id.clone(),
                            source_url: source.url.clone(),
                            kind: source.kind,
                            status: SourceStatus::ParseError {
                                reason: "the response is not a parseable publication feed".into(),
                            },
                            items_seen: 0,
                            candidates_emitted: 0,
                            skipped_without_title_or_https_link: 0,
                            charset_used: None,
                            warning: Some(
                                "Publication coverage from this endpoint is incomplete.".into(),
                            ),
                        });
                        continue;
                    }
                };
                if !feed_matches_kind(source.kind, &feed) {
                    source_runs.push(SourceRun {
                        source_id: source.id.clone(),
                        source_url: source.url.clone(),
                        kind: source.kind,
                        status: SourceStatus::ParseError {
                            reason: "the response feed format differs from its configuration"
                                .into(),
                        },
                        items_seen: 0,
                        candidates_emitted: 0,
                        skipped_without_title_or_https_link: 0,
                        charset_used: None,
                        warning: Some(
                            "Publication coverage from this endpoint is incomplete.".into(),
                        ),
                    });
                    continue;
                }
                source_runs.push(add_feed(source, &feed, &mut drafts));
            }
            SourceKind::HtmlIndex => {
                let decoded = decode_html(source, &content_type, &body);
                let (html_text, charset, decode_error) = decoded;
                if decode_error {
                    source_runs.push(SourceRun {
                        source_id: source.id.clone(),
                        source_url: source.url.clone(),
                        kind: source.kind,
                        status: SourceStatus::ParseError {
                            reason: "the index encoding could not be decoded".into(),
                        },
                        items_seen: 0,
                        candidates_emitted: 0,
                        skipped_without_title_or_https_link: 0,
                        charset_used: Some(charset),
                        warning: Some(
                            "This index was skipped because its text encoding is uncertain.".into(),
                        ),
                    });
                    continue;
                }
                source_runs.push(add_html_index(source, &html_text, charset, &mut drafts));
            }
        }
    }

    let candidates: Vec<Candidate> = drafts
        .into_iter()
        .map(|(url, draft)| candidate(url, draft))
        .take(MAX_CANDIDATES)
        .collect();
    let candidate_count = candidates.len();
    let mut report = DiscoveryReport {
        schema_version: REPORT_SCHEMA_VERSION,
        candidate_count,
        configured_responses_complete: false,
        coverage_scope: "Current responses from configured endpoints only; not a complete publisher archive or census of new halakhic publications.",
        sources: source_runs,
        candidates,
    };
    report.configured_responses_complete = configured_responses_complete(&report);
    Ok(report)
}

/// Return whether every configured endpoint response was fetched and parsed, no
/// response reported an observed omission, and the scan returned at least one
/// candidate. A true result is bounded by `coverage_scope` and is not an
/// exhaustive catalog or publication census.
pub fn configured_responses_complete(report: &DiscoveryReport) -> bool {
    report.candidate_count > 0
        && !report.sources.is_empty()
        && report.sources.iter().all(|source| {
            matches!(&source.status, SourceStatus::Complete)
                && source.warning.is_none()
                && source.skipped_without_title_or_https_link == 0
        })
}

fn validate_config(config: &SourceConfig) -> Result<(), String> {
    if config.schema_version != CONFIG_SCHEMA_VERSION {
        return Err(format!(
            "unsupported source configuration version {}",
            config.schema_version
        ));
    }
    if config.sources.is_empty() || config.sources.len() > MAX_SOURCES {
        return Err(format!(
            "the source list must contain 1 to {MAX_SOURCES} endpoints"
        ));
    }
    let mut ids = BTreeSet::new();
    for source in &config.sources {
        if source.id.is_empty()
            || source.id.len() > 64
            || !source
                .id
                .bytes()
                .all(|byte| byte.is_ascii_lowercase() || byte.is_ascii_digit() || byte == b'-')
            || !ids.insert(source.id.clone())
        {
            return Err("every source id must be unique lowercase ASCII text".into());
        }
        if source.name.trim().is_empty()
            || source.scope.trim().is_empty()
            || source.eligibility_rule.trim().is_empty()
            || source.name.len() > 200
            || source.scope.len() > 1_000
            || source.eligibility_rule.len() > 1_000
        {
            return Err(format!(
                "source {} is missing its public review context",
                source.id
            ));
        }
        let url = Url::parse(&source.url)
            .map_err(|_| format!("source {} has an invalid URL", source.id))?;
        if url.scheme() != "https"
            || url.host_str().is_none()
            || !url.username().is_empty()
            || url.password().is_some()
            || url.fragment().is_some()
            || is_private_host(&url)
        {
            return Err(format!(
                "source {} must use a public HTTPS URL without embedded credentials",
                source.id
            ));
        }
        if source.language != "he" && source.language != "en" && source.language != "mixed" {
            return Err(format!(
                "source {} uses an unsupported language label",
                source.id
            ));
        }
        match source.kind {
            SourceKind::HtmlIndex => {
                let selector_text = source
                    .item_selector
                    .as_deref()
                    .ok_or_else(|| format!("source {} needs an item_selector", source.id))?;
                if selector_text.len() > 500 || Selector::parse(selector_text).is_err() {
                    return Err(format!("source {} has an invalid item selector", source.id));
                }
                if let Some(label) = &source.fallback_charset {
                    if Encoding::for_label(label.as_bytes()).is_none() {
                        return Err(format!(
                            "source {} has an unknown fallback charset",
                            source.id
                        ));
                    }
                }
                if source
                    .max_items
                    .is_some_and(|limit| limit == 0 || limit > MAX_ITEMS_PER_SOURCE)
                {
                    return Err(format!("source {} has an invalid item limit", source.id));
                }
                if source.select_last_items && source.max_items.is_none() {
                    return Err(format!(
                        "source {} must set max_items when selecting from the end",
                        source.id
                    ));
                }
            }
            SourceKind::Rss | SourceKind::Atom => {
                if source.item_selector.is_some()
                    || source.fallback_charset.is_some()
                    || source.max_items.is_some()
                    || source.select_last_items
                {
                    return Err(format!(
                        "source {} has HTML-only settings on a feed",
                        source.id
                    ));
                }
            }
        }
    }
    Ok(())
}

fn default_true() -> bool {
    true
}

fn is_private_host(url: &Url) -> bool {
    let Some(host) = url.host_str() else {
        return true;
    };
    if host.eq_ignore_ascii_case("localhost")
        || host.ends_with(".localhost")
        || host.ends_with(".local")
        || host.ends_with(".internal")
        || host.ends_with(".test")
    {
        return true;
    }
    match host.parse::<IpAddr>() {
        Ok(std::net::IpAddr::V4(ip)) => {
            ip.is_private() || ip.is_loopback() || ip.is_link_local() || ip.is_unspecified()
        }
        Ok(std::net::IpAddr::V6(ip)) => {
            ip.is_loopback() || ip.is_unspecified() || is_ipv6_local(ip)
        }
        Err(_) => false,
    }
}

fn is_ipv6_local(ip: std::net::Ipv6Addr) -> bool {
    ip.is_unique_local()
        || ip.is_unicast_link_local()
        || ip.to_ipv4_mapped().is_some_and(|v4| {
            v4.is_private() || v4.is_loopback() || v4.is_link_local() || v4.is_unspecified()
        })
}

enum FetchError {
    Http(u16),
    Network,
}

fn fetch(agent: &ureq::Agent, source: &Source) -> Result<(Vec<u8>, String), FetchError> {
    let mut response = match agent.get(&source.url).call() {
        Ok(response) => response,
        Err(ureq::Error::StatusCode(code)) => return Err(FetchError::Http(code)),
        Err(_) => return Err(FetchError::Network),
    };
    let content_type = response
        .headers()
        .get("content-type")
        .and_then(|value| value.to_str().ok())
        .unwrap_or("")
        .to_owned();
    let body = response
        .body_mut()
        .with_config()
        .limit(MAX_RESPONSE_BYTES)
        .read_to_vec()
        .map_err(|_| FetchError::Network)?;
    Ok((body, content_type))
}

fn add_feed(
    source: &Source,
    feed: &Feed,
    drafts: &mut BTreeMap<String, CandidateDraft>,
) -> SourceRun {
    let mut seen = 0;
    let mut skipped = 0;
    let before = drafts.len();
    for entry in feed.entries.iter().take(MAX_ITEMS_PER_SOURCE) {
        seen += 1;
        let Some(title) = entry
            .title
            .as_ref()
            .map(|text| clean_text(&text.content))
            .filter(|s| !s.is_empty())
        else {
            skipped += 1;
            continue;
        };
        let Some(url) = preferred_entry_url(entry) else {
            skipped += 1;
            continue;
        };
        let authors = authors(entry);
        let date = source
            .publication_date_from_feed
            .then(|| entry.published.as_ref().map(|date| date.date().to_string()))
            .flatten();
        add_item(source, &title, &url, &authors, date.as_deref(), drafts);
    }
    let added = drafts.len().saturating_sub(before);
    SourceRun {
        source_id: source.id.clone(),
        source_url: source.url.clone(),
        kind: source.kind,
        status: if seen == 0 {
            SourceStatus::Empty
        } else {
            SourceStatus::Complete
        },
        items_seen: seen,
        candidates_emitted: added,
        skipped_without_title_or_https_link: skipped,
        charset_used: None,
        warning: if feed.entries.len() > MAX_ITEMS_PER_SOURCE {
            Some(format!(
                "The feed contains more than {MAX_ITEMS_PER_SOURCE} entries; older entries were not read."
            ))
        } else if skipped > 0 {
            Some(
                "Some feed entries were skipped because they lacked a title or public HTTPS publication link."
                    .into(),
            )
        } else {
            None
        },
    }
}

fn preferred_entry_url(entry: &Entry) -> Option<String> {
    entry
        .links
        .iter()
        .filter(|link| link.rel.as_deref().is_none_or(|rel| rel == "alternate"))
        .find_map(|link| canonical_public_https_url(&link.href))
}

fn feed_matches_kind(kind: SourceKind, feed: &Feed) -> bool {
    use feed_rs::model::FeedType;
    matches!(
        (kind, &feed.feed_type),
        (SourceKind::Atom, FeedType::Atom)
            | (
                SourceKind::Rss,
                FeedType::RSS0 | FeedType::RSS1 | FeedType::RSS2
            )
    )
}

fn authors(entry: &Entry) -> Vec<String> {
    let names: BTreeSet<String> = entry
        .authors
        .iter()
        .filter_map(|author| author.name.as_deref())
        .filter_map(safe_author_name)
        .collect();
    names.into_iter().collect()
}

fn safe_author_name(value: &str) -> Option<String> {
    let name = clean_text(value);
    (!name.is_empty() && !name.contains('@')).then_some(name)
}

fn decode_html(source: &Source, content_type: &str, body: &[u8]) -> (String, String, bool) {
    let header_charset = content_type.split(';').skip(1).find_map(|part| {
        let (name, value) = part.trim().split_once('=')?;
        name.trim()
            .eq_ignore_ascii_case("charset")
            .then(|| value.trim().trim_matches(['"', '\'']))
    });
    let configured_fallback = source.fallback_charset.as_deref();
    let encoding = header_charset
        .and_then(|name| Encoding::for_label(name.as_bytes()))
        .or_else(|| {
            (header_charset.is_none())
                .then_some(configured_fallback)
                .flatten()
                .and_then(|name| Encoding::for_label(name.as_bytes()))
        })
        .unwrap_or(UTF_8);
    let (decoded, had_errors) = encoding.decode_without_bom_handling(body);
    let error = had_errors;
    (
        decoded.into_owned(),
        encoding.name().to_ascii_lowercase(),
        error,
    )
}

fn add_html_index(
    source: &Source,
    html_text: &str,
    charset: String,
    drafts: &mut BTreeMap<String, CandidateDraft>,
) -> SourceRun {
    let before = drafts.len();
    let mut seen = 0;
    let mut skipped = 0;
    let document = Html::parse_document(html_text);
    let has_next_page = has_next_page_link(&document);
    let selector = Selector::parse(source.item_selector.as_deref().unwrap_or("a[href]"))
        .expect("the source selector was validated before fetching");
    let base = Url::parse(&source.url).expect("the source URL was validated before fetching");
    let item_limit = source.max_items.unwrap_or(MAX_ITEMS_PER_SOURCE);
    let mut matches: Vec<_> = document.select(&selector).collect();
    let exceeded_limit = matches.len() > item_limit;
    if source.select_last_items {
        matches = matches
            .into_iter()
            .rev()
            .take(item_limit)
            .collect::<Vec<_>>();
        matches.reverse();
    } else {
        matches.truncate(item_limit);
    }
    for element in matches {
        seen += 1;
        let title = clean_text(&element.text().collect::<String>());
        let href = element.value().attr("href").unwrap_or("");
        let Some(url) = base
            .join(href)
            .ok()
            .and_then(|url| canonical_public_https_url(url.as_str()))
        else {
            skipped += 1;
            continue;
        };
        if title.is_empty() {
            skipped += 1;
            continue;
        }
        add_item(source, &title, &url, &[], None, drafts);
    }
    let added = drafts.len().saturating_sub(before);
    SourceRun {
        source_id: source.id.clone(),
        source_url: source.url.clone(),
        kind: source.kind,
        status: if seen == 0 {
            SourceStatus::ParseError {
                reason: "the configured index selector matched no publication links".into(),
            }
        } else {
            SourceStatus::Complete
        },
        items_seen: seen,
        candidates_emitted: added,
        skipped_without_title_or_https_link: skipped,
        charset_used: Some(charset),
        warning: if seen == 0 {
            Some("The index loaded, but its configured selector returned no entries.".into())
        } else if exceeded_limit && !source.select_last_items {
            Some(format!(
                "More than {item_limit} entries matched; the configured item limit was applied."
            ))
        } else if has_next_page {
            Some(
                "The index advertises another or older page; only this configured response was scanned."
                    .into(),
            )
        } else if skipped > 0 {
            Some(
                "Some index links were skipped because they lacked a title or public HTTPS URL."
                    .into(),
            )
        } else {
            None
        },
    }
}

fn has_next_page_link(document: &Html) -> bool {
    let selector = Selector::parse("a, link").expect("static pagination selector is valid");
    document.select(&selector).any(|element| {
        let value = element.value();
        if value.attr("rel").is_some_and(|rel| {
            rel.split_ascii_whitespace()
                .any(|token| token.eq_ignore_ascii_case("next"))
        }) {
            return true;
        }
        let class_is_pagination = value.attr("class").is_some_and(|classes| {
            classes.split_ascii_whitespace().any(|class| {
                let class = class.to_ascii_lowercase();
                matches!(
                    class.as_str(),
                    "next"
                        | "next-page"
                        | "next_page"
                        | "nextpostslink"
                        | "older"
                        | "older-posts"
                        | "older_posts"
                ) || ((class.contains("pagination") || class.starts_with("nav-"))
                    && (class.contains("next") || class.contains("older")))
            })
        });
        if class_is_pagination {
            return true;
        }
        let text = element.text().collect::<String>();
        [
            value.attr("aria-label"),
            value.attr("title"),
            Some(text.as_str()),
        ]
        .into_iter()
        .flatten()
        .any(|label| {
            let normalized = clean_text(label).to_ascii_lowercase();
            matches!(
                normalized.as_str(),
                "next"
                    | "next page"
                    | "next posts"
                    | "older"
                    | "older posts"
                    | "הבא"
                    | "העמוד הבא"
                    | "הבא עמוד"
            ) || ((normalized.contains("next") || normalized.contains("older"))
                && (normalized.contains("page")
                    || normalized.contains("posts")
                    || normalized.contains("entries")))
                || (normalized.contains("הבא") && normalized.contains("עמוד"))
        })
    })
}

fn add_item(
    source: &Source,
    title: &str,
    item_url: &str,
    authors: &[String],
    date: Option<&str>,
    drafts: &mut BTreeMap<String, CandidateDraft>,
) {
    if drafts.len() >= MAX_CANDIDATES && !drafts.contains_key(item_url) {
        return;
    }
    let draft = drafts.entry(item_url.to_owned()).or_default();
    let title = clean_text(title);
    if draft.title.is_empty() {
        draft.title = title;
        draft.url = item_url.to_owned();
    } else if draft.title != title {
        draft.alternate_titles.insert(title);
    }
    for author in authors {
        let author = clean_text(author);
        if !author.is_empty() {
            draft.authors.insert(author);
        }
    }
    draft.languages.insert(source.language.clone());
    if let Some(date) = date {
        if !date.is_empty() {
            draft.dates.insert(date.to_owned());
        }
    }
    draft.discoveries.insert(DiscoveryProvenance {
        source_id: source.id.clone(),
        source_name: source.name.clone(),
        source_url: source.url.clone(),
        kind: source.kind,
        scope: source.scope.clone(),
        eligibility_rule: source.eligibility_rule.clone(),
        publication_date_from_feed: source.publication_date_from_feed,
    });
}

fn candidate(url: String, mut draft: CandidateDraft) -> Candidate {
    let id = hex::encode(Sha256::digest(url.as_bytes()));
    let mut review_flags = vec![
        ReviewFlag::HalakhicSubstanceAndScopeUnconfirmed,
        ReviewFlag::FullTextAndCitationsNotReviewed,
    ];
    if draft.authors.is_empty() {
        review_flags.push(ReviewFlag::AuthorNotEstablished);
    }
    if draft.dates.is_empty() {
        review_flags.push(ReviewFlag::PublicationDateNotEstablished);
    }
    if draft.dates.len() > 1 {
        review_flags.push(ReviewFlag::ConflictingPublicationDates);
    }
    let date =
        (draft.dates.len() == 1).then(|| draft.dates.iter().next().expect("one date").clone());
    let alternate_publication_dates: Vec<String> = draft
        .dates
        .iter()
        .filter(|observed| Some(observed.as_str()) != date.as_deref())
        .cloned()
        .collect();
    let mut discoveries: Vec<_> = draft.discoveries.iter().cloned().collect();
    discoveries.sort();
    Candidate {
        candidate_id: format!("hva-{}", &id[..24]),
        title: std::mem::take(&mut draft.title),
        alternate_titles: draft.alternate_titles.into_iter().collect(),
        url,
        authors: draft.authors.into_iter().collect(),
        languages: draft.languages.into_iter().collect(),
        publication_date: date,
        alternate_publication_dates,
        discoveries,
        editorial_review_required: true,
        review_flags,
    }
}

fn canonical_public_https_url(value: &str) -> Option<String> {
    let mut url = Url::parse(value).ok()?;
    if url.scheme() != "https"
        || url.host_str().is_none()
        || !url.username().is_empty()
        || url.password().is_some()
        || is_private_host(&url)
    {
        return None;
    }
    url.set_fragment(None);
    let retained: Vec<(String, String)> = url
        .query_pairs()
        .filter(|(key, _)| {
            let key = key.to_ascii_lowercase();
            !key.starts_with("utm_")
                && key != "fbclid"
                && key != "gclid"
                && key != "mc_cid"
                && key != "mc_eid"
        })
        .map(|(key, value)| (key.into_owned(), value.into_owned()))
        .collect();
    if url.query().is_some() {
        url.set_query(None);
        if !retained.is_empty() {
            url.query_pairs_mut().extend_pairs(retained);
        }
    }
    Some(url.into())
}

fn clean_text(value: &str) -> String {
    value.split_whitespace().collect::<Vec<_>>().join(" ")
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Read;

    use encoding_rs::WINDOWS_1255;

    const RSS: &str = include_str!("../tests/fixtures/rss_fixture.xml");

    const ATOM: &str = r#"<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><id>urn:example:feed</id><title>Example Journal</title>
<author><name>Institution Example</name></author>
<entry><id>urn:example:two</id><title>הלכות שבת: פרק חדש</title><published>2026-12-19T08:20:00Z</published><link rel="alternate" href="https://journal.example.org/paper/two"/><content>not emitted</content></entry>
</feed>"#;

    fn source(kind: SourceKind, url: &str) -> Source {
        Source {
            id: "fixture".into(),
            name: "Fixture".into(),
            kind,
            url: url.into(),
            language: "mixed".into(),
            scope: "test-only fixture".into(),
            eligibility_rule: "review fixture metadata".into(),
            publication_date_from_feed: true,
            max_items: None,
            select_last_items: false,
            item_selector: (kind == SourceKind::HtmlIndex).then(|| "a.entry".into()),
            fallback_charset: None,
        }
    }

    fn config(sources: Vec<Source>) -> SourceConfig {
        SourceConfig {
            schema_version: CONFIG_SCHEMA_VERSION,
            sources,
        }
    }

    #[test]
    fn rss_metadata_does_not_export_summaries_or_bodies() {
        let feed = feed_rs::parser::parse(RSS.as_bytes()).unwrap();
        let mut drafts = BTreeMap::new();
        let config = config(vec![source(
            SourceKind::Rss,
            "https://journal.example.org/feed.xml",
        )]);
        let run = add_feed(&config.sources[0], &feed, &mut drafts);
        let report = DiscoveryReport {
            schema_version: REPORT_SCHEMA_VERSION,
            candidate_count: drafts.len(),
            configured_responses_complete: true,
            coverage_scope: "test fixtures cover configured endpoint responses only",
            sources: vec![run],
            candidates: drafts
                .into_iter()
                .map(|(url, draft)| candidate(url, draft))
                .collect(),
        };
        let json = serde_json::to_string(&report).unwrap();
        assert!(json.contains("Example Responsum and Source Analysis"));
        assert!(json.contains("https://journal.example.org/articles/responsum-1"));
        assert!(json.contains("2026-12-18"));
        assert!(json.contains("Rabbi Example"));
        assert!(!json.contains("synthetic fixture body"));
        assert!(json.contains("\"configured_responses_complete\":true"));
        assert_eq!(report.candidates.len(), 1);
        assert!(configured_responses_complete(&report));
        assert!(report.candidates[0].editorial_review_required);

        let mut partial_metadata = report.clone();
        partial_metadata.sources[0].skipped_without_title_or_https_link = 1;
        assert!(!configured_responses_complete(&partial_metadata));
    }

    #[test]
    fn feed_with_some_unusable_entries_is_not_configured_responses_complete() {
        let feed = feed_rs::parser::parse(&br#"<?xml version="1.0"?><rss version="2.0"><channel><title>Review</title><link>https://journal.example.org/</link><description>Fixture</description><item><title>Complete article</title><link>https://journal.example.org/article</link></item><item><title>Entry without publication link</title></item></channel></rss>"#[..])
        .unwrap();
        let mut drafts = BTreeMap::new();
        let config = config(vec![source(
            SourceKind::Rss,
            "https://journal.example.org/feed.xml",
        )]);
        let run = add_feed(&config.sources[0], &feed, &mut drafts);
        assert_eq!(run.candidates_emitted, 1);
        assert_eq!(run.skipped_without_title_or_https_link, 1);
        assert!(run.warning.is_some());
        let report = DiscoveryReport {
            schema_version: REPORT_SCHEMA_VERSION,
            candidate_count: drafts.len(),
            configured_responses_complete: false,
            coverage_scope: "test fixtures cover configured endpoint responses only",
            sources: vec![run],
            candidates: drafts
                .into_iter()
                .map(|(url, draft)| candidate(url, draft))
                .collect(),
        };
        assert!(!configured_responses_complete(&report));
    }

    #[test]
    fn atom_feed_publisher_is_not_misreported_as_item_author() {
        let feed = feed_rs::parser::parse(ATOM.as_bytes()).unwrap();
        let mut drafts = BTreeMap::new();
        let config = config(vec![source(
            SourceKind::Atom,
            "https://journal.example.org/atom",
        )]);
        let run = add_feed(&config.sources[0], &feed, &mut drafts);
        assert_eq!(run.candidates_emitted, 1);
        let (_, draft) = drafts.into_iter().next().unwrap();
        assert_eq!(draft.title, "הלכות שבת: פרק חדש");
        assert!(draft.authors.is_empty());
        assert!(
            draft
                .discoveries
                .iter()
                .any(|discovery| discovery.source_name == "Fixture")
        );
        assert_eq!(draft.dates.into_iter().collect::<Vec<_>>(), ["2026-12-19"]);
    }

    #[test]
    fn author_contact_addresses_are_not_exported_as_names() {
        assert_eq!(
            safe_author_name("Rabbi Example"),
            Some("Rabbi Example".into())
        );
        assert_eq!(safe_author_name("editor@example.org"), None);
        assert_eq!(safe_author_name("Rabbi Example <editor@example.org>"), None);
    }

    #[test]
    fn catalog_entry_timestamp_is_not_called_publication_date() {
        let feed = feed_rs::parser::parse(ATOM.as_bytes()).unwrap();
        let catalog_source = Source {
            publication_date_from_feed: false,
            ..source(SourceKind::Atom, "https://catalog.example.org/new")
        };
        let mut drafts = BTreeMap::new();

        let run = add_feed(&catalog_source, &feed, &mut drafts);
        let (_, draft) = drafts.into_iter().next().unwrap();
        let item = candidate("https://journal.example.org/paper/two".into(), draft);

        assert_eq!(run.candidates_emitted, 1);
        assert!(item.publication_date.is_none());
        assert!(
            item.review_flags
                .contains(&ReviewFlag::PublicationDateNotEstablished)
        );
        assert!(!item.discoveries[0].publication_date_from_feed);
    }

    #[test]
    fn feed_kind_must_match_its_configuration() {
        let rss = feed_rs::parser::parse(RSS.as_bytes()).unwrap();
        let atom = feed_rs::parser::parse(ATOM.as_bytes()).unwrap();

        assert!(feed_matches_kind(SourceKind::Rss, &rss));
        assert!(feed_matches_kind(SourceKind::Atom, &atom));
        assert!(!feed_matches_kind(SourceKind::Rss, &atom));
        assert!(!feed_matches_kind(SourceKind::Atom, &rss));
    }

    #[test]
    fn duplicate_links_merge_provenance_and_keep_one_stable_id() {
        let config = config(vec![
            source(SourceKind::Rss, "https://one.example.org/feed"),
            Source {
                id: "second".into(),
                name: "Second".into(),
                url: "https://two.example.org/feed".into(),
                ..source(SourceKind::Rss, "https://two.example.org/feed")
            },
        ]);
        let feed = feed_rs::parser::parse(RSS.as_bytes()).unwrap();
        let mut drafts = BTreeMap::new();
        add_feed(&config.sources[0], &feed, &mut drafts);
        let mut duplicate = feed.clone();
        duplicate.entries[0].links[0].href =
            "https://journal.example.org/articles/responsum-1".into();
        add_feed(&config.sources[1], &duplicate, &mut drafts);
        let mut candidates: Vec<_> = drafts
            .into_iter()
            .map(|(url, draft)| candidate(url, draft))
            .collect();
        candidates.sort_by(|a, b| a.candidate_id.cmp(&b.candidate_id));
        assert_eq!(candidates.len(), 1);
        assert_eq!(candidates[0].discoveries.len(), 2);
        assert!(candidates[0].url.ends_with("/articles/responsum-1"));
        assert!(!candidates[0].url.contains("utm_"));
        let expected_id = format!(
            "hva-{}",
            &hex::encode(Sha256::digest(
                b"https://journal.example.org/articles/responsum-1"
            ))[..24]
        );
        assert_eq!(candidates[0].candidate_id, expected_id);
    }

    #[test]
    fn cp1255_index_fallback_decodes_hebrew_without_guessing_global_charset() {
        let html = "<html><body><a class='entry' href='?page=1'>המעין</a></body></html>";
        let bytes = WINDOWS_1255.encode(html).0.into_owned();
        let source = Source {
            fallback_charset: Some("windows-1255".into()),
            ..source(SourceKind::HtmlIndex, "https://journal.example.org/current")
        };
        let (decoded, charset, errors) = decode_html(&source, "text/html", &bytes);
        assert!(decoded.contains("המעין"));
        assert_eq!(charset, "windows-1255");
        assert!(!errors);
    }

    #[test]
    fn html_index_uses_exact_selected_link_and_records_provenance() {
        let source = source(
            SourceKind::HtmlIndex,
            "https://journal.example.org/current/",
        );
        let mut drafts = BTreeMap::new();
        let run = add_html_index(
            &source,
            "<html><body><a class='entry' href='../volume/12.pdf'>Journal volume twelve</a><a href='https://other.example'>ignored</a></body></html>",
            "utf-8".into(),
            &mut drafts,
        );
        assert_eq!(run.status, SourceStatus::Complete);
        assert_eq!(run.candidates_emitted, 1);
        let (_, draft) = drafts.into_iter().next().unwrap();
        assert_eq!(draft.url, "https://journal.example.org/volume/12.pdf");
        assert_eq!(draft.discoveries.len(), 1);
    }

    #[test]
    fn html_index_can_select_latest_matching_item_from_the_end() {
        let mut source = source(SourceKind::HtmlIndex, "https://journal.example.org/issues/");
        source.max_items = Some(1);
        source.select_last_items = true;
        let mut drafts = BTreeMap::new();
        let run = add_html_index(
            &source,
            "<a class='entry' href='/volume/148.pdf'>Issue 148</a><a class='entry' href='/volume/153.pdf'>Issue 153</a>",
            "utf-8".into(),
            &mut drafts,
        );

        assert_eq!(run.items_seen, 1);
        assert_eq!(run.candidates_emitted, 1);
        assert!(run.warning.is_none());
        let draft = drafts.values().next().unwrap();
        assert_eq!(draft.title, "Issue 153");
        assert_eq!(draft.url, "https://journal.example.org/volume/153.pdf");
    }

    #[test]
    fn html_index_with_next_page_is_not_reported_complete() {
        let source = source(
            SourceKind::HtmlIndex,
            "https://journal.example.org/current/",
        );
        let mut drafts = BTreeMap::new();
        let run = add_html_index(
            &source,
            "<html><body><a class='entry' href='/article/1'>Article one</a><a rel='next' href='?page=2'>Next page</a></body></html>",
            "utf-8".into(),
            &mut drafts,
        );
        let report = DiscoveryReport {
            schema_version: REPORT_SCHEMA_VERSION,
            candidate_count: drafts.len(),
            configured_responses_complete: false,
            coverage_scope: "test fixtures cover configured endpoint responses only",
            sources: vec![run.clone()],
            candidates: drafts
                .into_iter()
                .map(|(url, draft)| candidate(url, draft))
                .collect(),
        };

        assert!(
            run.warning
                .as_deref()
                .unwrap()
                .contains("another or older page")
        );
        assert!(!configured_responses_complete(&report));
    }

    #[test]
    fn article_title_with_next_word_does_not_look_paginated() {
        let source = source(
            SourceKind::HtmlIndex,
            "https://journal.example.org/current/",
        );
        let mut drafts = BTreeMap::new();
        let run = add_html_index(
            &source,
            "<html><body><a class='entry' href='/article/1'>Next-generation legal analysis</a></body></html>",
            "utf-8".into(),
            &mut drafts,
        );

        assert_eq!(run.status, SourceStatus::Complete);
        assert!(run.warning.is_none());
        assert_eq!(run.candidates_emitted, 1);
    }

    #[test]
    fn private_or_non_https_links_are_rejected() {
        assert!(canonical_public_https_url("http://journal.example.org/article").is_none());
        assert!(canonical_public_https_url("https://localhost/article").is_none());
        assert!(canonical_public_https_url("https://127.0.0.1/article").is_none());
        assert!(canonical_public_https_url("https://journal.example.org/article").is_some());
    }

    #[test]
    fn invalid_or_inaccessible_source_results_never_count_as_configured_responses_complete() {
        let report = DiscoveryReport {
            schema_version: REPORT_SCHEMA_VERSION,
            candidate_count: 0,
            configured_responses_complete: false,
            coverage_scope: "test fixtures cover configured endpoint responses only",
            sources: vec![SourceRun {
                source_id: "dead".into(),
                source_url: "https://example.org/not-feed".into(),
                kind: SourceKind::Rss,
                status: SourceStatus::HttpError { status_code: 403 },
                items_seen: 0,
                candidates_emitted: 0,
                skipped_without_title_or_https_link: 0,
                charset_used: None,
                warning: Some("coverage incomplete".into()),
            }],
            candidates: vec![],
        };
        assert!(!configured_responses_complete(&report));
    }

    #[test]
    fn zero_candidates_never_count_as_configured_responses_complete() {
        let report = DiscoveryReport {
            schema_version: REPORT_SCHEMA_VERSION,
            candidate_count: 0,
            configured_responses_complete: false,
            coverage_scope: "test fixtures cover configured endpoint responses only",
            sources: vec![SourceRun {
                source_id: "empty".into(),
                source_url: "https://example.org/feed".into(),
                kind: SourceKind::Rss,
                status: SourceStatus::Complete,
                items_seen: 0,
                candidates_emitted: 0,
                skipped_without_title_or_https_link: 0,
                charset_used: None,
                warning: None,
            }],
            candidates: vec![],
        };
        assert!(!configured_responses_complete(&report));
    }

    #[test]
    fn a_truncated_source_is_not_configured_responses_complete() {
        let report = DiscoveryReport {
            schema_version: REPORT_SCHEMA_VERSION,
            candidate_count: 1,
            configured_responses_complete: false,
            coverage_scope: "test fixtures cover configured endpoint responses only",
            sources: vec![SourceRun {
                source_id: "limited-index".into(),
                source_url: "https://example.org/issues".into(),
                kind: SourceKind::HtmlIndex,
                status: SourceStatus::Complete,
                items_seen: 20,
                candidates_emitted: 1,
                skipped_without_title_or_https_link: 0,
                charset_used: Some("utf-8".into()),
                warning: Some(
                    "More than 20 entries matched; the configured item limit was applied.".into(),
                ),
            }],
            candidates: vec![Candidate {
                candidate_id: "limited-index:book".into(),
                title: "A new book".into(),
                alternate_titles: vec![],
                url: "https://example.org/book".into(),
                authors: vec![],
                languages: vec!["en".into()],
                publication_date: None,
                alternate_publication_dates: vec![],
                discoveries: vec![],
                editorial_review_required: true,
                review_flags: vec![ReviewFlag::FullTextAndCitationsNotReviewed],
            }],
        };
        assert!(!configured_responses_complete(&report));
    }

    #[test]
    fn local_http_fixture_keeps_403_and_dead_route_failures_explicit() {
        use std::io::Write;
        use std::net::TcpListener;
        use std::thread;

        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let address = listener.local_addr().unwrap();
        let server = thread::spawn(move || {
            let (mut stream, _) = listener.accept().unwrap();
            let mut request = [0_u8; 1024];
            let _ = stream.read(&mut request);
            stream
                .write_all(
                    b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
                )
                .unwrap();
        });
        let forbidden_source = source(SourceKind::Rss, &format!("http://{address}/feed"));
        let agent: ureq::Agent = ureq::Agent::config_builder()
            .timeout_global(Some(Duration::from_secs(2)))
            .max_redirects(0)
            .build()
            .into();
        assert!(matches!(
            fetch(&agent, &forbidden_source),
            Err(FetchError::Http(403))
        ));
        server.join().unwrap();

        let dead_listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let dead_address = dead_listener.local_addr().unwrap();
        drop(dead_listener);
        let dead_source = source(SourceKind::Rss, &format!("http://{dead_address}/dead"));
        assert!(matches!(
            fetch(&agent, &dead_source),
            Err(FetchError::Network)
        ));
    }

    #[test]
    fn config_rejects_duplicate_ids_plain_http_embedded_credentials_and_bad_css() {
        let good = source(SourceKind::Rss, "https://journal.example.org/feed.xml");
        let error = validate_config(&config(vec![good.clone(), good])).unwrap_err();
        assert!(error.contains("unique"));
        let insecure = source(SourceKind::Rss, "http://journal.example.org/feed.xml");
        assert!(
            validate_config(&config(vec![insecure]))
                .unwrap_err()
                .contains("HTTPS")
        );
        let mut embedded = source(SourceKind::Rss, "https://journal.example.org/feed.xml");
        embedded.url = "https://user:secret@journal.example.org/feed.xml".into();
        assert!(validate_config(&config(vec![embedded])).is_err());
        let mut bad_css = source(SourceKind::HtmlIndex, "https://journal.example.org/current");
        bad_css.item_selector = Some("a:not(".into());
        assert!(validate_config(&config(vec![bad_css])).is_err());
        let mut no_tail_limit =
            source(SourceKind::HtmlIndex, "https://journal.example.org/current");
        no_tail_limit.select_last_items = true;
        assert!(
            validate_config(&config(vec![no_tail_limit]))
                .unwrap_err()
                .contains("max_items")
        );
        let mut feed_tail_limit = source(SourceKind::Rss, "https://journal.example.org/feed.xml");
        feed_tail_limit.select_last_items = true;
        assert!(
            validate_config(&config(vec![feed_tail_limit]))
                .unwrap_err()
                .contains("HTML-only settings")
        );
        assert!(
            parse_config("schema_version = [")
                .unwrap_err()
                .contains("line")
        );
    }
}
