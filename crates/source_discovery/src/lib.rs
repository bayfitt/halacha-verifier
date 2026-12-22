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
use quick_xml::events::Event;
use quick_xml::name::ResolveResult;
use quick_xml::reader::NsReader;
use scraper::{Html, Selector};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use url::Url;

pub const CONFIG_SCHEMA_VERSION: u32 = 2;
pub const REPORT_SCHEMA_VERSION: u32 = 5;
const MAX_SOURCES: usize = 20;
const MAX_ITEMS_PER_SOURCE: usize = 500;
const MAX_CANDIDATES: usize = MAX_SOURCES * MAX_ITEMS_PER_SOURCE;
const MAX_FEED_PAGES: usize = 20;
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

/// One public publisher, journal index, RSS feed, Atom feed, or manual source.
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
    /// Optional deterministic query-page traversal for feeds that omit `rel=next`.
    #[serde(default)]
    pub pagination: Option<FeedPagination>,
}

/// A publisher-specific RSS/Atom paging convention. The first page is the
/// configured URL; subsequent pages use the 1-based `query_parameter` value.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FeedPagination {
    pub query_parameter: String,
    pub page_size: usize,
    pub max_pages: usize,
}

/// Supported public source kinds. Automated kinds expose publication metadata;
/// manual-review sources are recorded without an HTTP request.
#[derive(Debug, Clone, Copy, Eq, PartialEq, Ord, PartialOrd, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceKind {
    Rss,
    Atom,
    HtmlIndex,
    /// A bounded source known to editors but not automatically fetched.
    ManualReview,
}

/// The reproducible output from one scan.
#[derive(Debug, Clone, Serialize)]
pub struct DiscoveryReport {
    pub schema_version: u32,
    pub candidate_count: usize,
    /// Whether every automatically fetched response was parsed without observed
    /// omissions. Manual-review sources remain visible but are not covered by this
    /// automated completeness flag. This never means the whole publisher archive
    /// or field is covered.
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
    /// The configured source is intentionally not fetched automatically.
    ManualReviewRequired {
        reason: String,
    },
    HttpError {
        status_code: u16,
    },
    NetworkError {
        reason: String,
    },
    ParseError {
        reason: String,
    },
}

/// A candidate retains exact publication and discovery URLs with their provenance.
#[derive(Debug, Clone, Serialize)]
pub struct Candidate {
    pub candidate_id: String,
    pub title: String,
    pub alternate_titles: Vec<String>,
    pub url: String,
    /// Legacy feed-author summary. Values are unverified; use `contributors`.
    pub authors: Vec<String>,
    /// Applies to the legacy `authors`, `publication_date`, and alternate-date
    /// summaries. The scanner can currently emit only feed-observed metadata.
    pub legacy_summary_status: MetadataVerificationStatus,
    pub contributors: Vec<ContributorObservation>,
    pub languages: Vec<String>,
    /// Legacy convenience summary, present only when one feed-observed date was
    /// found. It is never a publisher-page verification.
    pub publication_date: Option<String>,
    /// Legacy feed-observed summary values; see `publication_date_observations`.
    pub alternate_publication_dates: Vec<String>,
    pub publication_date_observations: Vec<PublicationDateObservation>,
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
    /// The source-scoped RSS GUID or Atom entry ID, when it is safe to retain.
    pub upstream_entry_id: Option<String>,
    pub kind: SourceKind,
    pub scope: String,
    pub eligibility_rule: String,
    pub publication_date_from_feed: bool,
}

/// How a metadata value was established. Discovery currently emits only
/// `FeedObserved`; `PublisherPageVerified` is reserved for explicit review.
#[derive(Debug, Clone, Copy, Eq, PartialEq, Ord, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MetadataVerificationStatus {
    FeedObserved,
    PublisherPageVerified,
}

/// Contributor categories needed to distinguish people, institutions and
/// publication roles. A feed author label alone does not establish personhood.
#[derive(Debug, Clone, Copy, Eq, PartialEq, Ord, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ContributorKind {
    Human,
    Institution,
    Publisher,
    Editor,
    Unknown,
}

/// The role attached to a contributor by the available metadata.
#[derive(Debug, Clone, Copy, Eq, PartialEq, Ord, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ContributorRole {
    Author,
    Publisher,
    Editor,
    Unknown,
}

/// A source-bound contributor observation. Feed labels remain unverified until
/// an explicit first-party page review is recorded.
#[derive(Debug, Clone, Eq, PartialEq, Ord, PartialOrd, Serialize)]
pub struct ContributorObservation {
    pub name: String,
    pub role: ContributorRole,
    pub kind: ContributorKind,
    pub source_id: String,
    /// The exact configured or paginated feed response that carried this label.
    pub source_url: String,
    /// The explicit RSS GUID or Atom ID from the feed entry, when present and safe.
    pub upstream_entry_id: Option<String>,
    /// The publication URL selected from this exact feed entry.
    pub feed_entry_url: String,
    /// Retained for compatibility; this is the candidate publication URL.
    pub evidence_url: String,
    pub verification_status: MetadataVerificationStatus,
}

/// Which feed date field yielded an observed date.
#[derive(Debug, Clone, Copy, Eq, PartialEq, Ord, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PublicationDateField {
    FeedPublished,
}

/// A source-bound publication-date observation. The scanner does not fetch or
/// verify the linked publication page, so generated records are feed-observed.
#[derive(Debug, Clone, Eq, PartialEq, Ord, PartialOrd, Serialize)]
pub struct PublicationDateObservation {
    pub source_id: String,
    /// Normalized calendar date parsed by feed-rs. None means the feed supplied
    /// timestamp text that the parser could not interpret as a date.
    pub value: Option<String>,
    /// Exact text inside the source feed's RSS `pubDate` or Atom `published` tag.
    pub raw_timestamp: Option<String>,
    pub source_field: PublicationDateField,
    /// The exact configured or paginated feed response that carried this date.
    pub source_url: String,
    /// The publication URL selected from this exact feed entry.
    pub upstream_entry_id: Option<String>,
    pub feed_entry_url: String,
    /// Retained for compatibility; this is the candidate publication URL.
    pub evidence_url: String,
    pub verification_status: MetadataVerificationStatus,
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
    contributors: BTreeSet<ContributorObservation>,
    languages: BTreeSet<String>,
    dates: BTreeSet<String>,
    date_observations: BTreeSet<PublicationDateObservation>,
    discoveries: BTreeSet<DiscoveryProvenance>,
}

/// Parse and validate a TOML source list.
pub fn parse_config(contents: &str) -> Result<SourceConfig, String> {
    let config: SourceConfig = toml::from_str(contents)
        .map_err(|error| format!("source configuration is invalid TOML: {error}"))?;
    validate_config(&config)?;
    Ok(config)
}

/// Fetch every configured public metadata endpoint except manual-review sources,
/// which are recorded without an HTTP request. An endpoint failure is recorded in
/// the report and does not conceal successful coverage of other endpoints.
pub fn discover(config: &SourceConfig) -> Result<DiscoveryReport, String> {
    validate_config(config)?;
    let agent = discovery_agent();
    let mut source_runs = Vec::with_capacity(config.sources.len());
    let mut drafts = BTreeMap::<String, CandidateDraft>::new();

    for source in &config.sources {
        if source.kind == SourceKind::ManualReview {
            source_runs.push(SourceRun {
                source_id: source.id.clone(),
                source_url: source.url.clone(),
                kind: source.kind,
                status: SourceStatus::ManualReviewRequired {
                    reason: "publisher access conditions require a person to review this source".into(),
                },
                items_seen: 0,
                candidates_emitted: 0,
                skipped_without_title_or_https_link: 0,
                charset_used: None,
                warning: Some(
                    "No automated request was made; this bounded source still requires manual review.".into(),
                ),
            });
            continue;
        }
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
            Err(FetchError::Redirect(code)) => {
                source_runs.push(SourceRun {
                    source_id: source.id.clone(),
                    source_url: source.url.clone(),
                    kind: source.kind,
                    status: SourceStatus::HttpError { status_code: code },
                    items_seen: 0,
                    candidates_emitted: 0,
                    skipped_without_title_or_https_link: 0,
                    charset_used: None,
                    warning: Some(
                        "The endpoint redirected; automatic redirects are disabled so every destination can be checked before connecting.".into(),
                    ),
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
                source_runs.push(add_feed_pages(source, &feed, &body, &agent, &mut drafts));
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
            SourceKind::ManualReview => unreachable!("manual-review sources are skipped above"),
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

fn discovery_agent() -> ureq::Agent {
    let client_config = ureq::Agent::config_builder()
        .user_agent(USER_AGENT)
        .timeout_global(Some(REQUEST_TIMEOUT))
        // A proxy can resolve destinations on the application's behalf and bypass
        // PublicResolver's private-address checks. Never inherit ambient proxy env.
        .proxy(None)
        .https_only(true)
        .max_redirects(0)
        .max_redirects_will_error(false)
        .build();
    ureq::Agent::with_parts(
        client_config,
        ureq::unversioned::transport::DefaultConnector::new(),
        PublicResolver,
    )
}

/// Return whether every automatically fetched endpoint response was parsed, no
/// response reported an observed omission, and the scan returned at least one
/// candidate. Manual-review sources are recorded but do not count as automated
/// responses. At least one automatically fetched source must be configured, so a
/// manual-only list cannot pass vacuously. A true result remains bounded by
/// `coverage_scope` and is not an exhaustive catalog or publication census.
pub fn configured_responses_complete(report: &DiscoveryReport) -> bool {
    report.candidate_count > 0
        && !report.sources.is_empty()
        && report
            .sources
            .iter()
            .any(|source| source.kind != SourceKind::ManualReview)
        && report
            .sources
            .iter()
            .all(|source| match (&source.kind, &source.status) {
                (SourceKind::ManualReview, SourceStatus::ManualReviewRequired { .. }) => {
                    source.items_seen == 0 && source.candidates_emitted == 0
                }
                (SourceKind::ManualReview, _) => false,
                (_, SourceStatus::Complete) => {
                    source.warning.is_none() && source.skipped_without_title_or_https_link == 0
                }
                _ => false,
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
                if source.pagination.is_some() {
                    return Err(format!(
                        "source {} has feed-only pagination settings on an HTML index",
                        source.id
                    ));
                }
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
                if let Some(pagination) = &source.pagination {
                    if pagination.query_parameter.is_empty()
                        || pagination.query_parameter.len() > 64
                        || !pagination.query_parameter.bytes().all(|byte| {
                            byte.is_ascii_lowercase()
                                || byte.is_ascii_digit()
                                || byte == b'_'
                                || byte == b'-'
                        })
                        || pagination.page_size == 0
                        || pagination.page_size > MAX_ITEMS_PER_SOURCE
                        || pagination.max_pages == 0
                        || pagination.max_pages > MAX_FEED_PAGES
                    {
                        return Err(format!(
                            "source {} has invalid feed pagination settings",
                            source.id
                        ));
                    }
                    if url
                        .query_pairs()
                        .any(|(name, _)| name == pagination.query_parameter)
                    {
                        return Err(format!(
                            "source {} URL already contains its pagination parameter",
                            source.id
                        ));
                    }
                }
            }
            SourceKind::ManualReview => {
                if source.pagination.is_some()
                    || source.item_selector.is_some()
                    || source.fallback_charset.is_some()
                    || source.max_items.is_some()
                    || source.select_last_items
                {
                    return Err(format!(
                        "source {} has automated feed or HTML settings on a manual-review source",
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
    match url.host() {
        Some(url::Host::Ipv4(ip)) => is_non_public_ip(IpAddr::V4(ip)),
        Some(url::Host::Ipv6(ip)) => is_non_public_ip(IpAddr::V6(ip)),
        Some(url::Host::Domain(host)) => {
            host.eq_ignore_ascii_case("localhost")
                || host.ends_with(".localhost")
                || host.ends_with(".local")
                || host.ends_with(".internal")
                || host.ends_with(".test")
                || host.ends_with(".home.arpa")
                || host.ends_with(".lan")
                || host.ends_with(".onion")
        }
        None => true,
    }
}

fn is_non_public_ip(ip: IpAddr) -> bool {
    match ip {
        IpAddr::V4(ip) => {
            let [a, b, c, _] = ip.octets();
            ip.is_private()
                || ip.is_loopback()
                || ip.is_link_local()
                || ip.is_unspecified()
                || ip.is_multicast()
                || ip.is_broadcast()
                || a == 0
                || a >= 240 // reserved for future use, including 255/8
                || (a == 100 && (64..=127).contains(&b)) // shared address space
                || (a == 192 && b == 0) // IETF protocol assignments
                || (a == 192 && b == 0 && c == 2) // documentation
                || (a == 192 && b == 88 && c == 99) // deprecated 6to4 relay anycast
                || (a == 198 && (b == 18 || b == 19)) // benchmarking
                || (a == 198 && b == 51 && c == 100) // documentation
                || (a == 203 && b == 0 && c == 113) // documentation
        }
        IpAddr::V6(ip) => {
            let segments = ip.segments();
            let global_unicast = (0x2000..=0x3fff).contains(&segments[0]);
            let ietf_protocol_assignment = segments[0] == 0x2001 && segments[1] <= 0x01ff; // 2001::/23
            let benchmarking = segments[0] == 0x2001 && segments[1] == 0x0002 && segments[2] == 0;
            let six_to_four = segments[0] == 0x2002;
            let documentation = (segments[0] == 0x2001 && segments[1] == 0x0db8)
                || (segments[0] == 0x3fff && segments[1] <= 0x0fff); // 2001:db8::/32, 3fff::/20
            ip.is_loopback()
                || ip.is_unspecified()
                || ip.is_unique_local()
                || ip.is_unicast_link_local()
                || ip.is_multicast()
                || ip
                    .to_ipv4_mapped()
                    .is_some_and(|v4| is_non_public_ip(IpAddr::V4(v4)))
                // Reject all IPv6 space outside ordinary global unicast. This
                // excludes both well-known and local-use NAT64 prefixes, plus
                // IPv4-compatible and other transition/translation ranges.
                || !global_unicast
                || ietf_protocol_assignment
                || benchmarking
                || six_to_four
                || documentation
        }
    }
}

#[derive(Debug, Default)]
struct PublicResolver;

impl ureq::unversioned::resolver::Resolver for PublicResolver {
    fn resolve(
        &self,
        uri: &ureq::http::Uri,
        config: &ureq::config::Config,
        timeout: ureq::unversioned::transport::NextTimeout,
    ) -> Result<ureq::unversioned::resolver::ResolvedSocketAddrs, ureq::Error> {
        let addresses = ureq::unversioned::resolver::DefaultResolver::default()
            .resolve(uri, config, timeout)?;
        if addresses
            .iter()
            .any(|address| is_non_public_ip(address.ip()))
        {
            return Err(ureq::Error::HostNotFound);
        }
        Ok(addresses)
    }
}

enum FetchError {
    Http(u16),
    Redirect(u16),
    Network,
}

fn fetch(agent: &ureq::Agent, source: &Source) -> Result<(Vec<u8>, String), FetchError> {
    fetch_url(agent, &source.url)
}

fn fetch_url(agent: &ureq::Agent, url: &str) -> Result<(Vec<u8>, String), FetchError> {
    let mut response = match agent.get(url).call() {
        Ok(response) => response,
        Err(ureq::Error::StatusCode(code)) => return Err(FetchError::Http(code)),
        Err(_) => return Err(FetchError::Network),
    };
    if response.status().is_redirection() {
        return Err(FetchError::Redirect(response.status().as_u16()));
    }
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

fn validate_feed_endpoint(value: &str) -> Option<String> {
    let url = Url::parse(value).ok()?;
    if url.scheme() != "https"
        || url.host_str().is_none()
        || !url.username().is_empty()
        || url.password().is_some()
        || url.fragment().is_some()
        || is_private_host(&url)
    {
        return None;
    }
    Some(url.to_string())
}

fn same_origin(left: &Url, right: &Url) -> bool {
    left.scheme() == right.scheme()
        && left.host_str() == right.host_str()
        && left.port_or_known_default() == right.port_or_known_default()
}

fn advertised_feed_page_url(feed: &Feed, current_url: &str) -> Option<String> {
    let current = Url::parse(current_url).ok()?;
    let link = feed.links.iter().find(|link| {
        link.rel
            .as_deref()
            .is_some_and(|rel| rel.eq_ignore_ascii_case("next"))
    })?;
    let next = current.join(&link.href).ok()?;
    let next_text = validate_feed_endpoint(next.as_str())?;
    let next = Url::parse(&next_text).ok()?;
    same_origin(&current, &next).then_some(next_text)
}

fn numbered_feed_page_url(base_url: &str, parameter: &str, page: usize) -> Option<String> {
    let mut url = Url::parse(base_url).ok()?;
    if url.scheme() != "https"
        || url.host_str().is_none()
        || !url.username().is_empty()
        || url.password().is_some()
        || url.fragment().is_some()
        || is_private_host(&url)
    {
        return None;
    }
    url.query_pairs_mut()
        .append_pair(parameter, &page.to_string());
    Some(url.to_string())
}

#[derive(Debug, Default)]
struct RawFeedEntry {
    upstream_entry_id: Option<String>,
    feed_entry_url: Option<String>,
    raw_timestamp: Option<String>,
}

fn is_core_feed_namespace(namespace: &ResolveResult<'_>, kind: SourceKind) -> bool {
    match (kind, namespace) {
        (SourceKind::Atom, ResolveResult::Bound(namespace)) => {
            namespace.as_ref() == "http://www.w3.org/2005/Atom"
        }
        (SourceKind::Rss, ResolveResult::Unbound) => true,
        (SourceKind::Rss, ResolveResult::Bound(namespace)) => {
            namespace.as_ref() == "http://purl.org/rss/1.0/"
        }
        _ => false,
    }
}

#[derive(Clone, Copy)]
enum RawFeedField {
    Id,
    EntryUrl,
    Timestamp,
}

/// Read only entry identity and publication time text from the original XML.
/// feed-rs intentionally normalizes timestamps and synthesizes IDs for entries
/// with no explicit identifier, so those values cannot be used as raw evidence.
fn extract_raw_feed_entries(xml: &[u8], kind: SourceKind) -> Option<Vec<RawFeedEntry>> {
    let entry_name = match kind {
        SourceKind::Rss => "item",
        SourceKind::Atom => "entry",
        SourceKind::HtmlIndex => return Some(Vec::new()),
        SourceKind::ManualReview => return None,
    };
    let mut reader = NsReader::from_reader(xml);
    reader.config_mut().trim_text(false);
    let mut buffer = Vec::new();
    let mut depth = 0usize;
    let mut current: Option<(usize, RawFeedEntry)> = None;
    let mut capture: Option<(usize, RawFeedField, String)> = None;
    let mut entries = Vec::new();

    loop {
        let (namespace, event) = reader.read_resolved_event_into(&mut buffer).ok()?;
        match event {
            Event::Start(start) => {
                depth += 1;
                let local_name = start.local_name();
                let is_core = is_core_feed_namespace(&namespace, kind);
                if current.is_none() && is_core && local_name.as_ref() == entry_name {
                    let mut entry = RawFeedEntry::default();
                    if kind == SourceKind::Rss {
                        if let Some(about) = start
                            .attributes()
                            .with_checks(false)
                            .filter_map(Result::ok)
                            .find(|attribute| {
                                let (namespace, local_name) =
                                    reader.resolver().resolve_attribute(attribute.key);
                                local_name.as_ref() == "about"
                                    && matches!(namespace, ResolveResult::Bound(ns)
                                        if ns.as_ref() == "http://www.w3.org/1999/02/22-rdf-syntax-ns#")
                            })
                            .and_then(|attribute| {
                                attribute
                                    .normalized_value(quick_xml::XmlVersion::Implicit1_0)
                                    .ok()
                            })
                        {
                            entry.upstream_entry_id = Some(about.into_owned());
                        }
                    }
                    current = Some((depth, entry));
                } else if is_core
                    && let Some((entry_depth, _)) = current.as_ref()
                    && depth == entry_depth + 1
                {
                    let field = match (kind, local_name.as_ref()) {
                        (SourceKind::Rss, "guid") | (SourceKind::Atom, "id") => {
                            Some(RawFeedField::Id)
                        }
                        (SourceKind::Rss, "pubDate") | (SourceKind::Atom, "published") => {
                            Some(RawFeedField::Timestamp)
                        }
                        (SourceKind::Rss, "link") | (SourceKind::Atom, "link") => {
                            let mut rel = None;
                            let mut href = None;
                            for attribute in
                                start.attributes().with_checks(false).filter_map(Result::ok)
                            {
                                match attribute.key.local_name().as_ref() {
                                    "rel" => {
                                        rel = attribute
                                            .normalized_value(quick_xml::XmlVersion::Implicit1_0)
                                            .ok()
                                            .map(|value| value.into_owned())
                                    }
                                    "href" => {
                                        href = attribute
                                            .normalized_value(quick_xml::XmlVersion::Implicit1_0)
                                            .ok()
                                            .map(|value| value.into_owned())
                                    }
                                    _ => {}
                                }
                            }
                            if kind == SourceKind::Atom
                                && rel
                                    .as_deref()
                                    .is_some_and(|value| !value.eq_ignore_ascii_case("alternate"))
                            {
                                None
                            } else if let Some(href) = href {
                                if let Some((_, entry)) = current.as_mut() {
                                    entry.feed_entry_url.get_or_insert(href);
                                }
                                None
                            } else {
                                Some(RawFeedField::EntryUrl)
                            }
                        }
                        _ => None,
                    };
                    if let Some(field) = field {
                        capture = Some((depth, field, String::new()));
                    }
                }
            }
            Event::Empty(start) => {
                let local_name = start.local_name();
                let is_core = is_core_feed_namespace(&namespace, kind);
                if current.is_none() && is_core && local_name.as_ref() == entry_name {
                    entries.push(RawFeedEntry::default());
                } else if is_core
                    && let Some((entry_depth, entry)) = current.as_mut()
                    && depth == *entry_depth
                    && kind == SourceKind::Atom
                    && local_name.as_ref() == "link"
                {
                    let mut rel = None;
                    let mut href = None;
                    for attribute in start.attributes().with_checks(false).filter_map(Result::ok) {
                        match attribute.key.local_name().as_ref() {
                            "rel" => {
                                rel = attribute
                                    .normalized_value(quick_xml::XmlVersion::Implicit1_0)
                                    .ok()
                                    .map(|value| value.into_owned())
                            }
                            "href" => {
                                href = attribute
                                    .normalized_value(quick_xml::XmlVersion::Implicit1_0)
                                    .ok()
                                    .map(|value| value.into_owned())
                            }
                            _ => {}
                        }
                    }
                    if rel
                        .as_deref()
                        .is_none_or(|value| value.eq_ignore_ascii_case("alternate"))
                    {
                        if let Some(href) = href {
                            entry.feed_entry_url.get_or_insert(href);
                        }
                    }
                }
            }
            Event::Text(text) => {
                if let Some((_, _, value)) = capture.as_mut() {
                    value.push_str(text.as_ref());
                }
            }
            Event::CData(text) => {
                if let Some((_, _, value)) = capture.as_mut() {
                    value.push_str(text.as_ref());
                }
            }
            Event::GeneralRef(reference) => {
                if let Some((_, _, value)) = capture.as_mut() {
                    value.push('&');
                    value.push_str(reference.as_ref());
                    value.push(';');
                }
            }
            Event::End(end) => {
                if is_core_feed_namespace(&namespace, kind)
                    && capture
                        .as_ref()
                        .is_some_and(|(capture_depth, _, _)| *capture_depth == depth)
                {
                    let (_, field, value) = capture.take().expect("capture depth was checked");
                    let decoded = if matches!(field, RawFeedField::Timestamp) {
                        Some(value)
                    } else {
                        quick_xml::escape::unescape(&value)
                            .ok()
                            .map(|decoded| decoded.into_owned())
                    };
                    if let Some((_, entry)) = current.as_mut() {
                        if let Some(decoded) = decoded {
                            match field {
                                RawFeedField::Id => {
                                    entry.upstream_entry_id.get_or_insert(decoded);
                                }
                                RawFeedField::EntryUrl => {
                                    entry.feed_entry_url.get_or_insert(decoded);
                                }
                                RawFeedField::Timestamp => {
                                    entry.raw_timestamp.get_or_insert(decoded);
                                }
                            }
                        }
                    }
                }
                if current
                    .as_ref()
                    .is_some_and(|(entry_depth, _)| *entry_depth == depth)
                    && end.local_name().as_ref() == entry_name
                {
                    if let Some((_, entry)) = current.take() {
                        entries.push(entry);
                    }
                }
                depth = depth.saturating_sub(1);
            }
            Event::Eof => break,
            _ => {}
        }
        buffer.clear();
    }
    current.is_none().then_some(entries)
}

fn add_feed(
    source: &Source,
    feed: &Feed,
    source_url: &str,
    raw_xml: &[u8],
    drafts: &mut BTreeMap<String, CandidateDraft>,
) -> SourceRun {
    let raw_entries = extract_raw_feed_entries(raw_xml, source.kind)
        .filter(|raw_entries| raw_entries.len() == feed.entries.len());
    let raw_alignment_failed = raw_entries.is_none();
    let raw_entries = raw_entries.unwrap_or_default();
    let mut seen = 0;
    let mut skipped = 0;
    let before = drafts.len();
    for (index, entry) in feed.entries.iter().take(MAX_ITEMS_PER_SOURCE).enumerate() {
        let raw_entry = raw_entries.get(index);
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
        let explicit_entry_id = raw_entry
            .and_then(|raw| raw.upstream_entry_id.as_deref())
            .and_then(safe_upstream_entry_id);
        let feed_entry_url = raw_entry
            .and_then(|raw| raw.feed_entry_url.as_deref())
            .and_then(|url| resolve_feed_entry_url(url, source_url))
            .unwrap_or_else(|| url.clone());
        add_item(
            source,
            source_url,
            &title,
            &url,
            explicit_entry_id.as_deref(),
            Some(&feed_entry_url),
            &authors,
            date.as_deref(),
            raw_entry.and_then(|raw| raw.raw_timestamp.as_deref()),
            drafts,
        );
    }
    let added = drafts.len().saturating_sub(before);
    let mut warnings = Vec::new();
    if feed.entries.len() > MAX_ITEMS_PER_SOURCE {
        warnings.push(format!(
            "The feed contains more than {MAX_ITEMS_PER_SOURCE} entries; older entries were not read."
        ));
    }
    if feed_advertises_next_page(feed) {
        warnings
            .push("The feed advertises a next page; only this response was scanned.".to_owned());
    }
    if raw_alignment_failed {
        warnings.push(
            "Raw feed entry metadata could not be aligned with parsed entries; explicit IDs, entry links, and raw timestamps were omitted."
                .to_owned(),
        );
    }
    if skipped > 0 {
        warnings.push(
            "Some feed entries were skipped because they lacked a title or public HTTPS publication link."
                .to_owned(),
        );
    }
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
        warning: (!warnings.is_empty()).then(|| warnings.join(" ")),
    }
}

fn resolve_feed_entry_url(value: &str, source_url: &str) -> Option<String> {
    let base = Url::parse(source_url).ok()?;
    let url = Url::parse(value).or_else(|_| base.join(value)).ok()?;
    if url.scheme() != "https"
        || url.host_str().is_none()
        || !url.username().is_empty()
        || url.password().is_some()
        || is_private_host(&url)
    {
        return None;
    }
    Some(url.to_string())
}

fn add_feed_pages(
    source: &Source,
    first_feed: &Feed,
    first_xml: &[u8],
    agent: &ureq::Agent,
    drafts: &mut BTreeMap<String, CandidateDraft>,
) -> SourceRun {
    let Some(pagination) = source.pagination.as_ref() else {
        return add_feed(source, first_feed, &source.url, first_xml, drafts);
    };

    let before = drafts.len();
    let mut current_url = source.url.clone();
    let mut current_owned: Option<Feed> = None;
    let mut current_xml = first_xml.to_vec();
    let mut visited = BTreeSet::from([current_url.clone()]);
    let mut items_seen = 0;
    let mut skipped = 0;
    let mut warnings = Vec::new();
    let mut failure = None;
    let mut raw_alignment_failed = false;

    for page_number in 1..=pagination.max_pages {
        let feed = if page_number == 1 {
            first_feed
        } else {
            current_owned
                .as_ref()
                .expect("a later page is fetched before the next iteration")
        };
        if !feed_matches_kind(source.kind, feed) {
            failure = Some(SourceStatus::ParseError {
                reason: "a paginated response differs from its configured feed format".into(),
            });
            warnings
                .push("A paginated response had the wrong feed format; scanning stopped.".into());
            break;
        }

        let remaining = MAX_ITEMS_PER_SOURCE.saturating_sub(items_seen);
        let page_limit = pagination.page_size.min(remaining);
        let available = feed.entries.len();
        let page_items = available.min(page_limit);
        let raw_entries = extract_raw_feed_entries(&current_xml, source.kind)
            .filter(|raw_entries| raw_entries.len() == feed.entries.len());
        raw_alignment_failed |= raw_entries.is_none();
        let raw_entries = raw_entries.unwrap_or_default();
        for (index, entry) in feed.entries.iter().take(page_items).enumerate() {
            let raw_entry = raw_entries.get(index);
            items_seen += 1;
            let Some(title) = entry
                .title
                .as_ref()
                .map(|text| clean_text(&text.content))
                .filter(|title| !title.is_empty())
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
            let explicit_entry_id = raw_entry
                .and_then(|raw| raw.upstream_entry_id.as_deref())
                .and_then(safe_upstream_entry_id);
            let feed_entry_url = raw_entry
                .and_then(|raw| raw.feed_entry_url.as_deref())
                .and_then(|url| resolve_feed_entry_url(url, &current_url))
                .unwrap_or_else(|| url.clone());
            add_item(
                source,
                &current_url,
                &title,
                &url,
                explicit_entry_id.as_deref(),
                Some(&feed_entry_url),
                &authors,
                date.as_deref(),
                raw_entry.and_then(|raw| raw.raw_timestamp.as_deref()),
                drafts,
            );
        }

        let advertised_next = feed_advertises_next_page(feed);
        if available > page_items {
            warnings.push(format!(
                "A feed page contained more than the configured or remaining item limit; only {page_items} entries from that page were read."
            ));
            break;
        }
        if items_seen >= MAX_ITEMS_PER_SOURCE {
            if advertised_next || available >= pagination.page_size {
                warnings.push(format!(
                    "The per-source limit of {MAX_ITEMS_PER_SOURCE} entries was reached; additional entries may not have been read."
                ));
            }
            break;
        }
        if !advertised_next && (available == 0 || available < pagination.page_size) {
            break;
        }
        if page_number == pagination.max_pages {
            warnings.push(format!(
                "The configured limit of {} feed pages was reached; later entries may not have been read.",
                pagination.max_pages
            ));
            break;
        }

        let next_url = if advertised_next {
            advertised_feed_page_url(feed, &current_url)
        } else {
            numbered_feed_page_url(&source.url, &pagination.query_parameter, page_number + 1)
        };
        let Some(next_url) = next_url else {
            failure = Some(SourceStatus::ParseError {
                reason: "the configured or advertised next-page URL is invalid".into(),
            });
            warnings.push(
                "The next-page URL was not a safe HTTPS endpoint on the configured publisher origin; scanning stopped."
                    .into(),
            );
            break;
        };
        if !visited.insert(next_url.clone()) {
            failure = Some(SourceStatus::ParseError {
                reason: "the feed repeated a previously visited page URL".into(),
            });
            warnings.push("The feed repeated a page URL; scanning stopped.".into());
            break;
        }

        let (body, _) = match fetch_url(agent, &next_url) {
            Ok(response) => response,
            Err(FetchError::Http(code) | FetchError::Redirect(code)) => {
                failure = Some(SourceStatus::HttpError { status_code: code });
                warnings.push(format!(
                    "Feed page {} returned HTTP {code}; automatic redirects are disabled.",
                    page_number + 1
                ));
                break;
            }
            Err(FetchError::Network) => {
                failure = Some(SourceStatus::NetworkError {
                    reason: "the paginated request failed, timed out, or exceeded its size limit"
                        .into(),
                });
                warnings.push(format!(
                    "Feed page {} could not be fetched; publication coverage is incomplete.",
                    page_number + 1
                ));
                break;
            }
        };
        let next_feed = match feed_rs::parser::parse(body.as_slice()) {
            Ok(feed) => feed,
            Err(_) => {
                failure = Some(SourceStatus::ParseError {
                    reason: "a paginated response is not a parseable publication feed".into(),
                });
                warnings.push(format!(
                    "Feed page {} could not be parsed; publication coverage is incomplete.",
                    page_number + 1
                ));
                break;
            }
        };
        if !feed_matches_kind(source.kind, &next_feed) {
            failure = Some(SourceStatus::ParseError {
                reason: "a paginated response differs from its configured feed format".into(),
            });
            warnings.push(format!(
                "Feed page {} used a different feed format; publication coverage is incomplete.",
                page_number + 1
            ));
            break;
        }
        current_url = next_url;
        current_xml = body;
        current_owned = Some(next_feed);
    }

    if skipped > 0 {
        warnings.push(
            "Some feed entries were skipped because they lacked a title or public HTTPS publication link."
                .into(),
        );
    }
    if raw_alignment_failed {
        warnings.push(
            "Raw feed entry metadata could not be aligned with parsed entries on one or more pages; explicit IDs, entry links, and raw timestamps were omitted for those pages."
                .into(),
        );
    }
    let items_added = drafts.len().saturating_sub(before);
    SourceRun {
        source_id: source.id.clone(),
        source_url: source.url.clone(),
        kind: source.kind,
        status: failure.unwrap_or_else(|| {
            if items_seen == 0 {
                SourceStatus::Empty
            } else {
                SourceStatus::Complete
            }
        }),
        items_seen,
        candidates_emitted: items_added,
        skipped_without_title_or_https_link: skipped,
        charset_used: None,
        warning: (!warnings.is_empty()).then(|| warnings.join(" ")),
    }
}

fn feed_advertises_next_page(feed: &Feed) -> bool {
    feed.links.iter().any(|link| {
        link.rel
            .as_deref()
            .is_some_and(|rel| rel.eq_ignore_ascii_case("next"))
    })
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

fn safe_upstream_entry_id(value: &str) -> Option<String> {
    (!value.trim().is_empty() && value.len() <= 2048 && !value.chars().any(char::is_control))
        .then(|| value.to_owned())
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
        add_item(
            source,
            &source.url,
            &title,
            &url,
            None,
            None,
            &[],
            None,
            None,
            drafts,
        );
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
    source_url: &str,
    title: &str,
    item_url: &str,
    upstream_entry_id: Option<&str>,
    feed_entry_url: Option<&str>,
    authors: &[String],
    date: Option<&str>,
    raw_timestamp: Option<&str>,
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
            draft.authors.insert(author.clone());
            draft.contributors.insert(ContributorObservation {
                name: author,
                role: ContributorRole::Author,
                kind: ContributorKind::Unknown,
                source_id: source.id.clone(),
                source_url: source_url.to_owned(),
                upstream_entry_id: upstream_entry_id.map(str::to_owned),
                feed_entry_url: feed_entry_url.unwrap_or(item_url).to_owned(),
                evidence_url: item_url.to_owned(),
                verification_status: MetadataVerificationStatus::FeedObserved,
            });
        }
    }
    draft.languages.insert(source.language.clone());
    if source.publication_date_from_feed && (date.is_some() || raw_timestamp.is_some()) {
        if let Some(date) = date.filter(|date| !date.is_empty()) {
            draft.dates.insert(date.to_owned());
        }
        draft.date_observations.insert(PublicationDateObservation {
            source_id: source.id.clone(),
            value: date.map(str::to_owned).filter(|date| !date.is_empty()),
            raw_timestamp: raw_timestamp.map(str::to_owned),
            source_field: PublicationDateField::FeedPublished,
            source_url: source_url.to_owned(),
            upstream_entry_id: upstream_entry_id.map(str::to_owned),
            feed_entry_url: feed_entry_url.unwrap_or(item_url).to_owned(),
            evidence_url: item_url.to_owned(),
            verification_status: MetadataVerificationStatus::FeedObserved,
        });
    }
    draft.discoveries.insert(DiscoveryProvenance {
        source_id: source.id.clone(),
        source_name: source.name.clone(),
        source_url: source_url.to_owned(),
        upstream_entry_id: upstream_entry_id.and_then(safe_upstream_entry_id),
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
    if !draft.contributors.iter().any(|contributor| {
        contributor.role == ContributorRole::Author
            && matches!(
                contributor.kind,
                ContributorKind::Human | ContributorKind::Institution
            )
            && contributor.verification_status == MetadataVerificationStatus::PublisherPageVerified
    }) {
        review_flags.push(ReviewFlag::AuthorNotEstablished);
    }
    if !draft.date_observations.iter().any(|observation| {
        observation.verification_status == MetadataVerificationStatus::PublisherPageVerified
    }) {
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
        legacy_summary_status: MetadataVerificationStatus::FeedObserved,
        contributors: draft.contributors.into_iter().collect(),
        languages: draft.languages.into_iter().collect(),
        publication_date: date,
        alternate_publication_dates,
        publication_date_observations: draft.date_observations.into_iter().collect(),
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
            pagination: None,
        }
    }

    fn config(sources: Vec<Source>) -> SourceConfig {
        SourceConfig {
            schema_version: CONFIG_SCHEMA_VERSION,
            sources,
        }
    }

    #[test]
    fn manual_review_sources_are_reported_without_an_http_request() {
        let mut manual = source(
            SourceKind::ManualReview,
            "https://www.chabad.org/library/article_cdo/aid/6016915/jewish/Halachah-for-Life.htm",
        );
        manual.publication_date_from_feed = false;

        let report = discover(&config(vec![manual])).expect("manual sources need no network");

        assert_eq!(report.candidate_count, 0);
        assert!(!report.configured_responses_complete);
        assert_eq!(report.sources.len(), 1);
        let run = &report.sources[0];
        assert_eq!(run.kind, SourceKind::ManualReview);
        assert_eq!(run.items_seen, 0);
        assert_eq!(run.candidates_emitted, 0);
        assert!(matches!(
            &run.status,
            SourceStatus::ManualReviewRequired { reason }
                if reason.contains("person to review")
        ));
        assert!(
            run.warning
                .as_deref()
                .is_some_and(|warning| warning.contains("No automated request was made"))
        );
    }

    #[test]
    fn discovery_agent_ignores_environment_proxy_configuration() {
        // Run this test with HTTPS_PROXY/ALL_PROXY set to a sentinel proxy as well
        // as in ordinary CI. The explicit `proxy(None)` must win over ureq's
        // environment-derived defaults, or the resolver's SSRF checks can be
        // bypassed by a proxy that resolves the target remotely.
        assert!(discovery_agent().config().proxy().is_none());
    }

    #[test]
    fn numeric_feed_pages_preserve_other_parameters_and_use_the_requested_page() {
        assert_eq!(
            numbered_feed_page_url("https://journal.example.org/feed?lang=he", "paged", 2)
                .as_deref(),
            Some("https://journal.example.org/feed?lang=he&paged=2")
        );
        assert!(numbered_feed_page_url("https://[::1]/feed", "paged", 2).is_none());
        assert!(
            numbered_feed_page_url("https://other.example.org/feed#next", "paged", 2).is_none()
        );
    }

    #[test]
    fn ip_classifier_rejects_reserved_ipv4_and_non_global_ipv6_ranges() {
        for address in ["240.0.0.1", "250.1.2.3", "255.255.255.254"] {
            assert!(is_non_public_ip(address.parse().unwrap()), "{address}");
        }
        assert!(!is_non_public_ip("8.8.8.8".parse().unwrap()));

        for address in [
            "64:ff9b::808:808",   // well-known NAT64
            "64:ff9b:1::808:808", // local-use NAT64
            "2001:2::1",          // benchmarking
            "2001:db8::1",        // documentation
            "2002:0808:0808::1",  // 6to4 embeds an IPv4 destination
            "3fff::1",            // documentation
            "3fff:0100::1",       // documentation, within 3fff::/20
            "3fff:0fff::1",       // final /20 second-hextet value
            "fd00::1",            // unique local
            "fe80::1",            // link local
            "ff02::1",            // multicast
            "::ffff:127.0.0.1",   // mapped loopback
            "::8.8.8.8",          // IPv4-compatible, not global unicast
        ] {
            assert!(is_non_public_ip(address.parse().unwrap()), "{address}");
        }
        assert!(!is_non_public_ip("2606:4700:4700::1111".parse().unwrap()));
    }

    #[test]
    fn advertised_feed_pages_must_be_public_https_on_the_same_origin() {
        let same_origin = feed_rs::parser::parse(
            &br#"<?xml version="1.0"?><rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel><title>Fixture</title><link>https://journal.example.org/</link><description>fixture</description><atom:link rel="next" href="/feed?page=2"/></channel></rss>"#[..],
        )
        .unwrap();
        assert_eq!(
            advertised_feed_page_url(&same_origin, "https://journal.example.org/feed").as_deref(),
            Some("https://journal.example.org/feed?page=2")
        );

        let cross_origin = feed_rs::parser::parse(
            &br#"<?xml version="1.0"?><rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel><title>Fixture</title><link>https://journal.example.org/</link><description>fixture</description><atom:link rel="next" href="https://other.example.org/feed?page=2"/></channel></rss>"#[..],
        )
        .unwrap();
        assert!(
            advertised_feed_page_url(&cross_origin, "https://journal.example.org/feed").is_none()
        );
    }

    #[test]
    fn rss_metadata_does_not_export_summaries_or_bodies() {
        let feed = feed_rs::parser::parse(RSS.as_bytes()).unwrap();
        let mut drafts = BTreeMap::new();
        let config = config(vec![source(
            SourceKind::Rss,
            "https://journal.example.org/feed.xml",
        )]);
        let run = add_feed(
            &config.sources[0],
            &feed,
            &config.sources[0].url,
            RSS.as_bytes(),
            &mut drafts,
        );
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
        let xml = br#"<?xml version="1.0"?><rss version="2.0"><channel><title>Review</title><link>https://journal.example.org/</link><description>Fixture</description><item><title>Complete article</title><link>https://journal.example.org/article</link></item><item><title>Entry without publication link</title></item></channel></rss>"#;
        let feed = feed_rs::parser::parse(&xml[..]).unwrap();
        let mut drafts = BTreeMap::new();
        let config = config(vec![source(
            SourceKind::Rss,
            "https://journal.example.org/feed.xml",
        )]);
        let run = add_feed(
            &config.sources[0],
            &feed,
            &config.sources[0].url,
            xml,
            &mut drafts,
        );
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
        let candidate = report.candidates.first().expect("usable RSS entry");
        assert!(candidate.discoveries[0].upstream_entry_id.is_none());
    }

    #[test]
    fn atom_feed_publisher_is_not_misreported_as_item_author() {
        let feed = feed_rs::parser::parse(ATOM.as_bytes()).unwrap();
        let mut drafts = BTreeMap::new();
        let config = config(vec![source(
            SourceKind::Atom,
            "https://journal.example.org/atom",
        )]);
        let run = add_feed(
            &config.sources[0],
            &feed,
            &config.sources[0].url,
            ATOM.as_bytes(),
            &mut drafts,
        );
        assert_eq!(run.candidates_emitted, 1);
        let (_, draft) = drafts.into_iter().next().unwrap();
        assert_eq!(draft.title, "הלכות שבת: פרק חדש");
        assert!(draft.authors.is_empty());
        assert!(draft.contributors.is_empty());
        assert!(draft.discoveries.iter().any(|discovery| {
            discovery.source_name == "Fixture"
                && discovery.upstream_entry_id.as_deref() == Some("urn:example:two")
        }));
        assert_eq!(draft.dates.into_iter().collect::<Vec<_>>(), ["2026-12-19"]);
    }

    #[test]
    fn atom_raw_lineage_ignores_extension_fields_with_matching_local_names() {
        let xml = br#"<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:x="https://example.org/extension">
  <id>urn:example:feed</id><title>Fixture</title>
  <entry>
    <x:id>urn:wrong:extension-id</x:id>
    <x:published>1900-01-01T00:00:00Z</x:published>
    <x:link href="https://wrong.example.org/article"/>
    <id>urn:example:atom-entry</id>
    <title>Atom article</title>
    <published>2026-12-22T12:00:00Z</published>
    <link rel="alternate" href="https://journal.example.org/article"/>
  </entry>
</feed>"#;
        let entries = extract_raw_feed_entries(xml, SourceKind::Atom)
            .expect("valid Atom entry metadata should parse");

        assert_eq!(entries.len(), 1);
        assert_eq!(
            entries[0].upstream_entry_id.as_deref(),
            Some("urn:example:atom-entry")
        );
        assert_eq!(
            entries[0].raw_timestamp.as_deref(),
            Some("2026-12-22T12:00:00Z")
        );
        assert_eq!(
            entries[0].feed_entry_url.as_deref(),
            Some("https://journal.example.org/article")
        );
    }

    #[test]
    fn raw_feed_alignment_failure_is_visible_and_blocks_complete_status() {
        let xml = br#"<?xml version="1.0"?><rss version="2.0"><channel><title>Fixture</title><link>https://journal.example.org/</link><description>fixture</description>
<item><guid>urn:example:one</guid><title>Article one</title><link>https://journal.example.org/one</link></item>
<item><guid>urn:example:two</guid><title>Article two</title><link>https://journal.example.org/two</link></item>
</channel></rss>"#;
        let mut feed = feed_rs::parser::parse(&xml[..]).expect("fixture is valid RSS");
        feed.entries.truncate(1);
        let mut drafts = BTreeMap::new();
        let source = source(SourceKind::Rss, "https://journal.example.org/feed");
        let run = add_feed(&source, &feed, &source.url, xml, &mut drafts);

        assert_eq!(run.items_seen, 1);
        assert_eq!(run.candidates_emitted, 1);
        assert!(run.warning.as_deref().is_some_and(|warning| {
            warning.contains("Raw feed entry metadata could not be aligned")
        }));
        let report = DiscoveryReport {
            schema_version: REPORT_SCHEMA_VERSION,
            candidate_count: drafts.len(),
            configured_responses_complete: false,
            coverage_scope: "current fixture response only",
            sources: vec![run],
            candidates: drafts
                .into_iter()
                .map(|(url, draft)| candidate(url, draft))
                .collect(),
        };
        assert!(!configured_responses_complete(&report));
    }

    #[test]
    fn feed_author_date_and_id_are_source_bound_observations_not_verified_claims() {
        let xml = br#"<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><title>OU Kol Echad</title><link>https://ou.example.org/</link><description>Fixture</description>
<item><guid isPermaLink="false">urn:example:item-42</guid><title>Research essay</title><link>https://ou.example.org/article/42</link><pubDate>Sun, 20 Dec 2026 08:20:00 +0000</pubDate><dc:creator>motzeny</dc:creator></item>
</channel></rss>"#;
        let feed = feed_rs::parser::parse(&xml[..]).unwrap();
        let mut drafts = BTreeMap::new();
        let mut ou_source = source(SourceKind::Rss, "https://ou.example.org/feed");
        ou_source.id = "ou-kol-echad".into();
        ou_source.name = "OU Kol Echad article feed".into();
        let config = config(vec![ou_source]);
        let run = add_feed(
            &config.sources[0],
            &feed,
            &config.sources[0].url,
            &xml[..],
            &mut drafts,
        );
        let (url, draft) = drafts.into_iter().next().unwrap();
        let item = candidate(url, draft);

        assert_eq!(REPORT_SCHEMA_VERSION, 5);
        assert_eq!(run.candidates_emitted, 1);
        assert_eq!(
            item.candidate_id,
            format!(
                "hva-{}",
                &hex::encode(Sha256::digest(item.url.as_bytes()))[..24]
            )
        );
        assert_eq!(item.authors, ["motzeny"]);
        assert_eq!(
            item.legacy_summary_status,
            MetadataVerificationStatus::FeedObserved
        );
        assert!(
            item.review_flags
                .contains(&ReviewFlag::AuthorNotEstablished)
        );
        assert!(
            item.review_flags
                .contains(&ReviewFlag::PublicationDateNotEstablished)
        );
        assert_eq!(item.contributors.len(), 1);
        assert_eq!(item.contributors[0].name, "motzeny");
        assert_eq!(item.contributors[0].role, ContributorRole::Author);
        assert_eq!(item.contributors[0].kind, ContributorKind::Unknown);
        assert_eq!(item.contributors[0].source_id, "ou-kol-echad");
        assert_eq!(
            item.contributors[0].source_url,
            "https://ou.example.org/feed"
        );
        assert_eq!(
            item.contributors[0].upstream_entry_id.as_deref(),
            Some("urn:example:item-42")
        );
        assert_eq!(
            item.contributors[0].feed_entry_url,
            "https://ou.example.org/article/42"
        );
        assert_eq!(item.contributors[0].evidence_url, item.url);
        assert_eq!(
            item.contributors[0].verification_status,
            MetadataVerificationStatus::FeedObserved
        );
        assert_eq!(item.publication_date.as_deref(), Some("2026-12-20"));
        assert_eq!(item.publication_date_observations.len(), 1);
        assert_eq!(
            item.publication_date_observations[0].source_id,
            "ou-kol-echad"
        );
        assert_eq!(
            item.publication_date_observations[0].value.as_deref(),
            Some("2026-12-20")
        );
        assert_eq!(
            item.publication_date_observations[0]
                .raw_timestamp
                .as_deref(),
            Some("Sun, 20 Dec 2026 08:20:00 +0000")
        );
        assert_eq!(
            item.publication_date_observations[0].source_field,
            PublicationDateField::FeedPublished
        );
        assert_eq!(
            item.publication_date_observations[0].source_url,
            "https://ou.example.org/feed"
        );
        assert_eq!(
            item.publication_date_observations[0]
                .upstream_entry_id
                .as_deref(),
            Some("urn:example:item-42")
        );
        assert_eq!(
            item.publication_date_observations[0].feed_entry_url,
            "https://ou.example.org/article/42"
        );
        assert_eq!(item.publication_date_observations[0].evidence_url, item.url);
        assert_eq!(
            item.publication_date_observations[0].verification_status,
            MetadataVerificationStatus::FeedObserved
        );
        assert_eq!(item.discoveries.len(), 1);
        assert_eq!(item.discoveries[0].source_name, "OU Kol Echad article feed");
        assert_eq!(
            item.discoveries[0].upstream_entry_id.as_deref(),
            Some("urn:example:item-42")
        );

        let serialized = serde_json::to_value(&item).unwrap();
        assert_eq!(serialized["legacy_summary_status"], "feed_observed");
        assert_eq!(
            serialized["contributors"][0]["verification_status"],
            "feed_observed"
        );
        assert_eq!(
            serde_json::to_value(MetadataVerificationStatus::PublisherPageVerified).unwrap(),
            "publisher_page_verified"
        );
    }

    #[test]
    fn atom_observations_preserve_timestamp_text_and_keep_normalized_date_separate() {
        let xml = br#"<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><id>urn:example:feed</id><title>Fixture</title>
<entry><id>urn:example:offset</id><title>Offset publication</title><published>2026-12-19T23:20:00-08:00</published><link rel="alternate" href="https://journal.example.org/offset"/></entry>
</feed>"#;
        let feed = feed_rs::parser::parse(&xml[..]).unwrap();
        let source = source(SourceKind::Atom, "https://journal.example.org/atom?page=2");
        let mut drafts = BTreeMap::new();
        add_feed(
            &source,
            &feed,
            "https://journal.example.org/atom?page=2",
            xml,
            &mut drafts,
        );
        let (url, draft) = drafts.into_iter().next().unwrap();
        let item = candidate(url, draft);
        let observation = &item.publication_date_observations[0];

        assert_eq!(
            observation.raw_timestamp.as_deref(),
            Some("2026-12-19T23:20:00-08:00")
        );
        assert_eq!(observation.value.as_deref(), Some("2026-12-20"));
        assert_eq!(
            observation.source_url,
            "https://journal.example.org/atom?page=2"
        );
        assert_eq!(
            observation.upstream_entry_id.as_deref(),
            Some("urn:example:offset")
        );
        assert_eq!(
            observation.feed_entry_url,
            "https://journal.example.org/offset"
        );
    }

    #[test]
    fn invalid_feed_timestamp_is_retained_without_a_normalized_date() {
        let xml = br#"<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Fixture</title><link>https://journal.example.org/</link><description>Fixture</description>
<item><guid>urn:example:invalid-date</guid><title>Undated article</title><link>https://journal.example.org/undated</link><pubDate>not a valid timestamp</pubDate></item>
</channel></rss>"#;
        let feed = feed_rs::parser::parse(&xml[..]).unwrap();
        let source = source(SourceKind::Rss, "https://journal.example.org/rss");
        let mut drafts = BTreeMap::new();
        add_feed(&source, &feed, &source.url, xml, &mut drafts);
        let (url, draft) = drafts.into_iter().next().unwrap();
        let item = candidate(url, draft);
        let observation = &item.publication_date_observations[0];

        assert_eq!(item.publication_date, None);
        assert_eq!(observation.value, None);
        assert_eq!(
            observation.raw_timestamp.as_deref(),
            Some("not a valid timestamp")
        );
        assert_eq!(
            observation.upstream_entry_id.as_deref(),
            Some("urn:example:invalid-date")
        );
    }

    #[test]
    fn different_feed_urls_keep_distinct_candidate_ids_even_with_same_entry_id() {
        let xml = br#"<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Fixture</title><link>https://journal.example.org/</link><description>Fixture</description>
<item><guid>urn:example:shared</guid><title>First link</title><link>https://journal.example.org/first</link></item>
<item><guid>urn:example:shared</guid><title>Second link</title><link>https://journal.example.org/second</link></item>
</channel></rss>"#;
        let feed = feed_rs::parser::parse(&xml[..]).unwrap();
        let source = source(SourceKind::Rss, "https://journal.example.org/rss");
        let mut drafts = BTreeMap::new();
        add_feed(&source, &feed, &source.url, xml, &mut drafts);
        let mut candidates: Vec<_> = drafts
            .into_iter()
            .map(|(url, draft)| candidate(url, draft))
            .collect();
        candidates.sort_by(|left, right| left.url.cmp(&right.url));

        assert_eq!(candidates.len(), 2);
        assert_ne!(candidates[0].candidate_id, candidates[1].candidate_id);
        assert_eq!(
            candidates[0].discoveries[0].upstream_entry_id.as_deref(),
            Some("urn:example:shared")
        );
        assert_eq!(
            candidates[1].discoveries[0].upstream_entry_id.as_deref(),
            Some("urn:example:shared")
        );
    }

    #[test]
    fn upstream_entry_id_rejects_empty_controlled_or_oversized_values() {
        assert_eq!(
            safe_upstream_entry_id("urn:example:entry-1").as_deref(),
            Some("urn:example:entry-1")
        );
        assert!(safe_upstream_entry_id("  \n").is_none());
        assert!(safe_upstream_entry_id("urn:example:\u{7}bad").is_none());
        assert!(safe_upstream_entry_id(&"x".repeat(2049)).is_none());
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

        let run = add_feed(
            &catalog_source,
            &feed,
            &catalog_source.url,
            ATOM.as_bytes(),
            &mut drafts,
        );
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
        add_feed(
            &config.sources[0],
            &feed,
            &config.sources[0].url,
            RSS.as_bytes(),
            &mut drafts,
        );
        let mut duplicate = feed.clone();
        duplicate.entries[0].links[0].href =
            "https://journal.example.org/articles/responsum-1".into();
        add_feed(
            &config.sources[1],
            &duplicate,
            &config.sources[1].url,
            RSS.as_bytes(),
            &mut drafts,
        );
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
    fn manual_sources_do_not_count_as_automated_responses_or_break_a_clean_subset() {
        let manual = SourceRun {
            source_id: "manual".into(),
            source_url: "https://example.org/archive".into(),
            kind: SourceKind::ManualReview,
            status: SourceStatus::ManualReviewRequired {
                reason: "requires a person to review".into(),
            },
            items_seen: 0,
            candidates_emitted: 0,
            skipped_without_title_or_https_link: 0,
            charset_used: None,
            warning: Some("No automated request was made.".into()),
        };
        let automated = SourceRun {
            source_id: "feed".into(),
            source_url: "https://example.org/feed".into(),
            kind: SourceKind::Rss,
            status: SourceStatus::Complete,
            items_seen: 1,
            candidates_emitted: 1,
            skipped_without_title_or_https_link: 0,
            charset_used: None,
            warning: None,
        };
        let complete_subset = DiscoveryReport {
            schema_version: REPORT_SCHEMA_VERSION,
            candidate_count: 1,
            configured_responses_complete: false,
            coverage_scope: "automated fixture source plus manual-review source",
            sources: vec![automated, manual],
            candidates: vec![],
        };
        assert!(configured_responses_complete(&complete_subset));

        let manual_only = DiscoveryReport {
            schema_version: REPORT_SCHEMA_VERSION,
            candidate_count: 1,
            configured_responses_complete: false,
            coverage_scope: "manual-review source only",
            sources: vec![complete_subset.sources[1].clone()],
            candidates: vec![],
        };
        assert!(!configured_responses_complete(&manual_only));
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
                legacy_summary_status: MetadataVerificationStatus::FeedObserved,
                contributors: vec![],
                languages: vec!["en".into()],
                publication_date: None,
                alternate_publication_dates: vec![],
                publication_date_observations: vec![],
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
