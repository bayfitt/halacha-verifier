//! Deterministic, injection-resistant Mermaid source generation for a checked
//! [`GraphProjection`](crate::graph::GraphProjection).
//!
//! Mermaid node and edge identifiers are always generated here. Package IDs
//! are used only to resolve references, and package-controlled visible text is
//! escaped before it is placed in Mermaid syntax. Inference edges with more
//! than one premise remain one hyperedge, represented by one intermediate
//! node.

use crate::{
    FindingStatus, RelationKind,
    graph::{
        GRAPH_MAX_ARTIFACT_BYTES, GRAPH_SCHEMA_VERSION, GraphEdge, GraphEdgeKind, GraphNode,
        GraphNodeKind, GraphProjection, validate_projection_limits,
    },
};
use std::{collections::BTreeMap, fmt::Write as _};

/// Render a graph projection to deterministic Mermaid flowchart source.
///
/// The projection's schema and self-hash are checked before rendering, and all
/// references are checked against its node table. The resulting graph is a
/// derived view; its visible statuses are copied from the projection and are
/// not additional verification results.
pub fn render_mermaid(projection: &GraphProjection) -> Result<String, String> {
    if projection.schema_version != GRAPH_SCHEMA_VERSION {
        return Err(format!(
            "unsupported graph schema version {}; expected {}",
            projection.schema_version, GRAPH_SCHEMA_VERSION
        ));
    }
    validate_projection_limits(projection)?;
    if !projection.has_valid_graph_sha256()? {
        return Err("graph projection SHA-256 does not match its contents".into());
    }
    for (name, value) in [
        ("projection id", projection.projection_id.as_str()),
        ("audit id", projection.audit_id.as_str()),
        ("claim id", projection.claim_id.as_str()),
        ("finding id", projection.finding_id.as_str()),
    ] {
        if value.trim().is_empty() {
            return Err(format!("graph projection has an empty {name}"));
        }
    }
    for (name, digest) in [
        ("source package", projection.source_package_sha256.as_str()),
        (
            "verifier report",
            projection.verifier_report_sha256.as_str(),
        ),
    ] {
        if !is_lower_sha256(digest) {
            return Err(format!(
                "graph projection has an invalid {name} SHA-256 digest"
            ));
        }
    }

    let mut node_names = BTreeMap::new();
    let mut node_kinds = BTreeMap::new();
    let mut claim_count = 0;
    let mut finding_count = 0;
    for (index, node) in projection.nodes.iter().enumerate() {
        validate_node(node, &projection.claim_id)?;
        if node.id.trim().is_empty() {
            return Err("graph projection has a node with an empty id".into());
        }
        claim_count += usize::from(node.kind == GraphNodeKind::Claim);
        finding_count += usize::from(node.kind == GraphNodeKind::Finding);
        if node_names
            .insert(node.id.as_str(), format!("n{index}"))
            .is_some()
        {
            return Err(format!(
                "graph projection has duplicate node id {:?}",
                node.id
            ));
        }
        node_kinds.insert(node.id.as_str(), node.kind);
    }

    let mut edge_ids = BTreeMap::new();
    let mut finding_edge_count = 0;
    let mut inference_edge_count = 0;
    let mut passage_edge_sources = BTreeMap::new();
    let mut atom_edge_targets = BTreeMap::new();
    for (index, edge) in projection.edges.iter().enumerate() {
        if edge.id.trim().is_empty() {
            return Err("graph projection has an edge with an empty id".into());
        }
        if edge_ids.insert(edge.id.as_str(), index).is_some() {
            return Err(format!(
                "graph projection has duplicate edge id {:?}",
                edge.id
            ));
        }
        if edge.from.is_empty() {
            return Err(format!("graph edge {:?} has no source nodes", edge.id));
        }
        if edge.from.len() > 1 && edge.kind != GraphEdgeKind::Inference {
            return Err(format!(
                "non-inference edge {:?} has multiple source nodes",
                edge.id
            ));
        }
        let mut unique_sources = BTreeMap::new();
        for source in &edge.from {
            if unique_sources.insert(source.as_str(), ()).is_some() {
                return Err(format!(
                    "graph edge {:?} repeats source node {:?}",
                    edge.id, source
                ));
            }
            if source == &edge.to {
                return Err(format!(
                    "graph edge {:?} targets one of its source nodes",
                    edge.id
                ));
            }
            if !node_names.contains_key(source.as_str()) {
                return Err(format!(
                    "graph edge {:?} refers to missing source node {:?}",
                    edge.id, source
                ));
            }
        }
        if !node_names.contains_key(edge.to.as_str()) {
            return Err(format!(
                "graph edge {:?} refers to missing target node {:?}",
                edge.id, edge.to
            ));
        }
        validate_edge_shape(edge, &node_kinds)?;
        match edge.kind {
            GraphEdgeKind::FindingForClaim => finding_edge_count += 1,
            GraphEdgeKind::Inference => inference_edge_count += 1,
            GraphEdgeKind::PassageSupportsPremise => {
                *passage_edge_sources
                    .entry(edge.from[0].as_str())
                    .or_insert(0usize) += 1;
            }
            GraphEdgeKind::FormulaUsesAtom => {
                *atom_edge_targets.entry(edge.to.as_str()).or_insert(0usize) += 1;
            }
        }
    }
    if claim_count != 1 || finding_count != 1 {
        return Err("graph projection must contain exactly one claim and one finding".into());
    }
    if finding_edge_count != 1 || inference_edge_count == 0 {
        return Err(
            "graph projection must contain one finding edge and at least one inference edge".into(),
        );
    }
    for node in &projection.nodes {
        match node.kind {
            GraphNodeKind::Passage
                if passage_edge_sources
                    .get(node.id.as_str())
                    .copied()
                    .unwrap_or_default()
                    != 1 =>
            {
                return Err(format!(
                    "passage node {:?} must have exactly one premise edge",
                    node.id
                ));
            }
            GraphNodeKind::Atom
                if atom_edge_targets
                    .get(node.id.as_str())
                    .copied()
                    .unwrap_or_default()
                    == 0 =>
            {
                return Err(format!(
                    "formula atom node {:?} is not used by any formula",
                    node.id
                ));
            }
            _ => {}
        }
    }

    let mut output = String::from("flowchart TD\n");
    let metadata = format!(
        "Derived evidence view; not a ruling | visualization status: finding and edge statuses are shown on their records | audit: {} | claim: {} | finding: {} | projection: {} | package SHA-256: {} | verifier report SHA-256: {} | graph SHA-256: {}",
        projection.audit_id,
        projection.claim_id,
        projection.finding_id,
        projection.projection_id,
        projection.source_package_sha256,
        projection.verifier_report_sha256,
        projection.graph_sha256,
    );
    writeln!(output, "meta0[\"{}\"]", escape_package_text(&metadata))
        .expect("writing to String cannot fail");

    for (index, node) in projection.nodes.iter().enumerate() {
        let name = node_names
            .get(node.id.as_str())
            .expect("node names were created for every graph node");
        let label = node_visible_text(node);
        writeln!(output, "{name}[\"{}\"]", escape_package_text(&label))
            .expect("writing to String cannot fail");
        debug_assert_eq!(name, &format!("n{index}"));
    }

    for (edge_index, edge) in projection.edges.iter().enumerate() {
        let edge_label = edge_visible_text(edge);
        let escaped_label = escape_package_text(&edge_label);
        if edge.from.len() > 1 {
            let hub = format!("h{edge_index}");
            writeln!(output, "{hub}{{\"{}\"}}", escaped_label)
                .expect("writing to String cannot fail");
            for source in &edge.from {
                let source_name = node_names
                    .get(source.as_str())
                    .expect("edge sources were validated above");
                writeln!(output, "{source_name} --> {hub}").expect("writing to String cannot fail");
            }
            let target_name = node_names
                .get(edge.to.as_str())
                .expect("edge targets were validated above");
            writeln!(output, "{hub} --> {target_name}").expect("writing to String cannot fail");
        } else {
            let source_name = node_names
                .get(edge.from[0].as_str())
                .expect("edge source was validated above");
            let target_name = node_names
                .get(edge.to.as_str())
                .expect("edge target was validated above");
            writeln!(output, "{source_name} -->|{escaped_label}| {target_name}")
                .expect("writing to String cannot fail");
        }
    }

    if output.len() > GRAPH_MAX_ARTIFACT_BYTES {
        return Err(format!(
            "rendered Mermaid graph exceeds the {GRAPH_MAX_ARTIFACT_BYTES}-byte artifact limit"
        ));
    }
    Ok(output)
}

fn validate_node(node: &GraphNode, projection_claim_id: &str) -> Result<(), String> {
    if node.label.en.trim().is_empty() || node.label.he.trim().is_empty() {
        return Err(format!(
            "graph node {:?} has an empty bilingual label",
            node.id
        ));
    }
    if node.canonical_ref.trim().is_empty() {
        return Err(format!(
            "graph node {:?} has no canonical reference",
            node.id
        ));
    }
    let valid = match node.kind {
        GraphNodeKind::Claim => {
            node.passage.is_none()
                && node.atom.is_none()
                && node.finding_status.is_none()
                && node.first_issue_link_id.is_none()
        }
        GraphNodeKind::Finding => {
            node.passage.is_none()
                && node.atom.is_none()
                && node.finding_status.is_some()
                && node
                    .first_issue_link_id
                    .as_ref()
                    .is_none_or(|id| !id.trim().is_empty())
        }
        GraphNodeKind::Premise => {
            node.passage.is_none()
                && node.atom.is_none()
                && node.finding_status.is_none()
                && node.first_issue_link_id.is_none()
        }
        GraphNodeKind::Passage => {
            node.passage.as_ref().is_some_and(|passage| {
                !passage.claim_id.is_empty()
                    && passage.claim_id == projection_claim_id
                    && !passage.premise_id.is_empty()
                    && !passage.source_id.is_empty()
                    && !passage.locator.trim().is_empty()
                    && is_lower_sha256(&passage.excerpt_sha256)
            }) && node.atom.is_none()
                && node.finding_status.is_none()
                && node.first_issue_link_id.is_none()
        }
        GraphNodeKind::Atom => {
            node.passage.is_none()
                && node.atom.is_some()
                && node.finding_status.is_none()
                && node.first_issue_link_id.is_none()
        }
    };
    if !valid {
        return Err(format!(
            "graph node {:?} has fields that do not match its kind",
            node.id
        ));
    }
    Ok(())
}

fn validate_edge_shape(
    edge: &GraphEdge,
    node_kinds: &BTreeMap<&str, GraphNodeKind>,
) -> Result<(), String> {
    let source_kinds = edge
        .from
        .iter()
        .map(|id| node_kinds.get(id.as_str()).copied())
        .collect::<Option<Vec<_>>>()
        .ok_or_else(|| format!("graph edge {:?} refers to a missing source node", edge.id))?;
    let target_kind = node_kinds
        .get(edge.to.as_str())
        .copied()
        .ok_or_else(|| format!("graph edge {:?} refers to a missing target node", edge.id))?;

    let endpoints_match = match edge.kind {
        GraphEdgeKind::FindingForClaim => {
            source_kinds == [GraphNodeKind::Claim] && target_kind == GraphNodeKind::Finding
        }
        GraphEdgeKind::PassageSupportsPremise => {
            source_kinds == [GraphNodeKind::Passage] && target_kind == GraphNodeKind::Premise
        }
        GraphEdgeKind::FormulaUsesAtom => {
            source_kinds.len() == 1
                && matches!(
                    source_kinds[0],
                    GraphNodeKind::Claim | GraphNodeKind::Premise
                )
                && target_kind == GraphNodeKind::Atom
        }
        GraphEdgeKind::Inference => {
            source_kinds
                .iter()
                .all(|kind| matches!(kind, GraphNodeKind::Claim | GraphNodeKind::Premise))
                && matches!(target_kind, GraphNodeKind::Claim | GraphNodeKind::Premise)
        }
    };
    if !endpoints_match {
        return Err(format!(
            "graph edge {:?} has endpoint kinds that do not match {:?}",
            edge.id, edge.kind
        ));
    }

    let metadata_matches =
        match edge.kind {
            GraphEdgeKind::FindingForClaim | GraphEdgeKind::FormulaUsesAtom => {
                edge.relation.is_none()
                    && edge.status.is_none()
                    && edge.source_assessment.is_none()
                    && edge.label.is_none()
            }
            GraphEdgeKind::PassageSupportsPremise => {
                edge.relation.is_none()
                    && edge.status.is_none()
                    && edge.source_assessment.is_some()
                    && edge.label.as_ref().is_some_and(|label| {
                        !label.en.trim().is_empty() && !label.he.trim().is_empty()
                    })
            }
            GraphEdgeKind::Inference => {
                edge.relation.is_some()
                    && edge.status.is_some()
                    && edge.source_assessment.is_none()
                    && edge.label.as_ref().is_some_and(|label| {
                        !label.en.trim().is_empty() && !label.he.trim().is_empty()
                    })
            }
        };
    if !metadata_matches {
        return Err(format!(
            "graph edge {:?} has fields that do not match its kind",
            edge.id
        ));
    }
    if edge.canonical_ref.trim().is_empty() {
        return Err(format!(
            "graph edge {:?} has no canonical reference",
            edge.id
        ));
    }
    Ok(())
}

fn is_lower_sha256(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

fn node_visible_text(node: &GraphNode) -> String {
    let mut label = format!(
        "{} | EN: {} | HE: {} | ref: {}",
        node_kind_label(node.kind),
        node.label.en,
        node.label.he,
        node.canonical_ref,
    );
    if let Some(status) = node.finding_status {
        write!(label, " | finding status: {}", status.label())
            .expect("writing to String cannot fail");
    }
    if let Some(first_issue_link_id) = &node.first_issue_link_id {
        write!(label, " | first issue link: {first_issue_link_id}")
            .expect("writing to String cannot fail");
    }
    label
}

fn edge_visible_text(edge: &GraphEdge) -> String {
    let mut label = format!(
        "{} | status: {} | ref: {}",
        edge_kind_label(edge.kind),
        edge.status.map_or("not recorded", FindingStatus::label),
        edge.canonical_ref,
    );
    if let Some(relation) = edge.relation {
        write!(label, " | relation: {}", relation_label(relation))
            .expect("writing to String cannot fail");
    }
    if let Some(assessment) = edge.source_assessment {
        write!(label, " | source assessment: {}", assessment.label())
            .expect("writing to String cannot fail");
    }
    if let Some(reason) = &edge.label {
        write!(label, " | EN: {} | HE: {}", reason.en, reason.he)
            .expect("writing to String cannot fail");
    }
    label
}

fn node_kind_label(kind: GraphNodeKind) -> &'static str {
    match kind {
        GraphNodeKind::Claim => "Claim",
        GraphNodeKind::Finding => "Finding",
        GraphNodeKind::Premise => "Premise",
        GraphNodeKind::Passage => "Passage",
        GraphNodeKind::Atom => "Formula atom",
    }
}

fn edge_kind_label(kind: GraphEdgeKind) -> &'static str {
    match kind {
        GraphEdgeKind::FindingForClaim => "Finding for claim",
        GraphEdgeKind::PassageSupportsPremise => "Passage supports premise",
        GraphEdgeKind::FormulaUsesAtom => "Formula uses atom",
        GraphEdgeKind::Inference => "Inference hyperedge",
    }
}

fn relation_label(relation: RelationKind) -> &'static str {
    match relation {
        RelationKind::Supports => "supports",
        RelationKind::Interprets => "interprets",
        RelationKind::AddsPremise => "adds_premise",
        RelationKind::AppliesException => "applies_exception",
        RelationKind::Outranks => "outranks",
        RelationKind::Challenges => "challenges",
    }
}

/// Keep package text inside Mermaid's quoted labels and edge-label delimiters.
/// Entity references are escaped first so text such as `&quot;` stays literal.
fn escape_package_text(input: &str) -> String {
    let mut escaped = String::with_capacity(input.len());
    for character in input.chars() {
        match character {
            '&' => escaped.push_str("&amp;"),
            '<' => escaped.push_str("&lt;"),
            '>' => escaped.push_str("&gt;"),
            '"' => escaped.push_str("&quot;"),
            '|' => escaped.push_str("&#124;"),
            '\\' => escaped.push_str("&#92;"),
            '#' => escaped.push_str("&#35;"),
            '\n' | '\r' | '\t' => escaped.push(' '),
            character if character.is_control() || is_bidi_format_control(character) => {
                write!(escaped, "[U+{:04X}]", character as u32)
                    .expect("writing to String cannot fail");
            }
            _ => escaped.push(character),
        }
    }
    escaped
}

fn is_bidi_format_control(character: char) -> bool {
    matches!(
        character as u32,
        0x061C | 0x200E | 0x200F | 0x202A..=0x202E | 0x2066..=0x2069
    )
}

#[cfg(test)]
mod tests {
    use super::render_mermaid;
    use crate::{
        FindingStatus, RelationKind, SourceLanguage, SourceMappingAssessment,
        graph::{
            GRAPH_MAX_CANONICAL_REF_BYTES, GRAPH_MAX_EDGE_SOURCE_REFERENCES,
            GRAPH_MAX_LABEL_FIELD_BYTES, GRAPH_MAX_SOURCES_PER_EDGE, GRAPH_MAX_TOTAL_LABEL_BYTES,
            GRAPH_SCHEMA_VERSION, GraphEdge, GraphEdgeKind, GraphLabel, GraphNode, GraphNodeKind,
            GraphPassageRef, GraphProjection,
        },
    };

    fn node(id: &str, kind: GraphNodeKind, en: &str, he: &str) -> GraphNode {
        GraphNode {
            id: id.into(),
            kind,
            label: GraphLabel {
                en: en.into(),
                he: he.into(),
            },
            canonical_ref: format!("claims/claim.json#/{id}"),
            passage: None,
            atom: None,
            finding_status: None,
            first_issue_link_id: None,
        }
    }

    fn edge(id: &str, from: Vec<&str>, to: &str, kind: GraphEdgeKind) -> GraphEdge {
        GraphEdge {
            id: id.into(),
            kind,
            from: from.into_iter().map(str::to_owned).collect(),
            to: to.into(),
            relation: None,
            status: None,
            source_assessment: None,
            label: None,
            canonical_ref: format!("claims/claim.json#/{id}"),
        }
    }

    fn projection(nodes: Vec<GraphNode>, edges: Vec<GraphEdge>) -> GraphProjection {
        let mut projection = GraphProjection {
            schema_version: GRAPH_SCHEMA_VERSION,
            projection_id: "g_test".into(),
            audit_id: "audit_test".into(),
            claim_id: "claim_test".into(),
            finding_id: "finding_test".into(),
            source_package_sha256: "1".repeat(64),
            verifier_report_sha256: "2".repeat(64),
            nodes,
            edges,
            graph_sha256: String::new(),
        };
        projection.graph_sha256 = projection
            .calculate_graph_sha256()
            .expect("test projection serializes");
        projection
    }

    #[test]
    fn multi_premise_inference_is_one_hyperedge_with_all_source_arrows() {
        let mut first = node(
            "premise_a",
            GraphNodeKind::Premise,
            "First premise",
            "הנחה ראשונה",
        );
        first.canonical_ref = "claims/c.json#/premises/a".into();
        let second = node(
            "premise_b",
            GraphNodeKind::Premise,
            "Second premise",
            "הנחה שנייה",
        );
        let target = node("conclusion", GraphNodeKind::Claim, "Conclusion", "מסקנה");
        let mut finding = node("finding", GraphNodeKind::Finding, "Finding", "ממצא");
        finding.finding_status = Some(FindingStatus::Supported);

        let mut inference = edge(
            "inference_0",
            vec!["premise_a", "premise_b"],
            "conclusion",
            GraphEdgeKind::Inference,
        );
        inference.relation = Some(RelationKind::AddsPremise);
        inference.status = Some(FindingStatus::Conditional);
        inference.label = Some(GraphLabel {
            en: "Both premises are needed".into(),
            he: "שתי ההנחות נדרשות".into(),
        });
        let finding_edge = edge(
            "finding_edge",
            vec!["conclusion"],
            "finding",
            GraphEdgeKind::FindingForClaim,
        );
        let graph = projection(
            vec![first, second, target, finding],
            vec![inference, finding_edge],
        );

        let rendered = render_mermaid(&graph).expect("valid projection renders");
        assert!(rendered.contains("h0{\"Inference hyperedge"));
        assert!(rendered.contains("status: conditional"));
        assert!(rendered.contains("n0 --> h0\n"));
        assert!(rendered.contains("n1 --> h0\n"));
        assert!(rendered.contains("h0 --> n2\n"));
        assert!(!rendered.contains("n0 -->|Inference hyperedge"));
        assert!(!rendered.contains("n1 -->|Inference hyperedge"));
        assert_eq!(
            rendered,
            render_mermaid(&graph).expect("repeat is deterministic")
        );
    }

    #[test]
    fn package_text_cannot_break_mermaid_labels_or_add_directives() {
        let payload =
            "claim\"]:::owned\n%% injected comment\n<img src=x onerror=1> &quot; | h0 --\n\u{202e}";
        let mut claim = node("claim_id", GraphNodeKind::Claim, payload, "טקסט בטוח");
        claim.canonical_ref = payload.into();
        let mut finding = node("finding_id", GraphNodeKind::Finding, "finding", "ממצא");
        finding.finding_status = Some(FindingStatus::Supported);
        finding.first_issue_link_id = Some(payload.into());
        let mut premise = node("premise_id", GraphNodeKind::Premise, "premise", "הנחה");
        premise.canonical_ref = payload.into();
        let mut passage = node("passage_id", GraphNodeKind::Passage, payload, "קטע מקור");
        passage.canonical_ref = payload.into();
        passage.passage = Some(GraphPassageRef {
            claim_id: "claim_test".into(),
            premise_id: "premise_id".into(),
            source_id: "source_id".into(),
            locator: "1:1".into(),
            language: SourceLanguage::Hebrew,
            excerpt_sha256: "a".repeat(64),
        });
        let mut finding_edge = edge(
            "edge_id",
            vec!["claim_id"],
            "finding_id",
            GraphEdgeKind::FindingForClaim,
        );
        finding_edge.canonical_ref = payload.into();
        let mut passage_edge = edge(
            "passage_edge",
            vec!["passage_id"],
            "premise_id",
            GraphEdgeKind::PassageSupportsPremise,
        );
        passage_edge.source_assessment = Some(SourceMappingAssessment::Ambiguous);
        passage_edge.label = Some(GraphLabel {
            en: payload.into(),
            he: "סיבה".into(),
        });
        let mut inference = edge(
            "inference_edge",
            vec!["premise_id"],
            "claim_id",
            GraphEdgeKind::Inference,
        );
        inference.relation = Some(RelationKind::Supports);
        inference.status = Some(FindingStatus::Supported);
        inference.label = Some(GraphLabel {
            en: "Reason".into(),
            he: "נימוק".into(),
        });

        let graph = projection(
            vec![claim, finding, premise, passage],
            vec![finding_edge, passage_edge, inference],
        );
        let rendered = render_mermaid(&graph).expect("valid projection renders");

        assert!(rendered.contains("finding status: supported"));
        assert!(rendered.contains("&quot;"));
        assert!(rendered.contains("&lt;img src=x onerror=1&gt;"));
        assert!(rendered.contains("&amp;quot;"));
        assert!(rendered.contains("&#124;"));
        assert!(rendered.contains("[U+202E]"));
        assert!(!rendered.contains("<img"));
        assert!(!rendered.lines().any(|line| line.starts_with("%% injected")));
        assert!(!rendered.lines().any(|line| line.starts_with("owned")));
    }

    #[test]
    fn renderer_rejects_missing_references_and_tampered_hashes() {
        let mut graph = projection(
            vec![node("claim", GraphNodeKind::Claim, "Claim", "טענה")],
            vec![edge(
                "bad_edge",
                vec!["missing"],
                "claim",
                GraphEdgeKind::Inference,
            )],
        );
        let error = render_mermaid(&graph).expect_err("missing endpoint must fail closed");
        assert!(error.contains("missing source node"));

        graph.edges.clear();
        graph.graph_sha256 = graph.calculate_graph_sha256().unwrap();
        graph.nodes[0].label.en.push_str(" changed");
        let error = render_mermaid(&graph).expect_err("tampered projection must fail closed");
        assert!(error.contains("SHA-256"));
    }

    #[test]
    fn renderer_rejects_duplicate_inference_sources_and_self_loops() {
        let premise = node("premise", GraphNodeKind::Premise, "Premise", "הנחה");
        let claim = node("claim", GraphNodeKind::Claim, "Claim", "טענה");
        let mut finding = node("finding", GraphNodeKind::Finding, "Finding", "ממצא");
        finding.finding_status = Some(FindingStatus::Supported);

        let mut duplicate = edge(
            "duplicate",
            vec!["premise", "premise"],
            "claim",
            GraphEdgeKind::Inference,
        );
        duplicate.relation = Some(RelationKind::Supports);
        duplicate.status = Some(FindingStatus::Supported);
        duplicate.label = Some(GraphLabel {
            en: "Reason".into(),
            he: "נימוק".into(),
        });
        let finding_edge = edge(
            "finding_edge",
            vec!["claim"],
            "finding",
            GraphEdgeKind::FindingForClaim,
        );
        let graph = projection(
            vec![premise.clone(), claim.clone(), finding.clone()],
            vec![duplicate, finding_edge.clone()],
        );
        let error = render_mermaid(&graph).expect_err("duplicate source must fail closed");
        assert!(error.contains("repeats source"));

        let mut loop_edge = edge("loop", vec!["claim"], "claim", GraphEdgeKind::Inference);
        loop_edge.relation = Some(RelationKind::Supports);
        loop_edge.status = Some(FindingStatus::Supported);
        loop_edge.label = Some(GraphLabel {
            en: "Reason".into(),
            he: "נימוק".into(),
        });
        let graph = projection(vec![premise, claim, finding], vec![loop_edge, finding_edge]);
        let error = render_mermaid(&graph).expect_err("self-loop must fail closed");
        assert!(error.contains("targets one of its source nodes"));
    }

    #[test]
    fn renderer_rejects_edge_kind_and_endpoint_kind_mismatches() {
        let claim = node("claim", GraphNodeKind::Claim, "Claim", "טענה");
        let mut finding = node("finding", GraphNodeKind::Finding, "Finding", "ממצא");
        finding.finding_status = Some(FindingStatus::Supported);
        let graph = projection(
            vec![claim, finding],
            vec![edge(
                "mismatch",
                vec!["finding"],
                "claim",
                GraphEdgeKind::FindingForClaim,
            )],
        );

        let error = render_mermaid(&graph).expect_err("mismatched edge shape must fail closed");
        assert!(error.contains("endpoint kinds that do not match"));
    }

    #[test]
    fn renderer_rejects_node_and_edge_metadata_mismatches() {
        let mut claim = node("claim", GraphNodeKind::Claim, "Claim", "טענה");
        claim.finding_status = Some(FindingStatus::Supported);
        let graph = projection(vec![claim], vec![]);
        let error = render_mermaid(&graph).expect_err("claim cannot carry finding status");
        assert!(error.contains("fields that do not match its kind"));

        let premise = node("premise", GraphNodeKind::Premise, "Premise", "הנחה");
        let target = node("claim", GraphNodeKind::Claim, "Claim", "טענה");
        let mut inference = edge(
            "inference",
            vec!["premise"],
            "claim",
            GraphEdgeKind::Inference,
        );
        inference.relation = Some(RelationKind::Supports);
        inference.status = Some(FindingStatus::Supported);
        let graph = projection(vec![premise, target], vec![inference]);
        let error = render_mermaid(&graph).expect_err("inference needs a bilingual reason");
        assert!(error.contains("fields that do not match its kind"));
    }

    #[test]
    fn renderer_rejects_missing_claim_finding_relationships() {
        let claim = node("claim", GraphNodeKind::Claim, "Claim", "טענה");
        let mut finding = node("finding", GraphNodeKind::Finding, "Finding", "ממצא");
        finding.finding_status = Some(FindingStatus::Supported);
        let graph = projection(vec![claim, finding], vec![]);

        let error = render_mermaid(&graph).expect_err("required claim/finding and inference edges");
        assert!(error.contains("one finding edge and at least one inference edge"));
    }

    #[test]
    fn renderer_rejects_oversized_labels_before_hashing() {
        let too_long = "x".repeat(GRAPH_MAX_LABEL_FIELD_BYTES + 1);
        let graph = projection(
            vec![node("claim", GraphNodeKind::Claim, &too_long, "טענה")],
            Vec::new(),
        );
        let error = render_mermaid(&graph).expect_err("oversized label must fail closed");
        assert!(error.contains("label limit"));
    }

    #[test]
    fn renderer_rejects_oversized_canonical_references_before_hashing() {
        let mut claim = node("claim", GraphNodeKind::Claim, "Claim", "טענה");
        claim.canonical_ref = "x".repeat(GRAPH_MAX_CANONICAL_REF_BYTES + 1);
        let graph = projection(vec![claim], Vec::new());
        let error = render_mermaid(&graph).expect_err("oversized references must fail closed");
        assert!(error.contains("canonical reference"));
    }

    #[test]
    fn renderer_bounds_each_edge_and_total_edge_references() {
        let too_many_sources = (0..=GRAPH_MAX_SOURCES_PER_EDGE)
            .map(|index| format!("premise-{index}"))
            .collect::<Vec<_>>();
        let edge = GraphEdge {
            id: "edge-too-wide".into(),
            kind: GraphEdgeKind::Inference,
            from: too_many_sources,
            to: "claim".into(),
            relation: Some(RelationKind::Supports),
            status: Some(FindingStatus::Supported),
            source_assessment: None,
            label: Some(GraphLabel {
                en: "Reason".into(),
                he: "נימוק".into(),
            }),
            canonical_ref: "claims/claim.json#/argument_chain/0".into(),
        };
        let graph = projection(Vec::new(), vec![edge]);
        let error = render_mermaid(&graph).expect_err("oversized inference must fail closed");
        assert!(error.contains("source references"));

        let wide_sources = (0..GRAPH_MAX_SOURCES_PER_EDGE)
            .map(|index| format!("premise-{index}"))
            .collect::<Vec<_>>();
        let edges = (0..=GRAPH_MAX_EDGE_SOURCE_REFERENCES / GRAPH_MAX_SOURCES_PER_EDGE)
            .map(|index| GraphEdge {
                id: format!("edge-{index}"),
                kind: GraphEdgeKind::Inference,
                from: wide_sources.clone(),
                to: "claim".into(),
                relation: Some(RelationKind::Supports),
                status: Some(FindingStatus::Supported),
                source_assessment: None,
                label: Some(GraphLabel {
                    en: "Reason".into(),
                    he: "נימוק".into(),
                }),
                canonical_ref: format!("claims/claim.json#/argument_chain/{index}"),
            })
            .collect::<Vec<_>>();
        let graph = projection(Vec::new(), edges);
        let error = render_mermaid(&graph).expect_err("excess total references must fail closed");
        assert!(error.contains("edge source references"));
    }

    #[test]
    fn renderer_bounds_the_total_label_budget() {
        let text = "x".repeat(GRAPH_MAX_LABEL_FIELD_BYTES);
        let nodes = (0..=GRAPH_MAX_TOTAL_LABEL_BYTES / (2 * GRAPH_MAX_LABEL_FIELD_BYTES))
            .map(|index| {
                node(
                    &format!("premise-{index}"),
                    GraphNodeKind::Premise,
                    &text,
                    &text,
                )
            })
            .collect();
        let graph = projection(nodes, Vec::new());
        let error = render_mermaid(&graph).expect_err("excess total labels must fail closed");
        assert!(error.contains("total label limit"));
    }
}
