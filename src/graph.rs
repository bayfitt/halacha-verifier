//! Deterministic, typed projection of one checked claim into an evidence graph.
//!
//! The projection intentionally contains passage locators and excerpt hashes,
//! never quoted passage text. It is a view over package records, not an
//! additional verification result or a halakhic disposition.

use crate::{
    AUDIT_SCHEMA_VERSION, ArgumentLink, AuditRecord, CLAIM_SCHEMA_VERSION, ClaimRecord, ClaimRole,
    Finding, FindingStatus, Formula, Modality, RelationKind, SourceLanguage,
    SourceMappingAssessment, sha256,
};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

pub const GRAPH_SCHEMA_VERSION: u16 = 1;
pub const GRAPH_MAX_NODES: usize = 500;
pub const GRAPH_MAX_EDGES: usize = 500;
pub const GRAPH_MAX_SOURCES_PER_EDGE: usize = 128;
pub const GRAPH_MAX_EDGE_SOURCE_REFERENCES: usize = 4096;
pub const GRAPH_MAX_LABEL_FIELD_BYTES: usize = 4096;
pub const GRAPH_MAX_PASSAGE_LOCATOR_BYTES: usize = 4096;
pub const GRAPH_MAX_TOTAL_LABEL_BYTES: usize = 128 * 1024;
pub const GRAPH_MAX_CANONICAL_REF_BYTES: usize = 512;
pub const GRAPH_MAX_ARTIFACT_BYTES: usize = 2 * 1024 * 1024;
pub const GRAPH_MAX_BATCH_ARTIFACT_BYTES: usize = 64 * 1024 * 1024;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GraphLabel {
    pub en: String,
    pub he: String,
}

impl From<&crate::LocalizedText> for GraphLabel {
    fn from(value: &crate::LocalizedText) -> Self {
        Self {
            en: value.en.clone(),
            he: value.he.clone(),
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraphNodeKind {
    Claim,
    Finding,
    Premise,
    Passage,
    Atom,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraphEdgeKind {
    FindingForClaim,
    PassageSupportsPremise,
    FormulaUsesAtom,
    Inference,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GraphPassageRef {
    pub claim_id: String,
    pub premise_id: String,
    pub source_id: String,
    pub locator: String,
    pub language: SourceLanguage,
    pub excerpt_sha256: String,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GraphAtomRef {
    pub id: u64,
    pub modality: Modality,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GraphNode {
    /// Opaque, safe, deterministic node ID suitable for later diagram rendering.
    pub id: String,
    pub kind: GraphNodeKind,
    /// Exact bilingual text copied from the canonical package.
    pub label: GraphLabel,
    /// Package-relative record and JSON pointer. It is data, not an executable URL.
    pub canonical_ref: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub passage: Option<GraphPassageRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub atom: Option<GraphAtomRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub finding_status: Option<FindingStatus>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub first_issue_link_id: Option<String>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GraphEdge {
    /// Opaque, safe, deterministic edge ID.
    pub id: String,
    pub kind: GraphEdgeKind,
    /// For inference edges this is the complete, ordered `ArgumentLink::from` set.
    /// It remains one hyperedge; it is never expanded into pairwise arrows.
    pub from: Vec<String>,
    pub to: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub relation: Option<RelationKind>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub status: Option<FindingStatus>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub source_assessment: Option<SourceMappingAssessment>,
    /// Inference reason or source-mapping rationale, copied from the package.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub label: Option<GraphLabel>,
    /// Package-relative record and JSON pointer. It is data, not an executable URL.
    pub canonical_ref: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GraphProjection {
    pub schema_version: u16,
    pub projection_id: String,
    pub audit_id: String,
    pub claim_id: String,
    pub finding_id: String,
    /// Exact digest of the source package archive.
    pub source_package_sha256: String,
    /// Digest of the separate verifier report bytes supplied by the caller.
    pub verifier_report_sha256: String,
    pub nodes: Vec<GraphNode>,
    pub edges: Vec<GraphEdge>,
    /// SHA-256 of compact canonical JSON for every field above except this one.
    pub graph_sha256: String,
}

#[derive(Serialize)]
struct ProjectionDigestContents<'a> {
    schema_version: u16,
    projection_id: &'a str,
    audit_id: &'a str,
    claim_id: &'a str,
    finding_id: &'a str,
    source_package_sha256: &'a str,
    verifier_report_sha256: &'a str,
    nodes: &'a [GraphNode],
    edges: &'a [GraphEdge],
}

impl GraphProjection {
    /// Recompute the projection self-hash from its canonical serialized fields.
    pub fn calculate_graph_sha256(&self) -> Result<String, String> {
        let contents = ProjectionDigestContents {
            schema_version: self.schema_version,
            projection_id: &self.projection_id,
            audit_id: &self.audit_id,
            claim_id: &self.claim_id,
            finding_id: &self.finding_id,
            source_package_sha256: &self.source_package_sha256,
            verifier_report_sha256: &self.verifier_report_sha256,
            nodes: &self.nodes,
            edges: &self.edges,
        };
        let bytes = serde_json::to_vec(&contents)
            .map_err(|error| format!("could not serialize graph hash contents: {error}"))?;
        Ok(sha256(&bytes))
    }

    /// Check the projection's self-hash without making any semantic claim about it.
    pub fn has_valid_graph_sha256(&self) -> Result<bool, String> {
        Ok(self.graph_sha256 == self.calculate_graph_sha256()?)
    }
}

/// Reject projections that can make hashing, rendering, or browser layout
/// consume disproportionate resources. Run this before calculating the
/// projection digest so oversized input cannot trigger large temporary JSON.
pub fn validate_projection_limits(projection: &GraphProjection) -> Result<(), String> {
    if projection.nodes.len() > GRAPH_MAX_NODES {
        return Err(format!(
            "graph projection has more than {GRAPH_MAX_NODES} nodes"
        ));
    }
    if projection.edges.len() > GRAPH_MAX_EDGES {
        return Err(format!(
            "graph projection has more than {GRAPH_MAX_EDGES} edges"
        ));
    }

    let mut label_bytes = 0usize;
    let mut add_label = |field: &str, value: &str| -> Result<(), String> {
        let bytes = value.len();
        if bytes > GRAPH_MAX_LABEL_FIELD_BYTES {
            return Err(format!(
                "graph {field} exceeds the {GRAPH_MAX_LABEL_FIELD_BYTES}-byte label limit"
            ));
        }
        label_bytes = label_bytes.saturating_add(bytes);
        if label_bytes > GRAPH_MAX_TOTAL_LABEL_BYTES {
            return Err(format!(
                "graph labels exceed the {GRAPH_MAX_TOTAL_LABEL_BYTES}-byte total label limit"
            ));
        }
        Ok(())
    };

    for node in &projection.nodes {
        add_label("node English", &node.label.en)?;
        add_label("node Hebrew", &node.label.he)?;
        if node.canonical_ref.len() > GRAPH_MAX_CANONICAL_REF_BYTES {
            return Err(format!(
                "graph node canonical reference exceeds {GRAPH_MAX_CANONICAL_REF_BYTES} bytes"
            ));
        }
        if node
            .passage
            .as_ref()
            .is_some_and(|passage| passage.locator.len() > GRAPH_MAX_PASSAGE_LOCATOR_BYTES)
        {
            return Err(format!(
                "graph passage locator exceeds the {GRAPH_MAX_PASSAGE_LOCATOR_BYTES}-byte limit"
            ));
        }
    }

    let mut edge_source_references = 0usize;
    for edge in &projection.edges {
        if edge.from.len() > GRAPH_MAX_SOURCES_PER_EDGE {
            return Err(format!(
                "graph edge has more than {GRAPH_MAX_SOURCES_PER_EDGE} source references"
            ));
        }
        edge_source_references = edge_source_references.saturating_add(edge.from.len());
        if edge_source_references > GRAPH_MAX_EDGE_SOURCE_REFERENCES {
            return Err(format!(
                "graph projection has more than {GRAPH_MAX_EDGE_SOURCE_REFERENCES} edge source references"
            ));
        }
        if edge.canonical_ref.len() > GRAPH_MAX_CANONICAL_REF_BYTES {
            return Err(format!(
                "graph edge canonical reference exceeds {GRAPH_MAX_CANONICAL_REF_BYTES} bytes"
            ));
        }
        if let Some(label) = &edge.label {
            add_label("edge English", &label.en)?;
            add_label("edge Hebrew", &label.he)?;
        }
    }

    Ok(())
}

/// Build a deterministic graph projection for one canonical claim and finding.
///
/// The caller is responsible for passing the exact package archive digest and
/// verifier-report digest that were checked by the surrounding workflow. This
/// function validates their form and validates graph references, but cannot
/// establish that a report digest belongs to a particular archive because the
/// report bytes are intentionally not an input here.
pub fn build_projection(
    audit: &AuditRecord,
    claim: &ClaimRecord,
    finding: &Finding,
    source_package_sha256: &str,
    verifier_report_sha256: &str,
) -> Result<GraphProjection, String> {
    validate_inputs(
        audit,
        claim,
        finding,
        source_package_sha256,
        verifier_report_sha256,
    )?;
    let finding_index = audit
        .findings
        .iter()
        .position(|candidate| candidate.id == finding.id)
        .ok_or_else(|| format!("finding {} is absent from audit.json", finding.id))?;

    let projection_id = stable_id(
        "g",
        &(
            GRAPH_SCHEMA_VERSION,
            audit.id.as_str(),
            claim.id.as_str(),
            finding.id.as_str(),
            source_package_sha256,
            verifier_report_sha256,
        ),
    )?;

    let claim_node_id = stable_id("n", &("claim", audit.id.as_str(), claim.id.as_str()))?;
    let finding_node_id = stable_id("n", &("finding", audit.id.as_str(), finding.id.as_str()))?;
    let mut nodes = vec![
        GraphNode {
            id: claim_node_id.clone(),
            kind: GraphNodeKind::Claim,
            label: GraphLabel::from(&claim.proposition),
            canonical_ref: format!("claims/{}.json#/proposition", claim.finding_id),
            passage: None,
            atom: None,
            finding_status: None,
            first_issue_link_id: None,
        },
        GraphNode {
            id: finding_node_id.clone(),
            kind: GraphNodeKind::Finding,
            label: GraphLabel::from(&finding.summary),
            canonical_ref: format!("audit.json#/findings/{finding_index}"),
            passage: None,
            atom: None,
            finding_status: Some(finding.status),
            first_issue_link_id: finding.first_issue_link_id.clone(),
        },
    ];

    let mut premise_node_ids = BTreeMap::new();
    let premise_indexes = claim
        .premises
        .iter()
        .enumerate()
        .map(|(index, premise)| (premise.id.as_str(), index))
        .collect::<BTreeMap<_, _>>();
    let mut ordered_premises = claim.premises.iter().collect::<Vec<_>>();
    ordered_premises.sort_by(|left, right| left.id.cmp(&right.id));
    for premise in &ordered_premises {
        let id = stable_id(
            "n",
            &(
                "premise",
                audit.id.as_str(),
                claim.id.as_str(),
                premise.id.as_str(),
            ),
        )?;
        let premise_index = premise_indexes
            .get(premise.id.as_str())
            .ok_or_else(|| format!("missing source index for premise {}", premise.id))?;
        premise_node_ids.insert(premise.id.clone(), id.clone());
        nodes.push(GraphNode {
            id,
            kind: GraphNodeKind::Premise,
            label: GraphLabel::from(&premise.statement),
            canonical_ref: format!("claims/{}.json#/premises/{premise_index}", claim.finding_id),
            passage: None,
            atom: None,
            finding_status: None,
            first_issue_link_id: None,
        });
    }

    let mut atom_node_ids = BTreeMap::new();
    let mut ordered_atoms = claim.atom_formalizations.iter().collect::<Vec<_>>();
    ordered_atoms.sort_by_key(|atom| (atom.id, atom.modality));
    for atom in &ordered_atoms {
        let atom_index = claim
            .atom_formalizations
            .iter()
            .position(|candidate| candidate.id == atom.id && candidate.modality == atom.modality)
            .ok_or_else(|| {
                format!(
                    "missing source index for atom {}/{}",
                    atom.id,
                    atom.modality.label()
                )
            })?;
        let id = stable_id(
            "n",
            &(
                "atom",
                audit.id.as_str(),
                claim.id.as_str(),
                atom.id,
                atom.modality,
            ),
        )?;
        atom_node_ids.insert((atom.id, atom.modality), id.clone());
        nodes.push(GraphNode {
            id,
            kind: GraphNodeKind::Atom,
            label: GraphLabel::from(&atom.meaning),
            canonical_ref: format!(
                "claims/{}.json#/atom_formalizations/{atom_index}",
                claim.finding_id
            ),
            passage: None,
            atom: Some(GraphAtomRef {
                id: atom.id,
                modality: atom.modality,
            }),
            finding_status: None,
            first_issue_link_id: None,
        });
    }

    let sources = audit
        .sources
        .iter()
        .map(|source| (source.id.as_str(), source))
        .collect::<BTreeMap<_, _>>();
    let mut edges = vec![GraphEdge {
        id: stable_id(
            "e",
            &("finding_for_claim", claim.id.as_str(), finding.id.as_str()),
        )?,
        kind: GraphEdgeKind::FindingForClaim,
        from: vec![claim_node_id.clone()],
        to: finding_node_id,
        relation: None,
        status: None,
        source_assessment: None,
        label: None,
        canonical_ref: format!("audit.json#/findings/{finding_index}"),
    }];

    // Keep source passage order deterministic while preserving every distinct
    // passage identity and the full mapping's own assessed status/rationale.
    for premise in &ordered_premises {
        let premise_node_id = premise_node_ids
            .get(&premise.id)
            .ok_or_else(|| format!("missing generated premise node {}", premise.id))?;
        let mut mappings = premise
            .source_mappings
            .iter()
            .enumerate()
            .collect::<Vec<_>>();
        mappings.sort_by(|(left_index, left), (right_index, right)| {
            (
                left.source_id.as_str(),
                left.locator.as_str(),
                left.quoted_text_sha256.as_str(),
                source_language_name(left.language),
                *left_index,
            )
                .cmp(&(
                    right.source_id.as_str(),
                    right.locator.as_str(),
                    right.quoted_text_sha256.as_str(),
                    source_language_name(right.language),
                    *right_index,
                ))
        });
        let premise_index = premise_indexes
            .get(premise.id.as_str())
            .ok_or_else(|| format!("missing source index for premise {}", premise.id))?;
        for (mapping_index, mapping) in mappings {
            if !sources.contains_key(mapping.source_id.as_str()) {
                return Err(format!(
                    "claim {} premise {} mapping refers to missing source {}",
                    claim.id, premise.id, mapping.source_id
                ));
            }
            let passage_key = (
                claim.id.as_str(),
                premise.id.as_str(),
                mapping.source_id.as_str(),
                mapping.locator.as_str(),
                mapping.quoted_text_sha256.as_str(),
            );
            let passage_node_id = stable_id("n", &("passage", passage_key))?;
            let passage_ref = GraphPassageRef {
                claim_id: claim.id.clone(),
                premise_id: premise.id.clone(),
                source_id: mapping.source_id.clone(),
                locator: mapping.locator.clone(),
                language: mapping.language,
                excerpt_sha256: mapping.quoted_text_sha256.clone(),
            };
            nodes.push(GraphNode {
                id: passage_node_id.clone(),
                kind: GraphNodeKind::Passage,
                label: GraphLabel::from(&mapping.rationale),
                canonical_ref: format!(
                    "claims/{}.json#/premises/{premise_index}/source_mappings/{mapping_index}",
                    claim.finding_id,
                ),
                passage: Some(passage_ref),
                atom: None,
                finding_status: None,
                first_issue_link_id: None,
            });
            edges.push(GraphEdge {
                id: stable_id(
                    "e",
                    &(
                        "passage_supports_premise",
                        passage_node_id.as_str(),
                        premise_node_id,
                    ),
                )?,
                kind: GraphEdgeKind::PassageSupportsPremise,
                from: vec![passage_node_id],
                to: premise_node_id.clone(),
                relation: None,
                status: None,
                source_assessment: Some(mapping.assessment),
                label: Some(GraphLabel::from(&mapping.rationale)),
                canonical_ref: format!(
                    "claims/{}.json#/premises/{premise_index}/source_mappings/{mapping_index}",
                    claim.finding_id,
                ),
            });
        }
    }

    // The set of atoms on each formula node is sorted by its typed identity.
    // The graph records formula membership and does not try to redraw the full
    // formula tree as an alternative source of logical meaning.
    let mut formula_roots = Vec::new();
    formula_roots.push((
        claim_node_id.clone(),
        &claim.conclusion,
        "conclusion".to_owned(),
    ));
    for premise in &ordered_premises {
        let root = premise_node_ids
            .get(&premise.id)
            .ok_or_else(|| format!("missing generated premise node {}", premise.id))?;
        let premise_index = premise_indexes
            .get(premise.id.as_str())
            .ok_or_else(|| format!("missing source index for premise {}", premise.id))?;
        formula_roots.push((
            root.clone(),
            &premise.formula,
            format!("premises/{premise_index}/formula"),
        ));
    }
    for (root_id, formula, path) in formula_roots {
        let mut formula_atoms = BTreeSet::new();
        collect_formula_atoms(formula, 0, &mut formula_atoms)?;
        for (atom_id, modality) in formula_atoms {
            let target = atom_node_ids.get(&(atom_id, modality)).ok_or_else(|| {
                format!("formula refers to undeclared atom {atom_id}/{modality:?}")
            })?;
            edges.push(GraphEdge {
                id: stable_id(
                    "e",
                    &("formula_uses_atom", root_id.as_str(), atom_id, modality),
                )?,
                kind: GraphEdgeKind::FormulaUsesAtom,
                from: vec![root_id.clone()],
                to: target.clone(),
                relation: None,
                status: None,
                source_assessment: None,
                label: None,
                canonical_ref: format!("claims/{}.json#/{path}", claim.finding_id),
            });
        }
    }

    // These edges deliberately remain in source argument-chain order. The
    // input IDs in each hyperedge remain in their original order as well.
    for (link_index, link) in claim.argument_chain.iter().enumerate() {
        let from = link
            .from
            .iter()
            .map(|node| graph_node_for_claim_id(node, claim, &claim_node_id, &premise_node_ids))
            .collect::<Result<Vec<_>, _>>()?;
        let to = graph_node_for_claim_id(&link.to, claim, &claim_node_id, &premise_node_ids)?;
        edges.push(inference_edge(claim, link, link_index, from, to)?);
    }

    // Node insertion order is already defined above. This explicit uniqueness
    // check guards future additions from silently aliasing unrelated records.
    ensure_unique_ids(nodes.iter().map(|node| node.id.as_str()), "node")?;
    ensure_unique_ids(edges.iter().map(|edge| edge.id.as_str()), "edge")?;

    let mut projection = GraphProjection {
        schema_version: GRAPH_SCHEMA_VERSION,
        projection_id,
        audit_id: audit.id.clone(),
        claim_id: claim.id.clone(),
        finding_id: finding.id.clone(),
        source_package_sha256: source_package_sha256.to_owned(),
        verifier_report_sha256: verifier_report_sha256.to_owned(),
        nodes,
        edges,
        graph_sha256: String::new(),
    };
    validate_projection_limits(&projection)?;
    projection.graph_sha256 = projection.calculate_graph_sha256()?;
    Ok(projection)
}

fn validate_inputs(
    audit: &AuditRecord,
    claim: &ClaimRecord,
    finding: &Finding,
    source_package_sha256: &str,
    verifier_report_sha256: &str,
) -> Result<(), String> {
    if audit.schema_version != AUDIT_SCHEMA_VERSION {
        return Err("audit has an unsupported schema version".into());
    }
    if claim.schema_version != CLAIM_SCHEMA_VERSION {
        return Err("claim has an unsupported schema version".into());
    }
    for (name, value) in [
        ("audit id", audit.id.as_str()),
        ("claim id", claim.id.as_str()),
        ("claim finding id", claim.finding_id.as_str()),
        ("finding id", finding.id.as_str()),
    ] {
        if !valid_id(value) {
            return Err(format!("{name} is not a valid stable package id"));
        }
    }
    for (name, digest) in [
        ("source package", source_package_sha256),
        ("verifier report", verifier_report_sha256),
    ] {
        if !valid_sha256(digest) {
            return Err(format!("{name} digest must be lowercase SHA-256 hex"));
        }
    }
    if claim.finding_id != finding.id {
        return Err(format!(
            "claim {} points to finding {}, not {}",
            claim.id, claim.finding_id, finding.id
        ));
    }
    let matching_findings = audit
        .findings
        .iter()
        .filter(|candidate| candidate.id == finding.id)
        .collect::<Vec<_>>();
    if matching_findings.len() != 1 || matching_findings[0] != finding {
        return Err(format!(
            "finding {} is missing, duplicated, or differs from audit.json",
            finding.id
        ));
    }
    require_label("claim proposition", &claim.proposition)?;
    require_label("finding summary", &finding.summary)?;

    if claim.premises.is_empty() {
        return Err(format!("claim {} has no premises", claim.id));
    }
    let mut premises = BTreeMap::new();
    for premise in &claim.premises {
        if !valid_id(&premise.id) || premises.insert(premise.id.as_str(), premise).is_some() {
            return Err(format!(
                "claim {} has an invalid or repeated premise id",
                claim.id
            ));
        }
        require_label("premise statement", &premise.statement)?;
    }
    if premises.contains_key(claim.id.as_str()) {
        return Err(format!(
            "claim {} collides with a premise id and cannot be projected unambiguously",
            claim.id
        ));
    }

    let mut sources = BTreeSet::new();
    for source in &audit.sources {
        if !valid_id(&source.id) || !sources.insert(source.id.as_str()) {
            return Err("audit contains an invalid or repeated source id".into());
        }
    }
    for premise in &claim.premises {
        if premise.source_ids.is_empty() || premise.source_mappings.is_empty() {
            return Err(format!(
                "claim {} premise {} has no mapped source passage",
                claim.id, premise.id
            ));
        }
        let cited_sources = premise
            .source_ids
            .iter()
            .map(String::as_str)
            .collect::<BTreeSet<_>>();
        if cited_sources.len() != premise.source_ids.len() {
            return Err(format!(
                "claim {} premise {} repeats a source id",
                claim.id, premise.id
            ));
        }
        let mut mapping_keys = BTreeSet::new();
        let mut mapped_sources = BTreeSet::new();
        for mapping in &premise.source_mappings {
            if !valid_id(&mapping.source_id)
                || mapping.locator.trim().is_empty()
                || !sources.contains(mapping.source_id.as_str())
            {
                return Err(format!(
                    "claim {} premise {} has an invalid or unknown passage reference",
                    claim.id, premise.id
                ));
            }
            if !mapping_keys.insert((mapping.source_id.as_str(), mapping.locator.as_str())) {
                return Err(format!(
                    "claim {} premise {} repeats a passage locator",
                    claim.id, premise.id
                ));
            }
            if !valid_sha256(&mapping.quoted_text_sha256)
                || sha256(mapping.quoted_text.as_bytes()) != mapping.quoted_text_sha256
            {
                return Err(format!(
                    "claim {} premise {} has an excerpt hash that does not match its text",
                    claim.id, premise.id
                ));
            }
            if mapping.quoted_text.trim().is_empty() {
                return Err(format!(
                    "claim {} premise {} has an empty excerpt",
                    claim.id, premise.id
                ));
            }
            require_label("passage mapping rationale", &mapping.rationale)?;
            mapped_sources.insert(mapping.source_id.as_str());
        }
        if cited_sources != mapped_sources {
            return Err(format!(
                "claim {} premise {} source ids do not match passage mappings",
                claim.id, premise.id
            ));
        }
    }

    validate_argument_chain(claim, finding, &premises)?;
    validate_atom_formalizations(claim)?;
    Ok(())
}

fn validate_argument_chain(
    claim: &ClaimRecord,
    finding: &Finding,
    premises: &BTreeMap<&str, &crate::Premise>,
) -> Result<(), String> {
    if claim.argument_chain.is_empty()
        || claim
            .argument_chain
            .last()
            .is_none_or(|link| link.to != claim.id)
    {
        return Err(format!(
            "claim {} argument chain must be nonempty and end at its conclusion",
            claim.id
        ));
    }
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
    let mut link_ids = BTreeSet::new();
    let mut weak_nodes = BTreeSet::new();
    let mut targeted_premises = BTreeSet::new();
    for (index, link) in claim.argument_chain.iter().enumerate() {
        if !valid_id(&link.id) || !link_ids.insert(link.id.as_str()) || link.from.is_empty() {
            return Err(format!(
                "claim {} has an invalid or repeated argument link",
                claim.id
            ));
        }
        let mut unique_from = BTreeSet::new();
        for node_id in &link.from {
            if !valid_id(node_id)
                || !unique_from.insert(node_id.as_str())
                || !available.contains(node_id.as_str())
            {
                return Err(format!(
                    "claim {} link {} refers to missing, repeated, or not-yet-derived input {}",
                    claim.id, link.id, node_id
                ));
            }
        }
        if link.to == claim.id {
            if index + 1 != claim.argument_chain.len() {
                return Err(format!(
                    "claim {} conclusion is targeted before the final link",
                    claim.id
                ));
            }
        } else if !premises.contains_key(link.to.as_str()) || available.contains(link.to.as_str()) {
            return Err(format!(
                "claim {} link {} has an invalid or already-available target {}",
                claim.id, link.id, link.to
            ));
        }
        if !weak_nodes.is_disjoint(&unique_from) && link.status == FindingStatus::Supported {
            return Err(format!(
                "claim {} link {} is marked supported despite a prior gap or conflict",
                claim.id, link.id
            ));
        }
        if premises.get(link.to.as_str()).is_some_and(|target| {
            matches!(
                target.role,
                ClaimRole::AddedPremise | ClaimRole::Inference | ClaimRole::Conclusion
            )
        }) {
            targeted_premises.insert(link.to.as_str());
        }
        if is_issue(link.status) {
            weak_nodes.insert(link.to.as_str());
        }
        available.insert(link.to.as_str());
    }
    for premise in claim.premises.iter().filter(|premise| {
        matches!(
            premise.role,
            ClaimRole::AddedPremise | ClaimRole::Inference | ClaimRole::Conclusion
        )
    }) {
        if !targeted_premises.contains(premise.id.as_str()) {
            return Err(format!(
                "claim {} derived premise {} is absent from its argument chain",
                claim.id, premise.id
            ));
        }
    }
    let first_issue = claim
        .argument_chain
        .iter()
        .find(|link| is_issue(link.status));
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
    if finding.status != expected_status
        || finding.first_issue_link_id.as_deref() != first_issue.map(|link| link.id.as_str())
        || finding.first_issue_summary.as_ref() != first_issue.map(|link| &link.reason)
    {
        return Err(format!(
            "finding {} status or first issue does not match the claim argument chain",
            finding.id
        ));
    }
    Ok(())
}

fn validate_atom_formalizations(claim: &ClaimRecord) -> Result<(), String> {
    let mut used = BTreeSet::new();
    collect_formula_atoms(&claim.conclusion, 0, &mut used)?;
    for premise in &claim.premises {
        collect_formula_atoms(&premise.formula, 0, &mut used)?;
    }
    let mut declared = BTreeSet::new();
    for atom in &claim.atom_formalizations {
        if atom.id > 1_000_000_000 || !declared.insert((atom.id, atom.modality)) {
            return Err(format!(
                "claim {} has an invalid or repeated formula atom",
                claim.id
            ));
        }
        require_label("atom meaning", &atom.meaning)?;
    }
    if used != declared {
        return Err(format!(
            "claim {} atom definitions do not exactly cover formula references",
            claim.id
        ));
    }
    Ok(())
}

fn collect_formula_atoms(
    formula: &Formula,
    depth: usize,
    atoms: &mut BTreeSet<(u64, Modality)>,
) -> Result<(), String> {
    if depth > 128 {
        return Err("formula is deeper than the package limit".into());
    }
    match formula {
        Formula::Atom { id, modality } => {
            if *id > 1_000_000_000 {
                return Err("formula atom id exceeds the package limit".into());
            }
            atoms.insert((*id, *modality));
        }
        Formula::Truth | Formula::Falsity => {}
        Formula::Not { value } => collect_formula_atoms(value, depth + 1, atoms)?,
        Formula::And { left, right }
        | Formula::Or { left, right }
        | Formula::Implies { left, right } => {
            collect_formula_atoms(left, depth + 1, atoms)?;
            collect_formula_atoms(right, depth + 1, atoms)?;
        }
    }
    Ok(())
}

fn graph_node_for_claim_id(
    package_node_id: &str,
    claim: &ClaimRecord,
    claim_node_id: &str,
    premise_node_ids: &BTreeMap<String, String>,
) -> Result<String, String> {
    if package_node_id == claim.id {
        return Ok(claim_node_id.to_owned());
    }
    premise_node_ids
        .get(package_node_id)
        .cloned()
        .ok_or_else(|| {
            format!(
                "claim {} references missing graph node {package_node_id}",
                claim.id
            )
        })
}

fn inference_edge(
    claim: &ClaimRecord,
    link: &ArgumentLink,
    link_index: usize,
    from: Vec<String>,
    to: String,
) -> Result<GraphEdge, String> {
    Ok(GraphEdge {
        id: stable_id("e", &("inference", claim.id.as_str(), link.id.as_str()))?,
        kind: GraphEdgeKind::Inference,
        from,
        to,
        relation: Some(link.kind),
        status: Some(link.status),
        source_assessment: None,
        label: Some(GraphLabel::from(&link.reason)),
        canonical_ref: format!(
            "claims/{}.json#/argument_chain/{link_index}",
            claim.finding_id
        ),
    })
}

fn stable_id<T: Serialize>(prefix: &str, value: &T) -> Result<String, String> {
    let bytes = serde_json::to_vec(value)
        .map_err(|error| format!("could not serialize stable graph id: {error}"))?;
    Ok(format!("{prefix}_{}", sha256(&bytes)))
}

fn ensure_unique_ids<'a>(ids: impl Iterator<Item = &'a str>, kind: &str) -> Result<(), String> {
    let mut unique = BTreeSet::new();
    if ids.into_iter().any(|id| !unique.insert(id)) {
        return Err(format!("graph contains a colliding {kind} id"));
    }
    Ok(())
}

fn valid_id(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= 80
        && value.as_bytes()[0].is_ascii_lowercase()
        && value.bytes().all(|byte| {
            byte.is_ascii_lowercase() || byte.is_ascii_digit() || byte == b'-' || byte == b'_'
        })
}

fn valid_sha256(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

fn require_label(field: &str, label: &crate::LocalizedText) -> Result<(), String> {
    if label.en.trim().is_empty() || label.he.trim().is_empty() {
        return Err(format!("{field} must contain English and Hebrew text"));
    }
    Ok(())
}

fn is_issue(status: FindingStatus) -> bool {
    matches!(
        status,
        FindingStatus::LogicalGap
            | FindingStatus::Contradiction
            | FindingStatus::InternalInconsistency
    )
}

fn source_language_name(language: SourceLanguage) -> &'static str {
    match language {
        SourceLanguage::Hebrew => "hebrew",
        SourceLanguage::Aramaic => "aramaic",
        SourceLanguage::English => "english",
        SourceLanguage::Other => "other",
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{AuditRecord, ClaimRecord};

    fn example() -> (AuditRecord, ClaimRecord, Finding) {
        let audit: AuditRecord =
            serde_json::from_str(include_str!("../examples/library-gap/audit.json"))
                .expect("example audit parses");
        let claim: ClaimRecord = serde_json::from_str(include_str!(
            "../examples/library-gap/claims/monday-does-not-entail-tuesday.json"
        ))
        .expect("example claim parses");
        let finding = audit
            .findings
            .iter()
            .find(|finding| finding.id == claim.finding_id)
            .expect("example finding exists")
            .clone();
        (audit, claim, finding)
    }

    fn project() -> (AuditRecord, ClaimRecord, Finding, GraphProjection) {
        let (audit, claim, finding) = example();
        let projection = build_projection(
            &audit,
            &claim,
            &finding,
            &sha256(b"exact package bytes"),
            &sha256(b"exact verifier report bytes"),
        )
        .expect("valid example projects");
        (audit, claim, finding, projection)
    }

    #[test]
    fn projection_is_deterministic_and_self_hashes_canonical_contents() {
        let (audit, claim, finding, first) = project();
        let second = build_projection(
            &audit,
            &claim,
            &finding,
            &first.source_package_sha256,
            &first.verifier_report_sha256,
        )
        .expect("same inputs project again");
        assert_eq!(first, second);
        assert!(first.has_valid_graph_sha256().unwrap());

        let mut changed = first.clone();
        changed.nodes[0].label.en.push('!');
        assert!(!changed.has_valid_graph_sha256().unwrap());
    }

    #[test]
    fn projection_preserves_ordered_multi_premise_hyperedge_and_status() {
        let (_, claim, _, projection) = project();
        let source_link = claim
            .argument_chain
            .last()
            .expect("example has a final link");
        let link_index = claim.argument_chain.len() - 1;
        let edge = projection
            .edges
            .iter()
            .find(|edge| {
                edge.kind == GraphEdgeKind::Inference
                    && edge
                        .canonical_ref
                        .ends_with(&format!("/argument_chain/{link_index}"))
            })
            .expect("final inference edge exists");
        let premise_nodes = claim
            .premises
            .iter()
            .map(|premise| {
                let premise_index = claim
                    .premises
                    .iter()
                    .position(|candidate| candidate.id == premise.id)
                    .expect("source premise index");
                (
                    premise.id.clone(),
                    projection
                        .nodes
                        .iter()
                        .find(|node| {
                            node.kind == GraphNodeKind::Premise
                                && node.canonical_ref
                                    == format!(
                                        "claims/{}.json#/premises/{premise_index}",
                                        claim.finding_id
                                    )
                        })
                        .expect("premise graph node exists")
                        .id
                        .clone(),
                )
            })
            .collect::<BTreeMap<_, _>>();
        let expected_from = source_link
            .from
            .iter()
            .map(|id| premise_nodes.get(id).expect("source premise node").clone())
            .collect::<Vec<_>>();
        assert_eq!(edge.from, expected_from);
        assert_eq!(edge.status, Some(source_link.status));
        assert_eq!(edge.relation, Some(source_link.kind));
        assert_eq!(edge.from.len(), 2);
    }

    #[test]
    fn canonical_references_use_valid_array_indexes() {
        let (audit, claim, finding, projection) = project();
        let finding_index = audit
            .findings
            .iter()
            .position(|candidate| candidate.id == finding.id)
            .expect("finding index");
        let finding_node = projection
            .nodes
            .iter()
            .find(|node| node.kind == GraphNodeKind::Finding)
            .expect("finding node");
        assert_eq!(
            finding_node.canonical_ref,
            format!("audit.json#/findings/{finding_index}")
        );

        for atom in &claim.atom_formalizations {
            let atom_index = claim
                .atom_formalizations
                .iter()
                .position(|candidate| {
                    candidate.id == atom.id && candidate.modality == atom.modality
                })
                .expect("atom index");
            let atom_node = projection
                .nodes
                .iter()
                .find(|node| {
                    node.kind == GraphNodeKind::Atom
                        && node.atom
                            == Some(GraphAtomRef {
                                id: atom.id,
                                modality: atom.modality,
                            })
                })
                .expect("atom node");
            assert_eq!(
                atom_node.canonical_ref,
                format!(
                    "claims/{}.json#/atom_formalizations/{atom_index}",
                    claim.finding_id
                )
            );
        }
    }

    #[test]
    fn projection_keeps_passage_locators_and_hashes_but_omits_quotes() {
        let (audit, mut claim, finding) = example();
        let mut sentinel_quotes = Vec::new();
        for (index, mapping) in claim
            .premises
            .iter_mut()
            .flat_map(|premise| premise.source_mappings.iter_mut())
            .enumerate()
        {
            mapping.quoted_text = format!("PRIVATE_QUOTATION_SENTINEL_{index}");
            mapping.quoted_text_sha256 = sha256(mapping.quoted_text.as_bytes());
            sentinel_quotes.push(mapping.quoted_text.clone());
        }
        let projection = build_projection(
            &audit,
            &claim,
            &finding,
            &sha256(b"package"),
            &sha256(b"report"),
        )
        .expect("sentinel source excerpts project");
        let serialized = serde_json::to_string(&projection).expect("projection serializes");
        for premise in &claim.premises {
            for mapping in &premise.source_mappings {
                assert!(serialized.contains(&mapping.locator));
                assert!(serialized.contains(&mapping.quoted_text_sha256));
            }
        }
        for quote in sentinel_quotes {
            assert!(!serialized.contains(&quote), "quote leaked into projection");
        }
        assert!(projection.nodes.iter().any(|node| {
            node.kind == GraphNodeKind::Passage
                && node
                    .passage
                    .as_ref()
                    .is_some_and(|passage| !passage.locator.is_empty())
        }));
    }

    #[test]
    fn projection_rejects_invalid_claim_references_and_digest_shapes() {
        let (audit, mut claim, finding) = example();
        claim.argument_chain[0].from[0] = "missing-premise".into();
        assert!(
            build_projection(
                &audit,
                &claim,
                &finding,
                &sha256(b"package"),
                &sha256(b"report"),
            )
            .unwrap_err()
            .contains("missing, repeated, or not-yet-derived input")
        );

        let (_, claim, finding) = example();
        assert!(
            build_projection(&audit, &claim, &finding, "not-a-digest", &sha256(b"report"))
                .unwrap_err()
                .contains("source package digest")
        );

        let (_, mut claim, finding) = example();
        claim.premises[0].id = claim.id.clone();
        assert!(
            build_projection(
                &audit,
                &claim,
                &finding,
                &sha256(b"package"),
                &sha256(b"report"),
            )
            .unwrap_err()
            .contains("collides with a premise id")
        );
    }
}
