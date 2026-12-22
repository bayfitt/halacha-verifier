use std::{
    fs,
    path::{Path, PathBuf},
    process::ExitCode,
};

use clap::{Parser, Subcommand};
use halacha_source_discovery::{configured_responses_complete, discover, parse_config};
use halacha_verifier::{
    ClaimRecord, FindingStatus, VerificationReport, package_directory, read_package_root,
    validate_package, verify_path,
};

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
        Command::Package {
            directory,
            output,
            json,
        } => package_and_verify(&directory, &output, json),
        Command::Discover { config, output } => discover_sources(&config, output.as_deref()),
    }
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
