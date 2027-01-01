use std::{
    fs,
    io::Write,
    path::{Path, PathBuf},
    process::ExitCode,
};

use clap::{Parser, Subcommand};
use halacha_source_discovery::{configured_responses_complete, discover, parse_config};
use halacha_verifier::graph::{GRAPH_MAX_ARTIFACT_BYTES, GRAPH_MAX_BATCH_ARTIFACT_BYTES};
use halacha_verifier::{
    ClaimRecord, FindingStatus, VerificationReport, graph_render::render_mermaid,
    package_directory, read_package_root, validate_package, validate_relative_path,
    verified_graph_for_path, verified_graphs_for_path, verify_path,
};

mod rattle_receipt;

#[derive(Debug, Parser)]
#[command(
    name = "halacha-verifier",
    version,
    about = "Replay formal checks and inspect provenance for published halakhic audits"
)]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Debug, Subcommand)]
enum Command {
    /// Check the pinned local Lean, Lake, cvc5 and Bubblewrap toolchain.
    Doctor {
        #[arg(long)]
        json: bool,
    },
    /// Replay Lean proofs, formula-derived cvc5 checks and any attached MM0 reference-checker checks in a ZIP or directory.
    Verify {
        package: PathBuf,
        #[arg(long)]
        json: bool,
    },
    /// Explain a claim's ordered source and inference chain in plain language.
    Explain { package: PathBuf, claim_id: String },
    /// Export one claim's deterministic JSON and Mermaid graph after full ZIP verification.
    GraphExport {
        package: PathBuf,
        claim_id: String,
        /// New directory for graph.json and graph.mmd; existing paths are rejected.
        #[arg(long, value_name = "DIR")]
        output_dir: PathBuf,
    },
    /// Export every claim graph from one package verification into a new directory.
    GraphExportAll {
        package: PathBuf,
        /// New directory containing one claim-ID directory per graph.
        #[arg(long, value_name = "DIR")]
        output_dir: PathBuf,
    },
    /// Create a deterministic ZIP and release it only after every check passes.
    Package {
        directory: PathBuf,
        #[arg(short, long)]
        output: PathBuf,
        #[arg(long)]
        json: bool,
    },
    /// Discover metadata for new serious publications from the curated source list.
    Discover {
        #[arg(long, default_value = "config/sources.toml")]
        config: PathBuf,
        #[arg(long)]
        output: Option<PathBuf>,
    },
    /// Create a detached, research-only receipt for the exact synthetic Monday-to-Tuesday edge.
    RattleCheck {
        package: PathBuf,
        #[arg(short, long)]
        output: PathBuf,
    },
    /// Check a detached Rattle receipt's structure, exact ZIP digest, and synthetic claim edge.
    RattleReceiptAudit { package: PathBuf, receipt: PathBuf },
}

fn main() -> ExitCode {
    match run(Cli::parse()) {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("error: {error}");
            ExitCode::from(1)
        }
    }
}

fn run(cli: Cli) -> Result<(), Box<dyn std::error::Error>> {
    match cli.command {
        Command::Doctor { json } => doctor(json),
        Command::Verify { package, json } => {
            let report = verify_path(&package)?;
            print_report(&report, json)?;
            Ok(())
        }
        Command::Explain { package, claim_id } => explain(&package, &claim_id),
        Command::GraphExport {
            package,
            claim_id,
            output_dir,
        } => export_claim_graph(&package, &claim_id, &output_dir),
        Command::GraphExportAll {
            package,
            output_dir,
        } => export_all_claim_graphs(&package, &output_dir),
        Command::Package {
            directory,
            output,
            json,
        } => package_and_verify(&directory, &output, json),
        Command::Discover { config, output } => discover_sources(&config, output.as_deref()),
        Command::RattleCheck { package, output } => {
            rattle_receipt::create_receipt(&package, &output)?;
            println!("Detached Rattle research receipt: {}", output.display());
            println!("Authority: non-authoritative research only");
            println!(
                "Boundary: this receipt does not validate source readings, translations, attribution, or halakhic truth."
            );
            Ok(())
        }
        Command::RattleReceiptAudit { package, receipt } => {
            let package_sha256 = rattle_receipt::audit_receipt(&package, &receipt)?;
            println!("Receipt structural consistency: PASS");
            println!("Package SHA-256: {package_sha256}");
            println!("Execution authentication: NOT ESTABLISHED");
            println!(
                "Reason: stdout, stderr, and verdict bytes are not retained; receipt has no signature."
            );
            println!("Signature: NONE");
            println!("Halachic authority: NONE");
            Ok(())
        }
    }
}

fn export_claim_graph(
    package: &Path,
    claim_id: &str,
    output_dir: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    ensure_new_graph_output_path(output_dir)?;
    let projection = verified_graph_for_path(package, claim_id)?;
    let mermaid = render_mermaid(&projection)
        .map_err(|error| std::io::Error::new(std::io::ErrorKind::InvalidData, error.to_string()))?;
    let graph_json = serde_json::to_vec_pretty(&projection)?;
    write_graph_bundle(output_dir, &graph_json, mermaid.as_bytes())?;

    println!("Graph export: {}", output_dir.display());
    println!("Package SHA-256: {}", projection.source_package_sha256);
    println!(
        "Verifier report SHA-256: {}",
        projection.verifier_report_sha256
    );
    println!("Graph SHA-256: {}", projection.graph_sha256);
    println!("Authority: derived evidence view; no halakhic ruling is produced");
    Ok(())
}

fn export_all_claim_graphs(
    package: &Path,
    output_dir: &Path,
) -> Result<(), Box<dyn std::error::Error>> {
    ensure_new_graph_output_path(output_dir)?;
    let parent = output_dir
        .parent()
        .filter(|parent| !parent.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    let projections = verified_graphs_for_path(package)?;
    fs::create_dir_all(parent)?;

    let nonce = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)?
        .as_nanos();
    let staging_dir = parent.join(format!(".hsa-graph-batch-{}-{nonce}", std::process::id()));
    fs::create_dir(&staging_dir)?;
    let write_result = (|| -> Result<(), Box<dyn std::error::Error>> {
        let mut batch_artifact_bytes = 0usize;
        for projection in &projections {
            let claim_dir = staging_dir.join(validate_relative_path(&projection.claim_id)?);
            let mermaid = render_mermaid(projection).map_err(|error| {
                std::io::Error::new(std::io::ErrorKind::InvalidData, error.to_string())
            })?;
            let graph_json = serde_json::to_vec_pretty(projection)?;
            let claim_artifact_bytes = graph_json.len().saturating_add(mermaid.len());
            batch_artifact_bytes = batch_artifact_bytes.saturating_add(claim_artifact_bytes);
            if batch_artifact_bytes > GRAPH_MAX_BATCH_ARTIFACT_BYTES {
                return Err(std::io::Error::new(
                    std::io::ErrorKind::InvalidData,
                    format!(
                        "graph export batch exceeds the {GRAPH_MAX_BATCH_ARTIFACT_BYTES}-byte artifact limit"
                    ),
                )
                .into());
            }
            write_graph_bundle(&claim_dir, &graph_json, mermaid.as_bytes())?;
        }
        ensure_new_graph_output_path(output_dir)?;
        fs::rename(&staging_dir, output_dir)?;
        Ok(())
    })();
    if write_result.is_err() {
        let _ = fs::remove_dir_all(&staging_dir);
    }
    write_result?;
    println!(
        "Graph exports: {} claim(s) in {}",
        projections.len(),
        output_dir.display()
    );
    if let Some(projection) = projections.first() {
        println!("Package SHA-256: {}", projection.source_package_sha256);
        println!(
            "Verifier report SHA-256: {}",
            projection.verifier_report_sha256
        );
    }
    println!("Authority: derived evidence views; no halakhic ruling is produced");
    Ok(())
}

fn ensure_new_graph_output_path(output_dir: &Path) -> std::io::Result<()> {
    if output_dir.as_os_str().is_empty() {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidInput,
            "graph output directory must not be empty",
        ));
    }
    match fs::symlink_metadata(output_dir) {
        Ok(_) => Err(std::io::Error::new(
            std::io::ErrorKind::AlreadyExists,
            format!(
                "refusing to overwrite existing path {}",
                output_dir.display()
            ),
        )),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error),
    }
}

fn write_graph_bundle(output_dir: &Path, graph_json: &[u8], mermaid: &[u8]) -> std::io::Result<()> {
    if graph_json.len() > GRAPH_MAX_ARTIFACT_BYTES || mermaid.len() > GRAPH_MAX_ARTIFACT_BYTES {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidData,
            format!(
                "graph JSON and Mermaid artifacts must each be at most {GRAPH_MAX_ARTIFACT_BYTES} bytes"
            ),
        ));
    }
    let parent = output_dir
        .parent()
        .filter(|parent| !parent.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    fs::create_dir_all(parent)?;
    fs::create_dir(output_dir)?;

    let write_result = (|| -> std::io::Result<()> {
        for (name, bytes) in [("graph.json", graph_json), ("graph.mmd", mermaid)] {
            let path = output_dir.join(name);
            let mut file = fs::OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(path)?;
            file.write_all(bytes)?;
            file.sync_all()?;
        }
        Ok(())
    })();
    if let Err(error) = write_result {
        // Remove only files created by this operation. If another process has
        // added anything to the new directory, leave it in place.
        let _ = fs::remove_file(output_dir.join("graph.json"));
        let _ = fs::remove_file(output_dir.join("graph.mmd"));
        let _ = fs::remove_dir(output_dir);
        return Err(error);
    }
    Ok(())
}

fn print_report(report: &VerificationReport, json: bool) -> Result<(), Box<dyn std::error::Error>> {
    if json {
        println!("{}", serde_json::to_string_pretty(report)?);
        return Ok(());
    }
    println!("Audit: {}", report.audit_id);
    println!("SHA-256: {}", report.audit_sha256);
    println!("Claims: {}", report.claims_checked);
    println!(
        "Formula atoms with a structured definition: {}",
        report.atom_formalizations_checked
    );
    println!(
        "Source mapping records structurally checked: {}",
        report.source_mappings_checked
    );
    println!(
        "Formal argument links replayed by Lean: {}",
        report.lean_checks
    );
    println!("cvc5 runs: {}", report.solver_checks);
    println!("MM0 reference-checker checks: {}", report.mm0_checks);
    println!("Files hashed: {}", report.files_checked);
    println!("Sandboxed: {}", report.sandboxed);
    println!(
        "Boundary: replay does not prove that a source reading, translation, attribution, or formula meaning is correct."
    );
    for finding in &report.findings {
        println!("{}: {}", finding.id, finding.status.label());
    }
    Ok(())
}

fn package_and_verify(
    directory: &Path,
    output: &Path,
    json: bool,
) -> Result<(), Box<dyn std::error::Error>> {
    if output.exists() {
        return Err(format!("refusing to overwrite existing file {}", output.display()).into());
    }
    let digest = package_directory(directory, output)?;
    match verify_path(output) {
        Ok(report) => {
            if report.audit_sha256 != digest {
                let _ = fs::remove_file(output);
                return Err("packed archive digest changed before verification".into());
            }
            if json {
                println!("{}", serde_json::to_string_pretty(&report)?);
            } else {
                println!("Verified package: {}", output.display());
                println!("SHA-256: {digest}");
                print_report(&report, false)?;
            }
            Ok(())
        }
        Err(error) => {
            let _ = fs::remove_file(output);
            Err(format!("package was not released because verification failed: {error}").into())
        }
    }
}

fn doctor(json: bool) -> Result<(), Box<dyn std::error::Error>> {
    let versions = serde_json::json!({
        "lean": halacha_verifier::doctor_version("lean", "--version")?,
        "lake": halacha_verifier::doctor_version("lake", "--version")?,
        "cvc5": halacha_verifier::doctor_solver_version()?,
        "bubblewrap": halacha_verifier::doctor_version("bwrap", "--version")?,
    });
    let lean = versions["lean"].as_str().unwrap_or_default();
    let lake = versions["lake"].as_str().unwrap_or_default();
    let cvc5 = versions["cvc5"].as_str().unwrap_or_default();
    if !lean.contains("version 4.37.1")
        || !lake.contains("Lake version 5.0.0")
        || !cvc5.starts_with("cvc5 1.5.0")
    {
        return Err(
            format!("checker versions do not match the pinned toolchain: {versions}").into(),
        );
    }
    if json {
        println!("{}", serde_json::to_string_pretty(&versions)?);
    } else {
        println!("Toolchain ready");
        for (name, version) in versions.as_object().into_iter().flatten() {
            println!("{name}: {version}");
        }
    }
    Ok(())
}

fn discover_sources(
    config_path: &Path,
    output: Option<&Path>,
) -> Result<(), Box<dyn std::error::Error>> {
    let contents = fs::read_to_string(config_path)?;
    let config = parse_config(&contents)?;
    let report = discover(&config)?;
    let serialized = serde_json::to_vec_pretty(&report)?;
    if let Some(path) = output {
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent)?;
        }
        fs::write(path, &serialized)?;
    } else {
        println!("{}", String::from_utf8(serialized)?);
    }
    if !configured_responses_complete(&report) {
        return Err("one or more configured endpoint responses were inaccessible, truncated, or had skipped entries; treat the scan as incomplete".into());
    }
    Ok(())
}

fn explain(package: &Path, claim_id: &str) -> Result<(), Box<dyn std::error::Error>> {
    let (root, _staging, _archive_sha256) = read_package_root(package)?;
    let (audit, claims, _, _) = validate_package(&root)?;
    let claim = claims
        .iter()
        .find(|claim| claim.id == claim_id || claim.finding_id == claim_id)
        .ok_or_else(|| format!("no claim named {claim_id}"))?;
    let finding = audit
        .findings
        .iter()
        .find(|finding| finding.id == claim.finding_id)
        .ok_or_else(|| format!("no finding named {}", claim.finding_id))?;
    explain_claim(
        claim,
        finding.status,
        finding.first_issue_link_id.as_deref(),
        &audit.sources,
    );
    Ok(())
}

fn explain_claim(
    claim: &ClaimRecord,
    status: FindingStatus,
    first_issue: Option<&str>,
    sources: &[halacha_verifier::Citation],
) {
    println!("{}", claim.proposition.en);
    println!("Result: {}", status.label());
    println!();
    println!("Starting claims:");
    for premise in &claim.premises {
        println!(
            "- {} [{}; {:?}; sources: {}]",
            premise.statement.en,
            premise.id,
            premise.layer,
            premise.source_ids.join(", ")
        );
        for mapping in &premise.source_mappings {
            let title = sources
                .iter()
                .find(|source| source.id == mapping.source_id)
                .map(|source| source.title.as_str())
                .unwrap_or("unknown source");
            println!(
                "  - Source mapping [{}]: {} · {} · {}",
                mapping.assessment.label(),
                title,
                mapping.locator,
                mapping.quoted_text
            );
            println!("    EN: {}", mapping.rationale.en);
            println!("    HE: {}", mapping.rationale.he);
        }
    }
    println!();
    println!("Argument chain:");
    for link in &claim.argument_chain {
        let marker = if Some(link.id.as_str()) == first_issue {
            "  <-- first issue"
        } else {
            ""
        };
        println!(
            "- {} -> {}: {} ({}){}",
            link.from.join(", "),
            link.to,
            link.reason.en,
            link.status.label(),
            marker
        );
    }
}

#[cfg(test)]
mod graph_export_tests {
    use super::write_graph_bundle;
    use std::fs;

    #[test]
    fn graph_export_writes_both_files_and_refuses_to_overwrite() {
        let parent = tempfile::tempdir().expect("temporary graph export parent");
        let output = parent.path().join("nested/claim-graph");

        write_graph_bundle(&output, b"{\"graph\":true}", b"flowchart TD\n")
            .expect("write a new graph bundle");
        assert_eq!(
            fs::read(output.join("graph.json")).unwrap(),
            b"{\"graph\":true}"
        );
        assert_eq!(
            fs::read(output.join("graph.mmd")).unwrap(),
            b"flowchart TD\n"
        );

        let error = write_graph_bundle(&output, b"replacement", b"replacement")
            .expect_err("existing graph output must not be overwritten");
        assert_eq!(error.kind(), std::io::ErrorKind::AlreadyExists);
        assert_eq!(
            fs::read(output.join("graph.json")).unwrap(),
            b"{\"graph\":true}"
        );
    }
}
