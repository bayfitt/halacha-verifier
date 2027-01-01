use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs::{self, File},
    io::{Read, Write},
    path::{Component, Path, PathBuf},
    process::{Command, Stdio},
    time::{Duration, Instant},
};
use thiserror::Error;
use walkdir::WalkDir;
use zip::{DateTime, ZipArchive, ZipWriter, write::SimpleFileOptions};

pub mod graph;
pub mod graph_render;
mod mm0;

pub const AUDIT_SCHEMA_VERSION: u16 = 6;
pub const CLAIM_SCHEMA_VERSION: u16 = 6;
const INTEGRITY_SCHEMA_VERSION: u16 = 2;
const MAX_ARCHIVE_BYTES: u64 = 512 * 1024 * 1024;
const MAX_ARCHIVE_ENTRIES: usize = 4096;
const MAX_ENTRY_BYTES: u64 = 64 * 1024 * 1024;
const CVC5_LINUX_X86_64_SHA256: &str =
    "f8ddc08a292b0d21ff0ec68371c742c14abe09df3a118ba913ec7e47459b602c";
pub const SOURCE_NOTICE_EN: &str = "Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.";
pub const SOURCE_NOTICE_HE: &str = "הציטוטים לקוחים ממסד הנתונים האישי שלי. קישורים לספריא מובאים לעיון. איני יכול להבטיח התאמה של כל אות ואות.";

#[derive(Debug, Error)]
pub enum VerifyError {
    #[error("could not read {path}: {source}")]
    Io {
        path: PathBuf,
        #[source]
        source: std::io::Error,
    },
    #[error("could not read audit JSON: {0}")]
    Json(#[from] serde_json::Error),
    #[error("invalid audit package: {0}")]
    Invalid(String),
    #[error("could not read audit ZIP: {0}")]
    Zip(#[from] zip::result::ZipError),
    #[error("tool failed: {0}")]
    Tool(String),
}

fn io_error(path: impl AsRef<Path>, source: std::io::Error) -> VerifyError {
    VerifyError::Io {
        path: path.as_ref().to_owned(),
        source,
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LocalizedText {
    pub en: String,
    pub he: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Finding {
    pub id: String,
    pub claim_type: ClaimType,
    pub status: FindingStatus,
    pub summary: LocalizedText,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub first_issue_link_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub first_issue_summary: Option<LocalizedText>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ClaimType {
    Descriptive,
    Interpretive,
    Deontic,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FindingStatus {
    Supported,
    Conditional,
    LogicalGap,
    Contradiction,
    InternalInconsistency,
}

impl FindingStatus {
    pub fn label(self) -> &'static str {
        match self {
            Self::Supported => "supported",
            Self::Conditional => "conditional",
            Self::LogicalGap => "logical_gap",
            Self::Contradiction => "contradiction",
            Self::InternalInconsistency => "internal_inconsistency",
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Citation {
    pub id: String,
    pub title: String,
    pub url: String,
    /// Stable intake-queue source identity. This remains separate from `id`,
    /// which is the alpha-leading identifier used by claim source mappings.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub queue_source_id: Option<String>,
    /// Editorially recorded contributor and byline evidence. This is not a
    /// machine-verified claim about authorship or source authenticity.
    pub contributors: Vec<Contributor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub reference: Option<String>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Contributor {
    pub name: String,
    pub role: ContributorRole,
    pub entity_kind: ContributorEntityKind,
    pub evidence_url: String,
    /// The exact byline/credit text or a concise note describing what the
    /// linked publisher page shows. Its state remains an editorial record.
    pub byline_evidence: String,
    pub state: ContributorEvidenceState,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ContributorRole {
    Author,
    Publisher,
    Editor,
    Translator,
    Commentator,
    SourceTextAuthor,
    SourceTextProvider,
    Unknown,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ContributorEntityKind {
    Human,
    Institution,
    System,
    Unknown,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ContributorEvidenceState {
    PublisherPageChecked,
    FeedObserved,
    Unverified,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CoverageBoundaryKind {
    PublisherContentsEntry,
    PageRange,
    SectionHeading,
    ReplyLetter,
    WholeDocument,
    EditorialBoundary,
    Other,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CoverageBoundary {
    pub kind: CoverageBoundaryKind,
    pub description: LocalizedText,
    pub evidence_url: String,
    pub state: ContributorEvidenceState,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct WorkCoverage {
    /// Stable across every audit item taken from the same publication.
    pub work_id: String,
    pub work_title: LocalizedText,
    /// Human-reviewed assertion that the listed units cover the complete work.
    pub inventory_complete: bool,
    /// Public source IDs that identify the work and establish its unit list.
    pub inventory_source_ids: Vec<String>,
    pub current_unit_id: String,
    /// Optional intake-queue identity. Public Site records must include it and
    /// the feed gate reconciles it against the reviewed queue inventory.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub queue_ref: Option<QueueUnitReference>,
    /// Full work order, including units that are still queued or in review.
    pub units: Vec<CoverageUnit>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QueueUnitReference {
    pub inventory_id: String,
    pub unit_id: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceAnalysisRun {
    /// Exact analysis adapter build. Its binary or container digest is recorded below.
    pub engine_id: String,
    pub engine_version: String,
    /// Explicit row identifier from the repository's reviewed analyzer registry.
    pub approval_id: String,
    pub adapter_sha256: String,
    /// Exact model identifier and weights or served-image digest.
    pub model_id: String,
    pub model_sha256: String,
    /// The prompt/rule bundle is pinned independently of the adapter.
    pub prompt_sha256: String,
    /// Digest of the pinned runtime and solver/toolchain bundle.
    pub runtime_toolchain_sha256: String,
    /// Digest of the versioned held-out evaluation record for this approval.
    pub evaluation_record_sha256: String,
    /// Digests bind source passages, proposition and atom formalizations, and their assessments.
    pub input_sha256: String,
    pub output_sha256: String,
    /// These settings are a recorded claim by the runner, not a proof of runtime determinism.
    pub deterministic_decode: bool,
    pub temperature_milli: u16,
    pub seed: u64,
    pub completed_at: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CoverageUnit {
    pub id: String,
    pub kind: CoverageUnitKind,
    pub title: LocalizedText,
    pub status: CoverageUnitStatus,
    /// Stable source identifier shared with the editorial intake queue. This
    /// may be numeric because some publishers use article IDs as identities.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_id: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub parent_id: Option<String>,
    /// Publisher evidence for the selected work-unit boundary. Complete
    /// units must carry this record; its state is still editorial evidence.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub boundary: Option<CoverageBoundary>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CoverageUnitKind {
    WholeWork,
    CompleteSiman,
    CompleteTeshuvah,
    SelfContainedChapter,
    StandaloneEssay,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CoverageUnitStatus {
    Queued,
    InReview,
    Audited,
    Excluded,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AuditRecord {
    pub schema_version: u16,
    pub id: String,
    pub published_at: String,
    pub title: LocalizedText,
    pub author: String,
    pub work: String,
    /// Human attestation that the submitted findings inventory covers every material claim.
    pub material_claim_inventory_complete: bool,
    pub coverage: WorkCoverage,
    pub source_analysis: SourceAnalysisRun,
    pub topics: Vec<String>,
    pub summary: LocalizedText,
    pub findings: Vec<Finding>,
    pub sources: Vec<Citation>,
    pub source_notice: LocalizedText,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Premise {
    pub id: String,
    pub statement: LocalizedText,
    pub formula: Formula,
    pub source_ids: Vec<String>,
    /// One evidence mapping for every cited source passage used for this premise.
    pub source_mappings: Vec<SourceMapping>,
    pub role: ClaimRole,
    pub layer: HistoricalLayer,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceMapping {
    pub source_id: String,
    /// Edition-specific page, folio, siman/se'if, section, or stable source locator.
    pub locator: String,
    pub language: SourceLanguage,
    /// Short excerpt from the research copy. The digest binds this exact UTF-8 string.
    pub quoted_text: String,
    pub quoted_text_sha256: String,
    /// The automated analyzer's source-to-premise assessment.
    pub assessment: SourceMappingAssessment,
    /// Plain-language explanation of why this passage was mapped to the premise.
    pub rationale: LocalizedText,
    /// Nonempty uncertainty blocks publication.
    pub uncertainty: Vec<LocalizedText>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceLanguage {
    Hebrew,
    Aramaic,
    English,
    Other,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceMappingAssessment {
    Supported,
    Unsupported,
    Ambiguous,
    Conflicting,
}

impl SourceMappingAssessment {
    pub fn label(self) -> &'static str {
        match self {
            Self::Supported => "supported",
            Self::Unsupported => "unsupported",
            Self::Ambiguous => "ambiguous",
            Self::Conflicting => "conflicting",
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HistoricalLayer {
    Chazal,
    Geonim,
    Rishonim,
    Acharonim,
    Contemporary,
    AuditorAssumption,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ClaimRole {
    ExplicitSourceStatement,
    ReportedOpinion,
    Interpretation,
    CaseClassification,
    AddedPremise,
    Inference,
    Conclusion,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Modality {
    Factual,
    Obligation,
    Prohibition,
    Permission,
    Exempted,
    Exception,
    Uncertain,
    Other,
}

impl Modality {
    fn label(self) -> &'static str {
        match self {
            Self::Factual => "factual",
            Self::Obligation => "obligation",
            Self::Prohibition => "prohibition",
            Self::Permission => "permission",
            Self::Exempted => "exempted",
            Self::Exception => "exception",
            Self::Uncertain => "uncertain",
            Self::Other => "other",
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Formula {
    Atom {
        id: u64,
        modality: Modality,
    },
    Truth,
    Falsity,
    Not {
        value: Box<Formula>,
    },
    And {
        left: Box<Formula>,
        right: Box<Formula>,
    },
    Or {
        left: Box<Formula>,
        right: Box<Formula>,
    },
    Implies {
        left: Box<Formula>,
        right: Box<Formula>,
    },
}

type AtomKey = (u64, Modality);

impl Formula {
    fn collect_atoms(
        &self,
        atoms: &mut BTreeSet<AtomKey>,
        depth: usize,
    ) -> Result<usize, VerifyError> {
        if depth > 128 {
            return Err(VerifyError::Invalid(
                "formal formula is deeper than 128 operators".into(),
            ));
        }
        let nodes = match self {
            Self::Atom { id, modality } => {
                if *id > 1_000_000_000 {
                    return Err(VerifyError::Invalid(
                        "formal atom id exceeds its allowed range".into(),
                    ));
                }
                atoms.insert((*id, *modality));
                1
            }
            Self::Truth | Self::Falsity => 1,
            Self::Not { value } => 1 + value.collect_atoms(atoms, depth + 1)?,
            Self::And { left, right }
            | Self::Or { left, right }
            | Self::Implies { left, right } => {
                1 + left.collect_atoms(atoms, depth + 1)? + right.collect_atoms(atoms, depth + 1)?
            }
        };
        if nodes > 4096 {
            return Err(VerifyError::Invalid(
                "formal formula has more than 4096 operators".into(),
            ));
        }
        Ok(nodes)
    }

    fn to_smt(&self) -> String {
        match self {
            Self::Atom { id, modality } => atom_name((*id, *modality)),
            Self::Truth => "true".into(),
            Self::Falsity => "false".into(),
            Self::Not { value } => format!("(not {})", value.to_smt()),
            Self::And { left, right } => format!("(and {} {})", left.to_smt(), right.to_smt()),
            Self::Or { left, right } => format!("(or {} {})", left.to_smt(), right.to_smt()),
            Self::Implies { left, right } => format!("(=> {} {})", left.to_smt(), right.to_smt()),
        }
    }

    fn to_lean(&self) -> String {
        match self {
            Self::Atom { id, modality } => format!(
                "HalachaVerifier.Formula.atom (HalachaVerifier.Atom.mk {id} HalachaVerifier.Modality.{})",
                modality.label()
            ),
            Self::Truth => "HalachaVerifier.Formula.truth".into(),
            Self::Falsity => "HalachaVerifier.Formula.falsity".into(),
            Self::Not { value } => format!("HalachaVerifier.Formula.neg ({})", value.to_lean()),
            Self::And { left, right } => format!(
                "HalachaVerifier.Formula.and ({}) ({})",
                left.to_lean(),
                right.to_lean()
            ),
            Self::Or { left, right } => format!(
                "HalachaVerifier.Formula.or ({}) ({})",
                left.to_lean(),
                right.to_lean()
            ),
            Self::Implies { left, right } => format!(
                "HalachaVerifier.Formula.imp ({}) ({})",
                left.to_lean(),
                right.to_lean()
            ),
        }
    }

    fn evaluate(&self, model: &BTreeMap<AtomKey, bool>) -> Result<bool, VerifyError> {
        Ok(match self {
            Self::Atom { id, modality } => *model.get(&(*id, *modality)).ok_or_else(|| {
                VerifyError::Invalid(format!(
                    "counterexample model omits atom {id}/{}",
                    modality.label()
                ))
            })?,
            Self::Truth => true,
            Self::Falsity => false,
            Self::Not { value } => !value.evaluate(model)?,
            Self::And { left, right } => left.evaluate(model)? && right.evaluate(model)?,
            Self::Or { left, right } => left.evaluate(model)? || right.evaluate(model)?,
            Self::Implies { left, right } => !left.evaluate(model)? || right.evaluate(model)?,
        })
    }
}

fn atom_name((id, modality): AtomKey) -> String {
    format!("a_{id}_{}", modality.label())
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ArgumentLink {
    pub id: String,
    pub from: Vec<String>,
    pub to: String,
    pub kind: RelationKind,
    pub status: FindingStatus,
    pub reason: LocalizedText,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RelationKind {
    Supports,
    Interprets,
    AddsPremise,
    AppliesException,
    Outranks,
    Challenges,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LeanCheck {
    pub solution_source: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PropositionFormalization {
    /// Automated assessment that the bilingual prose corresponds to the encoded conclusion formula.
    pub assessment: SourceMappingAssessment,
    /// Plain-language explanation of the proposed prose-to-formula mapping.
    pub rationale: LocalizedText,
    /// Nonempty uncertainty blocks publication.
    pub uncertainty: Vec<LocalizedText>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AtomFormalization {
    /// Atom identity is the pair (id, modality), matching the formal logic's variable key.
    pub id: u64,
    pub modality: Modality,
    /// Bilingual meaning attached to this atom for readers and source-analysis adapters.
    pub meaning: LocalizedText,
    /// Automated assessment of this meaning against every formula occurrence and its mapped sources.
    pub assessment: SourceMappingAssessment,
    pub rationale: LocalizedText,
    /// Nonempty uncertainty blocks publication.
    pub uncertainty: Vec<LocalizedText>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ClaimRecord {
    pub schema_version: u16,
    pub id: String,
    pub finding_id: String,
    pub proposition: LocalizedText,
    pub conclusion: Formula,
    pub proposition_formalization: PropositionFormalization,
    /// Complete bilingual glossary and source-analysis assessment for each formal atom.
    pub atom_formalizations: Vec<AtomFormalization>,
    pub premises: Vec<Premise>,
    pub argument_chain: Vec<ArgumentLink>,
    pub lean_check: LeanCheck,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct IntegrityFile {
    pub schema_version: u16,
    pub algorithm: String,
    pub files: BTreeMap<String, String>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct VerificationReport {
    pub schema_version: u16,
    pub audit_id: String,
    pub material_claim_inventory_complete: bool,
    pub claims_checked: usize,
    pub proposition_formalizations_checked: usize,
    pub atom_formalizations_checked: usize,
    pub source_mappings_checked: usize,
    pub files_checked: usize,
    pub lean_checks: usize,
    pub solver_checks: usize,
    pub mm0_checks: usize,
    pub audit_sha256: String,
    pub findings: Vec<Finding>,
    pub check_results: Vec<CheckResult>,
    pub tool_versions: BTreeMap<String, String>,
    pub sandboxed: bool,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct CheckResult {
    pub claim_id: String,
    pub step_id: String,
    pub checker: String,
    pub inputs: BTreeMap<String, String>,
    pub result: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub context_result: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub context_output_sha256: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub model: Option<BTreeMap<String, bool>>,
    /// For a logical-gap result, a second model satisfying the same premises
    /// and the conclusion. Together with `model` (which falsifies the
    /// conclusion), this proves that the premises entail neither polarity.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub positive_model: Option<BTreeMap<String, bool>>,
    /// Stable checker-result digest. Lean comparator JSON is canonicalized
    /// with its volatile `output` subtrees omitted; cvc5 and MM0 hash raw output.
    pub output_sha256: String,
    pub sandboxed: bool,
}

pub fn sha256(bytes: &[u8]) -> String {
    hex::encode(Sha256::digest(bytes))
}

fn sha256_file(path: &Path) -> Result<String, VerifyError> {
    let mut file = File::open(path).map_err(|error| io_error(path, error))?;
    let mut digest = Sha256::new();
    let mut buffer = [0u8; 64 * 1024];
    loop {
        let read = file
            .read(&mut buffer)
            .map_err(|error| io_error(path, error))?;
        if read == 0 {
            break;
        }
        digest.update(&buffer[..read]);
    }
    Ok(hex::encode(digest.finalize()))
}

pub fn validate_relative_path(value: &str) -> Result<PathBuf, VerifyError> {
    if value.is_empty()
        || value.starts_with('/')
        || value.starts_with('\\')
        || value.contains('\\')
        || value.contains(':')
        || value.chars().any(char::is_control)
    {
        return Err(VerifyError::Invalid(format!(
            "unsafe package path {value:?}"
        )));
    }
    if value
        .split('/')
        .any(|part| part.is_empty() || part == "." || part == ".." || part.starts_with('.'))
    {
        return Err(VerifyError::Invalid(format!(
            "unsafe package path {value:?}"
        )));
    }
    let path = Path::new(value);
    if path
        .components()
        .any(|part| !matches!(part, Component::Normal(_)))
    {
        return Err(VerifyError::Invalid(format!(
            "unsafe package path {value:?}"
        )));
    }
    Ok(path.to_owned())
}

fn valid_id(id: &str) -> bool {
    !id.is_empty()
        && id.len() <= 80
        && id.bytes().all(|byte| {
            byte.is_ascii_lowercase() || byte.is_ascii_digit() || byte == b'-' || byte == b'_'
        })
        && id.as_bytes()[0].is_ascii_lowercase()
}

fn valid_source_id(id: &str) -> bool {
    !id.is_empty()
        && id.len() <= 80
        && id.bytes().all(|byte| {
            byte.is_ascii_lowercase() || byte.is_ascii_digit() || byte == b'-' || byte == b'_'
        })
        && id.as_bytes()[0].is_ascii_alphanumeric()
}

fn validate_url(url: &str) -> Result<(), VerifyError> {
    let Some(authority) = url
        .strip_prefix("https://")
        .and_then(|tail| tail.split('/').next())
    else {
        return Err(VerifyError::Invalid(format!(
            "citation URL must use HTTPS: {url:?}"
        )));
    };
    if authority.is_empty() || authority.contains('@') || authority.contains(['?', '#']) {
        return Err(VerifyError::Invalid(format!(
            "citation URL has an invalid authority: {url:?}"
        )));
    }
    Ok(())
}

fn validate_contributor(contributor: &Contributor) -> Result<(), VerifyError> {
    if contributor.name.trim().is_empty() || contributor.name.len() > 512 {
        return Err(VerifyError::Invalid(
            "contributor name must be nonempty and within the size limit".into(),
        ));
    }
    if contributor.byline_evidence.trim().is_empty() || contributor.byline_evidence.len() > 8192 {
        return Err(VerifyError::Invalid(
            "contributor byline evidence must be nonempty and within the size limit".into(),
        ));
    }
    validate_url(&contributor.evidence_url)
}

fn parse_rfc3339_shape(value: &str) -> bool {
    let bytes = value.as_bytes();
    if bytes.len() < 20
        || bytes.get(4) != Some(&b'-')
        || bytes.get(7) != Some(&b'-')
        || bytes.get(10) != Some(&b'T')
        || bytes.get(13) != Some(&b':')
        || bytes.get(16) != Some(&b':')
    {
        return false;
    }
    let number = |start: usize, end: usize| -> Option<u32> {
        let text = std::str::from_utf8(bytes.get(start..end)?).ok()?;
        if !text.bytes().all(|byte| byte.is_ascii_digit()) {
            return None;
        }
        text.parse().ok()
    };
    let Some(year) = number(0, 4) else {
        return false;
    };
    let Some(month) = number(5, 7) else {
        return false;
    };
    let Some(day) = number(8, 10) else {
        return false;
    };
    let Some(hour) = number(11, 13) else {
        return false;
    };
    let Some(minute) = number(14, 16) else {
        return false;
    };
    let Some(second) = number(17, 19) else {
        return false;
    };
    let leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
    let max_day = match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if leap => 29,
        2 => 28,
        _ => return false,
    };
    if day == 0 || day > max_day || hour > 23 || minute > 59 || second > 60 {
        return false;
    }
    let mut end = 19;
    if bytes.get(end) == Some(&b'.') {
        end += 1;
        let start = end;
        while bytes.get(end).is_some_and(u8::is_ascii_digit) {
            end += 1;
        }
        if end == start {
            return false;
        }
    }
    match bytes.get(end) {
        Some(b'Z') => end + 1 == bytes.len(),
        Some(b'+' | b'-') => {
            end + 6 == bytes.len()
                && bytes.get(end + 3) == Some(&b':')
                && bytes.get(end + 1).is_some_and(u8::is_ascii_digit)
                && bytes.get(end + 2).is_some_and(u8::is_ascii_digit)
                && bytes.get(end + 4).is_some_and(u8::is_ascii_digit)
                && bytes.get(end + 5).is_some_and(u8::is_ascii_digit)
                && number(end + 1, end + 3).is_some_and(|h| h <= 23)
                && number(end + 4, end + 6).is_some_and(|m| m <= 59)
        }
        _ => false,
    }
}

fn rfc3339_order_key(value: &str) -> Option<(i64, bool, u32)> {
    if !parse_rfc3339_shape(value) {
        return None;
    }
    let bytes = value.as_bytes();
    let number = |start: usize, end: usize| -> Option<i64> {
        std::str::from_utf8(bytes.get(start..end)?)
            .ok()?
            .parse()
            .ok()
    };
    let year = number(0, 4)?;
    let month = usize::try_from(number(5, 7)?).ok()?;
    let day = number(8, 10)?;
    let hour = number(11, 13)?;
    let minute = number(14, 16)?;
    let second = number(17, 19)?;
    let month_days = [0i64, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334];
    let mut days = year * 365 + year / 4 - year / 100 + year / 400 + if year > 0 { 1 } else { 0 };
    days += *month_days.get(month.checked_sub(1)?)?;
    if month > 2 && year % 4 == 0 && (year % 100 != 0 || year % 400 == 0) {
        days += 1;
    }
    days += day - 1;

    let timezone_start =
        (19..bytes.len()).find(|index| matches!(bytes[*index], b'Z' | b'+' | b'-'))?;
    let mut nanoseconds = 0u32;
    if bytes.get(19) == Some(&b'.') {
        let fraction = &bytes[20..timezone_start];
        for digit in fraction.iter().take(9) {
            nanoseconds = nanoseconds * 10 + u32::from(*digit - b'0');
        }
        for _ in fraction.len().min(9)..9 {
            nanoseconds *= 10;
        }
    }
    let offset_seconds = match bytes[timezone_start] {
        b'Z' => 0,
        sign @ (b'+' | b'-') => {
            let magnitude = number(timezone_start + 1, timezone_start + 3)? * 3600
                + number(timezone_start + 4, timezone_start + 6)? * 60;
            if sign == b'+' { magnitude } else { -magnitude }
        }
        _ => return None,
    };
    let local_seconds = days * 86_400 + hour * 3_600 + minute * 60 + second.min(59);
    Some((local_seconds - offset_seconds, second == 60, nanoseconds))
}

fn timestamp_not_after(observed_at: &str, published_at: &str) -> bool {
    rfc3339_order_key(observed_at)
        .zip(rfc3339_order_key(published_at))
        .is_some_and(|(observed, published)| observed <= published)
}

pub fn parse_audit(root: &Path) -> Result<AuditRecord, VerifyError> {
    let audit_path = root.join("audit.json");
    let bytes = fs::read(&audit_path).map_err(|error| io_error(&audit_path, error))?;
    parse_audit_bytes(&bytes)
}

fn parse_audit_bytes(bytes: &[u8]) -> Result<AuditRecord, VerifyError> {
    let audit: AuditRecord = serde_json::from_slice(bytes)?;
    if audit.schema_version != AUDIT_SCHEMA_VERSION {
        return Err(VerifyError::Invalid(format!(
            "unsupported audit schema version {}",
            audit.schema_version
        )));
    }
    if !valid_id(&audit.id) {
        return Err(VerifyError::Invalid("audit id is invalid".into()));
    }
    if !parse_rfc3339_shape(&audit.published_at) {
        return Err(VerifyError::Invalid(
            "published_at must include an RFC 3339 date and timezone".into(),
        ));
    }
    require_bilingual("title", &audit.title)?;
    require_bilingual("summary", &audit.summary)?;
    require_bilingual("source_notice", &audit.source_notice)?;
    if audit.source_notice.en != SOURCE_NOTICE_EN || audit.source_notice.he != SOURCE_NOTICE_HE {
        return Err(VerifyError::Invalid(
            "source_notice must use the approved bilingual personal-database notice".into(),
        ));
    }
    if audit.author.trim().is_empty() || audit.work.trim().is_empty() {
        return Err(VerifyError::Invalid(
            "author and work must be identified".into(),
        ));
    }
    if !audit.material_claim_inventory_complete {
        return Err(VerifyError::Invalid(
            "material claim inventory must be explicitly attested complete".into(),
        ));
    }
    if audit.findings.is_empty() {
        return Err(VerifyError::Invalid(
            "a published audit must contain at least one checked finding".into(),
        ));
    }
    if audit.sources.is_empty() {
        return Err(VerifyError::Invalid(
            "a published audit must cite its source".into(),
        ));
    }
    let mut finding_ids = BTreeSet::new();
    for finding in &audit.findings {
        if !valid_id(&finding.id) || !finding_ids.insert(&finding.id) {
            return Err(VerifyError::Invalid(
                "finding ids must be unique lowercase slugs".into(),
            ));
        }
        require_bilingual("finding summary", &finding.summary)?;
        let has_formal_issue = matches!(
            finding.status,
            FindingStatus::LogicalGap
                | FindingStatus::Contradiction
                | FindingStatus::InternalInconsistency
        );
        if has_formal_issue != finding.first_issue_link_id.is_some()
            || has_formal_issue != finding.first_issue_summary.is_some()
        {
            return Err(VerifyError::Invalid(format!(
                "finding {} needs a bilingual first-issue reference exactly when its status reports a gap or conflict",
                finding.id
            )));
        }
        if let Some(summary) = &finding.first_issue_summary {
            require_bilingual("first issue summary", summary)?;
        }
    }
    let mut source_ids = BTreeSet::new();
    let mut queue_source_ids = BTreeSet::new();
    for source in &audit.sources {
        if !valid_id(&source.id) || !source_ids.insert(source.id.clone()) {
            return Err(VerifyError::Invalid(
                "source ids must be unique lowercase slugs".into(),
            ));
        }
        if source.title.trim().is_empty() {
            return Err(VerifyError::Invalid(
                "every source must have a title".into(),
            ));
        }
        validate_url(&source.url)?;
        if let Some(queue_source_id) = &source.queue_source_id {
            if !valid_source_id(queue_source_id)
                || !queue_source_ids.insert(queue_source_id.clone())
            {
                return Err(VerifyError::Invalid(
                    "queue source ids must be valid and unique across citation records".into(),
                ));
            }
        }
        if source.contributors.is_empty() {
            return Err(VerifyError::Invalid(
                "every citation must carry at least one typed contributor record".into(),
            ));
        }
        for contributor in &source.contributors {
            validate_contributor(contributor)?;
        }
    }
    validate_source_analysis_run(&audit.source_analysis, &audit.published_at)?;
    validate_work_coverage(&audit.coverage, &source_ids, &queue_source_ids)?;
    Ok(audit)
}

fn valid_sha256(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

fn validate_source_analysis_run(
    run: &SourceAnalysisRun,
    published_at: &str,
) -> Result<(), VerifyError> {
    if run.engine_id.trim().is_empty()
        || run.engine_version.trim().is_empty()
        || run.model_id.trim().is_empty()
    {
        return Err(VerifyError::Invalid(
            "source analysis must identify its engine, engine version and model".into(),
        ));
    }
    if !valid_id(&run.approval_id) {
        return Err(VerifyError::Invalid(
            "source analysis approval_id must be a lowercase slug".into(),
        ));
    }
    for (field, digest) in [
        ("adapter_sha256", &run.adapter_sha256),
        ("model_sha256", &run.model_sha256),
        ("prompt_sha256", &run.prompt_sha256),
        ("runtime_toolchain_sha256", &run.runtime_toolchain_sha256),
        ("evaluation_record_sha256", &run.evaluation_record_sha256),
        ("input_sha256", &run.input_sha256),
        ("output_sha256", &run.output_sha256),
    ] {
        if !valid_sha256(digest) {
            return Err(VerifyError::Invalid(format!(
                "source analysis {field} must be a lowercase SHA-256 digest"
            )));
        }
    }
    if !run.deterministic_decode || run.temperature_milli != 0 {
        return Err(VerifyError::Invalid(
            "published source analysis must record deterministic decoding at zero temperature"
                .into(),
        ));
    }
    if !parse_rfc3339_shape(&run.completed_at)
        || !timestamp_not_after(&run.completed_at, published_at)
    {
        return Err(VerifyError::Invalid(
            "source analysis completion must be a valid date no later than publication".into(),
        ));
    }
    Ok(())
}

fn validate_source_mapping(mapping: &SourceMapping) -> Result<(), VerifyError> {
    if !valid_id(&mapping.source_id) || mapping.locator.trim().is_empty() {
        return Err(VerifyError::Invalid(
            "source mapping must identify a source and a nonempty passage locator".into(),
        ));
    }
    if mapping.quoted_text.trim().is_empty() || mapping.quoted_text.len() > 16 * 1024 {
        return Err(VerifyError::Invalid(
            "source mapping excerpt must contain 1 to 16384 UTF-8 bytes".into(),
        ));
    }
    if !valid_sha256(&mapping.quoted_text_sha256)
        || sha256(mapping.quoted_text.as_bytes()) != mapping.quoted_text_sha256
    {
        return Err(VerifyError::Invalid(
            "source mapping excerpt SHA-256 does not match its exact UTF-8 text".into(),
        ));
    }
    require_bilingual("source mapping rationale", &mapping.rationale)?;
    for uncertainty in &mapping.uncertainty {
        require_bilingual("source mapping uncertainty", uncertainty)?;
    }
    if mapping.assessment != SourceMappingAssessment::Supported {
        return Err(VerifyError::Invalid(
            "unsupported, conflicting or ambiguous source mappings block publication".into(),
        ));
    }
    if !mapping.uncertainty.is_empty() {
        return Err(VerifyError::Invalid(
            "unresolved source mapping uncertainty blocks publication".into(),
        ));
    }
    Ok(())
}

fn validate_work_coverage(
    coverage: &WorkCoverage,
    source_ids: &BTreeSet<String>,
    queue_source_ids: &BTreeSet<String>,
) -> Result<(), VerifyError> {
    if !valid_id(&coverage.work_id) || !valid_id(&coverage.current_unit_id) {
        return Err(VerifyError::Invalid(
            "coverage work and current-unit ids must be lowercase slugs".into(),
        ));
    }
    if let Some(queue_ref) = &coverage.queue_ref {
        if !valid_id(&queue_ref.inventory_id)
            || !valid_id(&queue_ref.unit_id)
            || queue_ref.unit_id != coverage.current_unit_id
        {
            return Err(VerifyError::Invalid(
                "coverage queue reference must use valid IDs and name the current unit".into(),
            ));
        }
    }
    require_bilingual("coverage work title", &coverage.work_title)?;
    if !coverage.inventory_complete {
        return Err(VerifyError::Invalid(
            "coverage inventory must be complete before an audit can be packaged".into(),
        ));
    }
    if coverage.inventory_source_ids.is_empty() {
        return Err(VerifyError::Invalid(
            "coverage inventory must cite its public source".into(),
        ));
    }
    let mut inventory_source_ids = BTreeSet::new();
    for source_id in &coverage.inventory_source_ids {
        if !valid_id(source_id)
            || !source_ids.contains(source_id)
            || !inventory_source_ids.insert(source_id)
        {
            return Err(VerifyError::Invalid(
                "coverage inventory source ids must uniquely reference audit sources".into(),
            ));
        }
    }
    if coverage.units.len() > 10_000 {
        return Err(VerifyError::Invalid(
            "coverage inventory exceeds the 10000-unit limit".into(),
        ));
    }
    if coverage.units.is_empty() {
        return Err(VerifyError::Invalid(
            "coverage must list at least one unit of the work".into(),
        ));
    }
    let mut ids = BTreeSet::new();
    let mut current_unit_seen = false;
    for unit in &coverage.units {
        if !valid_id(&unit.id) || !ids.insert(&unit.id) {
            return Err(VerifyError::Invalid(
                "coverage unit ids must be unique lowercase slugs".into(),
            ));
        }
        require_bilingual("coverage unit title", &unit.title)?;
        let complete_boundary_required = matches!(
            unit.kind,
            CoverageUnitKind::WholeWork
                | CoverageUnitKind::CompleteSiman
                | CoverageUnitKind::CompleteTeshuvah
                | CoverageUnitKind::SelfContainedChapter
                | CoverageUnitKind::StandaloneEssay
        );
        if let Some(source_id) = &unit.source_id {
            if !valid_source_id(source_id) {
                return Err(VerifyError::Invalid(format!(
                    "coverage unit {} has an invalid stable source id",
                    unit.id
                )));
            }
        }
        if complete_boundary_required && unit.source_id.is_none() {
            return Err(VerifyError::Invalid(format!(
                "complete coverage unit {} needs a stable source id",
                unit.id
            )));
        }
        if complete_boundary_required && unit.boundary.is_none() {
            return Err(VerifyError::Invalid(format!(
                "complete coverage unit {} needs an explicit boundary record",
                unit.id
            )));
        }
        if let Some(parent_id) = &unit.parent_id {
            if !valid_id(parent_id) {
                return Err(VerifyError::Invalid(format!(
                    "coverage unit {} has an invalid parent id",
                    unit.id
                )));
            }
        }
        if let Some(boundary) = &unit.boundary {
            require_bilingual("coverage unit boundary description", &boundary.description)?;
            validate_url(&boundary.evidence_url)?;
        }
        if unit.id == coverage.current_unit_id {
            if current_unit_seen || unit.status != CoverageUnitStatus::Audited {
                return Err(VerifyError::Invalid(
                    "the current coverage unit must appear once with audited status".into(),
                ));
            }
            current_unit_seen = true;
        }
    }
    let units_by_id = coverage
        .units
        .iter()
        .map(|unit| (unit.id.as_str(), unit))
        .collect::<BTreeMap<_, _>>();
    for unit in &coverage.units {
        if let Some(parent_id) = &unit.parent_id {
            let Some(parent) = units_by_id.get(parent_id.as_str()) else {
                return Err(VerifyError::Invalid(format!(
                    "coverage unit {} refers to missing parent {parent_id}",
                    unit.id
                )));
            };
            if parent.id == unit.id
                || unit.source_id.is_none()
                || parent.source_id.is_none()
                || unit.source_id != parent.source_id
            {
                return Err(VerifyError::Invalid(format!(
                    "coverage unit {} must share a source id with a distinct parent",
                    unit.id
                )));
            }
        }
        let mut ancestors = BTreeSet::new();
        let mut cursor = Some(unit);
        while let Some(current) = cursor {
            if !ancestors.insert(current.id.as_str()) {
                return Err(VerifyError::Invalid(
                    "coverage parent relationships must not contain cycles".into(),
                ));
            }
            cursor = current
                .parent_id
                .as_deref()
                .and_then(|parent_id| units_by_id.get(parent_id).copied());
        }
    }
    if !current_unit_seen {
        return Err(VerifyError::Invalid(
            "current_unit_id must identify a listed coverage unit".into(),
        ));
    }
    let current_unit = coverage
        .units
        .iter()
        .find(|unit| unit.id == coverage.current_unit_id)
        .expect("current unit was checked above");
    if current_unit
        .source_id
        .as_ref()
        .is_none_or(|source_id| !queue_source_ids.contains(source_id))
    {
        return Err(VerifyError::Invalid(
            "current coverage unit source id must match exactly one citation queue_source_id"
                .into(),
        ));
    }
    Ok(())
}

fn require_bilingual(field: &str, value: &LocalizedText) -> Result<(), VerifyError> {
    if value.en.trim().is_empty() || value.he.trim().is_empty() {
        return Err(VerifyError::Invalid(format!(
            "{field} must have nonempty English and Hebrew text"
        )));
    }
    Ok(())
}

pub fn parse_claim(path: &Path) -> Result<ClaimRecord, VerifyError> {
    let bytes = fs::read(path).map_err(|error| io_error(path, error))?;
    parse_claim_bytes(&bytes)
}

fn parse_claim_bytes(bytes: &[u8]) -> Result<ClaimRecord, VerifyError> {
    let claim: ClaimRecord = serde_json::from_slice(bytes)?;
    if claim.schema_version != CLAIM_SCHEMA_VERSION {
        return Err(VerifyError::Invalid(format!(
            "claim {} has an unsupported schema version",
            claim.id
        )));
    }
    if !valid_id(&claim.id) || !valid_id(&claim.finding_id) {
        return Err(VerifyError::Invalid(
            "claim or finding id is invalid".into(),
        ));
    }
    require_bilingual("claim proposition", &claim.proposition)?;
    if claim.proposition_formalization.assessment != SourceMappingAssessment::Supported
        || !claim.proposition_formalization.uncertainty.is_empty()
    {
        return Err(VerifyError::Invalid(format!(
            "claim {} proposition-to-formula mapping must be supported and have no unresolved uncertainty",
            claim.id
        )));
    }
    require_bilingual(
        "claim proposition-to-formula rationale",
        &claim.proposition_formalization.rationale,
    )?;
    if claim.premises.is_empty() {
        return Err(VerifyError::Invalid(format!(
            "claim {} has no explicit premises",
            claim.id
        )));
    }
    let mut premise_ids = BTreeSet::new();
    let mut used_atoms = BTreeSet::new();
    for premise in &claim.premises {
        if premise.id == claim.id {
            return Err(VerifyError::Invalid(format!(
                "claim {} and its premises must use distinct node ids",
                claim.id
            )));
        }
        if !valid_id(&premise.id) || !premise_ids.insert(&premise.id) {
            return Err(VerifyError::Invalid(format!(
                "claim {} contains a premise without an id or role",
                claim.id
            )));
        }
        let cited_ids = premise.source_ids.iter().collect::<BTreeSet<_>>();
        if premise.source_ids.is_empty()
            || cited_ids.len() != premise.source_ids.len()
            || premise.source_ids.iter().any(|source| !valid_id(source))
            || premise.source_mappings.is_empty()
        {
            return Err(VerifyError::Invalid(format!(
                "claim {} has a premise without unique source ids and source mappings",
                claim.id
            )));
        }
        let mut mapping_keys = BTreeSet::new();
        let mut mapped_ids = BTreeSet::new();
        for mapping in &premise.source_mappings {
            validate_source_mapping(mapping)?;
            if !mapping_keys.insert((&mapping.source_id, &mapping.locator)) {
                return Err(VerifyError::Invalid(format!(
                    "claim {} premise {} repeats a source passage mapping",
                    claim.id, premise.id
                )));
            }
            mapped_ids.insert(&mapping.source_id);
        }
        if mapped_ids != cited_ids {
            return Err(VerifyError::Invalid(format!(
                "claim {} premise {} source ids do not match its passage mappings",
                claim.id, premise.id
            )));
        }
        require_bilingual("premise", &premise.statement)?;
        premise.formula.collect_atoms(&mut used_atoms, 0)?;
    }
    claim.conclusion.collect_atoms(&mut used_atoms, 0)?;
    let mut declared_atoms = BTreeSet::new();
    for atom in &claim.atom_formalizations {
        if atom.id > 1_000_000_000 || !declared_atoms.insert((atom.id, atom.modality)) {
            return Err(VerifyError::Invalid(format!(
                "claim {} contains an out-of-range or duplicate atom definition",
                claim.id
            )));
        }
        require_bilingual("formal atom meaning", &atom.meaning)?;
        if atom.assessment != SourceMappingAssessment::Supported || !atom.uncertainty.is_empty() {
            return Err(VerifyError::Invalid(format!(
                "claim {} atom {}/{} mapping must be supported and have no unresolved uncertainty",
                claim.id,
                atom.id,
                atom.modality.label()
            )));
        }
        require_bilingual("formal atom mapping rationale", &atom.rationale)?;
    }
    if declared_atoms != used_atoms {
        return Err(VerifyError::Invalid(format!(
            "claim {} atom definitions must cover exactly every atom used by its premise and conclusion formulas",
            claim.id
        )));
    }
    for link in &claim.argument_chain {
        if !valid_id(&link.id)
            || link.from.is_empty()
            || !valid_id(&link.to)
            || link.from.iter().any(|node| !valid_id(node))
        {
            return Err(VerifyError::Invalid(format!(
                "claim {} contains an incomplete argument link",
                claim.id
            )));
        }
        require_bilingual("argument-link reason", &link.reason)?;
    }
    let check = &claim.lean_check;
    validate_relative_path(&check.solution_source)?;
    Ok(claim)
}

pub fn check_integrity(root: &Path) -> Result<(usize, String), VerifyError> {
    let (count, audit_hash, _) = check_integrity_with_files(root)?;
    Ok((count, audit_hash))
}

fn check_integrity_with_files(
    root: &Path,
) -> Result<(usize, String, BTreeMap<String, String>), VerifyError> {
    let integrity_path = root.join("integrity.json");
    let integrity_bytes =
        fs::read(&integrity_path).map_err(|error| io_error(&integrity_path, error))?;
    let integrity: IntegrityFile = serde_json::from_slice(&integrity_bytes)?;
    if integrity.schema_version != INTEGRITY_SCHEMA_VERSION || integrity.algorithm != "sha256" {
        return Err(VerifyError::Invalid(
            "integrity manifest must use schema 2 and sha256".into(),
        ));
    }
    if integrity.files.is_empty() || !integrity.files.contains_key("audit.json") {
        return Err(VerifyError::Invalid(
            "integrity manifest must hash audit.json".into(),
        ));
    }
    let listed: BTreeSet<String> = integrity.files.keys().cloned().collect();
    for entry in &listed {
        validate_relative_path(entry)?;
    }
    let mut observed = BTreeSet::new();
    for item in WalkDir::new(root).follow_links(false) {
        let item = item
            .map_err(|error| VerifyError::Invalid(format!("package traversal failed: {error}")))?;
        if item.file_type().is_symlink() {
            return Err(VerifyError::Invalid(
                "symbolic links are not allowed in a public audit package".into(),
            ));
        }
        if item.file_type().is_dir() || item.path() == integrity_path {
            continue;
        }
        if !item.file_type().is_file() {
            return Err(VerifyError::Invalid(
                "special files are not allowed in an audit package".into(),
            ));
        }
        let relative = item
            .path()
            .strip_prefix(root)
            .map_err(|error| VerifyError::Invalid(error.to_string()))?
            .to_string_lossy()
            .replace('\\', "/");
        validate_relative_path(&relative)?;
        observed.insert(relative);
    }
    if listed != observed {
        return Err(VerifyError::Invalid(
            "integrity manifest does not list exactly the regular files in the package".into(),
        ));
    }
    for (relative, expected) in &integrity.files {
        if expected.len() != 64 || !expected.bytes().all(|byte| byte.is_ascii_hexdigit()) {
            return Err(VerifyError::Invalid(format!(
                "invalid SHA256 digest for {relative}"
            )));
        }
        let path = root.join(validate_relative_path(relative)?);
        let bytes = fs::read(&path).map_err(|error| io_error(&path, error))?;
        let actual = sha256(&bytes);
        if actual != *expected {
            return Err(VerifyError::Invalid(format!(
                "SHA256 mismatch for {relative}"
            )));
        }
    }
    let audit_path = root.join("audit.json");
    let digest = sha256(&fs::read(&audit_path).map_err(|error| io_error(&audit_path, error))?);
    Ok((listed.len(), digest, integrity.files))
}

fn expected_mm0_attachments(
    root: &Path,
    claims: &[ClaimRecord],
) -> Result<Vec<mm0::ProofAttachment>, VerifyError> {
    let mut claim_digests = BTreeMap::new();
    for claim in claims {
        let path = root.join(format!("claims/{}.json", claim.finding_id));
        let claim_bytes = fs::read(&path).map_err(|error| io_error(&path, error))?;
        claim_digests.insert(
            format!("claims/{}.json", claim.finding_id),
            sha256(&claim_bytes),
        );
    }
    expected_mm0_attachments_with_digests(claims, &claim_digests)
}

fn expected_mm0_attachments_with_digests(
    claims: &[ClaimRecord],
    claim_digests: &BTreeMap<String, String>,
) -> Result<Vec<mm0::ProofAttachment>, VerifyError> {
    let mut attachments = Vec::new();
    for claim in claims {
        let claim_path = format!("claims/{}.json", claim.finding_id);
        let claim_digest = claim_digests.get(&claim_path).ok_or_else(|| {
            VerifyError::Invalid(format!(
                "validated package is missing input digest for {claim_path}"
            ))
        })?;
        for link in &claim.argument_chain {
            if let Some(attachment) = mm0::export_link(claim, link, claim_digest)? {
                attachments.push(attachment);
            }
        }
    }
    Ok(attachments)
}

fn validate_mm0_attachments(
    root: &Path,
    expected: &[mm0::ProofAttachment],
    required: bool,
) -> Result<bool, VerifyError> {
    let mut expected_paths = BTreeSet::new();
    for attachment in expected {
        if !expected_paths.insert(attachment.mm0_path.as_str())
            || !expected_paths.insert(attachment.mm1_path.as_str())
        {
            return Err(VerifyError::Invalid(
                "MM0 exporter generated duplicate proof paths".into(),
            ));
        }
    }
    let mut observed = BTreeSet::new();
    for item in WalkDir::new(root).follow_links(false) {
        let item = item.map_err(|error| VerifyError::Invalid(error.to_string()))?;
        if !item.file_type().is_file() {
            continue;
        }
        let relative = item
            .path()
            .strip_prefix(root)
            .map_err(|error| VerifyError::Invalid(error.to_string()))?
            .to_string_lossy()
            .replace('\\', "/");
        if relative.starts_with("mm0/") {
            observed.insert(relative);
        }
    }
    if observed.is_empty() {
        if required && !expected.is_empty() {
            return Err(VerifyError::Invalid(
                "proof archive is missing its generated MM0 attachments".into(),
            ));
        }
        return Ok(false);
    }
    if observed
        != expected_paths
            .iter()
            .map(|path| (*path).to_owned())
            .collect()
    {
        return Err(VerifyError::Invalid(
            "MM0 attachment inventory does not match the eligible claim links".into(),
        ));
    }
    for attachment in expected {
        for (path, expected_bytes) in [
            (&attachment.mm0_path, &attachment.mm0),
            (&attachment.mm1_path, &attachment.mm1),
        ] {
            let full_path = root.join(validate_relative_path(path)?);
            let actual = fs::read(&full_path).map_err(|error| io_error(&full_path, error))?;
            if actual != *expected_bytes {
                return Err(VerifyError::Invalid(format!(
                    "MM0 attachment {path} does not match its claim-bound deterministic export"
                )));
            }
        }
    }
    Ok(true)
}

struct ValidatedPackage {
    audit: AuditRecord,
    claims: Vec<ClaimRecord>,
    file_count: usize,
    audit_hash: String,
    input_hashes: BTreeMap<String, String>,
    lean_sources: BTreeMap<String, Vec<u8>>,
    mm0_attachments: Vec<mm0::ProofAttachment>,
}

pub fn validate_package(
    root: &Path,
) -> Result<(AuditRecord, Vec<ClaimRecord>, usize, String), VerifyError> {
    let validated = validate_package_with_inputs(root)?;
    Ok((
        validated.audit,
        validated.claims,
        validated.file_count,
        validated.audit_hash,
    ))
}

fn validate_package_with_inputs(root: &Path) -> Result<ValidatedPackage, VerifyError> {
    if !root.is_dir() {
        return Err(VerifyError::Invalid(
            "audit package root is not a directory".into(),
        ));
    }
    let audit_path = root.join("audit.json");
    let audit_bytes = fs::read(&audit_path).map_err(|error| io_error(&audit_path, error))?;
    let audit_input_hash = sha256(&audit_bytes);
    let audit = parse_audit_bytes(&audit_bytes)?;
    let mut input_hashes = BTreeMap::from([("audit.json".to_owned(), audit_input_hash.clone())]);
    let mut lean_sources = BTreeMap::new();
    let mut claims = Vec::new();
    let mut referenced_findings = BTreeSet::new();
    let mut unique_ids = BTreeSet::new();
    for finding in &audit.findings {
        let filename = format!("claims/{}.json", finding.id);
        let relative = validate_relative_path(&filename)?;
        let path = root.join(relative);
        let claim_bytes = fs::read(&path).map_err(|error| io_error(&path, error))?;
        input_hashes.insert(filename.clone(), sha256(&claim_bytes));
        let claim = parse_claim_bytes(&claim_bytes)?;
        if claim.finding_id != finding.id {
            return Err(VerifyError::Invalid(format!(
                "claim {} points to finding {}, expected {}",
                claim.id, claim.finding_id, finding.id
            )));
        }
        if !unique_ids.insert(claim.id.clone()) {
            return Err(VerifyError::Invalid(format!(
                "duplicate claim id {}",
                claim.id
            )));
        }
        referenced_findings.insert(claim.finding_id.clone());
        if claim.argument_chain.is_empty() {
            return Err(VerifyError::Invalid(format!(
                "claim {} has no explicit argument links",
                claim.id
            )));
        }
        if claim
            .argument_chain
            .last()
            .is_none_or(|link| link.to != claim.id)
        {
            return Err(VerifyError::Invalid(format!(
                "claim {} argument chain must end at its conclusion",
                claim.id
            )));
        }
        let premise_by_id = claim
            .premises
            .iter()
            .map(|premise| (premise.id.as_str(), premise))
            .collect::<BTreeMap<_, _>>();
        let mut available = claim
            .premises
            .iter()
            .filter(|premise| {
                matches!(
                    premise.role,
                    ClaimRole::ExplicitSourceStatement
                        | ClaimRole::ReportedOpinion
                        | ClaimRole::Interpretation
                        | ClaimRole::CaseClassification
                )
            })
            .map(|premise| premise.id.as_str())
            .collect::<BTreeSet<_>>();
        let mut weak_nodes = BTreeSet::new();
        let mut link_ids = BTreeSet::new();
        let mut targeted_premises = BTreeSet::new();
        for link in &claim.argument_chain {
            if !link_ids.insert(&link.id) || available.contains(link.to.as_str()) {
                return Err(VerifyError::Invalid(format!(
                    "claim {} has an invalid or dangling argument link",
                    claim.id
                )));
            }
            let mut from_ids = BTreeSet::new();
            for from in &link.from {
                if !from_ids.insert(from.as_str()) || !available.contains(from.as_str()) {
                    return Err(VerifyError::Invalid(format!(
                        "claim {} link {} uses a missing or repeated input node {from}",
                        claim.id, link.id
                    )));
                }
            }
            if link.to != claim.id && !premise_by_id.contains_key(link.to.as_str()) {
                return Err(VerifyError::Invalid(format!(
                    "claim {} link {} targets an unknown node",
                    claim.id, link.id
                )));
            }
            if !weak_nodes.is_disjoint(&from_ids) && link.status == FindingStatus::Supported {
                return Err(VerifyError::Invalid(format!(
                    "claim {} link {} depends on an earlier gap or conflict and cannot be marked supported",
                    claim.id, link.id
                )));
            }
            if let Some(target) = premise_by_id.get(link.to.as_str()) {
                if matches!(
                    target.role,
                    ClaimRole::AddedPremise | ClaimRole::Inference | ClaimRole::Conclusion
                ) {
                    targeted_premises.insert(link.to.as_str());
                }
            }
            if matches!(
                link.status,
                FindingStatus::LogicalGap
                    | FindingStatus::Contradiction
                    | FindingStatus::InternalInconsistency
            ) {
                weak_nodes.insert(link.to.as_str());
            }
            available.insert(link.to.as_str());
        }
        for premise in &claim.premises {
            if matches!(
                premise.role,
                ClaimRole::AddedPremise | ClaimRole::Inference | ClaimRole::Conclusion
            ) && !targeted_premises.contains(premise.id.as_str())
            {
                return Err(VerifyError::Invalid(format!(
                    "claim {} derived node {} is absent from the argument chain",
                    claim.id, premise.id
                )));
            }
        }
        let first_issue = claim.argument_chain.iter().find(|link| {
            matches!(
                link.status,
                FindingStatus::LogicalGap
                    | FindingStatus::Contradiction
                    | FindingStatus::InternalInconsistency
            )
        });
        let expected_status = first_issue.map(|link| link.status).unwrap_or_else(|| {
            if claim
                .argument_chain
                .iter()
                .any(|link| link.status == FindingStatus::Conditional)
            {
                FindingStatus::Conditional
            } else {
                FindingStatus::Supported
            }
        });
        if finding.status != expected_status {
            return Err(VerifyError::Invalid(format!(
                "finding {} status does not match its earliest formally checked argument link",
                finding.id
            )));
        }
        if finding.first_issue_link_id.as_deref() != first_issue.map(|link| link.id.as_str()) {
            return Err(VerifyError::Invalid(format!(
                "finding {} does not identify its earliest gap or conflict link",
                finding.id
            )));
        }
        if finding.first_issue_summary.as_ref() != first_issue.map(|link| &link.reason) {
            return Err(VerifyError::Invalid(format!(
                "finding {} first-issue explanation does not match the cited argument link",
                finding.id
            )));
        }
        let known_sources = audit
            .sources
            .iter()
            .map(|source| source.id.as_str())
            .collect::<BTreeSet<_>>();
        if claim
            .premises
            .iter()
            .flat_map(|premise| {
                premise.source_ids.iter().chain(
                    premise
                        .source_mappings
                        .iter()
                        .map(|mapping| &mapping.source_id),
                )
            })
            .any(|source| !known_sources.contains(source.as_str()))
        {
            return Err(VerifyError::Invalid(format!(
                "claim {} cites a source id absent from audit.json",
                claim.id
            )));
        }
        let expected_solution = format!("claims/{}.lean", finding.id);
        if claim.lean_check.solution_source != expected_solution {
            return Err(VerifyError::Invalid(format!(
                "claim {} solution source must be {expected_solution}",
                claim.id
            )));
        }
        let solution = root.join(validate_relative_path(&claim.lean_check.solution_source)?);
        if !solution.is_file() {
            return Err(VerifyError::Invalid(format!(
                "claim {} is missing solution source {}",
                claim.id, claim.lean_check.solution_source
            )));
        }
        let solution_bytes = fs::read(&solution).map_err(|error| io_error(&solution, error))?;
        input_hashes.insert(
            claim.lean_check.solution_source.clone(),
            sha256(&solution_bytes),
        );
        lean_sources.insert(claim.lean_check.solution_source.clone(), solution_bytes);
        claims.push(claim);
    }
    let (input_sha256, output_sha256) = source_analysis_digests(&audit, &claims)?;
    if input_sha256 != audit.source_analysis.input_sha256 {
        return Err(VerifyError::Invalid(
            "source analysis input SHA-256 does not match the packaged source passages and premises"
                .into(),
        ));
    }
    if output_sha256 != audit.source_analysis.output_sha256 {
        return Err(VerifyError::Invalid(
            "source analysis output SHA-256 does not match the packaged mapping assessments and reasons"
                .into(),
        ));
    }
    if referenced_findings.len() != audit.findings.len() {
        return Err(VerifyError::Invalid(
            "not every published finding has a formal claim".into(),
        ));
    }
    let (count, audit_hash, integrity_hashes) = check_integrity_with_files(root)?;
    if audit_hash != audit_input_hash
        || input_hashes
            .iter()
            .any(|(path, digest)| integrity_hashes.get(path) != Some(digest))
    {
        return Err(VerifyError::Invalid(
            "audit or claim inputs changed while the package was being validated".into(),
        ));
    }
    if count + 1 != root_regular_file_count(root)? {
        return Err(VerifyError::Invalid(
            "integrity inventory is incomplete".into(),
        ));
    }
    let mm0_attachments = expected_mm0_attachments_with_digests(&claims, &input_hashes)?;
    validate_mm0_attachments(root, &mm0_attachments, false)?;
    let mut allowed = BTreeSet::from([
        "audit.json".to_owned(),
        "integrity.json".to_owned(),
        "README.md".to_owned(),
    ]);
    for finding in &audit.findings {
        allowed.insert(format!("claims/{}.json", finding.id));
        allowed.insert(format!("claims/{}.lean", finding.id));
    }
    for attachment in &mm0_attachments {
        allowed.insert(attachment.mm0_path.clone());
        allowed.insert(attachment.mm1_path.clone());
    }
    for item in WalkDir::new(root).follow_links(false) {
        let item = item.map_err(|error| VerifyError::Invalid(error.to_string()))?;
        if item.path() == root {
            continue;
        }
        let relative = item
            .path()
            .strip_prefix(root)
            .map_err(|error| VerifyError::Invalid(error.to_string()))?
            .to_string_lossy()
            .replace('\\', "/");
        if item.file_type().is_dir() {
            let allowed_claim_dir = relative == "claims";
            let allowed_mm0_dir = relative == "mm0"
                || (relative.starts_with("mm0/")
                    && relative.split('/').count() == 2
                    && mm0_attachments
                        .iter()
                        .any(|proof| proof.mm0_path.starts_with(&format!("{relative}/"))));
            if !allowed_claim_dir && !allowed_mm0_dir {
                return Err(VerifyError::Invalid(format!(
                    "unapproved public package directory {relative}"
                )));
            }
        } else if !allowed.contains(&relative) {
            return Err(VerifyError::Invalid(format!(
                "unapproved public package file {relative}"
            )));
        }
    }
    Ok(ValidatedPackage {
        audit,
        claims,
        file_count: count,
        audit_hash,
        input_hashes,
        lean_sources,
        mm0_attachments,
    })
}

fn source_analysis_digests(
    audit: &AuditRecord,
    claims: &[ClaimRecord],
) -> Result<(String, String), VerifyError> {
    let sources = audit
        .sources
        .iter()
        .map(|source| (source.id.as_str(), source))
        .collect::<BTreeMap<_, _>>();
    let mut ordered_claims = claims.iter().collect::<Vec<_>>();
    ordered_claims.sort_by(|left, right| left.id.cmp(&right.id));

    let mut input_rows = Vec::new();
    let mut output_rows = Vec::new();
    let mut formalization_inputs = Vec::new();
    let mut formalization_outputs = Vec::new();
    let mut atom_formalization_inputs = Vec::new();
    let mut atom_formalization_outputs = Vec::new();
    for claim in ordered_claims {
        formalization_inputs.push(serde_json::json!({
            "claim_id": claim.id,
            "proposition": claim.proposition,
            "conclusion": claim.conclusion,
        }));
        formalization_outputs.push(serde_json::json!({
            "claim_id": claim.id,
            "assessment": claim.proposition_formalization.assessment,
            "rationale": claim.proposition_formalization.rationale,
            "uncertainty": claim.proposition_formalization.uncertainty,
        }));
        let mut claim_atoms = claim.atom_formalizations.iter().collect::<Vec<_>>();
        claim_atoms.sort_by_key(|atom| (atom.id, atom.modality));
        let mut conclusion_atoms = BTreeSet::new();
        claim.conclusion.collect_atoms(&mut conclusion_atoms, 0)?;
        for atom in claim_atoms {
            let mut premise_ids = Vec::new();
            let mut premises = claim.premises.iter().collect::<Vec<_>>();
            premises.sort_by(|left, right| left.id.cmp(&right.id));
            for premise in premises {
                let mut premise_atoms = BTreeSet::new();
                premise.formula.collect_atoms(&mut premise_atoms, 0)?;
                if premise_atoms.contains(&(atom.id, atom.modality)) {
                    premise_ids.push(premise.id.as_str());
                }
            }
            atom_formalization_inputs.push(serde_json::json!({
                "claim_id": claim.id,
                "atom_id": atom.id,
                "modality": atom.modality,
                "meaning": atom.meaning,
                "occurs_in_conclusion": conclusion_atoms.contains(&(atom.id, atom.modality)),
                "premise_ids": premise_ids,
            }));
            atom_formalization_outputs.push(serde_json::json!({
                "claim_id": claim.id,
                "atom_id": atom.id,
                "modality": atom.modality,
                "assessment": atom.assessment,
                "rationale": atom.rationale,
                "uncertainty": atom.uncertainty,
            }));
        }
        let mut premises = claim.premises.iter().collect::<Vec<_>>();
        premises.sort_by(|left, right| left.id.cmp(&right.id));
        for premise in premises {
            let mut mappings = premise.source_mappings.iter().collect::<Vec<_>>();
            mappings.sort_by(|left, right| {
                (&left.source_id, &left.locator).cmp(&(&right.source_id, &right.locator))
            });
            for mapping in mappings {
                let source = sources.get(mapping.source_id.as_str()).ok_or_else(|| {
                    VerifyError::Invalid(format!(
                        "source mapping names unknown citation {}",
                        mapping.source_id
                    ))
                })?;
                input_rows.push(serde_json::json!({
                    "claim_id": claim.id,
                    "premise_id": premise.id,
                    "statement": premise.statement,
                    "formula": premise.formula,
                    "role": premise.role,
                    "layer": premise.layer,
                    "source": source,
                    "source_id": mapping.source_id,
                    "locator": mapping.locator,
                    "language": mapping.language,
                    "quoted_text": mapping.quoted_text,
                    "quoted_text_sha256": mapping.quoted_text_sha256,
                }));
                output_rows.push(serde_json::json!({
                    "claim_id": claim.id,
                    "premise_id": premise.id,
                    "source_id": mapping.source_id,
                    "locator": mapping.locator,
                    "assessment": mapping.assessment,
                    "rationale": mapping.rationale,
                    "uncertainty": mapping.uncertainty,
                }));
            }
        }
    }
    let input = serde_json::json!({
        "schema_version": 4,
        "mappings": input_rows,
        "formalizations": formalization_inputs,
        "atom_formalizations": atom_formalization_inputs,
    });
    let output = serde_json::json!({
        "schema_version": 4,
        "mappings": output_rows,
        "formalizations": formalization_outputs,
        "atom_formalizations": atom_formalization_outputs,
    });
    let input_bytes = serde_json::to_vec(&input)?;
    let output_bytes = serde_json::to_vec(&output)?;
    Ok((sha256(&input_bytes), sha256(&output_bytes)))
}

fn root_regular_file_count(root: &Path) -> Result<usize, VerifyError> {
    WalkDir::new(root)
        .follow_links(false)
        .into_iter()
        .try_fold(0usize, |count, item| {
            let item = item.map_err(|error| VerifyError::Invalid(error.to_string()))?;
            if item.file_type().is_file() {
                Ok(count + 1)
            } else {
                Ok(count)
            }
        })
}

fn create_staging_dir() -> Result<tempfile::TempDir, VerifyError> {
    let root = std::env::var_os("HALACHA_VERIFIER_CACHE_DIR")
        .map(PathBuf::from)
        .or_else(|| {
            std::env::var_os("XDG_CACHE_HOME")
                .map(|path| PathBuf::from(path).join("halacha-verifier"))
        })
        .or_else(|| {
            std::env::var_os("HOME").map(|path| PathBuf::from(path).join(".cache/halacha-verifier"))
        })
        .unwrap_or_else(std::env::temp_dir);
    fs::create_dir_all(&root).map_err(|error| io_error(&root, error))?;
    tempfile::Builder::new()
        .prefix("audit-")
        .tempdir_in(&root)
        .map_err(|error| io_error(&root, error))
}

fn extract_archive(archive_path: &Path, root: &Path) -> Result<(), VerifyError> {
    let metadata = fs::metadata(archive_path).map_err(|error| io_error(archive_path, error))?;
    if metadata.len() > MAX_ARCHIVE_BYTES {
        return Err(VerifyError::Invalid(
            "audit archive exceeds the 512 MiB compressed-size limit".into(),
        ));
    }
    let file = File::open(archive_path).map_err(|error| io_error(archive_path, error))?;
    let mut archive = ZipArchive::new(file)?;
    if archive.len() > MAX_ARCHIVE_ENTRIES {
        return Err(VerifyError::Invalid(
            "audit archive contains too many entries".into(),
        ));
    }
    let mut names = BTreeSet::new();
    let mut total_bytes = 0u64;
    for index in 0..archive.len() {
        let mut entry = archive.by_index(index)?;
        let filename = entry.name()?.into_owned();
        if entry.is_symlink() {
            return Err(VerifyError::Invalid(
                "symbolic links are not allowed in an audit archive".into(),
            ));
        }
        if filename.ends_with('/') {
            if filename
                .trim_end_matches('/')
                .split('/')
                .any(|part| part.is_empty() || part == "." || part == "..")
            {
                return Err(VerifyError::Invalid(format!(
                    "unsafe ZIP directory path {filename:?}"
                )));
            }
            continue;
        }
        if !names.insert(filename.clone()) {
            return Err(VerifyError::Invalid(format!(
                "duplicate ZIP entry {filename:?}"
            )));
        }
        let relative = validate_relative_path(&filename)?;
        if entry.size() > MAX_ENTRY_BYTES {
            return Err(VerifyError::Invalid(format!(
                "ZIP entry {filename:?} exceeds the 64 MiB size limit"
            )));
        }
        total_bytes = total_bytes.saturating_add(entry.size());
        if total_bytes > MAX_ARCHIVE_BYTES {
            return Err(VerifyError::Invalid(
                "audit archive expands beyond the 512 MiB limit".into(),
            ));
        }
        let destination = root.join(relative);
        let parent = destination
            .parent()
            .ok_or_else(|| VerifyError::Invalid(format!("ZIP entry {filename:?} has no parent")))?;
        fs::create_dir_all(parent).map_err(|error| io_error(parent, error))?;
        let mut output = File::options()
            .write(true)
            .create_new(true)
            .open(&destination)
            .map_err(|error| io_error(&destination, error))?;
        let declared_size = entry.size();
        let copied = std::io::copy(&mut entry.by_ref().take(declared_size + 1), &mut output)
            .map_err(|error| io_error(&destination, error))?;
        if copied != declared_size {
            return Err(VerifyError::Invalid(format!(
                "ZIP entry {filename:?} was truncated"
            )));
        }
        output
            .flush()
            .map_err(|error| io_error(&destination, error))?;
    }
    if !root.join("audit.json").is_file() || !root.join("integrity.json").is_file() {
        return Err(VerifyError::Invalid(
            "archive must contain audit.json and integrity.json at its root".into(),
        ));
    }
    Ok(())
}

pub fn read_package_root(
    path: &Path,
) -> Result<(PathBuf, Option<tempfile::TempDir>, Option<String>), VerifyError> {
    if path.is_dir() {
        return Ok((path.to_owned(), None, None));
    }
    let staging = create_staging_dir()?;
    let snapshot_path = staging.path().join("source.zip");
    let mut source = File::open(path).map_err(|error| io_error(path, error))?;
    let metadata = source.metadata().map_err(|error| io_error(path, error))?;
    if !metadata.is_file() || metadata.len() > MAX_ARCHIVE_BYTES {
        return Err(VerifyError::Invalid(
            "audit archive must be a regular file no larger than 512 MiB".into(),
        ));
    }
    let mut snapshot = File::options()
        .write(true)
        .create_new(true)
        .open(&snapshot_path)
        .map_err(|error| io_error(&snapshot_path, error))?;
    let mut hasher = Sha256::new();
    let mut copied = 0u64;
    let mut buffer = [0u8; 64 * 1024];
    loop {
        let count = source
            .read(&mut buffer)
            .map_err(|error| io_error(path, error))?;
        if count == 0 {
            break;
        }
        copied = copied.saturating_add(count as u64);
        if copied > MAX_ARCHIVE_BYTES {
            return Err(VerifyError::Invalid(
                "audit archive exceeds the 512 MiB compressed-size limit".into(),
            ));
        }
        snapshot
            .write_all(&buffer[..count])
            .map_err(|error| io_error(&snapshot_path, error))?;
        hasher.update(&buffer[..count]);
    }
    snapshot
        .flush()
        .map_err(|error| io_error(&snapshot_path, error))?;
    drop(snapshot);
    let archive_sha256 = format!("{:x}", hasher.finalize());
    let contents_root = staging.path().join("contents");
    fs::create_dir(&contents_root).map_err(|error| io_error(&contents_root, error))?;
    extract_archive(&snapshot_path, &contents_root)?;
    Ok((contents_root, Some(staging), Some(archive_sha256)))
}

fn formula_for_node<'a>(claim: &'a ClaimRecord, node: &str) -> Result<&'a Formula, VerifyError> {
    if node == claim.id {
        return Ok(&claim.conclusion);
    }
    claim
        .premises
        .iter()
        .find(|premise| premise.id == node)
        .map(|premise| &premise.formula)
        .ok_or_else(|| {
            VerifyError::Invalid(format!(
                "claim {} refers to missing formula node {node}",
                claim.id
            ))
        })
}

fn link_theorem_name(link: &ArgumentLink) -> String {
    format!("audit_step_{}", link.id.replace('-', "_"))
}

fn lean_result_type(status: FindingStatus, premises_name: &str, conclusion_name: &str) -> String {
    match status {
        FindingStatus::Supported | FindingStatus::Conditional => {
            format!(
                "HalachaVerifier.HasModel {premises_name} ∧ HalachaVerifier.Entails {premises_name} {conclusion_name}"
            )
        }
        FindingStatus::LogicalGap => {
            format!("HalachaVerifier.UnderDetermined {premises_name} {conclusion_name}")
        }
        FindingStatus::Contradiction => {
            format!(
                "HalachaVerifier.HasModel {premises_name} ∧ HalachaVerifier.Refutes {premises_name} {conclusion_name}"
            )
        }
        FindingStatus::InternalInconsistency => {
            format!("¬ HalachaVerifier.HasModel {premises_name}")
        }
    }
}

fn render_lean_challenge(claim: &ClaimRecord) -> Result<(String, Vec<String>), VerifyError> {
    let mut source = String::from("import HalachaVerifier.Model\n\n");
    let mut theorem_names = Vec::new();
    for link in &claim.argument_chain {
        let name = link_theorem_name(link);
        let premise_formulas = link
            .from
            .iter()
            .map(|node| formula_for_node(claim, node).map(Formula::to_lean))
            .collect::<Result<Vec<_>, _>>()?
            .join(",\n  ");
        let conclusion = formula_for_node(claim, &link.to)?.to_lean();
        source.push_str(&format!(
            "theorem {name} : {} := by\n  sorry\n\n",
            lean_result_type(
                link.status,
                &format!("[\n  {premise_formulas}\n]"),
                &format!("({conclusion})")
            )
        ));
        theorem_names.push(name);
    }
    Ok((source, theorem_names))
}

fn render_comparator_config(theorem_names: &[String]) -> String {
    serde_json::json!({
        "challenge_module": "Challenge",
        "solution_module": "Solution",
        "theorem_names": theorem_names,
        "permitted_axioms": ["propext", "Quot.sound", "Classical.choice"]
    })
    .to_string()
}

fn run_lean(
    claim: &ClaimRecord,
    source: &[u8],
) -> Result<(String, bool, BTreeMap<String, String>), VerifyError> {
    let (challenge_source, theorem_names) = render_lean_challenge(claim)?;
    let comparator_config = render_comparator_config(&theorem_names);
    let runner = create_staging_dir()?;
    let lakefile = runner.path().join("lakefile.toml");
    let manifest = runner.path().join("lake-manifest.json");
    let toolchain = runner.path().join("lean-toolchain");
    let library = runner.path().join("HalachaVerifier");
    fs::create_dir(&library).map_err(|error| io_error(&library, error))?;
    let model = library.join("Model.lean");
    let challenge = runner.path().join("Challenge.lean");
    let solution = runner.path().join("Solution.lean");
    let config = runner.path().join("comparator.json");
    fs::write(&lakefile, include_str!("../lean/lakefile.toml"))
        .map_err(|error| io_error(&lakefile, error))?;
    fs::write(&manifest, include_str!("../lean/lake-manifest.json"))
        .map_err(|error| io_error(&manifest, error))?;
    fs::write(&toolchain, include_str!("../lean/lean-toolchain"))
        .map_err(|error| io_error(&toolchain, error))?;
    fs::write(&model, include_str!("../lean/HalachaVerifier/Model.lean"))
        .map_err(|error| io_error(&model, error))?;
    fs::write(&challenge, challenge_source.as_bytes())
        .map_err(|error| io_error(&challenge, error))?;
    fs::write(&solution, source).map_err(|error| io_error(&solution, error))?;
    fs::write(&config, comparator_config.as_bytes()).map_err(|error| io_error(&config, error))?;
    let mut command = Command::new("lake");
    command
        .current_dir(runner.path())
        .arg("comparator")
        .arg("--config")
        .arg(&config)
        .arg("--paranoid")
        .arg("--json");
    let output = run_process_bounded(
        command,
        "Lean paranoid comparator",
        Duration::from_secs(20 * 60),
    )?;
    let stdout = String::from_utf8_lossy(&output.stdout).trim().to_owned();
    if !output.status.success() {
        return Err(VerifyError::Tool(format!(
            "Lean check for claim {} failed. stderr: {}; generated challenge: {}; stdout: {}",
            claim.id,
            String::from_utf8_lossy(&output.stderr).trim(),
            challenge_source,
            stdout
        )));
    }
    let report: serde_json::Value = serde_json::from_str(&stdout)?;
    let judgment = report.get("judgement").and_then(serde_json::Value::as_str);
    let sandboxed = report
        .get("sandboxed")
        .and_then(serde_json::Value::as_bool)
        .unwrap_or(false);
    if judgment != Some("accepted") || !sandboxed {
        return Err(VerifyError::Tool(format!(
            "Lean comparator rejected claim {} or did not sandbox it: {stdout}",
            claim.id
        )));
    }
    let output_sha256 = normalized_lean_report_sha256(&report)?;
    let mut inputs = BTreeMap::new();
    inputs.insert(
        "generated/Challenge.lean".into(),
        sha256(challenge_source.as_bytes()),
    );
    inputs.insert(
        "generated/comparator.json".into(),
        sha256(comparator_config.as_bytes()),
    );
    inputs.insert(claim.lean_check.solution_source.clone(), sha256(source));
    inputs.insert(
        "core/HalachaVerifier/Model.lean".into(),
        sha256(include_bytes!("../lean/HalachaVerifier/Model.lean")),
    );
    Ok((output_sha256, sandboxed, inputs))
}

fn normalized_lean_report_sha256(report: &serde_json::Value) -> Result<String, VerifyError> {
    fn remove_volatile_outputs(value: &mut serde_json::Value) {
        match value {
            serde_json::Value::Object(object) => {
                object.remove("output");
                for child in object.values_mut() {
                    remove_volatile_outputs(child);
                }
            }
            serde_json::Value::Array(items) => {
                for item in items {
                    remove_volatile_outputs(item);
                }
            }
            _ => {}
        }
    }

    let mut stable_report = report.clone();
    remove_volatile_outputs(&mut stable_report);
    let bytes = serde_json::to_vec(&stable_report)?;
    Ok(sha256(&bytes))
}

fn solver_path() -> Result<PathBuf, VerifyError> {
    let path = std::env::var_os("HALACHA_VERIFIER_CVC5")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("cvc5"));
    if path.is_absolute() && path.is_file() {
        return path.canonicalize().map_err(|error| io_error(path, error));
    }
    if let Some(paths) = std::env::var_os("PATH") {
        for directory in std::env::split_paths(&paths) {
            let candidate = directory.join(&path);
            if candidate.is_file() {
                return candidate
                    .canonicalize()
                    .map_err(|error| io_error(candidate, error));
            }
        }
    }
    Err(VerifyError::Tool(
        "cvc5 is missing. Run scripts/install-checkers.sh and make sure ~/.local/bin is on PATH"
            .into(),
    ))
}

fn solver_condition(premises: &[&Formula], conclusion: &Formula, status: FindingStatus) -> String {
    let context = solver_context(premises);
    match status {
        FindingStatus::Supported | FindingStatus::Conditional | FindingStatus::LogicalGap => {
            format!("(and {context} (not {}))", conclusion.to_smt())
        }
        FindingStatus::Contradiction => {
            format!("(and {context} {})", conclusion.to_smt())
        }
        FindingStatus::InternalInconsistency => context,
    }
}

fn solver_context(premises: &[&Formula]) -> String {
    let premises = premises
        .iter()
        .map(|formula| formula.to_smt())
        .collect::<Vec<_>>();
    if premises.len() == 1 {
        premises[0].clone()
    } else {
        format!("(and {})", premises.join(" "))
    }
}

fn requires_satisfiable_context(status: FindingStatus) -> bool {
    matches!(
        status,
        FindingStatus::Supported | FindingStatus::Conditional | FindingStatus::Contradiction
    )
}

fn render_solver_query(
    premises: &[&Formula],
    conclusion: &Formula,
    status: FindingStatus,
    include_values: bool,
) -> (String, BTreeMap<String, AtomKey>) {
    let mut atom_keys = BTreeSet::new();
    for premise in premises {
        let _ = premise.collect_atoms(&mut atom_keys, 0);
    }
    let _ = conclusion.collect_atoms(&mut atom_keys, 0);
    let names = atom_keys
        .iter()
        .copied()
        .map(|atom| (atom_name(atom), atom))
        .collect::<BTreeMap<_, _>>();
    let mut query = String::from("(set-logic QF_UF)\n");
    for name in names.keys() {
        query.push_str(&format!("(declare-fun {name} () Bool)\n"));
    }
    query.push_str(&format!(
        "(assert {})\n(check-sat)\n",
        solver_condition(premises, conclusion, status)
    ));
    if include_values && !names.is_empty() {
        query.push_str(&format!(
            "(get-value ({}))\n",
            names.keys().cloned().collect::<Vec<_>>().join(" ")
        ));
    }
    (query, names)
}

fn parse_solver_model(
    stdout: &str,
    names: &BTreeMap<String, AtomKey>,
) -> Result<BTreeMap<AtomKey, bool>, VerifyError> {
    let mut lines = stdout.lines();
    if lines.next().map(str::trim) != Some("sat") {
        return Err(VerifyError::Tool(
            "cvc5 counterexample query did not start with sat".into(),
        ));
    }
    let values = lines
        .flat_map(|line| line.split(|ch: char| ch == '(' || ch == ')' || ch.is_whitespace()))
        .filter(|part| !part.is_empty())
        .collect::<Vec<_>>();
    if values.len() != names.len() * 2 {
        return Err(VerifyError::Tool(format!(
            "cvc5 returned {} model tokens for {} formal atoms",
            values.len(),
            names.len()
        )));
    }
    let mut model = BTreeMap::new();
    for pair in values.chunks_exact(2) {
        let atom = names.get(pair[0]).ok_or_else(|| {
            VerifyError::Tool(format!("cvc5 returned an unknown atom {}", pair[0]))
        })?;
        let value = match pair[1] {
            "true" => true,
            "false" => false,
            other => {
                return Err(VerifyError::Tool(format!(
                    "cvc5 returned non-Boolean value {other}"
                )));
            }
        };
        if model.insert(*atom, value).is_some() {
            return Err(VerifyError::Tool(
                "cvc5 returned a duplicate atom value".into(),
            ));
        }
    }
    Ok(model)
}

fn validate_model_polarity(
    premises: &[&Formula],
    conclusion: &Formula,
    model: &BTreeMap<AtomKey, bool>,
    conclusion_holds: bool,
    claim_id: &str,
    step_id: &str,
    polarity_name: &str,
) -> Result<(), VerifyError> {
    let premises_hold = premises
        .iter()
        .all(|formula| formula.evaluate(model).unwrap_or(false));
    let observed_conclusion = conclusion.evaluate(model)?;
    if !premises_hold || observed_conclusion != conclusion_holds {
        return Err(VerifyError::Tool(format!(
            "cvc5 {polarity_name} witness for claim {claim_id}, step {step_id} failed independent evaluation"
        )));
    }
    Ok(())
}

fn validate_logical_gap_witnesses(
    premises: &[&Formula],
    conclusion: &Formula,
    negative_model: &BTreeMap<AtomKey, bool>,
    positive_model: &BTreeMap<AtomKey, bool>,
    claim_id: &str,
    step_id: &str,
) -> Result<(), VerifyError> {
    validate_model_polarity(
        premises,
        conclusion,
        negative_model,
        false,
        claim_id,
        step_id,
        "negative-polarity logical-gap",
    )?;
    validate_model_polarity(
        premises,
        conclusion,
        positive_model,
        true,
        claim_id,
        step_id,
        "positive-polarity logical-gap",
    )
}

fn combined_logical_gap_output_sha256(negative: &str, positive: &str) -> String {
    let mut digest = Sha256::new();
    digest.update(b"halacha-verifier/logical-gap-models/v1\0");
    digest.update((negative.len() as u64).to_be_bytes());
    digest.update(negative.as_bytes());
    digest.update((positive.len() as u64).to_be_bytes());
    digest.update(positive.as_bytes());
    hex::encode(digest.finalize())
}

fn execute_smt(query: &str, claim_id: &str, step_id: &str) -> Result<String, VerifyError> {
    let staging = create_staging_dir()?;
    let input = staging.path().join(format!("{step_id}.smt2"));
    fs::write(&input, query).map_err(|error| io_error(&input, error))?;
    let executable = solver_path()?;
    let mut command = Command::new("bwrap");
    command
        .args([
            "--ro-bind",
            "/",
            "/",
            "--tmpfs",
            "/tmp",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--unshare-all",
            "--die-with-parent",
            "--new-session",
            "--clearenv",
            "--setenv",
            "LC_ALL",
            "C",
            "--",
        ])
        .arg(&executable)
        .arg("--lang=smt2")
        .arg("--seed=1")
        .arg("--sat-random-seed=1")
        .arg("--produce-models")
        .arg("--check-models")
        .arg("--rlimit=1000000")
        .arg("--tlimit=30000")
        .arg(&input);
    let output = run_process_bounded(command, "sandboxed cvc5", Duration::from_secs(45))?;
    if !output.status.success() {
        return Err(VerifyError::Tool(format!(
            "cvc5 check for claim {claim_id}, step {step_id} failed: {}",
            String::from_utf8_lossy(&output.stderr).trim()
        )));
    }
    Ok(String::from_utf8_lossy(&output.stdout).into_owned())
}

fn run_solver(
    claim: &ClaimRecord,
    link: &ArgumentLink,
) -> Result<
    (
        String,
        String,
        BTreeMap<String, String>,
        Option<BTreeMap<String, bool>>,
        Option<BTreeMap<String, bool>>,
        usize,
        Option<String>,
        Option<String>,
    ),
    VerifyError,
> {
    let premises = link
        .from
        .iter()
        .map(|node| formula_for_node(claim, node))
        .collect::<Result<Vec<_>, _>>()?;
    let conclusion = formula_for_node(claim, &link.to)?;
    let mut runs = 0usize;
    let mut inputs = BTreeMap::new();
    let (context_result, context_output_sha256) = if requires_satisfiable_context(link.status) {
        let (context_query, _) = render_solver_query(
            &premises,
            conclusion,
            FindingStatus::InternalInconsistency,
            false,
        );
        let context_output = execute_smt(&context_query, &claim.id, &link.id)?;
        runs += 1;
        let context_result = parse_satisfiability_result(
            &context_output,
            &claim.id,
            &link.id,
            "premise consistency check",
        )?;
        if context_result != "sat" {
            return Err(VerifyError::Tool(format!(
                "claim {}, step {} has inconsistent premises; classify the link as internal_inconsistency",
                claim.id, link.id
            )));
        }
        inputs.insert(
            format!("generated/{}.context.smt2", link.id),
            sha256(context_query.as_bytes()),
        );
        (
            Some(context_result),
            Some(sha256(context_output.as_bytes())),
        )
    } else {
        (None, None)
    };
    if link.status == FindingStatus::LogicalGap {
        // A missing derivation is not the same as a contradiction. Require a
        // model with the conclusion false and another model with it true,
        // both satisfying every premise. One negative-polarity witness alone
        // also exists whenever the premises entail the negation of the
        // conclusion, which must be reported as a contradiction.
        let (negative_query, names) =
            render_solver_query(&premises, conclusion, FindingStatus::LogicalGap, true);
        let negative_output = execute_smt(&negative_query, &claim.id, &link.id)?;
        runs += 1;
        let negative_result = parse_satisfiability_result(
            &negative_output,
            &claim.id,
            &link.id,
            "negative-polarity logical-gap check",
        )?;
        if negative_result != "sat" {
            return Err(VerifyError::Tool(format!(
                "claim {} expected a counterexample model for logical gap {}, got {}",
                claim.id, link.id, negative_result
            )));
        }
        let negative_model = parse_solver_model(&negative_output, &names)?;

        let (positive_query, positive_names) =
            render_solver_query(&premises, conclusion, FindingStatus::Contradiction, true);
        let positive_output = execute_smt(&positive_query, &claim.id, &link.id)?;
        runs += 1;
        let positive_result = parse_satisfiability_result(
            &positive_output,
            &claim.id,
            &link.id,
            "positive-polarity logical-gap check",
        )?;
        if positive_result != "sat" {
            return Err(VerifyError::Tool(format!(
                "claim {} has no model satisfying the conclusion under the premises; classify logical gap {} as a contradiction",
                claim.id, link.id
            )));
        }
        let positive_model = parse_solver_model(&positive_output, &positive_names)?;
        validate_logical_gap_witnesses(
            &premises,
            conclusion,
            &negative_model,
            &positive_model,
            &claim.id,
            &link.id,
        )?;

        inputs.insert(
            format!("generated/{}.negative.smt2", link.id),
            sha256(negative_query.as_bytes()),
        );
        inputs.insert(
            format!("generated/{}.positive.smt2", link.id),
            sha256(positive_query.as_bytes()),
        );
        let serialize_model = |model: BTreeMap<AtomKey, bool>| {
            model
                .into_iter()
                .map(|((id, modality), value)| (atom_name((id, modality)), value))
                .collect()
        };
        return Ok((
            "sat_both_polarities".into(),
            combined_logical_gap_output_sha256(&negative_output, &positive_output),
            inputs,
            Some(serialize_model(negative_model)),
            Some(serialize_model(positive_model)),
            runs,
            context_result,
            context_output_sha256,
        ));
    }

    let (query, _) = render_solver_query(&premises, conclusion, link.status, false);
    let stdout = execute_smt(&query, &claim.id, &link.id)?;
    runs += 1;
    let actual = parse_satisfiability_result(&stdout, &claim.id, &link.id, "argument check")?;
    if actual == "unknown" || actual != "unsat" {
        return Err(VerifyError::Tool(format!(
            "claim {} expected cvc5 unsat, got {}",
            claim.id, actual
        )));
    }
    inputs.insert(
        format!("generated/{}.smt2", link.id),
        sha256(query.as_bytes()),
    );
    Ok((
        actual,
        sha256(stdout.as_bytes()),
        inputs,
        None,
        None,
        runs,
        context_result,
        context_output_sha256,
    ))
}

fn parse_satisfiability_result(
    stdout: &str,
    claim_id: &str,
    step_id: &str,
    check_name: &str,
) -> Result<String, VerifyError> {
    let results = stdout
        .lines()
        .map(str::trim)
        .filter(|line| matches!(*line, "sat" | "unsat" | "unknown"))
        .collect::<Vec<_>>();
    if results.len() != 1 {
        return Err(VerifyError::Tool(format!(
            "cvc5 must return exactly one satisfiability result for the {check_name} of claim {claim_id}, step {step_id}; got {}",
            results.len()
        )));
    }
    Ok(results[0].to_owned())
}

fn run_process_bounded(
    mut command: Command,
    description: &str,
    timeout: Duration,
) -> Result<std::process::Output, VerifyError> {
    const MAX_TOOL_OUTPUT: u64 = 8 * 1024 * 1024;
    command.stdout(Stdio::piped()).stderr(Stdio::piped());
    let mut child = command
        .spawn()
        .map_err(|error| VerifyError::Tool(format!("cannot start {description}: {error}")))?;
    let stdout = child
        .stdout
        .take()
        .ok_or_else(|| VerifyError::Tool(format!("{description} stdout is unavailable")))?;
    let stderr = child
        .stderr
        .take()
        .ok_or_else(|| VerifyError::Tool(format!("{description} stderr is unavailable")))?;
    let stdout_reader = std::thread::spawn(move || {
        let mut limited = stdout.take(MAX_TOOL_OUTPUT + 1);
        let mut bytes = Vec::new();
        let result = limited.read_to_end(&mut bytes);
        (bytes, result)
    });
    let stderr_reader = std::thread::spawn(move || {
        let mut limited = stderr.take(MAX_TOOL_OUTPUT + 1);
        let mut bytes = Vec::new();
        let result = limited.read_to_end(&mut bytes);
        (bytes, result)
    });
    let started = Instant::now();
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break status,
            Ok(None) => {}
            Err(error) => {
                let _ = child.kill();
                let _ = child.wait();
                let _ = stdout_reader.join();
                let _ = stderr_reader.join();
                return Err(VerifyError::Tool(format!(
                    "could not wait for {description}: {error}"
                )));
            }
        }
        if started.elapsed() >= timeout {
            let _ = child.kill();
            let _ = child.wait();
            let _ = stdout_reader.join();
            let _ = stderr_reader.join();
            return Err(VerifyError::Tool(format!(
                "{description} exceeded its {}-second time limit",
                timeout.as_secs()
            )));
        }
        std::thread::sleep(Duration::from_millis(20));
    };
    let (stdout, stdout_result) = stdout_reader
        .join()
        .map_err(|_| VerifyError::Tool(format!("{description} stdout reader failed")))?;
    let (stderr, stderr_result) = stderr_reader
        .join()
        .map_err(|_| VerifyError::Tool(format!("{description} stderr reader failed")))?;
    stdout_result.map_err(|error| {
        VerifyError::Tool(format!("could not read {description} stdout: {error}"))
    })?;
    stderr_result.map_err(|error| {
        VerifyError::Tool(format!("could not read {description} stderr: {error}"))
    })?;
    if stdout.len() as u64 > MAX_TOOL_OUTPUT || stderr.len() as u64 > MAX_TOOL_OUTPUT {
        return Err(VerifyError::Tool(format!(
            "{description} exceeded the 8 MiB output limit"
        )));
    }
    Ok(std::process::Output {
        status,
        stdout,
        stderr,
    })
}

fn tool_version(command: &str, flag: &str) -> Result<String, VerifyError> {
    let output = Command::new(command)
        .arg(flag)
        .output()
        .map_err(|error| VerifyError::Tool(format!("cannot start {command}: {error}")))?;
    if !output.status.success() {
        return Err(VerifyError::Tool(format!("{command} {flag} failed")));
    }
    Ok(String::from_utf8_lossy(&output.stdout)
        .lines()
        .next()
        .unwrap_or_default()
        .trim()
        .to_owned())
}

pub fn doctor_version(command: &str, flag: &str) -> Result<String, VerifyError> {
    tool_version(command, flag)
}

pub fn doctor_solver_version() -> Result<String, VerifyError> {
    let solver = solver_path()?;
    tool_version(solver.to_string_lossy().as_ref(), "--version")
}

fn executable_path(command: &str) -> Result<PathBuf, VerifyError> {
    let path = Path::new(command);
    if path.is_absolute() && path.is_file() {
        return path.canonicalize().map_err(|error| io_error(path, error));
    }
    if let Some(paths) = std::env::var_os("PATH") {
        for directory in std::env::split_paths(&paths) {
            let candidate = directory.join(path);
            if candidate.is_file() {
                return candidate
                    .canonicalize()
                    .map_err(|error| io_error(candidate, error));
            }
        }
    }
    Err(VerifyError::Tool(format!("{command} is missing from PATH")))
}

fn checked_toolchain_versions(include_mm0: bool) -> Result<BTreeMap<String, String>, VerifyError> {
    let solver = solver_path()?;
    let lean = executable_path("lean")?;
    let lake = executable_path("lake")?;
    let bwrap = executable_path("bwrap")?;
    let mut versions = BTreeMap::new();
    versions.insert("lean".into(), tool_version("lean", "--version")?);
    versions.insert("lake".into(), tool_version("lake", "--version")?);
    versions.insert(
        "cvc5".into(),
        tool_version(solver.to_string_lossy().as_ref(), "--version")?,
    );
    versions.insert(
        "bubblewrap".into(),
        tool_version(bwrap.to_string_lossy().as_ref(), "--version")?,
    );
    if !versions
        .get("lean")
        .is_some_and(|version| version.contains("version 4.37.1"))
        || !versions
            .get("lake")
            .is_some_and(|version| version.contains("Lake version 5.0.0"))
        || !versions
            .get("cvc5")
            .is_some_and(|version| version.starts_with("cvc5 1.5.0"))
    {
        return Err(VerifyError::Tool(format!(
            "checker version mismatch: expected Lean 4.37.1, Lake 5.0.0, cvc5 1.5.0; got {versions:?}"
        )));
    }
    versions.insert("lean_binary_sha256".into(), sha256_file(&lean)?);
    versions.insert("lake_binary_sha256".into(), sha256_file(&lake)?);
    let cvc5_binary_sha256 = sha256_file(&solver)?;
    if cvc5_binary_sha256 != CVC5_LINUX_X86_64_SHA256 {
        return Err(VerifyError::Tool(format!(
            "cvc5 binary digest mismatch: expected the pinned Linux x86_64 release {CVC5_LINUX_X86_64_SHA256}, got {cvc5_binary_sha256}"
        )));
    }
    versions.insert("cvc5_binary_sha256".into(), cvc5_binary_sha256);
    if include_mm0 {
        let mm0_rs = executable_path("mm0-rs")?;
        let mm0_c = executable_path("mm0-c")?;
        if mm0_rs.parent() != mm0_c.parent() {
            return Err(VerifyError::Tool(
                "mm0-rs and mm0-c must come from the same pinned toolchain directory".into(),
            ));
        }
        let provenance_path = mm0_rs
            .parent()
            .ok_or_else(|| VerifyError::Tool("MM0 binary has no parent directory".into()))?
            .join("provenance.json");
        let provenance_bytes = fs::read(&provenance_path).map_err(|error| {
            VerifyError::Tool(format!(
                "could not read the MM0 installer provenance at {}: {error}",
                provenance_path.display()
            ))
        })?;
        let provenance: serde_json::Value = serde_json::from_slice(&provenance_bytes)?;
        let mm0_rs_sha256 = sha256_file(&mm0_rs)?;
        let mm0_c_sha256 = sha256_file(&mm0_c)?;
        if provenance
            .get("schema_version")
            .and_then(serde_json::Value::as_u64)
            != Some(1)
            || provenance
                .get("source_commit")
                .and_then(serde_json::Value::as_str)
                != Some(mm0::UPSTREAM_COMMIT)
            || provenance
                .get("mm0_rs_sha256")
                .and_then(serde_json::Value::as_str)
                != Some(&mm0_rs_sha256)
            || provenance
                .get("mm0_c_sha256")
                .and_then(serde_json::Value::as_str)
                != Some(&mm0_c_sha256)
            || provenance
                .get("cargo_lock_sha256")
                .and_then(serde_json::Value::as_str)
                .is_none_or(|digest| !valid_sha256(digest))
            || ["rustc_version", "cargo_version", "c_compiler_version"]
                .iter()
                .any(|name| {
                    provenance
                        .get(*name)
                        .and_then(serde_json::Value::as_str)
                        .is_none_or(|value| value.trim().is_empty())
                })
        {
            return Err(VerifyError::Tool(
                "MM0 binaries do not match their pinned installer provenance".into(),
            ));
        }
        versions.insert("mm0_upstream_commit".into(), mm0::UPSTREAM_COMMIT.into());
        versions.insert("mm0_rs_binary_sha256".into(), mm0_rs_sha256);
        versions.insert("mm0_c_binary_sha256".into(), mm0_c_sha256);
        versions.insert("mm0_provenance_sha256".into(), sha256(&provenance_bytes));
        for name in [
            "cargo_lock_sha256",
            "rustc_version",
            "cargo_version",
            "c_compiler_version",
        ] {
            versions.insert(
                format!("mm0_{name}"),
                provenance[name].as_str().unwrap_or_default().to_owned(),
            );
        }
    }
    Ok(versions)
}

fn sandboxed_mm0_command(
    executable: &Path,
    arguments: impl IntoIterator<Item = PathBuf>,
    writable: Option<&Path>,
    read_only: Option<&Path>,
) -> Result<Command, VerifyError> {
    let bwrap = executable_path("bwrap")?;
    let path = std::env::var_os("PATH").unwrap_or_default();
    let mut command = Command::new(bwrap);
    command.args([
        "--ro-bind",
        "/",
        "/",
        "--tmpfs",
        "/tmp",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--clearenv",
        "--setenv",
        "PATH",
    ]);
    command.arg(path);
    command.args([
        "--setenv",
        "HOME",
        "/nonexistent",
        "--setenv",
        "TMPDIR",
        "/tmp",
    ]);
    if let Some(directory) = writable {
        command.arg("--bind").arg(directory).arg(directory);
    }
    if let Some(directory) = read_only {
        command.arg("--ro-bind").arg(directory).arg(directory);
    }
    command.arg("--").arg(executable).args(arguments);
    Ok(command)
}

fn run_mm0_checks(attachments: &[mm0::ProofAttachment]) -> Result<Vec<CheckResult>, VerifyError> {
    let mm0_rs = executable_path("mm0-rs")?;
    let mm0_c = executable_path("mm0-c")?;
    let mut results = Vec::new();
    for attachment in attachments {
        let staging = create_staging_dir()?;
        let mm0_path = staging.path().join("proof.mm0");
        let mm1_path = staging.path().join("proof.mm1");
        let mmb_path = staging.path().join("proof.mmb");
        fs::write(&mm0_path, &attachment.mm0).map_err(|error| io_error(&mm0_path, error))?;
        fs::write(&mm1_path, &attachment.mm1).map_err(|error| io_error(&mm1_path, error))?;
        let compile = sandboxed_mm0_command(
            &mm0_rs,
            [
                PathBuf::from("compile"),
                PathBuf::from("-W"),
                mm1_path.clone(),
                mmb_path.clone(),
            ],
            Some(staging.path()),
            None,
        )?;
        let compile_output = run_process_bounded(
            compile,
            "pinned MM1-to-MMB compiler",
            Duration::from_secs(5 * 60),
        )?;
        if !compile_output.status.success() || !mmb_path.is_file() {
            return Err(VerifyError::Tool(format!(
                "MM1 compilation failed for claim {}, link {}: stdout: {}; stderr: {}",
                attachment.claim_id,
                attachment.link_id,
                String::from_utf8_lossy(&compile_output.stdout),
                String::from_utf8_lossy(&compile_output.stderr)
            )));
        }
        let mmb_sha256 = sha256_file(&mmb_path)?;
        let spec = File::open(&mm0_path).map_err(|error| io_error(&mm0_path, error))?;
        let mut check =
            sandboxed_mm0_command(&mm0_c, [mmb_path.clone()], None, Some(staging.path()))?;
        check.stdin(Stdio::from(spec));
        let check_output =
            run_process_bounded(check, "MM0 reference checker", Duration::from_secs(5 * 60))?;
        if !check_output.status.success() {
            return Err(VerifyError::Tool(format!(
                "MM0 reference checker rejected claim {}, link {}: stdout: {}; stderr: {}",
                attachment.claim_id,
                attachment.link_id,
                String::from_utf8_lossy(&check_output.stdout),
                String::from_utf8_lossy(&check_output.stderr)
            )));
        }
        let mut inputs = BTreeMap::from([
            (
                attachment.claim_path.clone(),
                attachment.claim_sha256.clone(),
            ),
            (attachment.mm0_path.clone(), sha256(&attachment.mm0)),
            (attachment.mm1_path.clone(), sha256(&attachment.mm1)),
            (
                "ordered_link_binding_sha256".into(),
                attachment.binding_sha256.clone(),
            ),
            ("mm0_upstream_commit".into(), mm0::UPSTREAM_COMMIT.into()),
        ]);
        inputs.insert("generated/mmb_sha256".into(), mmb_sha256);
        results.push(CheckResult {
            claim_id: attachment.claim_id.clone(),
            step_id: attachment.link_id.clone(),
            checker: "mm0-c-pinned-reference-checker-sandboxed".into(),
            inputs,
            result: "accepted".into(),
            context_result: None,
            context_output_sha256: None,
            model: None,
            positive_model: None,
            output_sha256: sha256(&check_output.stdout),
            sandboxed: true,
        });
    }
    Ok(results)
}

fn verify_package(
    root: &Path,
    source_archive_sha256: Option<&str>,
) -> Result<VerificationReport, VerifyError> {
    let validated = validate_package_with_inputs(root)?;
    let audit = validated.audit;
    let claims = validated.claims;
    let file_count = validated.file_count;
    let audit_hash = validated.audit_hash;
    let input_hashes = validated.input_hashes;
    let lean_sources = validated.lean_sources;
    let expected_mm0 = validated.mm0_attachments;
    let mm0_attached = validate_mm0_attachments(root, &expected_mm0, true)?;
    let mm0_attachments = if mm0_attached {
        expected_mm0
    } else {
        Vec::new()
    };
    // Reject a missing or unexpected checker before executing any package-supplied Lean file.
    // Hash large checker binaries incrementally so verification does not copy them into memory.
    let tool_versions = checked_toolchain_versions(!mm0_attachments.is_empty())?;
    let mut lean_checks = 0usize;
    let mut solver_checks = 0usize;
    let mut sandboxed = true;
    let mut check_results = Vec::new();
    for claim in &claims {
        let finding = audit
            .findings
            .iter()
            .find(|finding| finding.id == claim.finding_id)
            .ok_or_else(|| VerifyError::Invalid(format!("claim {} has no finding", claim.id)))?;
        let source = lean_sources
            .get(&claim.lean_check.solution_source)
            .ok_or_else(|| {
                VerifyError::Invalid(format!(
                    "validated package is missing Lean input {}",
                    claim.lean_check.solution_source
                ))
            })?;
        let (output_sha256, in_sandbox, mut lean_inputs) = run_lean(claim, source)?;
        // Bind each Lean receipt to the exact audit record validated above.
        // The report's archive digest is not a substitute for this file digest.
        let audit_input_hash = input_hashes.get("audit.json").ok_or_else(|| {
            VerifyError::Invalid("validated package is missing its audit input digest".into())
        })?;
        lean_inputs.insert("audit.json".into(), audit_input_hash.clone());
        sandboxed &= in_sandbox;
        let claim_path = format!("claims/{}.json", finding.id);
        let claim_input_hash = input_hashes.get(&claim_path).ok_or_else(|| {
            VerifyError::Invalid(format!(
                "validated package is missing input digest for {claim_path}"
            ))
        })?;
        lean_inputs.insert(claim_path, claim_input_hash.clone());
        for link in &claim.argument_chain {
            lean_checks += 1;
            check_results.push(CheckResult {
                claim_id: claim.id.clone(),
                step_id: link.id.clone(),
                checker: "lean-lake-comparator-paranoid".into(),
                inputs: lean_inputs.clone(),
                result: "accepted".into(),
                context_result: None,
                context_output_sha256: None,
                model: None,
                positive_model: None,
                output_sha256: output_sha256.clone(),
                sandboxed: in_sandbox,
            });
            let (
                result,
                output_sha256,
                solver_inputs,
                model,
                positive_model,
                runs,
                context_result,
                context_output_sha256,
            ) = run_solver(claim, link)?;
            solver_checks += runs;
            check_results.push(CheckResult {
                claim_id: claim.id.clone(),
                step_id: link.id.clone(),
                checker: "cvc5-1.5.0-sandboxed".into(),
                inputs: solver_inputs,
                result,
                context_result,
                context_output_sha256,
                model,
                positive_model,
                output_sha256,
                sandboxed: true,
            });
        }
    }
    let mm0_results = run_mm0_checks(&mm0_attachments)?;
    let mm0_checks = mm0_results.len();
    check_results.extend(mm0_results);
    let archive_hash = source_archive_sha256.unwrap_or(&audit_hash).to_owned();
    Ok(VerificationReport {
        schema_version: AUDIT_SCHEMA_VERSION,
        audit_id: audit.id,
        material_claim_inventory_complete: audit.material_claim_inventory_complete,
        claims_checked: claims.len(),
        proposition_formalizations_checked: claims.len(),
        atom_formalizations_checked: claims
            .iter()
            .map(|claim| claim.atom_formalizations.len())
            .sum(),
        source_mappings_checked: claims
            .iter()
            .flat_map(|claim| &claim.premises)
            .map(|premise| premise.source_mappings.len())
            .sum(),
        files_checked: file_count,
        lean_checks,
        solver_checks,
        mm0_checks,
        audit_sha256: archive_hash,
        findings: audit.findings,
        check_results,
        tool_versions,
        sandboxed,
    })
}

pub fn package_directory(source: &Path, destination: &Path) -> Result<String, VerifyError> {
    let source = source
        .canonicalize()
        .map_err(|error| io_error(source, error))?;
    if !source.is_dir() {
        return Err(VerifyError::Invalid(
            "package source must be a directory".into(),
        ));
    }
    if destination.exists() {
        return Err(VerifyError::Invalid(format!(
            "refusing to overwrite existing package {}",
            destination.display()
        )));
    }
    let destination = if destination.is_absolute() {
        destination.to_owned()
    } else {
        std::env::current_dir()
            .map_err(|error| io_error(".", error))?
            .join(destination)
    };
    if let Some(parent) = destination.parent() {
        fs::create_dir_all(parent).map_err(|error| io_error(parent, error))?;
    }
    let destination_parent = destination
        .parent()
        .unwrap_or_else(|| Path::new("."))
        .canonicalize()
        .map_err(|error| {
            io_error(
                destination.parent().unwrap_or_else(|| Path::new(".")),
                error,
            )
        })?;
    let destination_name = destination
        .file_name()
        .ok_or_else(|| VerifyError::Invalid("package output must name a file".into()))?;
    if destination_parent
        .join(destination_name)
        .starts_with(&source)
    {
        return Err(VerifyError::Invalid(
            "package output cannot be inside the source directory".into(),
        ));
    }
    let audit = parse_audit(&source)?;
    let mut claims = Vec::new();
    for finding in &audit.findings {
        let claim_path = source.join(format!("claims/{}.json", finding.id));
        claims.push(parse_claim(&claim_path)?);
    }
    let mm0_attachments = expected_mm0_attachments(&source, &claims)?;
    let mut generated_mm0 = BTreeMap::new();
    for attachment in mm0_attachments {
        for (relative, bytes) in [
            (attachment.mm0_path, attachment.mm0),
            (attachment.mm1_path, attachment.mm1),
        ] {
            if source.join(&relative).exists() {
                return Err(VerifyError::Invalid(format!(
                    "MM0 attachments are generated by package; remove source file {relative}"
                )));
            }
            if generated_mm0.insert(relative.clone(), bytes).is_some() {
                return Err(VerifyError::Invalid(format!(
                    "MM0 exporter generated duplicate path {relative}"
                )));
            }
        }
    }

    let mut files = BTreeMap::new();
    for item in WalkDir::new(&source).follow_links(false) {
        let item = item.map_err(|error| VerifyError::Invalid(error.to_string()))?;
        if item.file_type().is_symlink() {
            return Err(VerifyError::Invalid(
                "symbolic links are not allowed in an audit source".into(),
            ));
        }
        if !item.file_type().is_dir() && !item.file_type().is_file() {
            return Err(VerifyError::Invalid(
                "special files are not allowed in an audit source".into(),
            ));
        }
        if !item.file_type().is_file() {
            continue;
        }
        let relative = item
            .path()
            .strip_prefix(&source)
            .map_err(|error| VerifyError::Invalid(error.to_string()))?
            .to_string_lossy()
            .replace('\\', "/");
        if relative == "integrity.json" || relative.starts_with(".git/") {
            return Err(VerifyError::Invalid(format!(
                "reserved or non-package path {relative:?}"
            )));
        }
        validate_relative_path(&relative)?;
        let bytes = fs::read(item.path()).map_err(|error| io_error(item.path(), error))?;
        files.insert(relative, sha256(&bytes));
    }
    for (relative, bytes) in &generated_mm0 {
        files.insert(relative.clone(), sha256(bytes));
    }
    if !files.contains_key("audit.json") {
        return Err(VerifyError::Invalid(
            "package source must contain audit.json at its root".into(),
        ));
    }
    let integrity = IntegrityFile {
        schema_version: INTEGRITY_SCHEMA_VERSION,
        algorithm: "sha256".into(),
        files,
    };
    let integrity_bytes = serde_json::to_vec_pretty(&integrity)?;
    let file = File::create(&destination).map_err(|error| io_error(&destination, error))?;
    let mut writer = ZipWriter::new(file);
    let options = SimpleFileOptions::default()
        .compression_method(zip::CompressionMethod::Deflated)
        .last_modified_time(DateTime::default())
        .unix_permissions(0o644);
    for (name, digest) in &integrity.files {
        let bytes = if let Some(generated) = generated_mm0.get(name) {
            generated.clone()
        } else {
            let path = source.join(validate_relative_path(name)?);
            fs::read(&path).map_err(|error| io_error(path, error))?
        };
        if sha256(&bytes) != *digest {
            return Err(VerifyError::Invalid(format!(
                "package source changed while reading {name}"
            )));
        }
        writer.start_file(name, options)?;
        writer
            .write_all(&bytes)
            .map_err(|error| io_error(&destination, error))?;
    }
    writer.start_file("integrity.json", options)?;
    writer
        .write_all(&integrity_bytes)
        .map_err(|error| io_error(&destination, error))?;
    writer.finish()?;
    let bytes = fs::read(&destination).map_err(|error| io_error(&destination, error))?;
    Ok(sha256(&bytes))
}

pub fn verify_path(path: &Path) -> Result<VerificationReport, VerifyError> {
    let (root, staging, archive_sha256) = read_package_root(path)?;
    let result = verify_package(&root, archive_sha256.as_deref());
    drop(staging);
    result
}

/// Verify one exact ZIP snapshot and derive a claim graph bound to its report.
///
/// Directory inputs are rejected because they do not have an archive digest.
/// The generated graph is a detached view; its existence does not add evidence
/// about source authenticity, translation, or the truth of a halakhic claim.
pub fn verified_graph_for_path(
    path: &Path,
    claim_id: &str,
) -> Result<graph::GraphProjection, VerifyError> {
    verified_graphs_for_path(path)?
        .into_iter()
        .find(|projection| projection.claim_id == claim_id)
        .ok_or_else(|| VerifyError::Invalid(format!("no claim named {claim_id}")))
}

/// Verify one exact ZIP snapshot and derive all claim graphs from its report.
///
/// Site builds should use this batch form so a package is replayed once even
/// when it contains many claims. The returned projections share the same
/// package and verifier-report digests and are emitted in audit finding order.
pub fn verified_graphs_for_path(path: &Path) -> Result<Vec<graph::GraphProjection>, VerifyError> {
    let (root, staging, archive_sha256) = read_package_root(path)?;
    let archive_sha256 = archive_sha256.ok_or_else(|| {
        VerifyError::Invalid("claim graph export requires an exact ZIP package".into())
    })?;
    let integrity_path = root.join("integrity.json");
    let integrity_sha256_before = sha256_file(&integrity_path)?;
    let report = verify_package(&root, Some(&archive_sha256))?;
    let integrity_sha256_after_verify = sha256_file(&integrity_path)?;
    if integrity_sha256_before != integrity_sha256_after_verify {
        return Err(VerifyError::Invalid(
            "package integrity manifest changed during graph verification".into(),
        ));
    }
    validate_package(&root)?;
    let integrity_sha256_after_revalidation = sha256_file(&integrity_path)?;
    if integrity_sha256_before != integrity_sha256_after_revalidation {
        return Err(VerifyError::Invalid(
            "package integrity manifest changed during graph projection".into(),
        ));
    }

    // Parse the same byte buffers whose digests are compared with the accepted
    // verifier inputs. Do not project the records returned by a separate path
    // read: a same-UID writer could swap a file during validate_package(), then
    // restore it before integrity checking and leave the parsed object stale.
    let audit_path = root.join("audit.json");
    let audit_bytes = fs::read(&audit_path).map_err(|error| io_error(&audit_path, error))?;
    let package_audit_sha256 = sha256(&audit_bytes);
    let audit: AuditRecord = serde_json::from_slice(&audit_bytes)?;
    if report.audit_id != audit.id
        || report.audit_sha256 != archive_sha256
        || report.findings != audit.findings
    {
        return Err(VerifyError::Invalid(
            "verified report no longer matches the package snapshot".into(),
        ));
    }

    let report_bytes = serde_json::to_vec(&report)?;
    let verifier_report_sha256 = sha256(&report_bytes);
    let mut projections = Vec::with_capacity(audit.findings.len());
    let mut claim_ids = BTreeSet::new();
    for candidate_finding in &audit.findings {
        let claim_relative = format!("claims/{}.json", candidate_finding.id);
        let claim_path = root.join(validate_relative_path(&claim_relative)?);
        let claim_bytes = fs::read(&claim_path).map_err(|error| io_error(&claim_path, error))?;
        let candidate: ClaimRecord = serde_json::from_slice(&claim_bytes)?;
        if candidate.finding_id != candidate_finding.id {
            return Err(VerifyError::Invalid(format!(
                "claim {} points to finding {}, expected {}",
                candidate.id, candidate.finding_id, candidate_finding.id
            )));
        }
        if !claim_ids.insert(candidate.id.clone()) {
            return Err(VerifyError::Invalid(format!(
                "package contains duplicate claim ID {}",
                candidate.id
            )));
        }
        if verified_lean_input_sha256(&report, &candidate.id, "audit.json")? != package_audit_sha256
        {
            return Err(VerifyError::Invalid(
                "verified report audit input does not match the package bytes used for graph projection"
                    .into(),
            ));
        }
        if verified_lean_input_sha256(&report, &candidate.id, &claim_relative)?
            != sha256(&claim_bytes)
        {
            return Err(VerifyError::Invalid(
                "verified report claim input does not match the package bytes used for graph projection"
                    .into(),
            ));
        }
        projections.push(
            graph::build_projection(
                &audit,
                &candidate,
                candidate_finding,
                &archive_sha256,
                &verifier_report_sha256,
            )
            .map_err(VerifyError::Invalid)?,
        );
    }
    drop(staging);
    Ok(projections)
}

fn verified_lean_input_sha256(
    report: &VerificationReport,
    claim_id: &str,
    relative_path: &str,
) -> Result<String, VerifyError> {
    let hashes = report
        .check_results
        .iter()
        .filter(|result| {
            result.claim_id == claim_id
                && result.checker == "lean-lake-comparator-paranoid"
                && result.result == "accepted"
                && result.sandboxed
        })
        .filter_map(|result| result.inputs.get(relative_path))
        .cloned()
        .collect::<BTreeSet<_>>();
    if hashes.len() != 1 {
        return Err(VerifyError::Invalid(format!(
            "verified report does not bind one exact {relative_path} input for claim {claim_id}"
        )));
    }
    let hash = hashes.into_iter().next().expect("one hash checked above");
    if hash.len() != 64 || !hash.bytes().all(|byte| byte.is_ascii_hexdigit()) {
        return Err(VerifyError::Invalid(format!(
            "verified report contains an invalid SHA-256 for {relative_path}"
        )));
    }
    Ok(hash)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn archive_report_digest_is_bound_to_the_extracted_snapshot() {
        let directory = tempfile::tempdir().expect("temporary package directory");
        let archive_path = directory.path().join("input.zip");
        let mut archive = ZipWriter::new(File::create(&archive_path).expect("archive file"));
        for name in ["audit.json", "integrity.json"] {
            archive
                .start_file(name, SimpleFileOptions::default())
                .expect("start archive entry");
            archive.write_all(b"{}").expect("write archive entry");
        }
        archive.finish().expect("finish archive");
        let expected_digest = sha256_file(&archive_path).expect("hash archive bytes");

        let (root, _staging, observed_digest) =
            read_package_root(&archive_path).expect("read package snapshot");

        assert!(root.join("audit.json").is_file());
        assert_eq!(observed_digest.as_deref(), Some(expected_digest.as_str()));
    }

    #[test]
    fn validated_package_carries_the_exact_lean_source_bytes() {
        let example = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/library-gap");
        let directory = tempfile::tempdir().expect("temporary package directory");
        let archive = directory.path().join("library-gap.zip");
        package_directory(&example, &archive).expect("package example");
        let (root, _staging, _) = read_package_root(&archive).expect("read packaged example");
        let validated = validate_package_with_inputs(&root).expect("validate example package");
        for claim in &validated.claims {
            let relative = &claim.lean_check.solution_source;
            let expected = fs::read(root.join(relative)).expect("read example Lean source");
            let observed = validated
                .lean_sources
                .get(relative)
                .expect("validated Lean source bytes");
            assert_eq!(observed, &expected);
            assert_eq!(
                validated.input_hashes.get(relative),
                Some(&sha256(&expected))
            );
        }
    }

    #[test]
    fn source_analysis_digest_binds_the_claim_proposition_to_its_formula() {
        let example = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/library-gap");
        let audit: AuditRecord =
            serde_json::from_slice(&fs::read(example.join("audit.json")).unwrap()).unwrap();
        let claim: ClaimRecord = serde_json::from_slice(
            &fs::read(example.join("claims/monday-does-not-entail-tuesday.json")).unwrap(),
        )
        .unwrap();
        let original = source_analysis_digests(&audit, std::slice::from_ref(&claim)).unwrap();

        let mut changed_atom = claim.clone();
        changed_atom.atom_formalizations[0].meaning.en = "The library closes Monday.".into();
        let changed_atom = source_analysis_digests(&audit, &[changed_atom]).unwrap();
        assert_ne!(original.0, changed_atom.0);
        assert_eq!(original.1, changed_atom.1);

        let mut changed = claim.clone();
        changed.proposition.en = "The library must close Sunday.".into();
        let changed = source_analysis_digests(&audit, &[changed]).unwrap();

        assert_ne!(original.0, changed.0);
        assert_eq!(original.1, changed.1);

        let mut changed_attribution = audit.clone();
        changed_attribution.sources[0].contributors[0].name = "Different synthetic credit".into();
        let changed_attribution =
            source_analysis_digests(&changed_attribution, std::slice::from_ref(&claim)).unwrap();
        assert_ne!(original.0, changed_attribution.0);
        assert_eq!(original.1, changed_attribution.1);

        let mut changed_queue_identity = audit;
        changed_queue_identity.sources[0].queue_source_id = Some("fictional-library-rule-2".into());
        let changed_queue_identity =
            source_analysis_digests(&changed_queue_identity, std::slice::from_ref(&claim)).unwrap();
        assert_ne!(original.0, changed_queue_identity.0);
        assert_eq!(original.1, changed_queue_identity.1);
    }

    #[test]
    fn atom_formalizations_must_cover_exactly_the_formula_atoms() {
        let example = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/library-gap");
        let claim_path = example.join("claims/monday-does-not-entail-tuesday.json");
        let mut claim: ClaimRecord =
            serde_json::from_slice(&fs::read(&claim_path).unwrap()).unwrap();
        let directory = tempfile::tempdir().expect("temporary claim directory");
        let temporary_claim = directory.path().join("claim.json");

        claim.atom_formalizations.pop();
        fs::write(&temporary_claim, serde_json::to_vec(&claim).unwrap()).unwrap();
        assert!(parse_claim(&temporary_claim).is_err());

        let mut claim: ClaimRecord =
            serde_json::from_slice(&fs::read(&claim_path).unwrap()).unwrap();
        claim
            .atom_formalizations
            .push(claim.atom_formalizations[0].clone());
        fs::write(&temporary_claim, serde_json::to_vec(&claim).unwrap()).unwrap();
        assert!(parse_claim(&temporary_claim).is_err());
    }

    #[test]
    fn claim_and_premise_ids_must_be_disjoint() {
        let example = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/library-gap");
        let claim_path = example.join("claims/monday-does-not-entail-tuesday.json");
        let mut claim: ClaimRecord =
            serde_json::from_slice(&fs::read(&claim_path).unwrap()).unwrap();
        claim.premises[0].id = claim.id.clone();

        let directory = tempfile::tempdir().expect("temporary claim directory");
        let temporary_claim = directory.path().join("claim.json");
        fs::write(&temporary_claim, serde_json::to_vec(&claim).unwrap()).unwrap();

        let error = parse_claim(&temporary_claim).expect_err("claim/premise collision rejected");
        assert!(matches!(
            error,
            VerifyError::Invalid(message)
                if message.contains("claim") && message.contains("premises must use distinct node ids")
        ));
    }

    #[test]
    fn graph_export_requires_an_exact_zip_package_digest() {
        let package_directory = tempfile::tempdir().expect("temporary package directory");

        let error = verified_graph_for_path(package_directory.path(), "example-claim")
            .expect_err("directory input has no exact archive digest");
        assert!(matches!(
            error,
            VerifyError::Invalid(message)
                if message == "claim graph export requires an exact ZIP package"
        ));
    }

    #[test]
    fn graph_report_input_binding_requires_one_accepted_sandboxed_hash() {
        let digest = "a".repeat(64);
        let report = VerificationReport {
            schema_version: AUDIT_SCHEMA_VERSION,
            audit_id: "example-audit".into(),
            material_claim_inventory_complete: true,
            claims_checked: 1,
            proposition_formalizations_checked: 1,
            atom_formalizations_checked: 1,
            source_mappings_checked: 1,
            files_checked: 3,
            lean_checks: 1,
            solver_checks: 1,
            mm0_checks: 0,
            audit_sha256: "b".repeat(64),
            findings: Vec::new(),
            check_results: vec![CheckResult {
                claim_id: "example-claim".into(),
                step_id: "example-step".into(),
                checker: "lean-lake-comparator-paranoid".into(),
                inputs: BTreeMap::from([("audit.json".into(), digest.clone())]),
                result: "accepted".into(),
                context_result: None,
                context_output_sha256: None,
                model: None,
                positive_model: None,
                output_sha256: "c".repeat(64),
                sandboxed: true,
            }],
            tool_versions: BTreeMap::new(),
            sandboxed: true,
        };

        assert_eq!(
            verified_lean_input_sha256(&report, "example-claim", "audit.json").unwrap(),
            digest
        );

        let mut conflicting_report = report.clone();
        let mut conflicting_result = conflicting_report.check_results[0].clone();
        conflicting_result.step_id = "another-step".into();
        conflicting_result
            .inputs
            .insert("audit.json".into(), "d".repeat(64));
        conflicting_report.check_results.push(conflicting_result);
        assert!(
            verified_lean_input_sha256(&conflicting_report, "example-claim", "audit.json").is_err()
        );

        let mut unsandboxed_report = report;
        unsandboxed_report.check_results[0].sandboxed = false;
        assert!(
            verified_lean_input_sha256(&unsandboxed_report, "example-claim", "audit.json").is_err()
        );
    }

    #[test]
    fn lean_report_digest_ignores_volatile_process_output_but_binds_verdicts() {
        let first = serde_json::json!({
            "version": "0.1.0",
            "sandboxed": true,
            "report": {
                "build_solution": {
                    "output": {"proc": {"stdout": "Built Solution (250ms)"}},
                    "judgement": "success"
                },
                "judgement": "accepted"
            }
        });
        let second = serde_json::json!({
            "version": "0.1.0",
            "sandboxed": true,
            "report": {
                "build_solution": {
                    "output": {"proc": {"stdout": "Built Solution (1.2s)"}},
                    "judgement": "success"
                },
                "judgement": "accepted"
            }
        });
        assert_eq!(
            normalized_lean_report_sha256(&first).unwrap(),
            normalized_lean_report_sha256(&second).unwrap()
        );

        let mut rejected = second;
        rejected["report"]["judgement"] = serde_json::Value::String("rejected".into());
        assert_ne!(
            normalized_lean_report_sha256(&first).unwrap(),
            normalized_lean_report_sha256(&rejected).unwrap()
        );
    }

    #[test]
    fn coverage_identifies_one_audited_unit_and_keeps_siblings_queued() {
        let coverage = WorkCoverage {
            work_id: "test-book".into(),
            work_title: LocalizedText {
                en: "Test book".into(),
                he: "ספר בדיקה".into(),
            },
            inventory_complete: true,
            inventory_source_ids: vec!["contents-page".into()],
            current_unit_id: "siman-1".into(),
            queue_ref: Some(QueueUnitReference {
                inventory_id: "test-inventory".into(),
                unit_id: "siman-1".into(),
            }),
            units: vec![
                CoverageUnit {
                    id: "siman-1".into(),
                    kind: CoverageUnitKind::CompleteSiman,
                    title: LocalizedText {
                        en: "Complete siman 1".into(),
                        he: "סימן א שלם".into(),
                    },
                    status: CoverageUnitStatus::Audited,
                    source_id: Some("siman-source-1".into()),
                    parent_id: None,
                    boundary: Some(CoverageBoundary {
                        kind: CoverageBoundaryKind::PublisherContentsEntry,
                        description: LocalizedText {
                            en: "The publisher's contents entry identifies the complete siman."
                                .into(),
                            he: "רשומת תוכן המו״ל מזהה את הסימן השלם.".into(),
                        },
                        evidence_url: "https://example.org/siman-1".into(),
                        state: ContributorEvidenceState::PublisherPageChecked,
                    }),
                },
                CoverageUnit {
                    id: "siman-2".into(),
                    kind: CoverageUnitKind::CompleteSiman,
                    title: LocalizedText {
                        en: "Complete siman 2".into(),
                        he: "סימן ב שלם".into(),
                    },
                    status: CoverageUnitStatus::Queued,
                    source_id: Some("3065".into()),
                    parent_id: None,
                    boundary: Some(CoverageBoundary {
                        kind: CoverageBoundaryKind::PublisherContentsEntry,
                        description: LocalizedText {
                            en: "The publisher's contents entry identifies the complete siman."
                                .into(),
                            he: "רשומת תוכן המו״ל מזהה את הסימן השלם.".into(),
                        },
                        evidence_url: "https://example.org/siman-2".into(),
                        state: ContributorEvidenceState::PublisherPageChecked,
                    }),
                },
            ],
        };
        let source_ids = BTreeSet::from(["contents-page".to_owned()]);
        let queue_source_ids = BTreeSet::from(["siman-source-1".to_owned()]);
        assert!(validate_work_coverage(&coverage, &source_ids, &queue_source_ids).is_ok());

        let missing_queue_citation = BTreeSet::new();
        assert!(validate_work_coverage(&coverage, &source_ids, &missing_queue_citation).is_err());

        let wrong_queue_citation = BTreeSet::from(["3065".to_owned()]);
        assert!(validate_work_coverage(&coverage, &source_ids, &wrong_queue_citation).is_err());

        let mut mismatched_queue_ref = coverage.clone();
        mismatched_queue_ref.queue_ref = Some(QueueUnitReference {
            inventory_id: "test-inventory".into(),
            unit_id: "siman-2".into(),
        });
        assert!(
            validate_work_coverage(&mismatched_queue_ref, &source_ids, &queue_source_ids).is_err()
        );

        let mut not_audited = coverage.clone();
        not_audited.units[0].status = CoverageUnitStatus::Queued;
        assert!(validate_work_coverage(&not_audited, &source_ids, &queue_source_ids).is_err());

        let mut incomplete_inventory = coverage.clone();
        incomplete_inventory.inventory_complete = false;
        assert!(
            validate_work_coverage(&incomplete_inventory, &source_ids, &queue_source_ids).is_err()
        );

        let mut unknown_inventory_source = coverage.clone();
        unknown_inventory_source.inventory_source_ids = vec!["missing-source".into()];
        assert!(
            validate_work_coverage(&unknown_inventory_source, &source_ids, &queue_source_ids)
                .is_err()
        );

        let mut missing_current = coverage.clone();
        missing_current.current_unit_id = "siman-3".into();
        assert!(validate_work_coverage(&missing_current, &source_ids, &queue_source_ids).is_err());

        let mut duplicate = coverage;
        duplicate.units.push(duplicate.units[0].clone());
        assert!(validate_work_coverage(&duplicate, &source_ids, &queue_source_ids).is_err());
    }

    #[test]
    fn coverage_requires_valid_parent_source_and_boundary_records() {
        let example = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/library-gap");
        let audit: AuditRecord =
            serde_json::from_slice(&fs::read(example.join("audit.json")).unwrap()).unwrap();
        let source_ids = BTreeSet::from(["fictional-library-rule".to_owned()]);
        let queue_source_ids = audit
            .sources
            .iter()
            .filter_map(|source| source.queue_source_id.clone())
            .collect::<BTreeSet<_>>();

        let mut missing_source = audit.coverage.clone();
        missing_source.units[0].source_id = None;
        assert!(validate_work_coverage(&missing_source, &source_ids, &queue_source_ids).is_err());

        let mut missing_boundary = audit.coverage.clone();
        missing_boundary.units[0].boundary = None;
        assert!(validate_work_coverage(&missing_boundary, &source_ids, &queue_source_ids).is_err());

        let mut invalid_source = audit.coverage.clone();
        invalid_source.units[0].source_id = Some("not a source ID".into());
        assert!(validate_work_coverage(&invalid_source, &source_ids, &queue_source_ids).is_err());

        let mut missing_parent = audit.coverage.clone();
        missing_parent.units[0].parent_id = Some("missing-parent".into());
        assert!(validate_work_coverage(&missing_parent, &source_ids, &queue_source_ids).is_err());

        let mut self_parent = audit.coverage.clone();
        self_parent.units[0].parent_id = Some(self_parent.units[0].id.clone());
        assert!(validate_work_coverage(&self_parent, &source_ids, &queue_source_ids).is_err());
    }

    #[test]
    fn material_claim_inventory_must_be_explicitly_attested_complete() {
        let bytes = include_bytes!("../examples/library-gap/audit.json");
        let mut audit: AuditRecord = serde_json::from_slice(bytes).expect("example audit parses");
        audit.material_claim_inventory_complete = false;
        let directory = tempfile::tempdir().expect("temporary audit directory");
        std::fs::write(
            directory.path().join("audit.json"),
            serde_json::to_vec(&audit).expect("audit serializes"),
        )
        .expect("temporary audit is written");
        assert!(parse_audit(directory.path()).is_err());
    }

    #[test]
    fn source_notice_requires_the_exact_approved_bilingual_text() {
        let bytes = include_bytes!("../examples/library-gap/audit.json");
        let mut audit: AuditRecord = serde_json::from_slice(bytes).expect("example audit parses");
        assert_eq!(audit.source_notice.en, SOURCE_NOTICE_EN);
        assert_eq!(audit.source_notice.he, SOURCE_NOTICE_HE);

        audit.source_notice.he.push(' ');
        let directory = tempfile::tempdir().expect("temporary audit directory");
        fs::write(
            directory.path().join("audit.json"),
            serde_json::to_vec(&audit).expect("audit serializes"),
        )
        .expect("temporary audit is written");
        assert!(parse_audit(directory.path()).is_err());
    }

    #[test]
    fn source_mapping_requires_a_bound_excerpt_and_clear_supported_reason() {
        let quote = "The library opens Monday.";
        let mapping = SourceMapping {
            source_id: "fictional-library-rule".into(),
            locator: "paragraph 1".into(),
            language: SourceLanguage::English,
            quoted_text: quote.into(),
            quoted_text_sha256: sha256(quote.as_bytes()),
            assessment: SourceMappingAssessment::Supported,
            rationale: LocalizedText {
                en: "The excerpt directly states the Monday opening premise.".into(),
                he: "הקטע אומר במפורש שהספרייה פתוחה ביום שני.".into(),
            },
            uncertainty: Vec::new(),
        };
        assert!(validate_source_mapping(&mapping).is_ok());

        let mut changed_quote = mapping.clone();
        changed_quote.quoted_text.push('!');
        assert!(validate_source_mapping(&changed_quote).is_err());

        let mut ambiguous = mapping.clone();
        ambiguous.assessment = SourceMappingAssessment::Ambiguous;
        assert!(validate_source_mapping(&ambiguous).is_err());

        let mut unresolved = mapping;
        unresolved.uncertainty.push(LocalizedText {
            en: "The edition's wording needs comparison.".into(),
            he: "יש להשוות את נוסח המהדורה.".into(),
        });
        assert!(validate_source_mapping(&unresolved).is_err());
    }

    #[test]
    fn source_analysis_requires_pinned_digests_and_deterministic_settings() {
        let digest = "a".repeat(64);
        let run = SourceAnalysisRun {
            engine_id: "synthetic-example".into(),
            engine_version: "1".into(),
            approval_id: "synthetic-example-approval".into(),
            adapter_sha256: digest.clone(),
            model_id: "fixture".into(),
            model_sha256: digest.clone(),
            prompt_sha256: digest.clone(),
            runtime_toolchain_sha256: digest.clone(),
            evaluation_record_sha256: digest.clone(),
            input_sha256: digest.clone(),
            output_sha256: digest,
            deterministic_decode: true,
            temperature_milli: 0,
            seed: 0,
            completed_at: "2026-12-21T00:00:00Z".into(),
        };
        let published_at = "2026-12-21T12:00:00Z";
        assert!(validate_source_analysis_run(&run, published_at).is_ok());

        let mut nondeterministic = run.clone();
        nondeterministic.deterministic_decode = false;
        assert!(validate_source_analysis_run(&nondeterministic, published_at).is_err());

        let mut nonzero_temperature = run.clone();
        nonzero_temperature.temperature_milli = 1;
        assert!(validate_source_analysis_run(&nonzero_temperature, published_at).is_err());

        let mut invalid_digest = run.clone();
        invalid_digest.model_sha256 = "not-a-digest".into();
        assert!(validate_source_analysis_run(&invalid_digest, published_at).is_err());

        let mut invalid_approval_id = run.clone();
        invalid_approval_id.approval_id = "Not An ID".into();
        assert!(validate_source_analysis_run(&invalid_approval_id, published_at).is_err());

        let mut invalid_runtime_digest = run.clone();
        invalid_runtime_digest.runtime_toolchain_sha256 = "not-a-digest".into();
        assert!(validate_source_analysis_run(&invalid_runtime_digest, published_at).is_err());

        let mut invalid_evaluation_digest = run.clone();
        invalid_evaluation_digest.evaluation_record_sha256 = "not-a-digest".into();
        assert!(validate_source_analysis_run(&invalid_evaluation_digest, published_at).is_err());

        let mut future_run = run;
        future_run.completed_at = "2026-12-21T12:00:00.000000001Z".into();
        assert!(validate_source_analysis_run(&future_run, published_at).is_err());
    }

    #[test]
    fn relative_paths_reject_archive_escape_and_windows_paths() {
        for bad in [
            "../audit.json",
            "claims/../../secrets",
            "/audit.json",
            r"C:\secret.txt",
            r"..\local\private.db",
            ".env",
            "claims/.private.json",
            "claims//claim.json",
        ] {
            assert!(validate_relative_path(bad).is_err(), "{bad}");
        }
        assert!(validate_relative_path("claims/audit-1.json").is_ok());
    }

    #[test]
    fn sha256_is_stable_and_standard() {
        assert_eq!(
            sha256(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
    }

    #[test]
    fn formula_tree_drives_the_lean_and_smt_encodings() {
        let monday = Formula::Atom {
            id: 1,
            modality: Modality::Factual,
        };
        let permitted = Formula::Atom {
            id: 1,
            modality: Modality::Permission,
        };
        let formula = Formula::And {
            left: Box::new(monday),
            right: Box::new(Formula::Not {
                value: Box::new(permitted),
            }),
        };
        let smt = formula.to_smt();
        let lean = formula.to_lean();
        assert_eq!(smt, "(and a_1_factual (not a_1_permission))");
        assert!(lean.contains("HalachaVerifier.Modality.factual"));
        assert!(lean.contains("HalachaVerifier.Modality.permission"));
        assert!(lean.contains("HalachaVerifier.Formula.neg"));
    }

    #[test]
    fn supported_and_contradiction_checks_require_consistent_premises() {
        let falsehood = Formula::Falsity;
        let truth = Formula::Truth;
        assert!(requires_satisfiable_context(FindingStatus::Supported));
        assert!(requires_satisfiable_context(FindingStatus::Conditional));
        assert!(requires_satisfiable_context(FindingStatus::Contradiction));
        assert!(!requires_satisfiable_context(FindingStatus::LogicalGap));
        assert!(!requires_satisfiable_context(
            FindingStatus::InternalInconsistency
        ));
        assert_eq!(solver_context(&[&falsehood]), "false");
        assert_eq!(
            solver_condition(&[&falsehood], &truth, FindingStatus::Supported),
            "(and false (not true))"
        );
        assert_eq!(
            solver_condition(&[&falsehood], &truth, FindingStatus::InternalInconsistency),
            "false"
        );
    }

    #[test]
    fn logical_gap_requires_witnesses_for_both_conclusion_polarities() {
        let premise = Formula::Atom {
            id: 0,
            modality: Modality::Factual,
        };
        let conclusion = Formula::Atom {
            id: 1,
            modality: Modality::Factual,
        };
        let negative_model = BTreeMap::from([
            ((0, Modality::Factual), true),
            ((1, Modality::Factual), false),
        ]);
        let positive_model = BTreeMap::from([
            ((0, Modality::Factual), true),
            ((1, Modality::Factual), true),
        ]);
        assert!(
            validate_logical_gap_witnesses(
                &[&premise],
                &conclusion,
                &negative_model,
                &positive_model,
                "example-claim",
                "example-step",
            )
            .is_ok()
        );

        let negative_query =
            render_solver_query(&[&premise], &conclusion, FindingStatus::LogicalGap, false).0;
        let positive_query = render_solver_query(
            &[&premise],
            &conclusion,
            FindingStatus::Contradiction,
            false,
        )
        .0;
        assert!(negative_query.contains("(assert (and a_0_factual (not a_1_factual)))"));
        assert!(positive_query.contains("(assert (and a_0_factual a_1_factual))"));

        // If the premise forces the conclusion false, a negative model exists,
        // but no positive-polarity model can exist; that is a contradiction,
        // not an underdetermined gap.
        let forced_false_conclusion = Formula::Not {
            value: Box::new(premise.clone()),
        };
        let only_negative_model = BTreeMap::from([((0, Modality::Factual), true)]);
        assert!(
            validate_model_polarity(
                &[&premise],
                &forced_false_conclusion,
                &only_negative_model,
                false,
                "example-claim",
                "example-step",
                "negative-polarity logical-gap",
            )
            .is_ok()
        );
        assert!(
            validate_model_polarity(
                &[&premise],
                &forced_false_conclusion,
                &only_negative_model,
                true,
                "example-claim",
                "example-step",
                "positive-polarity logical-gap",
            )
            .is_err()
        );
    }

    #[test]
    fn generated_lean_status_obligations_match_the_two_polarity_model() {
        assert_eq!(
            lean_result_type(FindingStatus::LogicalGap, "premises", "conclusion"),
            "HalachaVerifier.UnderDetermined premises conclusion"
        );
        assert_eq!(
            lean_result_type(FindingStatus::Supported, "premises", "conclusion"),
            "HalachaVerifier.HasModel premises ∧ HalachaVerifier.Entails premises conclusion"
        );
        assert_eq!(
            lean_result_type(FindingStatus::Contradiction, "premises", "conclusion"),
            "HalachaVerifier.HasModel premises ∧ HalachaVerifier.Refutes premises conclusion"
        );
    }

    #[test]
    fn rfc3339_timestamps_reject_impossible_calendar_values() {
        assert!(parse_rfc3339_shape("2024-02-29T12:00:00Z"));
        assert!(parse_rfc3339_shape("2026-12-21T12:00:00.125-05:00"));
        assert!(!parse_rfc3339_shape("2025-02-29T12:00:00Z"));
        assert!(!parse_rfc3339_shape("2026-13-21T12:00:00Z"));
        assert!(!parse_rfc3339_shape("2026-12-21T27:00:00Z"));
        assert!(timestamp_not_after(
            "2026-12-21T07:00:00-05:00",
            "2026-12-21T12:00:00Z"
        ));
        assert!(!timestamp_not_after(
            "2026-12-21T12:00:00.000000001Z",
            "2026-12-21T12:00:00Z"
        ));
    }
}
