use std::fs;
use std::path::PathBuf;

use clap::{Parser, Subcommand};
use halacha_source_discovery::{configured_responses_complete, discover, parse_config};

#[derive(Debug, Parser)]
#[command(
    name = "halacha-source-discovery",
    version,
    about = "Discover metadata for recent serious halakhic publications"
)]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Debug, Subcommand)]
enum Command {
    /// Scan the manually curated public RSS, Atom, and issue-index sources.
    Discover {
        /// TOML publication source list.
        #[arg(long, default_value = "config/sources.toml")]
        config: PathBuf,
        /// Emit a stable JSON report for another agent or workflow.
        #[arg(long)]
        json: bool,
        /// Write the report to this file instead of standard output.
        #[arg(long)]
        output: Option<PathBuf>,
    },
}

fn main() {
    let cli = Cli::parse();
    let result = match cli.command {
        Command::Discover {
            config,
            json,
            output,
        } => run_discovery(&config, json, output),
    };
    if let Err((message, code)) = result {
        eprintln!("{message}");
        std::process::exit(code);
    }
}

fn run_discovery(
    config_path: &PathBuf,
    json: bool,
    output_path: Option<PathBuf>,
) -> Result<(), (String, i32)> {
    let config_text = fs::read_to_string(config_path).map_err(|error| {
        (
            format!(
                "could not read source configuration {}: {error}",
                config_path.display()
            ),
            2,
        )
    })?;
    let config = parse_config(&config_text).map_err(|error| (error, 2))?;
    let report = discover(&config).map_err(|error| (error, 2))?;
    let responses_complete = configured_responses_complete(&report);

    if json || output_path.is_some() {
        let serialized = serde_json::to_string_pretty(&report)
            .map_err(|_| ("could not serialize discovery results".into(), 2))?;
        if let Some(path) = output_path {
            fs::write(path, serialized)
                .map_err(|_| ("could not write the discovery report".into(), 2))?;
        } else {
            println!("{serialized}");
        }
    } else {
        println!(
            "Discovered {} publication candidates",
            report.candidate_count
        );
        println!("Coverage scope: {}", report.coverage_scope);
        for source in &report.sources {
            match &source.status {
                halacha_source_discovery::SourceStatus::Complete => println!(
                    "{} response parsed with {} candidates",
                    source.source_id, source.candidates_emitted
                ),
                halacha_source_discovery::SourceStatus::Empty => {
                    println!("{} responded but contained no entries", source.source_id)
                }
                halacha_source_discovery::SourceStatus::ManualReviewRequired { reason } => {
                    println!(
                        "{} is manual-review only; no automated request was made ({reason})",
                        source.source_id
                    )
                }
                halacha_source_discovery::SourceStatus::HttpError { status_code } => println!(
                    "{} failed with HTTP status {}",
                    source.source_id, status_code
                ),
                halacha_source_discovery::SourceStatus::NetworkError { .. }
                | halacha_source_discovery::SourceStatus::ParseError { .. } => {
                    println!(
                        "{} response could not be parsed completely",
                        source.source_id
                    )
                }
            }
            if let Some(warning) = &source.warning {
                println!("  note: {warning}");
            }
        }
    }

    if responses_complete {
        Ok(())
    } else {
        Err((
            "no candidates were returned, or one or more automatically fetched endpoint responses were inaccessible, truncated, or had skipped entries; manual-review sources still require a person to check them"
                .into(),
            1,
        ))
    }
}
