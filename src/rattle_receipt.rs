//! Detached, research-only receipt for the one synthetic Rattle edge.
//!
//! This module deliberately does not participate in `verify` or `package`.
//! It accepts only a ZIP which the existing v6 package validator accepts, and
//! it never passes package-provided source files to the Rattle compiler.

use std::{
    env,
    ffi::OsStr,
    fs,
    io::{Read, Write},
    path::{Path, PathBuf},
    process::{Child, Command, ExitStatus, Stdio},
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

use halacha_verifier::{
    ArgumentLink, AuditRecord, ClaimRecord, FindingStatus, Formula, RelationKind,
    read_package_root, sha256, validate_package,
};
use serde::{Deserialize, Serialize};
use thiserror::Error;
use walkdir::WalkDir;

const AUDIT_ID: &str = "synthetic-library-tuesday";
const CLAIM_ID: &str = "library-opens-both-days";
const FINDING_ID: &str = "monday-does-not-entail-tuesday";
const LINK_ID: &str = "later-writer-adds-tuesday";
const INPUT_NODE_ID: &str = "earlier-rule-monday";
const TARGET_NODE_ID: &str = "later-premise-tuesday";
const EXPECTED_LOGIC_ROOT_COUNT: usize = 42;
const EXPECTED_LOGIC_ROOT_NAMES: [&str; EXPECTED_LOGIC_ROOT_COUNT] = [
    "std",
    "native",
    "collections",
    "seplogic",
    "RattleIntegers",
    "RattleTrees",
    "RattleIeee",
    "RattleLanguage",
    "RattleTypeCheck",
    "RattleMemory",
    "RattleDenotation",
    "RattleMachine",
    "RattleGuarantees",
    "RattleLinuxInputs",
    "RattleAssembly",
    "RattleRoutines",
    "RattleCallTable",
    "RattleLinux",
    "RattleAssertions",
    "RattleTriples",
    "RattleOwnership",
    "RattleSpecs",
    "RattleLinuxSignatures",
    "RattleDescriptions",
    "RattleGenerated",
    "RattleSep",
    "RattleTypes",
    "RattleContracts",
    "RattleStatements",
    "RattleCoroutines",
    "RattleTyping",
    "RattleFutures",
    "RattleGlue",
    "reals",
    "RattleFloats",
    "RattleForeign",
    "RattleSwapping",
    "text",
    "RattleChecker",
    "RattleLinuxDescriptors",
    "RattleReordering",
    "RattleLinuxHost",
];
const RATTLE_WORKSPACE_SYMLINK_ROOT_NAMES: [&str; 6] =
    ["std", "native", "collections", "seplogic", "reals", "text"];
const EXPECTED_EDGE_BINDING_SHA256: &str =
    "d12a14d9f7bfa57cc6709acf9524920a97c9cb3878676e8b6743a3015ee5b2e3";

// This byte pin is from the inspected local Rattle executable. The receipt
// identifies these exact bytes; it is not a signed or reproducible-build
// attestation for the upstream source.
const EXPECTED_RATTLE_BINARY_SHA256: &str =
    "1bb0df99196b8097108c8aef5fb6a3d83ae45270cb336a9be9ff5105d8d2e1f7";
// These system-tool pins were reviewed on the Debian host used for the
// detached receipt lane. They intentionally fail closed on hosts with other
// package builds; refresh them only after reviewing the replacement binaries.
const PINNED_BWRAP_PATH: &str = "/usr/bin/bwrap";
const EXPECTED_BWRAP_BINARY_SHA256: &str =
    "573236e5328ac2ebb08f59ae3a9805b4f8d12bdef14be8af4450d5463294985f";
const PINNED_GIT_PATH: &str = "/usr/bin/git";
const EXPECTED_GIT_BINARY_SHA256: &str =
    "356db14e102d68a1a37d8a1ac577dfd678d45d46e92f468bef8b7154e7bfdc60";
const EXPECTED_RATTLE_SOURCE_SHA256: &str =
    "f1a5d83ebcb94e8769f5544c777a627b71262dd942d973d9050084fe43c6a40c";
const EXPECTED_ANTT_PROOF_SHA256: &str =
    "6fe899b13bd4be3082d8b4993a50e3540209de69e4124163ca02b0799254f6d7";
const EXPECTED_PROOF_THEOREM_NAME: &str = "synthetic_contract_and_model_witnesses";
const EXPECTED_PROOF_THEOREM_STATEMENT: &str =
    "ContractAndModelWitnesses {𝓁} (atom zero factual ∷ []) (atom (suc zero) factual)";
const EXPECTED_PROOF_CONTRACT_NEEDS_MODULE: &str = "Rattle.gap.crate.needs";
const EXPECTED_PROOF_CONTRACT_NEEDS_TYPES: [&str; 2] = ["monday_only-needs", "both_days-needs"];
const EXPECTED_PROOF_CONTRACT_GOAL_NAMES: [&str; 4] = [
    "monday_only-returns-clause-premise_atom_0_factual-goal",
    "monday_only-returns-clause-target_atom_1_factual_false-goal",
    "both_days-returns-clause-premise_atom_0_factual-goal",
    "both_days-returns-clause-target_atom_1_factual_true-goal",
];
const RECEIPT_LIMITATIONS: [&str; 3] = [
    "This receipt records a synthetic, explicitly human-mapped encoding from the Monday-to-Tuesday claim edge to pinned Rattle and AnTT source; it contains no independent human-review record and does not validate source readings, translations, attribution, or halakhic truth. The theorem carries generated proof records for both contract witnesses together with a separate local model witness; it does not relate the model valuations to the Rattle function outputs with a typed equality.",
    "Rattle is not approved as a production-authoritative verifier. The receipt is detached from HSA v6 packages and is not a signature.",
    "Each tracked Rattle stage records checksums for its source files, options, and dependency interfaces, and later stages check those records. This detached receipt remains unsigned and is not a reproducible-build attestation for the local Rattle executable.",
];
// Exact reviewed `formal/rattle/verify.sh` bytes. Any runner change needs a
// separate adapter review and an explicit pin update before a receipt can pass.
const EXPECTED_RUNNER_SHA256: &str =
    "bfc7e7e6d15ee17ec911601e86c6915bc6d85c9bf3152013811bf494434c0ca9";
// ELF BuildID reported for the pinned executable in the OpenRattle CI artifact.
const RATTLE_BUILD_ID: &str = "bb0ef37d9b7ee63fb39706b7deb121775bd13a13";
const REVIEWED_RATTLE_SOURCE_COMMIT: &str = "f9cd6f89d1423695806cc7320c71807d98fb471c";
const REVIEWED_COMPILER_SOURCE_COMMIT: &str = "6c8b12cadce3a7832ff24d2c8fde96c3cba342ab";
const BOOTSTRAP_COMPILER_CACHE_KEY: &str =
    "compiler-Linux-d09ff40a4d610141e4b274219423dd2e7d169ad4fec5eb01447ea1bd13539956";
const TOOLCHAIN_IDENTITY_BASIS: &str = "exact executable SHA-256 pin and public workflow metadata; not a signed source-build attestation";
const RUN_TIMEOUT: Duration = Duration::from_secs(20 * 60);

#[derive(Debug, Error)]
pub enum ReceiptError {
    #[error("Rattle receipt rejected: {0}")]
    Rejected(String),
    #[error("Rattle receipt I/O error at {path}: {source}")]
    Io {
        path: PathBuf,
        #[source]
        source: std::io::Error,
    },
    #[error("Rattle receipt JSON processing failed: {0}")]
    Json(#[from] serde_json::Error),
}

fn io_error(path: impl AsRef<Path>, source: std::io::Error) -> ReceiptError {
    ReceiptError::Io {
        path: path.as_ref().to_owned(),
        source,
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct EdgeInput {
    node_id: String,
    formula: Formula,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct EdgeBinding {
    schema_version: u16,
    audit_id: String,
    claim_id: String,
    finding_id: String,
    link_id: String,
    ordered_inputs: Vec<EdgeInput>,
    target_node_id: String,
    target_formula: Formula,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct SourceDigest {
    path: String,
    sha256: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct LogicRootIdentity {
    name: String,
    declared_sha256: String,
    source_files: Vec<String>,
    source_origin: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct RattleLogicInputs {
    root_env: String,
    source_commit: String,
    root_metadata_files: Vec<SourceDigest>,
    root_metadata_sha256: String,
    logic_hashes_env: String,
    logic_hashes_path: String,
    logic_hashes_sha256: String,
    logic_roots: Vec<LogicRootIdentity>,
    #[serde(skip)]
    root_path: PathBuf,
    #[serde(skip)]
    logic_hashes_absolute_path: PathBuf,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct ProofBinding {
    path: String,
    sha256: String,
    theorem_name: String,
    theorem_statement: String,
    contract_needs_module: String,
    contract_needs_types: Vec<String>,
    contract_goal_names: Vec<String>,
    edge_binding_sha256: String,
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct RattleSourceBinding {
    edge_binding_sha256: String,
    proof: ProofBinding,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct PackageIdentity {
    sha256: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct ClaimIdentity {
    path: String,
    sha256: String,
    claim_id: String,
    finding_id: String,
    link_id: String,
    ordered_inputs: Vec<EdgeInput>,
    target_node_id: String,
    target_formula: Formula,
    edge_binding_sha256: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct ToolchainIdentity {
    reviewed_source_commit: String,
    compiler_source_commit: String,
    bootstrap_compiler_cache_key: String,
    build_id: String,
    binary_sha256: String,
    identity_basis: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct StageCommand {
    stage: String,
    argv_template: Vec<String>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct CheckerOutput {
    exit_code: i32,
    pass_marker: String,
    logic_root_count: u8,
    logic_hashes_sha256: String,
    stdout_sha256: String,
    stderr_sha256: String,
    verdict_sha256: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct SandboxIdentity {
    program: String,
    binary_sha256: String,
    version: String,
    argv_template: Vec<String>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct CheckedRun {
    entrypoint: String,
    entrypoint_sha256: String,
    timeout_seconds: u64,
    commands: Vec<StageCommand>,
    sandbox: SandboxIdentity,
    checker_output: CheckerOutput,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RattleReceipt {
    schema_version: u16,
    receipt_type: String,
    status: String,
    authority: String,
    generated_at_unix_seconds: u64,
    package: PackageIdentity,
    claim: ClaimIdentity,
    rattle_source_files: Vec<SourceDigest>,
    rattle_source_tree_sha256: String,
    rattle_logic_inputs: RattleLogicInputs,
    proof_binding: ProofBinding,
    toolchain: ToolchainIdentity,
    checked_run: CheckedRun,
    limitations: Vec<String>,
}

/// Run the complete checked Rattle script and write one detached receipt.
///
/// The output is created with `create_new`, so an existing file or symlink is
/// never overwritten. This function does not modify the input archive.
pub fn create_receipt(
    package_path: &Path,
    output_path: &Path,
) -> Result<RattleReceipt, ReceiptError> {
    ensure_regular_zip_path(package_path)?;
    ensure_output_absent(output_path)?;

    let repo_root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let rattle_root = repo_root.join("formal/rattle");
    ensure_output_detached(output_path, &rattle_root)?;
    let logic_inputs_before = inspect_rattle_logic_inputs()?;
    let source_files_before = source_tree(&repo_root, &rattle_root)?;
    let source_tree_sha256 = digest_serialized(&source_files_before)?;
    let source_binding = check_rattle_source_binding(&rattle_root)?;

    let (package_root, _snapshot, archive_sha256) = read_package_root(package_path)
        .map_err(|error| ReceiptError::Rejected(format!("could not snapshot ZIP: {error}")))?;
    let archive_sha256 = archive_sha256.ok_or_else(|| {
        ReceiptError::Rejected("a ZIP archive is required; directories are not accepted".into())
    })?;
    let (audit, claims, _, _) = validate_package(&package_root).map_err(|error| {
        ReceiptError::Rejected(format!("v6 package validation failed: {error}"))
    })?;
    let claim = exact_synthetic_claim(&audit, &claims)?;
    let claim_path = format!("claims/{FINDING_ID}.json");
    let claim_bytes = fs::read(package_root.join(&claim_path))
        .map_err(|error| io_error(package_root.join(&claim_path), error))?;
    let binding = edge_binding(&audit, claim)?;
    let binding_bytes = serde_json::to_vec(&binding)?;
    let binding_sha256 = sha256(&binding_bytes);
    if binding_sha256 != EXPECTED_EDGE_BINDING_SHA256
        || source_binding.edge_binding_sha256 != binding_sha256
        || source_binding.proof.edge_binding_sha256 != binding_sha256
    {
        return Err(ReceiptError::Rejected(
            "validated claim edge does not match the pinned Rattle and AnTT source bindings".into(),
        ));
    }

    let rattle_bin = pinned_rattle_binary()?;
    let bwrap = pinned_bwrap_binary()?;
    let bwrap_sha256 = EXPECTED_BWRAP_BINARY_SHA256.to_owned();
    let bwrap_version = command_version(&bwrap)?;
    if sha256_file(&bwrap)? != EXPECTED_BWRAP_BINARY_SHA256 {
        return Err(ReceiptError::Rejected(
            "Bubblewrap changed after its pinned version check".into(),
        ));
    }
    let run_dir = tempfile::Builder::new()
        .prefix("hsa-rattle-check-")
        .tempdir()
        .map_err(|error| io_error(env::temp_dir(), error))?;
    let run_dir_path = run_dir
        .path()
        .canonicalize()
        .map_err(|error| io_error(run_dir.path(), error))?;
    let stdout_path = run_dir_path.join("checker.stdout");
    let stderr_path = run_dir_path.join("checker.stderr");
    let sandbox_args = sandbox_argv_template();

    let status = run_checked_script(
        &bwrap,
        &rattle_bin,
        repo_root,
        &rattle_root,
        &logic_inputs_before,
        &run_dir_path,
        &stdout_path,
        &stderr_path,
    )?;
    if sha256_file(&rattle_bin)? != EXPECTED_RATTLE_BINARY_SHA256
        || sha256_file(&bwrap)? != EXPECTED_BWRAP_BINARY_SHA256
    {
        return Err(ReceiptError::Rejected(
            "Rattle or Bubblewrap executable changed during the checked run".into(),
        ));
    }
    let stdout = fs::read(&stdout_path).map_err(|error| io_error(&stdout_path, error))?;
    let stderr = fs::read(&stderr_path).map_err(|error| io_error(&stderr_path, error))?;
    if !status.success() {
        return Err(ReceiptError::Rejected(format!(
            "full Rattle check exited with {status}; stderr: {}",
            short_output(&stderr)
        )));
    }
    let stdout_text = String::from_utf8_lossy(&stdout);
    let (_verdict_path, verdict_sha256) = parse_pass_output(
        &stdout_text,
        &run_dir_path,
        &logic_inputs_before.logic_hashes_sha256,
    )?;

    let source_files_after = source_tree(&repo_root, &rattle_root)?;
    if source_files_before != source_files_after
        || digest_serialized(&source_files_after)? != source_tree_sha256
        || inspect_rattle_logic_inputs()? != logic_inputs_before
        || check_rattle_source_binding(&rattle_root)? != source_binding
    {
        return Err(ReceiptError::Rejected(
            "HSA Rattle sources or external logic inputs changed during the checked run; refusing a stale receipt".into(),
        ));
    }
    let entrypoint_sha256 = source_digest(&source_files_after, "formal/rattle/verify.sh")?;
    let logic_hashes_sha256 = logic_inputs_before.logic_hashes_sha256.clone();

    let claim_identity = ClaimIdentity {
        path: claim_path,
        sha256: sha256(&claim_bytes),
        claim_id: claim.id.clone(),
        finding_id: claim.finding_id.clone(),
        link_id: LINK_ID.into(),
        ordered_inputs: binding.ordered_inputs.clone(),
        target_node_id: binding.target_node_id.clone(),
        target_formula: binding.target_formula.clone(),
        edge_binding_sha256: binding_sha256,
    };
    let receipt = RattleReceipt {
        schema_version: 1,
        receipt_type: "hsa-rattle-synthetic-edge".into(),
        status: "checker_passed_for_research_only".into(),
        authority: "non_authoritative_research_only".into(),
        generated_at_unix_seconds: SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_secs(),
        package: PackageIdentity {
            sha256: archive_sha256,
        },
        claim: claim_identity,
        rattle_source_tree_sha256: source_tree_sha256,
        rattle_source_files: source_files_after,
        rattle_logic_inputs: logic_inputs_before,
        proof_binding: source_binding.proof,
        toolchain: ToolchainIdentity {
            reviewed_source_commit: REVIEWED_RATTLE_SOURCE_COMMIT.into(),
            compiler_source_commit: REVIEWED_COMPILER_SOURCE_COMMIT.into(),
            bootstrap_compiler_cache_key: BOOTSTRAP_COMPILER_CACHE_KEY.into(),
            build_id: RATTLE_BUILD_ID.into(),
            binary_sha256: EXPECTED_RATTLE_BINARY_SHA256.into(),
            identity_basis: TOOLCHAIN_IDENTITY_BASIS.into(),
        },
        checked_run: CheckedRun {
            entrypoint: "formal/rattle/verify.sh".into(),
            entrypoint_sha256,
            timeout_seconds: RUN_TIMEOUT.as_secs(),
            commands: checked_commands(),
            sandbox: SandboxIdentity {
                program: "bubblewrap".into(),
                binary_sha256: bwrap_sha256,
                version: bwrap_version,
                argv_template: sandbox_args,
            },
            checker_output: CheckerOutput {
                exit_code: status.code().unwrap_or(-1),
                pass_marker: "RATTLE_RESULT=PASS".into(),
                logic_root_count: EXPECTED_LOGIC_ROOT_COUNT as u8,
                logic_hashes_sha256,
                stdout_sha256: sha256(&stdout),
                stderr_sha256: sha256(&stderr),
                verdict_sha256,
            },
        },
        limitations: RECEIPT_LIMITATIONS
            .iter()
            .map(|text| (*text).into())
            .collect(),
    };
    write_new_receipt(output_path, &receipt)?;
    Ok(receipt)
}

/// Check a detached receipt against one exact ZIP snapshot and its synthetic
/// Monday-to-Tuesday claim edge. This is structural consistency only: the
/// original stdout, stderr, and verdict bytes are not retained, and receipts
/// are unsigned, so this function cannot authenticate execution.
pub fn audit_receipt(package_path: &Path, receipt_path: &Path) -> Result<String, ReceiptError> {
    ensure_regular_zip_path(package_path)?;
    const MAX_RECEIPT_BYTES: u64 = 1024 * 1024;
    let path_metadata =
        fs::symlink_metadata(receipt_path).map_err(|error| io_error(receipt_path, error))?;
    if !path_metadata.file_type().is_file() || path_metadata.len() > MAX_RECEIPT_BYTES {
        return Err(ReceiptError::Rejected(
            "receipt must be a regular file no larger than 1 MiB".into(),
        ));
    }
    let receipt_file =
        fs::File::open(receipt_path).map_err(|error| io_error(receipt_path, error))?;
    let opened_metadata = receipt_file
        .metadata()
        .map_err(|error| io_error(receipt_path, error))?;
    if !opened_metadata.is_file() || opened_metadata.len() > MAX_RECEIPT_BYTES {
        return Err(ReceiptError::Rejected(
            "receipt must remain a regular file no larger than 1 MiB when opened".into(),
        ));
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        if path_metadata.dev() != opened_metadata.dev()
            || path_metadata.ino() != opened_metadata.ino()
        {
            return Err(ReceiptError::Rejected(
                "receipt path changed while it was being opened".into(),
            ));
        }
    }
    let mut receipt_bytes = Vec::with_capacity(opened_metadata.len() as usize);
    receipt_file
        .take(MAX_RECEIPT_BYTES + 1)
        .read_to_end(&mut receipt_bytes)
        .map_err(|error| io_error(receipt_path, error))?;
    if receipt_bytes.len() as u64 > MAX_RECEIPT_BYTES {
        return Err(ReceiptError::Rejected(
            "receipt exceeds the 1 MiB input limit".into(),
        ));
    }
    let receipt: RattleReceipt = serde_json::from_slice(&receipt_bytes)?;

    let (package_root, _snapshot, archive_sha256) = read_package_root(package_path)
        .map_err(|error| ReceiptError::Rejected(format!("could not snapshot ZIP: {error}")))?;
    let archive_sha256 = archive_sha256.ok_or_else(|| {
        ReceiptError::Rejected("a ZIP archive is required; directories are not accepted".into())
    })?;
    if receipt.package.sha256 != archive_sha256 {
        return Err(ReceiptError::Rejected(
            "receipt package SHA-256 does not match the exact supplied ZIP bytes".into(),
        ));
    }

    let (audit, claims, _, _) = validate_package(&package_root).map_err(|error| {
        ReceiptError::Rejected(format!("v6 package validation failed: {error}"))
    })?;
    let claim = exact_synthetic_claim(&audit, &claims)?;
    let claim_path = format!("claims/{FINDING_ID}.json");
    let claim_bytes = fs::read(package_root.join(&claim_path))
        .map_err(|error| io_error(package_root.join(&claim_path), error))?;
    let binding = edge_binding(&audit, claim)?;
    let binding_sha256 = sha256(&serde_json::to_vec(&binding)?);
    if binding_sha256 != EXPECTED_EDGE_BINDING_SHA256 {
        return Err(ReceiptError::Rejected(
            "validated package edge does not match the reviewed synthetic edge pin".into(),
        ));
    }

    validate_receipt_invariants(
        &receipt,
        &archive_sha256,
        &claim_bytes,
        &binding,
        &binding_sha256,
    )?;
    Ok(archive_sha256)
}

fn validate_receipt_invariants(
    receipt: &RattleReceipt,
    archive_sha256: &str,
    claim_bytes: &[u8],
    binding: &EdgeBinding,
    binding_sha256: &str,
) -> Result<(), ReceiptError> {
    if receipt.schema_version != 1
        || receipt.receipt_type != "hsa-rattle-synthetic-edge"
        || receipt.status != "checker_passed_for_research_only"
        || receipt.authority != "non_authoritative_research_only"
        || receipt.generated_at_unix_seconds == 0
    {
        return Err(ReceiptError::Rejected(
            "receipt schema, type, status, authority, or timestamp invariant failed".into(),
        ));
    }
    if receipt.package.sha256 != archive_sha256 {
        return Err(ReceiptError::Rejected(
            "receipt package digest differs from the supplied ZIP".into(),
        ));
    }
    let expected_claim = ClaimIdentity {
        path: format!("claims/{FINDING_ID}.json"),
        sha256: sha256(claim_bytes),
        claim_id: CLAIM_ID.into(),
        finding_id: FINDING_ID.into(),
        link_id: LINK_ID.into(),
        ordered_inputs: binding.ordered_inputs.clone(),
        target_node_id: binding.target_node_id.clone(),
        target_formula: binding.target_formula.clone(),
        edge_binding_sha256: binding_sha256.into(),
    };
    if receipt.claim != expected_claim {
        return Err(ReceiptError::Rejected(
            "receipt claim identity or ordered synthetic edge does not match the validated package"
                .into(),
        ));
    }

    let source_files = &receipt.rattle_source_files;
    if source_files
        .windows(2)
        .any(|pair| pair[0].path >= pair[1].path)
        || source_files
            .iter()
            .any(|source| !is_safe_rattle_source_path(&source.path) || !is_sha256(&source.sha256))
        || digest_serialized(source_files)? != receipt.rattle_source_tree_sha256
        || source_digest(source_files, "formal/rattle/src/library_gap.rt")?
            != EXPECTED_RATTLE_SOURCE_SHA256
        || source_digest(source_files, "formal/rattle/proofs/Lib.antt")?
            != EXPECTED_ANTT_PROOF_SHA256
        || source_digest(source_files, "formal/rattle/verify.sh")? != EXPECTED_RUNNER_SHA256
    {
        return Err(ReceiptError::Rejected(
            "receipt Rattle source inventory, pins, or tree digest is inconsistent".into(),
        ));
    }

    let logic = &receipt.rattle_logic_inputs;
    let metadata_paths = [
        "bazel/BUILD.bazel",
        "bazel/logic.bzl",
        "bazel/hash_library.sh",
    ];
    if logic.root_env != "RATTLE_ROOT"
        || logic.source_commit != REVIEWED_RATTLE_SOURCE_COMMIT
        || logic.logic_hashes_env != "RATTLE_LOGIC_HASHES"
        || logic.logic_hashes_path != "bazel-bin/bazel/linux_logic.hashes"
        || !is_sha256(&logic.logic_hashes_sha256)
        || logic.root_metadata_files.len() != metadata_paths.len()
        || logic
            .root_metadata_files
            .iter()
            .map(|source| source.path.as_str())
            .ne(metadata_paths)
        || logic
            .root_metadata_files
            .iter()
            .any(|source| !is_sha256(&source.sha256))
        || digest_serialized(&(&logic.source_commit, &logic.root_metadata_files))?
            != logic.root_metadata_sha256
        || logic.logic_roots.len() != EXPECTED_LOGIC_ROOT_COUNT
        || logic
            .logic_roots
            .iter()
            .map(|root| root.name.as_str())
            .ne(EXPECTED_LOGIC_ROOT_NAMES)
    {
        return Err(ReceiptError::Rejected(
            "receipt Rattle root or 42-root logic manifest invariant failed".into(),
        ));
    }
    for root in &logic.logic_roots {
        let expected_origin = if root.name == "RattleCallTable" {
            "generated_bazel_external"
        } else if RATTLE_WORKSPACE_SYMLINK_ROOT_NAMES.contains(&root.name.as_str()) {
            "rattle_workspace_symlink"
        } else {
            "rattle_source_tree"
        };
        let unique_files = root
            .source_files
            .iter()
            .collect::<std::collections::HashSet<_>>();
        if !is_sha256(&root.declared_sha256)
            || root.source_origin != expected_origin
            || root.source_files.is_empty()
            || unique_files.len() != root.source_files.len()
            || root.source_files.iter().any(|source| {
                let path = Path::new(source);
                path.is_absolute()
                    || source.contains('\\')
                    || !source.ends_with(".antt")
                    || path
                        .components()
                        .any(|component| !matches!(component, std::path::Component::Normal(_)))
            })
        {
            return Err(ReceiptError::Rejected(format!(
                "receipt logic root {} has an invalid hash, origin, or source path",
                root.name
            )));
        }
    }

    let expected_proof = ProofBinding {
        path: "formal/rattle/proofs/Lib.antt".into(),
        sha256: EXPECTED_ANTT_PROOF_SHA256.into(),
        theorem_name: EXPECTED_PROOF_THEOREM_NAME.into(),
        theorem_statement: EXPECTED_PROOF_THEOREM_STATEMENT.into(),
        contract_needs_module: EXPECTED_PROOF_CONTRACT_NEEDS_MODULE.into(),
        contract_needs_types: EXPECTED_PROOF_CONTRACT_NEEDS_TYPES
            .iter()
            .map(|value| (*value).into())
            .collect(),
        contract_goal_names: EXPECTED_PROOF_CONTRACT_GOAL_NAMES
            .iter()
            .map(|value| (*value).into())
            .collect(),
        edge_binding_sha256: EXPECTED_EDGE_BINDING_SHA256.into(),
    };
    if receipt.proof_binding != expected_proof
        || receipt.toolchain.reviewed_source_commit != REVIEWED_RATTLE_SOURCE_COMMIT
        || receipt.toolchain.compiler_source_commit != REVIEWED_COMPILER_SOURCE_COMMIT
        || receipt.toolchain.bootstrap_compiler_cache_key != BOOTSTRAP_COMPILER_CACHE_KEY
        || receipt.toolchain.build_id != RATTLE_BUILD_ID
        || receipt.toolchain.binary_sha256 != EXPECTED_RATTLE_BINARY_SHA256
        || receipt.toolchain.identity_basis != TOOLCHAIN_IDENTITY_BASIS
    {
        return Err(ReceiptError::Rejected(
            "receipt proof or toolchain identity invariant failed".into(),
        ));
    }

    let checked = &receipt.checked_run;
    let output = &checked.checker_output;
    if checked.entrypoint != "formal/rattle/verify.sh"
        || checked.entrypoint_sha256 != source_digest(source_files, "formal/rattle/verify.sh")?
        || checked.timeout_seconds != RUN_TIMEOUT.as_secs()
        || checked.commands != checked_commands()
        || checked.sandbox.program != "bubblewrap"
        || checked.sandbox.binary_sha256 != EXPECTED_BWRAP_BINARY_SHA256
        || checked.sandbox.version.trim().is_empty()
        || checked.sandbox.argv_template != sandbox_argv_template()
        || output.exit_code != 0
        || output.pass_marker != "RATTLE_RESULT=PASS"
        || output.logic_root_count as usize != EXPECTED_LOGIC_ROOT_COUNT
        || output.logic_hashes_sha256 != logic.logic_hashes_sha256
        || !is_sha256(&output.stdout_sha256)
        || !is_sha256(&output.stderr_sha256)
        || !is_sha256(&output.verdict_sha256)
        || receipt.limitations
            != RECEIPT_LIMITATIONS
                .iter()
                .map(|text| (*text).to_owned())
                .collect::<Vec<_>>()
    {
        return Err(ReceiptError::Rejected(
            "receipt checked-run or limitation invariant failed".into(),
        ));
    }
    Ok(())
}

fn is_sha256(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

fn is_safe_rattle_source_path(value: &str) -> bool {
    let Some(relative) = value.strip_prefix("formal/rattle/") else {
        return false;
    };
    !value.contains('\\')
        && relative
            .split('/')
            .all(|component| !component.is_empty() && component != "." && component != "..")
}

fn ensure_regular_zip_path(path: &Path) -> Result<(), ReceiptError> {
    let metadata = fs::symlink_metadata(path).map_err(|error| io_error(path, error))?;
    if !metadata.file_type().is_file() {
        return Err(ReceiptError::Rejected(
            "input must be a regular ZIP file, not a directory or symlink".into(),
        ));
    }
    Ok(())
}

fn ensure_output_absent(path: &Path) -> Result<(), ReceiptError> {
    match fs::symlink_metadata(path) {
        Ok(_) => Err(ReceiptError::Rejected(format!(
            "refusing to overwrite existing receipt {}",
            path.display()
        ))),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
            let parent = path
                .parent()
                .filter(|parent| !parent.as_os_str().is_empty())
                .unwrap_or(Path::new("."));
            let metadata = fs::metadata(parent).map_err(|error| io_error(parent, error))?;
            if !metadata.is_dir() {
                return Err(ReceiptError::Rejected(format!(
                    "receipt parent is not a directory: {}",
                    parent.display()
                )));
            }
            Ok(())
        }
        Err(error) => Err(io_error(path, error)),
    }
}

fn ensure_output_detached(output: &Path, rattle_root: &Path) -> Result<(), ReceiptError> {
    let parent = output
        .parent()
        .filter(|parent| !parent.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let parent = parent
        .canonicalize()
        .map_err(|error| io_error(parent, error))?;
    let rattle_root = rattle_root
        .canonicalize()
        .map_err(|error| io_error(rattle_root, error))?;
    if parent.starts_with(rattle_root) {
        return Err(ReceiptError::Rejected(
            "detached receipt output cannot be written inside formal/rattle".into(),
        ));
    }
    Ok(())
}

fn exact_synthetic_claim<'a>(
    audit: &AuditRecord,
    claims: &'a [ClaimRecord],
) -> Result<&'a ClaimRecord, ReceiptError> {
    if audit.id != AUDIT_ID {
        return Err(ReceiptError::Rejected(
            "Rattle receipt is limited to the synthetic library audit".into(),
        ));
    }
    let claim = claims
        .iter()
        .find(|claim| claim.id == CLAIM_ID && claim.finding_id == FINDING_ID)
        .ok_or_else(|| ReceiptError::Rejected("synthetic claim is absent".into()))?;
    if claims.len() != 1 {
        return Err(ReceiptError::Rejected(
            "Rattle receipt accepts only the one-claim synthetic package".into(),
        ));
    }
    Ok(claim)
}

fn formula_for_node<'a>(claim: &'a ClaimRecord, node: &str) -> Option<&'a Formula> {
    if node == claim.id {
        return Some(&claim.conclusion);
    }
    claim
        .premises
        .iter()
        .find(|premise| premise.id == node)
        .map(|premise| &premise.formula)
}

fn edge_binding(audit: &AuditRecord, claim: &ClaimRecord) -> Result<EdgeBinding, ReceiptError> {
    let link = claim
        .argument_chain
        .iter()
        .find(|link| link.id == LINK_ID)
        .ok_or_else(|| ReceiptError::Rejected("the required synthetic edge is absent".into()))?;
    validate_exact_edge(claim, link)?;
    let input_formula = formula_for_node(claim, INPUT_NODE_ID)
        .ok_or_else(|| ReceiptError::Rejected("synthetic input node is absent".into()))?;
    let target_formula = formula_for_node(claim, TARGET_NODE_ID)
        .ok_or_else(|| ReceiptError::Rejected("synthetic target node is absent".into()))?;
    Ok(EdgeBinding {
        schema_version: 1,
        audit_id: audit.id.clone(),
        claim_id: claim.id.clone(),
        finding_id: claim.finding_id.clone(),
        link_id: link.id.clone(),
        ordered_inputs: vec![EdgeInput {
            node_id: INPUT_NODE_ID.into(),
            formula: input_formula.clone(),
        }],
        target_node_id: TARGET_NODE_ID.into(),
        target_formula: target_formula.clone(),
    })
}

fn validate_exact_edge(claim: &ClaimRecord, link: &ArgumentLink) -> Result<(), ReceiptError> {
    let expected_monday = Formula::Atom {
        id: 0,
        modality: halacha_verifier::Modality::Factual,
    };
    let expected_tuesday = Formula::Atom {
        id: 1,
        modality: halacha_verifier::Modality::Factual,
    };
    let expected_conclusion = Formula::And {
        left: Box::new(expected_monday.clone()),
        right: Box::new(expected_tuesday.clone()),
    };
    let final_link = claim.argument_chain.last();
    if claim.id != CLAIM_ID
        || claim.finding_id != FINDING_ID
        || claim.conclusion != expected_conclusion
        || claim.argument_chain.len() != 2
        || link.id != LINK_ID
        || link.from.len() != 1
        || link.from[0] != INPUT_NODE_ID
        || link.to != TARGET_NODE_ID
        || link.kind != RelationKind::AddsPremise
        || link.status != FindingStatus::LogicalGap
        || formula_for_node(claim, INPUT_NODE_ID) != Some(&expected_monday)
        || formula_for_node(claim, TARGET_NODE_ID) != Some(&expected_tuesday)
        || final_link.is_none_or(|final_link| {
            final_link.id != "final-conclusion-under-added-premise"
                || final_link.from != [INPUT_NODE_ID.to_owned(), TARGET_NODE_ID.to_owned()]
                || final_link.to != CLAIM_ID
                || final_link.kind != RelationKind::Supports
                || final_link.status != FindingStatus::Conditional
        })
    {
        return Err(ReceiptError::Rejected(
            "only the exact Monday-to-Tuesday synthetic logical-gap edge is accepted".into(),
        ));
    }
    Ok(())
}

fn source_tree(repo_root: &Path, rattle_root: &Path) -> Result<Vec<SourceDigest>, ReceiptError> {
    let mut result = Vec::new();
    for entry in WalkDir::new(rattle_root).follow_links(false) {
        let entry = entry.map_err(|error| {
            ReceiptError::Rejected(format!("could not inventory Rattle sources: {error}"))
        })?;
        if entry.path() == rattle_root {
            continue;
        }
        if entry.file_type().is_symlink() {
            return Err(ReceiptError::Rejected(
                "symlinks are not allowed under formal/rattle".into(),
            ));
        }
        if entry.file_type().is_dir() {
            continue;
        }
        if !entry.file_type().is_file() {
            return Err(ReceiptError::Rejected(
                "special files are not allowed under formal/rattle".into(),
            ));
        }
        let relative = entry
            .path()
            .strip_prefix(repo_root)
            .map_err(|error| ReceiptError::Rejected(error.to_string()))?
            .to_string_lossy()
            .replace('\\', "/");
        let digest = sha256_file(entry.path())?;
        result.push(SourceDigest {
            path: relative,
            sha256: digest,
        });
    }
    result.sort_by(|left, right| left.path.cmp(&right.path));
    if !result
        .iter()
        .any(|entry| entry.path == "formal/rattle/src/library_gap.rt")
        || !result
            .iter()
            .any(|entry| entry.path == "formal/rattle/proofs/Lib.antt")
        || !result
            .iter()
            .any(|entry| entry.path == "formal/rattle/verify.sh")
    {
        return Err(ReceiptError::Rejected(
            "Rattle source, AnTT proof, or checked runner is missing".into(),
        ));
    }
    Ok(result)
}

fn inspect_rattle_logic_inputs() -> Result<RattleLogicInputs, ReceiptError> {
    let configured_root = env::var_os("RATTLE_ROOT")
        .map(PathBuf::from)
        .ok_or_else(|| ReceiptError::Rejected("RATTLE_ROOT is required".into()))?;
    if !configured_root.is_absolute() {
        return Err(ReceiptError::Rejected(
            "RATTLE_ROOT must be an absolute path".into(),
        ));
    }
    let root_metadata = fs::symlink_metadata(&configured_root)
        .map_err(|error| io_error(&configured_root, error))?;
    if !root_metadata.file_type().is_dir() {
        return Err(ReceiptError::Rejected(
            "RATTLE_ROOT must be a real directory, not a symlink".into(),
        ));
    }
    let root = configured_root
        .canonicalize()
        .map_err(|error| io_error(&configured_root, error))?;

    let source_commit = git_output(&root, &["rev-parse", "HEAD"])?;
    if source_commit != REVIEWED_RATTLE_SOURCE_COMMIT {
        return Err(ReceiptError::Rejected(format!(
            "RATTLE_ROOT is not the reviewed Rattle source commit (expected {REVIEWED_RATTLE_SOURCE_COMMIT}, got {source_commit})"
        )));
    }
    let dirty = git_output(&root, &["status", "--porcelain", "--untracked-files=all"])?;
    if !dirty.is_empty() {
        return Err(ReceiptError::Rejected(
            "RATTLE_ROOT source checkout must be clean before a receipt can be issued".into(),
        ));
    }

    let mut root_metadata_files = Vec::new();
    for relative in [
        "bazel/BUILD.bazel",
        "bazel/logic.bzl",
        "bazel/hash_library.sh",
    ] {
        let path = root.join(relative);
        let metadata = fs::symlink_metadata(&path).map_err(|error| io_error(&path, error))?;
        if !metadata.file_type().is_file() {
            return Err(ReceiptError::Rejected(format!(
                "RATTLE_ROOT metadata {relative} is not a regular file"
            )));
        }
        root_metadata_files.push(SourceDigest {
            path: relative.into(),
            sha256: sha256_file(&path)?,
        });
    }

    let configured_hashes = env::var_os("RATTLE_LOGIC_HASHES")
        .map(PathBuf::from)
        .ok_or_else(|| ReceiptError::Rejected("RATTLE_LOGIC_HASHES is required".into()))?;
    if !configured_hashes.is_absolute() {
        return Err(ReceiptError::Rejected(
            "RATTLE_LOGIC_HASHES must be an absolute path".into(),
        ));
    }
    let hashes_path = resolve_logic_hashes_path(&root, &configured_hashes)?;
    let manifest_bytes = fs::read(&hashes_path).map_err(|error| io_error(&hashes_path, error))?;
    let logic_roots = parse_logic_hash_manifest(&manifest_bytes)?;
    let logic_hashes_sha256 = sha256(&manifest_bytes);
    let root_metadata_sha256 = digest_serialized(&(&source_commit, &root_metadata_files))?;

    Ok(RattleLogicInputs {
        root_env: "RATTLE_ROOT".into(),
        source_commit,
        root_metadata_files,
        root_metadata_sha256,
        logic_hashes_env: "RATTLE_LOGIC_HASHES".into(),
        logic_hashes_path: "bazel-bin/bazel/linux_logic.hashes".into(),
        logic_hashes_sha256,
        logic_roots,
        root_path: root,
        logic_hashes_absolute_path: configured_hashes,
    })
}

fn git_output(root: &Path, arguments: &[&str]) -> Result<String, ReceiptError> {
    let git = pinned_git_binary()?;
    let output = Command::new(&git)
        .env_clear()
        .args(arguments)
        .current_dir(root)
        .output()
        .map_err(|error| {
            ReceiptError::Rejected(format!("could not inspect RATTLE_ROOT with git: {error}"))
        })?;
    if sha256_file(&git)? != EXPECTED_GIT_BINARY_SHA256 {
        return Err(ReceiptError::Rejected(
            "Git executable changed during Rattle source inspection".into(),
        ));
    }
    if !output.status.success() {
        return Err(ReceiptError::Rejected(format!(
            "git {} failed while inspecting RATTLE_ROOT",
            arguments.join(" ")
        )));
    }
    Ok(String::from_utf8_lossy(&output.stdout).trim().to_owned())
}

fn resolve_logic_hashes_path(root: &Path, configured: &Path) -> Result<PathBuf, ReceiptError> {
    let expected = root.join("bazel-bin/bazel/linux_logic.hashes");
    if configured != expected {
        return Err(ReceiptError::Rejected(
            "RATTLE_LOGIC_HASHES must name RATTLE_ROOT/bazel-bin/bazel/linux_logic.hashes".into(),
        ));
    }
    let resolved = configured
        .canonicalize()
        .map_err(|error| io_error(configured, error))?;
    let metadata = fs::metadata(&resolved).map_err(|error| io_error(&resolved, error))?;
    if !metadata.is_file() {
        return Err(ReceiptError::Rejected(
            "RATTLE_LOGIC_HASHES must resolve to a regular Bazel manifest file".into(),
        ));
    }
    Ok(resolved)
}

fn parse_logic_hash_manifest(bytes: &[u8]) -> Result<Vec<LogicRootIdentity>, ReceiptError> {
    let text = std::str::from_utf8(bytes).map_err(|_| {
        ReceiptError::Rejected("Rattle logic hash manifest is not valid UTF-8".into())
    })?;
    if text.contains('\r') || !text.ends_with('\n') {
        return Err(ReceiptError::Rejected(
            "Rattle logic hash manifest must use canonical LF lines and end with a newline".into(),
        ));
    }
    let lines = text.lines().collect::<Vec<_>>();
    if lines.len() != EXPECTED_LOGIC_ROOT_COUNT {
        return Err(ReceiptError::Rejected(format!(
            "Rattle logic hash manifest must contain exactly {EXPECTED_LOGIC_ROOT_COUNT} roots"
        )));
    }

    let mut roots = Vec::with_capacity(EXPECTED_LOGIC_ROOT_COUNT);
    let mut names = std::collections::HashSet::with_capacity(EXPECTED_LOGIC_ROOT_COUNT);
    for (line_number, line) in lines.into_iter().enumerate() {
        let fields = line.split(' ').collect::<Vec<_>>();
        if fields.len() < 3 || fields.iter().any(|field| field.is_empty()) {
            return Err(ReceiptError::Rejected(format!(
                "Rattle logic hash manifest line {} is malformed",
                line_number + 1
            )));
        }
        let name = fields[0];
        if !name
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || byte == b'_')
            || !names.insert(name.to_owned())
        {
            return Err(ReceiptError::Rejected(format!(
                "Rattle logic hash manifest line {} has an invalid or duplicate root name",
                line_number + 1
            )));
        }
        let declared_sha256 = fields[1];
        if declared_sha256.len() != 64
            || !declared_sha256
                .bytes()
                .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
        {
            return Err(ReceiptError::Rejected(format!(
                "Rattle logic hash manifest line {} has an invalid SHA-256",
                line_number + 1
            )));
        }
        let source_files = fields[2..]
            .iter()
            .map(|file| {
                let path = Path::new(file);
                let safe_relative = !path.is_absolute()
                    && path
                        .components()
                        .all(|component| matches!(component, std::path::Component::Normal(_)))
                    && file.ends_with(".antt")
                    && !file.contains('\\');
                if !safe_relative {
                    return Err(ReceiptError::Rejected(format!(
                        "Rattle logic hash manifest line {} contains an unsafe source path",
                        line_number + 1
                    )));
                }
                Ok((*file).to_owned())
            })
            .collect::<Result<Vec<_>, _>>()?;
        let unique_files = source_files
            .iter()
            .collect::<std::collections::HashSet<_>>();
        if unique_files.len() != source_files.len() {
            return Err(ReceiptError::Rejected(format!(
                "Rattle logic hash manifest line {} repeats a source path",
                line_number + 1
            )));
        }
        roots.push(LogicRootIdentity {
            name: name.into(),
            declared_sha256: declared_sha256.into(),
            source_files,
            source_origin: if name == "RattleCallTable" {
                "generated_bazel_external".into()
            } else if RATTLE_WORKSPACE_SYMLINK_ROOT_NAMES.contains(&name) {
                "rattle_workspace_symlink".into()
            } else {
                "rattle_source_tree".into()
            },
        });
    }
    if roots
        .iter()
        .map(|root| root.name.as_str())
        .ne(EXPECTED_LOGIC_ROOT_NAMES)
    {
        return Err(ReceiptError::Rejected(
            "Rattle logic hash manifest root names or order do not match the reviewed 42-root Linux mapping".into(),
        ));
    }
    Ok(roots)
}

fn source_digest(sources: &[SourceDigest], path: &str) -> Result<String, ReceiptError> {
    sources
        .iter()
        .find(|source| source.path == path)
        .map(|source| source.sha256.clone())
        .ok_or_else(|| ReceiptError::Rejected(format!("Rattle source {path} is missing")))
}

fn digest_serialized<T: Serialize>(value: &T) -> Result<String, ReceiptError> {
    Ok(sha256(&serde_json::to_vec(value)?))
}

fn check_rattle_source_binding(rattle_root: &Path) -> Result<RattleSourceBinding, ReceiptError> {
    let source_path = rattle_root.join("src/library_gap.rt");
    let source_bytes = fs::read(&source_path).map_err(|error| io_error(&source_path, error))?;
    validate_pinned_source_hash(
        &source_bytes,
        EXPECTED_RATTLE_SOURCE_SHA256,
        "Rattle source is not the reviewed Monday-to-Tuesday encoding",
    )?;
    let source = std::str::from_utf8(&source_bytes)
        .map_err(|_| ReceiptError::Rejected("Rattle source is not valid UTF-8".into()))?;
    reject_unproved_markers(&source)?;
    let proof_path = rattle_root.join("proofs/Lib.antt");
    let proof_bytes = fs::read(&proof_path).map_err(|error| io_error(&proof_path, error))?;
    let proof_sha256 = sha256(&proof_bytes);
    validate_pinned_source_hash(
        &proof_bytes,
        EXPECTED_ANTT_PROOF_SHA256,
        "AnTT source is not the reviewed Monday-to-Tuesday underdetermination proof",
    )?;
    let proof = std::str::from_utf8(&proof_bytes)
        .map_err(|_| ReceiptError::Rejected("AnTT proof source is not valid UTF-8".into()))?;
    reject_unproved_markers(&proof)?;
    let marker = parse_edge_binding_marker(&source)?;
    if marker.digest.len() != 64 || !marker.digest.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err(ReceiptError::Rejected(
            "Rattle source must contain exactly one valid HSA edge binding marker".into(),
        ));
    }
    validate_exact_proof_statement(&proof)?;
    Ok(RattleSourceBinding {
        edge_binding_sha256: marker.digest,
        proof: ProofBinding {
            path: "formal/rattle/proofs/Lib.antt".into(),
            sha256: proof_sha256,
            theorem_name: EXPECTED_PROOF_THEOREM_NAME.into(),
            theorem_statement: EXPECTED_PROOF_THEOREM_STATEMENT.into(),
            contract_needs_module: EXPECTED_PROOF_CONTRACT_NEEDS_MODULE.into(),
            contract_needs_types: EXPECTED_PROOF_CONTRACT_NEEDS_TYPES
                .iter()
                .map(|name| (*name).into())
                .collect(),
            contract_goal_names: EXPECTED_PROOF_CONTRACT_GOAL_NAMES
                .iter()
                .map(|name| (*name).into())
                .collect(),
            edge_binding_sha256: EXPECTED_EDGE_BINDING_SHA256.into(),
        },
    })
}

fn validate_pinned_source_hash(
    bytes: &[u8],
    expected_sha256: &str,
    rejection: &str,
) -> Result<(), ReceiptError> {
    if sha256(bytes) == expected_sha256 {
        Ok(())
    } else {
        Err(ReceiptError::Rejected(rejection.into()))
    }
}

fn validate_exact_proof_statement(proof: &str) -> Result<(), ReceiptError> {
    let header = format!("pub {EXPECTED_PROOF_THEOREM_NAME} {{𝓁}} :");
    let lines = proof.lines().map(str::trim).collect::<Vec<_>>();
    let declaration_positions = lines
        .iter()
        .enumerate()
        .filter_map(|(index, line)| (*line == header).then_some(index))
        .collect::<Vec<_>>();
    let named_declarations = lines
        .iter()
        .filter(|line| line.starts_with(&format!("pub {EXPECTED_PROOF_THEOREM_NAME} ")))
        .count();
    let exact_statement = declaration_positions.len() == 1
        && lines
            .get(declaration_positions[0] + 1)
            .is_some_and(|statement| *statement == EXPECTED_PROOF_THEOREM_STATEMENT);
    if !exact_statement || named_declarations != 1 {
        return Err(ReceiptError::Rejected(
            "AnTT proof must declare exactly the reviewed synthetic contract-and-model witness bundle"
                .into(),
        ));
    }
    Ok(())
}

#[derive(Debug, Eq, PartialEq)]
struct EdgeSourceMarker {
    digest: String,
}

fn parse_edge_binding_marker(source: &str) -> Result<EdgeSourceMarker, ReceiptError> {
    let expected = [
        format!("// HSA_EDGE_BINDING_SHA256={EXPECTED_EDGE_BINDING_SHA256}"),
        format!("// HSA_CLAIM_ID={CLAIM_ID}"),
        format!("// HSA_FINDING_ID={FINDING_ID}"),
        format!("// HSA_LINK_ID={LINK_ID}"),
        format!("// HSA_INPUT[0]={INPUT_NODE_ID}:atom(0,factual)"),
        format!("// HSA_TARGET={TARGET_NODE_ID}:atom(1,factual)"),
    ];
    let observed = source
        .lines()
        .map(str::trim)
        .filter(|line| line.starts_with("// HSA_"))
        .map(str::to_owned)
        .collect::<Vec<_>>();
    if observed != expected {
        return Err(ReceiptError::Rejected(
            "Rattle source binding marker does not exactly match the synthetic HSA claim edge"
                .into(),
        ));
    }
    Ok(EdgeSourceMarker {
        digest: EXPECTED_EDGE_BINDING_SHA256.to_owned(),
    })
}

fn pinned_rattle_binary() -> Result<PathBuf, ReceiptError> {
    let configured = env::var_os("RATTLE_BIN")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("rattle"));
    let binary = resolve_binary_path(&configured, env::var_os("PATH").as_deref())?;
    let metadata = fs::symlink_metadata(&binary).map_err(|error| io_error(&binary, error))?;
    if !metadata.file_type().is_file() {
        return Err(ReceiptError::Rejected(
            "Rattle toolchain path is not a regular executable".into(),
        ));
    }
    let actual = sha256_file(&binary)?;
    if actual != EXPECTED_RATTLE_BINARY_SHA256 {
        return Err(ReceiptError::Rejected(format!(
            "Rattle binary is not the pinned toolchain (expected {EXPECTED_RATTLE_BINARY_SHA256}, got {actual})"
        )));
    }
    Ok(binary)
}

fn resolve_binary_path(
    configured: &Path,
    search_path: Option<&OsStr>,
) -> Result<PathBuf, ReceiptError> {
    let is_bare_name = configured.file_name() == Some(configured.as_os_str());
    if !is_bare_name {
        return configured
            .canonicalize()
            .map_err(|error| io_error(configured, error));
    }

    let Some(search_path) = search_path else {
        return Err(ReceiptError::Rejected(
            "Rattle binary was not found because PATH is unset".into(),
        ));
    };
    for directory in env::split_paths(search_path) {
        if directory.as_os_str().is_empty() {
            continue;
        }
        let candidate = directory.join(configured);
        if !is_executable_file(&candidate) {
            continue;
        }
        if let Ok(binary) = candidate.canonicalize() {
            return Ok(binary);
        }
    }
    Err(ReceiptError::Rejected(format!(
        "Rattle binary {} was not found as an executable on PATH",
        configured.display()
    )))
}

fn is_executable_file(path: &Path) -> bool {
    let Ok(metadata) = fs::metadata(path) else {
        return false;
    };
    if !metadata.is_file() {
        return false;
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        metadata.permissions().mode() & 0o111 != 0
    }
    #[cfg(not(unix))]
    {
        true
    }
}

fn pinned_system_binary(
    configured_path: &Path,
    expected_path: &str,
    expected_sha256: &str,
    tool: &str,
) -> Result<PathBuf, ReceiptError> {
    let expected_path = Path::new(expected_path);
    if configured_path != expected_path || !expected_path.is_absolute() {
        return Err(ReceiptError::Rejected(format!(
            "{tool} must use the pinned absolute path {}",
            expected_path.display()
        )));
    }
    let metadata =
        fs::symlink_metadata(expected_path).map_err(|error| io_error(expected_path, error))?;
    if !metadata.file_type().is_file() {
        return Err(ReceiptError::Rejected(format!(
            "pinned {tool} path is not a regular file: {}",
            expected_path.display()
        )));
    }
    let binary = expected_path
        .canonicalize()
        .map_err(|error| io_error(expected_path, error))?;
    if binary != expected_path {
        return Err(ReceiptError::Rejected(format!(
            "pinned {tool} path resolves somewhere else: {}",
            expected_path.display()
        )));
    }
    let actual = sha256_file(&binary)?;
    if actual != expected_sha256 {
        return Err(ReceiptError::Rejected(format!(
            "{tool} binary is not the pinned system tool (expected {expected_sha256}, got {actual})"
        )));
    }
    Ok(binary)
}

fn pinned_bwrap_binary() -> Result<PathBuf, ReceiptError> {
    pinned_system_binary(
        pinned_bwrap_path(),
        PINNED_BWRAP_PATH,
        EXPECTED_BWRAP_BINARY_SHA256,
        "Bubblewrap",
    )
}

fn pinned_git_binary() -> Result<PathBuf, ReceiptError> {
    pinned_system_binary(
        pinned_git_path(),
        PINNED_GIT_PATH,
        EXPECTED_GIT_BINARY_SHA256,
        "Git",
    )
}

fn pinned_bwrap_path() -> &'static Path {
    Path::new(PINNED_BWRAP_PATH)
}

fn pinned_git_path() -> &'static Path {
    Path::new(PINNED_GIT_PATH)
}

fn sha256_file(path: &Path) -> Result<String, ReceiptError> {
    let bytes = fs::read(path).map_err(|error| io_error(path, error))?;
    Ok(sha256(&bytes))
}

fn command_version(binary: &Path) -> Result<String, ReceiptError> {
    let output = Command::new(binary)
        .env_clear()
        .arg("--version")
        .output()
        .map_err(|error| io_error(binary, error))?;
    if !output.status.success() {
        return Err(ReceiptError::Rejected(format!(
            "{} --version failed with {}",
            binary.display(),
            output.status
        )));
    }
    let version = String::from_utf8_lossy(&output.stdout).trim().to_owned();
    if version.is_empty() {
        return Err(ReceiptError::Rejected(
            "Bubblewrap returned no version string".into(),
        ));
    }
    Ok(version)
}

fn sandbox_argv_template() -> Vec<String> {
    vec![
        "--ro-bind / /".into(),
        "--bind <RUN_DIR> <RUN_DIR>".into(),
        "--dev /dev".into(),
        "--proc /proc".into(),
        "--unshare-all".into(),
        "--die-with-parent".into(),
        "--new-session".into(),
        "--clearenv".into(),
        "--setenv PATH /usr/local/bin:/usr/bin:/bin".into(),
        "--setenv HOME /nonexistent".into(),
        "--setenv TMPDIR <RUN_DIR>".into(),
        "--setenv RATTLE_KEEP_OUTPUT 1".into(),
        "--setenv RATTLE_BIN <pinned-executable-path>".into(),
        "--setenv RATTLE_ROOT <reviewed-module-root>".into(),
        "--setenv RATTLE_LOGIC_HASHES <42-root-manifest>".into(),
        "--chdir <repository-root> -- /bin/bash formal/rattle/verify.sh".into(),
    ]
}

fn run_checked_script(
    bwrap: &Path,
    rattle_bin: &Path,
    repo_root: &Path,
    _hsa_rattle_root: &Path,
    logic_inputs: &RattleLogicInputs,
    run_dir: &Path,
    stdout_path: &Path,
    stderr_path: &Path,
) -> Result<ExitStatus, ReceiptError> {
    let script = repo_root.join("formal/rattle/verify.sh");
    let script_bytes = fs::read(&script).map_err(|error| io_error(&script, error))?;
    validate_pinned_runner(&script_bytes)?;
    let mut command = Command::new(bwrap);
    command.env_clear();
    command.args(["--ro-bind", "/", "/"]);
    command.arg("--bind").arg(run_dir).arg(run_dir);
    command.args([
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
        "/usr/local/bin:/usr/bin:/bin",
        "--setenv",
        "HOME",
        "/nonexistent",
        "--setenv",
        "TMPDIR",
    ]);
    command.arg(run_dir);
    command.args(["--setenv", "RATTLE_KEEP_OUTPUT", "1"]);
    command.args(["--setenv", "RATTLE_BIN"]);
    command.arg(rattle_bin);
    command.args(["--setenv", "RATTLE_ROOT"]);
    command.arg(&logic_inputs.root_path);
    command.args(["--setenv", "RATTLE_LOGIC_HASHES"]);
    command.arg(&logic_inputs.logic_hashes_absolute_path);
    command.arg("--chdir").arg(repo_root).arg("--");
    command.arg("/bin/bash").arg("formal/rattle/verify.sh");
    let stdout = fs::File::create(stdout_path).map_err(|error| io_error(stdout_path, error))?;
    let stderr = fs::File::create(stderr_path).map_err(|error| io_error(stderr_path, error))?;
    command
        .stdout(Stdio::from(stdout))
        .stderr(Stdio::from(stderr));
    let mut child = command.spawn().map_err(|error| {
        ReceiptError::Rejected(format!("could not start sandboxed Rattle run: {error}"))
    })?;
    wait_bounded(&mut child, RUN_TIMEOUT)
}

fn wait_bounded(child: &mut Child, timeout: Duration) -> Result<ExitStatus, ReceiptError> {
    let started = Instant::now();
    loop {
        if let Some(status) = child.try_wait().map_err(|error| {
            ReceiptError::Rejected(format!("could not collect Rattle process status: {error}"))
        })? {
            return Ok(status);
        }
        if started.elapsed() >= timeout {
            let _ = child.kill();
            let _ = child.wait();
            return Err(ReceiptError::Rejected(format!(
                "full Rattle run exceeded {} seconds",
                timeout.as_secs()
            )));
        }
        thread::sleep(Duration::from_millis(100));
    }
}

fn validate_full_runner_script(script: &str) -> Result<(), ReceiptError> {
    if script
        .split_whitespace()
        .any(|argument| argument == "--untracked")
    {
        return Err(ReceiptError::Rejected(
            "Rattle runner disables source and interface provenance with --untracked".into(),
        ));
    }
    for required in [
        "set -euo pipefail",
        "--crate-name gap",
        "--library-crates gap",
        "--threads 1",
        "--logic-hashes",
        "RATTLE_ROOT",
        "RATTLE_LOGIC_HASHES",
        "linux_logic.hashes",
        "RATTLE_MIN_TMP_FREE_BYTES=536870912",
        "RATTLE_KEEP_OUTPUT",
        "cleanup_output()",
        "args.extend(b\"--logic\\0\")",
        "snapshot_hsa_input(source, hsa_snapshot_base / name, expected_digest)",
        "\"$rattle_bin\" contracts",
        "\"$rattle_bin\" theorem",
        "\"$hsa_snapshot_root/library_gap.rt\"",
        "--antt \"Lib.antt=$hsa_snapshot_root/Lib.antt\"",
        "--checked-logic",
        "--contracts",
        "--antt",
        "\"$rattle_bin\" logic",
        "\"$rattle_bin\" contracts",
        "\"$rattle_bin\" theorem",
        "\"$rattle_bin\" typing",
        "\"$rattle_bin\" verdict",
        "RATTLE_RESULT=PASS",
        "RATTLE_LOGIC_ROOT_COUNT=42",
        "RATTLE_LOGIC_MANIFEST_SHA256=",
        "RATTLE_VERDICT_SHA256=",
        "RATTLE_VERDICT=",
        "RATTLE_OUTPUT_ERROR=",
        "require_nonempty_artifact \"$out/logic/libraries\" logic",
        "require_nonempty_artifact \"$out/gap.contracts\" contracts",
        "require_nonempty_artifact \"$out/gap.theorem\" theorem",
        "require_nonempty_artifact \"$out/gap.typing\" typing",
        "require_nonempty_artifact \"$out/gap.verdict\" verdict",
    ] {
        if !script.contains(required) {
            return Err(ReceiptError::Rejected(format!(
                "checked Rattle runner is missing required full-pipeline marker {required:?}"
            )));
        }
    }
    for (name, digest) in [
        ("library_gap.rt", EXPECTED_RATTLE_SOURCE_SHA256),
        ("Lib.antt", EXPECTED_ANTT_PROOF_SHA256),
    ] {
        let pin = format!("\"{name}\": \"{digest}\"");
        if !script.contains(&pin) {
            return Err(ReceiptError::Rejected(format!(
                "checked Rattle runner is missing the reviewed HSA input pin for {name}"
            )));
        }
    }
    let stages = ["logic", "contracts", "theorem", "typing", "verdict"];
    let positions = stages
        .iter()
        .map(|stage| script.find(&format!("\"$rattle_bin\" {stage}")))
        .collect::<Option<Vec<_>>>()
        .ok_or_else(|| ReceiptError::Rejected("Rattle stage sequence is incomplete".into()))?;
    if positions.windows(2).any(|pair| pair[0] >= pair[1]) {
        return Err(ReceiptError::Rejected(
            "Rattle stages are not in full checked order".into(),
        ));
    }
    let verdict_pos = positions[4];
    let pass_pos = script.find("RATTLE_RESULT=PASS").unwrap_or(0);
    if pass_pos <= verdict_pos {
        return Err(ReceiptError::Rejected(
            "Rattle runner can report success before the verdict stage".into(),
        ));
    }
    // The reviewed Bash runner uses `${VAR:?message}` for fail-fast input
    // checks. Preserve the forbidden partial-proof checks without treating
    // that shell expansion as an AnTT `?` proof placeholder.
    reject_partial_markers(script)?;
    Ok(())
}

fn reject_unproved_markers(source: &str) -> Result<(), ReceiptError> {
    reject_partial_markers(source)?;
    if source.contains('?') {
        return Err(ReceiptError::Rejected(
            "Rattle source or runner contains an unresolved `?` proof goal".into(),
        ));
    }
    Ok(())
}

fn reject_partial_markers(source: &str) -> Result<(), ReceiptError> {
    let lower = source.to_ascii_lowercase();
    for forbidden in [
        "--only",
        "--unproved",
        "--trial",
        "--no-callees",
        "--unproved-module",
        "--axiom",
        "--sliced",
        "proved = false",
        "prim.axiom",
        "sorry",
        "admit",
        ".dev",
    ] {
        if lower.contains(forbidden) {
            return Err(ReceiptError::Rejected(format!(
                "Rattle source or runner contains forbidden partial/unproved marker {forbidden:?}"
            )));
        }
    }
    Ok(())
}

fn validate_pinned_runner(script_bytes: &[u8]) -> Result<(), ReceiptError> {
    let actual = sha256(script_bytes);
    if actual != EXPECTED_RUNNER_SHA256 {
        return Err(ReceiptError::Rejected(format!(
            "Rattle runner is not the reviewed byte-pinned script (expected {EXPECTED_RUNNER_SHA256}, got {actual})"
        )));
    }
    let script = std::str::from_utf8(script_bytes)
        .map_err(|_| ReceiptError::Rejected("Rattle runner is not valid UTF-8".into()))?;
    validate_full_runner_script(script)
}

fn checked_commands() -> Vec<StageCommand> {
    let common = vec![
        "--crate-name".into(),
        "gap".into(),
        "--library-crates".into(),
        "gap".into(),
        "--threads".into(),
        "1".into(),
        "--logic-hashes".into(),
        "$RATTLE_LOGIC_HASHES".into(),
        "--logic <42 verified name=source-root mappings from RATTLE_ROOT>".into(),
    ];
    let mut checked = common.clone();
    checked.extend(["--checked-logic".into(), "$TMP/hsa-rattle.*/logic".into()]);
    let mut logic = vec!["logic".into()];
    logic.extend(common.clone());
    logic.extend(["--output".into(), "$TMP/hsa-rattle.*/logic".into()]);
    let mut contracts = vec!["contracts".into()];
    contracts.extend(checked.clone());
    contracts.extend([
        "--output".into(),
        "$TMP/hsa-rattle.*/gap.contracts".into(),
        "formal/rattle/src/library_gap.rt".into(),
    ]);
    let mut theorem = vec!["theorem".into()];
    theorem.extend(checked.clone());
    theorem.extend([
        "--output".into(),
        "$TMP/hsa-rattle.*/gap.theorem".into(),
        "--contracts".into(),
        "$TMP/hsa-rattle.*/gap.contracts".into(),
        "--antt".into(),
        "Lib.antt=formal/rattle/proofs/Lib.antt".into(),
        "formal/rattle/src/library_gap.rt".into(),
    ]);
    let mut typing = vec!["typing".into()];
    typing.extend(checked.clone());
    typing.extend([
        "--output".into(),
        "$TMP/hsa-rattle.*/gap.typing".into(),
        "--contracts".into(),
        "$TMP/hsa-rattle.*/gap.contracts".into(),
        "$TMP/hsa-rattle.*/gap.theorem".into(),
    ]);
    let mut verdict = vec!["verdict".into()];
    verdict.extend(checked);
    verdict.extend([
        "--output".into(),
        "$TMP/hsa-rattle.*/gap.verdict".into(),
        "$TMP/hsa-rattle.*/gap.theorem".into(),
    ]);
    [logic, contracts, theorem, typing, verdict]
        .into_iter()
        .zip(["logic", "contracts", "theorem", "typing", "verdict"])
        .map(|(argv_template, stage)| StageCommand {
            stage: stage.into(),
            argv_template,
        })
        .collect()
}

fn parse_pass_output(
    stdout: &str,
    run_dir: &Path,
    expected_logic_hashes_sha256: &str,
) -> Result<(PathBuf, String), ReceiptError> {
    let pass_lines = stdout
        .lines()
        .filter(|line| line.trim() == "RATTLE_RESULT=PASS")
        .count();
    if pass_lines != 1 {
        return Err(ReceiptError::Rejected(
            "checker did not emit exactly one RATTLE_RESULT=PASS marker".into(),
        ));
    }
    let logic_root_lines = stdout
        .lines()
        .filter(|line| line.trim() == "RATTLE_LOGIC_ROOT_COUNT=42")
        .count();
    if logic_root_lines != 1 {
        return Err(ReceiptError::Rejected(
            "checker did not confirm exactly 42 validated Rattle logic roots".into(),
        ));
    }
    let logic_hashes_lines = stdout
        .lines()
        .filter_map(|line| line.trim().strip_prefix("RATTLE_LOGIC_MANIFEST_SHA256="))
        .collect::<Vec<_>>();
    if logic_hashes_lines.len() != 1 || logic_hashes_lines[0] != expected_logic_hashes_sha256 {
        return Err(ReceiptError::Rejected(
            "checker did not report the preflight-validated Rattle logic manifest digest".into(),
        ));
    }
    let verdict_lines = stdout
        .lines()
        .filter_map(|line| line.trim().strip_prefix("RATTLE_VERDICT="))
        .collect::<Vec<_>>();
    if verdict_lines.len() != 1 {
        return Err(ReceiptError::Rejected(
            "checker did not identify exactly one verdict artifact".into(),
        ));
    }
    let verdict = PathBuf::from(verdict_lines[0]);
    let canonical = verdict
        .canonicalize()
        .map_err(|error| io_error(&verdict, error))?;
    if !canonical.starts_with(run_dir) {
        return Err(ReceiptError::Rejected(
            "Rattle verdict artifact escaped the private run directory".into(),
        ));
    }
    if canonical
        .file_name()
        .is_none_or(|name| name != std::ffi::OsStr::new("gap.verdict"))
    {
        return Err(ReceiptError::Rejected(
            "Rattle verdict artifact has an unexpected name".into(),
        ));
    }
    let metadata = fs::symlink_metadata(&canonical).map_err(|error| io_error(&canonical, error))?;
    if !metadata.file_type().is_file() || metadata.len() == 0 {
        return Err(ReceiptError::Rejected(
            "Rattle verdict artifact is not a nonempty regular file".into(),
        ));
    }
    let verdict_digest_lines = stdout
        .lines()
        .filter_map(|line| line.trim().strip_prefix("RATTLE_VERDICT_SHA256="))
        .collect::<Vec<_>>();
    if verdict_digest_lines.len() != 1 || !is_sha256(verdict_digest_lines[0]) {
        return Err(ReceiptError::Rejected(
            "checker did not report exactly one valid verdict artifact digest".into(),
        ));
    }
    let observed_digest = sha256_file(&canonical)?;
    if verdict_digest_lines[0] != observed_digest {
        return Err(ReceiptError::Rejected(
            "checker verdict artifact digest does not match its reported digest".into(),
        ));
    }
    Ok((canonical, observed_digest))
}

fn short_output(bytes: &[u8]) -> String {
    String::from_utf8_lossy(bytes)
        .replace('\n', " ")
        .chars()
        .take(500)
        .collect()
}

fn write_new_receipt(path: &Path, receipt: &RattleReceipt) -> Result<(), ReceiptError> {
    ensure_output_absent(path)?;
    let bytes = serde_json::to_vec_pretty(receipt)?;
    let mut file = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .map_err(|error| io_error(path, error))?;
    if let Err(error) = file.write_all(&bytes).and_then(|_| file.sync_all()) {
        let _ = fs::remove_file(path);
        return Err(io_error(path, error));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(unix)]
    #[test]
    fn bare_rattle_name_resolves_to_first_executable_on_path() {
        use std::os::unix::fs::PermissionsExt;

        let non_executable_dir = tempfile::tempdir().expect("temporary PATH entry");
        let executable_dir = tempfile::tempdir().expect("temporary PATH entry");
        fs::write(non_executable_dir.path().join("rattle"), b"not executable")
            .expect("write non-executable candidate");
        let executable = executable_dir.path().join("rattle");
        fs::write(&executable, b"pinned executable fixture").expect("write executable candidate");
        let mut permissions = fs::metadata(&executable)
            .expect("candidate metadata")
            .permissions();
        permissions.set_mode(0o755);
        fs::set_permissions(&executable, permissions).expect("make candidate executable");

        let search_path = env::join_paths([non_executable_dir.path(), executable_dir.path()])
            .expect("PATH entries join");
        let resolved = resolve_binary_path(Path::new("rattle"), Some(&search_path))
            .expect("resolve executable from PATH");
        assert_eq!(
            resolved,
            fs::canonicalize(executable).expect("canonical executable")
        );
    }

    #[cfg(unix)]
    #[test]
    fn bare_rattle_name_skips_empty_and_non_executable_path_entries() {
        let directory = tempfile::tempdir().expect("temporary PATH entry");
        fs::write(directory.path().join("rattle"), b"not executable")
            .expect("write non-executable candidate");
        let search_path = env::join_paths([Path::new(""), directory.path()]).expect("PATH joins");
        let resolved = resolve_binary_path(Path::new("rattle"), Some(&search_path));
        assert!(matches!(resolved, Err(ReceiptError::Rejected(_))));
    }

    fn example_claim() -> (AuditRecord, ClaimRecord) {
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/library-gap");
        let audit: AuditRecord = serde_json::from_slice(
            &fs::read(root.join("audit.json")).expect("example audit exists"),
        )
        .expect("example audit parses");
        let claim: ClaimRecord = serde_json::from_slice(
            &fs::read(root.join("claims/monday-does-not-entail-tuesday.json"))
                .expect("example claim exists"),
        )
        .expect("example claim parses");
        (audit, claim)
    }

    #[test]
    fn canonical_binding_matches_the_pinned_edge_marker() {
        let (audit, claim) = example_claim();
        let binding = edge_binding(&audit, &claim).expect("the fixture edge is exact");
        let digest = sha256(&serde_json::to_vec(&binding).expect("binding serializes"));
        assert_eq!(digest, EXPECTED_EDGE_BINDING_SHA256);
        assert_eq!(binding.ordered_inputs[0].node_id, INPUT_NODE_ID);
        assert_eq!(binding.target_node_id, TARGET_NODE_ID);
    }

    #[test]
    fn source_marker_must_name_the_same_typed_edge() {
        let marker_block = format!(
            "// HSA_EDGE_BINDING_SHA256={EXPECTED_EDGE_BINDING_SHA256}\n// HSA_CLAIM_ID={CLAIM_ID}\n// HSA_FINDING_ID={FINDING_ID}\n// HSA_LINK_ID={LINK_ID}\n// HSA_INPUT[0]={INPUT_NODE_ID}:atom(0,factual)\n// HSA_TARGET={TARGET_NODE_ID}:atom(1,factual)\n"
        );
        assert!(parse_edge_binding_marker(&marker_block).is_ok());
        assert!(
            parse_edge_binding_marker(&marker_block.replace("atom(0,factual)", "atom(1,factual)"))
                .is_err()
        );
    }

    #[test]
    fn reviewed_rattle_and_antt_sources_are_exactly_pinned() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("formal/rattle");
        let source = fs::read(root.join("src/library_gap.rt")).expect("Rattle source exists");
        let proof = fs::read(root.join("proofs/Lib.antt")).expect("AnTT proof exists");
        assert!(
            validate_pinned_source_hash(
                &source,
                EXPECTED_RATTLE_SOURCE_SHA256,
                "changed Rattle source",
            )
            .is_ok()
        );
        assert!(
            validate_pinned_source_hash(&proof, EXPECTED_ANTT_PROOF_SHA256, "changed AnTT proof",)
                .is_ok()
        );

        let mut changed_source = source;
        changed_source.extend_from_slice(b"// same edge marker, different source bytes\n");
        assert!(
            validate_pinned_source_hash(
                &changed_source,
                EXPECTED_RATTLE_SOURCE_SHA256,
                "changed Rattle source",
            )
            .is_err()
        );
        let mut changed_proof = proof;
        changed_proof.extend_from_slice(b"-- changed proof bytes\n");
        assert!(
            validate_pinned_source_hash(
                &changed_proof,
                EXPECTED_ANTT_PROOF_SHA256,
                "changed AnTT proof",
            )
            .is_err()
        );
        let binding = check_rattle_source_binding(&root).expect("reviewed sources bind to edge");
        assert_eq!(binding.edge_binding_sha256, EXPECTED_EDGE_BINDING_SHA256);
        assert_eq!(binding.proof.sha256, EXPECTED_ANTT_PROOF_SHA256);
        assert_eq!(binding.proof.theorem_name, EXPECTED_PROOF_THEOREM_NAME);
        assert_eq!(
            binding.proof.theorem_statement,
            EXPECTED_PROOF_THEOREM_STATEMENT
        );
        assert_eq!(
            binding.proof.contract_needs_module,
            EXPECTED_PROOF_CONTRACT_NEEDS_MODULE
        );
        assert_eq!(
            binding.proof.contract_needs_types,
            EXPECTED_PROOF_CONTRACT_NEEDS_TYPES
                .iter()
                .map(|name| (*name).to_owned())
                .collect::<Vec<_>>()
        );
        assert_eq!(
            binding.proof.contract_goal_names,
            EXPECTED_PROOF_CONTRACT_GOAL_NAMES
                .iter()
                .map(|name| (*name).to_owned())
                .collect::<Vec<_>>()
        );
    }

    #[test]
    fn exact_proof_statement_binds_expected_contract_and_model_bundle() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("formal/rattle/proofs/Lib.antt");
        let proof = fs::read_to_string(root).expect("reviewed proof source exists");
        assert!(validate_exact_proof_statement(&proof).is_ok());

        let unrelated = proof.replace(
            &format!(
                "pub {EXPECTED_PROOF_THEOREM_NAME} {{𝓁}} :\n  {EXPECTED_PROOF_THEOREM_STATEMENT}"
            ),
            &format!("pub unrelated_valid_theorem {{𝓁}} :\n  {EXPECTED_PROOF_THEOREM_STATEMENT}"),
        );
        assert!(validate_exact_proof_statement(&unrelated).is_err());
    }

    fn valid_logic_hash_manifest() -> String {
        EXPECTED_LOGIC_ROOT_NAMES
            .iter()
            .map(|name| format!("{name} {} src/Lib.antt\n", "a".repeat(64)))
            .collect()
    }

    #[test]
    fn logic_hash_manifest_requires_42_unique_well_formed_roots() {
        let manifest = valid_logic_hash_manifest();
        let roots =
            parse_logic_hash_manifest(manifest.as_bytes()).expect("manifest is well formed");
        assert_eq!(roots.len(), EXPECTED_LOGIC_ROOT_COUNT);
        assert_eq!(roots[0].source_origin, "rattle_workspace_symlink");
        assert_eq!(roots[16].name, "RattleCallTable");
        assert_eq!(roots[16].source_origin, "generated_bazel_external");
        assert_eq!(roots[17].source_origin, "rattle_source_tree");
        assert_eq!(roots[33].source_origin, "rattle_workspace_symlink");
        assert_eq!(roots[37].source_origin, "rattle_workspace_symlink");

        let too_few = manifest
            .lines()
            .take(EXPECTED_LOGIC_ROOT_COUNT - 1)
            .collect::<Vec<_>>()
            .join("\n")
            + "\n";
        assert!(parse_logic_hash_manifest(too_few.as_bytes()).is_err());

        let wrong_order = manifest.replacen("native", "not_native", 1);
        assert!(parse_logic_hash_manifest(wrong_order.as_bytes()).is_err());

        let unsafe_path = manifest.replacen("src/Lib.antt", "../outside.antt", 1);
        assert!(parse_logic_hash_manifest(unsafe_path.as_bytes()).is_err());

        let malformed_hash = manifest.replacen(&"a".repeat(64), &"A".repeat(64), 1);
        assert!(parse_logic_hash_manifest(malformed_hash.as_bytes()).is_err());
    }

    #[cfg(unix)]
    #[test]
    fn bazel_manifest_symlink_resolves_to_a_regular_file() {
        use std::os::unix::fs::symlink;

        let root = tempfile::tempdir().expect("temporary Rattle root");
        let output = tempfile::tempdir().expect("temporary Bazel output root");
        let target = output.path().join("linux_logic.hashes");
        fs::write(&target, valid_logic_hash_manifest()).expect("manifest target exists");
        let configured = root.path().join("bazel-bin/bazel/linux_logic.hashes");
        fs::create_dir_all(configured.parent().expect("manifest parent"))
            .expect("create Bazel output symlink parent");
        symlink(&target, &configured).expect("Bazel manifest symlink created");

        let resolved = resolve_logic_hashes_path(root.path(), &configured)
            .expect("Bazel symlink resolves to the generated manifest");
        assert_eq!(
            resolved,
            target.canonicalize().expect("target canonicalizes")
        );
    }

    #[test]
    fn changed_link_target_is_rejected() {
        let (_audit, mut claim) = example_claim();
        let link = claim
            .argument_chain
            .iter_mut()
            .find(|link| link.id == LINK_ID)
            .expect("fixture link exists");
        link.to = "library-opens-both-days".into();
        let audit = example_claim().0;
        assert!(edge_binding(&audit, &claim).is_err());
    }

    #[test]
    fn partial_or_unproved_runner_is_rejected() {
        let script = "set -euo pipefail\nRATTLE_ROOT RATTLE_LOGIC_HASHES linux_logic.hashes\n--crate-name gap --library-crates gap --threads 1 --logic-hashes\nargs.extend(b\"--logic\\0\")\n--checked-logic --contracts --antt\n\"$rattle_bin\" logic\n\"$rattle_bin\" contracts\n\"$rattle_bin\" theorem\n\"$rattle_bin\" typing\n\"$rattle_bin\" verdict --only\nRATTLE_RESULT=PASS RATTLE_LOGIC_ROOT_COUNT=42 RATTLE_LOGIC_MANIFEST_SHA256= RATTLE_VERDICT=\n";
        assert!(validate_full_runner_script(script).is_err());
    }

    #[test]
    fn runner_tampering_cannot_spoof_a_pass_marker() {
        let directory = tempfile::tempdir().expect("temporary directory");
        let verdict = directory.path().join("gap.verdict");
        fs::write(&verdict, b"fake").expect("write fake verdict");
        let spoofed_runner = b"printf 'RATTLE_RESULT=PASS\\nRATTLE_VERDICT=%s\\n' gap.verdict";
        assert!(validate_pinned_runner(spoofed_runner).is_err());
    }

    #[test]
    fn reviewed_runner_bytes_match_pin_and_full_pipeline_contract() {
        let runner = Path::new(env!("CARGO_MANIFEST_DIR")).join("formal/rattle/verify.sh");
        let bytes = fs::read(&runner).expect("reviewed Rattle runner exists");
        assert_eq!(sha256(&bytes), EXPECTED_RUNNER_SHA256);
        validate_pinned_runner(&bytes).expect("reviewed runner has the full checked pipeline");
    }

    #[test]
    fn fake_system_tool_paths_do_not_match_the_pinned_absolute_paths() {
        let directory = tempfile::tempdir().expect("temporary directory");
        let fake_bwrap = directory.path().join("bwrap");
        let fake_git = directory.path().join("git");
        fs::write(&fake_bwrap, b"#!/bin/sh\nexit 0\n").expect("write fake bwrap");
        fs::write(&fake_git, b"#!/bin/sh\nexit 0\n").expect("write fake git");

        let bwrap_error = pinned_system_binary(
            &fake_bwrap,
            PINNED_BWRAP_PATH,
            EXPECTED_BWRAP_BINARY_SHA256,
            "Bubblewrap",
        )
        .expect_err("fake bwrap path is not the pinned absolute path");
        let git_error = pinned_system_binary(
            &fake_git,
            PINNED_GIT_PATH,
            EXPECTED_GIT_BINARY_SHA256,
            "Git",
        )
        .expect_err("fake git path is not the pinned absolute path");

        assert!(bwrap_error.to_string().contains(PINNED_BWRAP_PATH));
        assert!(git_error.to_string().contains(PINNED_GIT_PATH));
        assert!(Path::new(PINNED_BWRAP_PATH).is_absolute());
        assert!(Path::new(PINNED_GIT_PATH).is_absolute());
    }

    #[cfg(unix)]
    #[test]
    fn fixed_tool_paths_ignore_path_first_fake_binaries() {
        use std::os::unix::fs::PermissionsExt;

        let directory = tempfile::tempdir().expect("temporary directory");
        for name in ["bwrap", "git"] {
            let fake = directory.path().join(name);
            fs::write(&fake, b"#!/bin/sh\nexit 99\n").expect("write fake PATH executable");
            let mut permissions = fs::metadata(&fake)
                .expect("read fake metadata")
                .permissions();
            permissions.set_mode(0o755);
            fs::set_permissions(&fake, permissions).expect("make fake executable");
        }

        let output = Command::new(env::current_exe().expect("current test executable"))
            .args([
                "--exact",
                "rattle_receipt::tests::pinned_system_tool_path_probe",
                "--nocapture",
            ])
            .env_clear()
            .env("PATH", directory.path())
            .env("HSA_TEST_PINNED_TOOL_PATH_PROBE", "1")
            .output()
            .expect("run fixed-path probe with a hostile PATH");
        assert!(
            output.status.success(),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
        let stdout = String::from_utf8_lossy(&output.stdout);
        assert!(stdout.contains(PINNED_BWRAP_PATH), "{stdout}");
        assert!(stdout.contains(PINNED_GIT_PATH), "{stdout}");
        assert!(
            !stdout.contains(directory.path().to_string_lossy().as_ref()),
            "{stdout}"
        );
    }

    #[cfg(unix)]
    #[test]
    fn pinned_system_tool_path_probe() {
        if env::var_os("HSA_TEST_PINNED_TOOL_PATH_PROBE").is_some() {
            println!("{}", pinned_bwrap_path().display());
            println!("{}", pinned_git_path().display());
        }
    }

    #[test]
    fn pinned_system_binary_checks_both_matching_and_mismatched_hashes() {
        let directory = tempfile::tempdir().expect("temporary directory");
        let binary = directory.path().join("trusted-test-tool");
        fs::write(&binary, b"reviewed test tool bytes").expect("write test tool");
        let expected_path = binary.to_str().expect("temporary path is UTF-8");
        let expected_sha256 = sha256_file(&binary).expect("hash test tool");

        assert_eq!(
            pinned_system_binary(&binary, expected_path, &expected_sha256, "test tool")
                .expect("matching path and digest accepted"),
            binary
        );
        assert!(
            pinned_system_binary(&binary, expected_path, &"0".repeat(64), "test tool").is_err()
        );
    }

    #[test]
    fn pass_output_must_name_a_verdict_inside_the_run_directory() {
        let directory = tempfile::tempdir().expect("temporary directory");
        let verdict = directory.path().join("gap.verdict");
        fs::write(&verdict, b"checked").expect("write verdict");
        let expected_manifest_sha256 = "a".repeat(64);
        let verdict_sha256 = sha256_file(&verdict).expect("hash verdict");
        let output = format!(
            "RATTLE_RESULT=PASS\nRATTLE_LOGIC_ROOT_COUNT=42\nRATTLE_LOGIC_MANIFEST_SHA256={expected_manifest_sha256}\nRATTLE_VERDICT_SHA256={verdict_sha256}\nRATTLE_VERDICT={}\n",
            verdict.display(),
        );
        assert!(parse_pass_output(&output, directory.path(), &expected_manifest_sha256).is_ok());
        let wrong_manifest = output.replace(&expected_manifest_sha256, &"b".repeat(64));
        assert!(
            parse_pass_output(&wrong_manifest, directory.path(), &expected_manifest_sha256)
                .is_err()
        );
        let wrong_verdict = output.replace(&verdict_sha256, &"b".repeat(64));
        assert!(
            parse_pass_output(&wrong_verdict, directory.path(), &expected_manifest_sha256).is_err()
        );
        let missing_verdict_digest =
            output.replace(&format!("RATTLE_VERDICT_SHA256={verdict_sha256}\n"), "");
        assert!(
            parse_pass_output(
                &missing_verdict_digest,
                directory.path(),
                &expected_manifest_sha256,
            )
            .is_err()
        );
        let outside = tempfile::NamedTempFile::new().expect("outside artifact");
        let output = format!(
            "RATTLE_RESULT=PASS\nRATTLE_LOGIC_ROOT_COUNT=42\nRATTLE_LOGIC_MANIFEST_SHA256={expected_manifest_sha256}\nRATTLE_VERDICT_SHA256={}\nRATTLE_VERDICT={}\n",
            "c".repeat(64),
            outside.path().display()
        );
        assert!(parse_pass_output(&output, directory.path(), &expected_manifest_sha256).is_err());
    }

    fn assert_schema_required_matches(
        schema: &serde_json::Value,
        pointer: &str,
        value: &serde_json::Value,
    ) {
        let required = schema
            .pointer(&format!("{pointer}/required"))
            .and_then(serde_json::Value::as_array)
            .expect("schema object has required fields")
            .iter()
            .map(|field| {
                field
                    .as_str()
                    .expect("required field is a string")
                    .to_owned()
            })
            .collect::<std::collections::BTreeSet<_>>();
        let actual = value
            .as_object()
            .expect("serialized struct is an object")
            .keys()
            .cloned()
            .collect::<std::collections::BTreeSet<_>>();
        assert_eq!(required, actual, "schema fields differ at {pointer}");
    }

    #[test]
    fn receipt_serde_fields_match_schema_and_tracked_provenance_limit_is_explicit() {
        let source = SourceDigest {
            path: "formal/rattle/src/library_gap.rt".into(),
            sha256: EXPECTED_RATTLE_SOURCE_SHA256.into(),
        };
        let logic_root = LogicRootIdentity {
            name: "std".into(),
            declared_sha256: "a".repeat(64),
            source_files: vec!["src/Lib.antt".into()],
            source_origin: "rattle_workspace_symlink".into(),
        };
        let logic_inputs = RattleLogicInputs {
            root_env: "RATTLE_ROOT".into(),
            source_commit: REVIEWED_RATTLE_SOURCE_COMMIT.into(),
            root_metadata_files: vec![SourceDigest {
                path: "bazel/BUILD.bazel".into(),
                sha256: "b".repeat(64),
            }],
            root_metadata_sha256: "c".repeat(64),
            logic_hashes_env: "RATTLE_LOGIC_HASHES".into(),
            logic_hashes_path: "bazel-bin/bazel/linux_logic.hashes".into(),
            logic_hashes_sha256: "d".repeat(64),
            logic_roots: vec![logic_root],
            root_path: PathBuf::from("/rattle"),
            logic_hashes_absolute_path: PathBuf::from("/rattle/bazel-bin/bazel/linux_logic.hashes"),
        };
        let edge = EdgeInput {
            node_id: INPUT_NODE_ID.into(),
            formula: Formula::Atom {
                id: 0,
                modality: halacha_verifier::Modality::Factual,
            },
        };
        let proof_binding = ProofBinding {
            path: "formal/rattle/proofs/Lib.antt".into(),
            sha256: EXPECTED_ANTT_PROOF_SHA256.into(),
            theorem_name: EXPECTED_PROOF_THEOREM_NAME.into(),
            theorem_statement: EXPECTED_PROOF_THEOREM_STATEMENT.into(),
            contract_needs_module: EXPECTED_PROOF_CONTRACT_NEEDS_MODULE.into(),
            contract_needs_types: EXPECTED_PROOF_CONTRACT_NEEDS_TYPES
                .iter()
                .map(|name| (*name).into())
                .collect(),
            contract_goal_names: EXPECTED_PROOF_CONTRACT_GOAL_NAMES
                .iter()
                .map(|name| (*name).into())
                .collect(),
            edge_binding_sha256: EXPECTED_EDGE_BINDING_SHA256.into(),
        };
        let receipt = RattleReceipt {
            schema_version: 1,
            receipt_type: "hsa-rattle-synthetic-edge".into(),
            status: "checker_passed_for_research_only".into(),
            authority: "non_authoritative_research_only".into(),
            generated_at_unix_seconds: 0,
            package: PackageIdentity {
                sha256: "e".repeat(64),
            },
            claim: ClaimIdentity {
                path: "claims/monday-does-not-entail-tuesday.json".into(),
                sha256: "f".repeat(64),
                claim_id: CLAIM_ID.into(),
                finding_id: FINDING_ID.into(),
                link_id: LINK_ID.into(),
                ordered_inputs: vec![edge],
                target_node_id: TARGET_NODE_ID.into(),
                target_formula: Formula::Atom {
                    id: 1,
                    modality: halacha_verifier::Modality::Factual,
                },
                edge_binding_sha256: EXPECTED_EDGE_BINDING_SHA256.into(),
            },
            rattle_source_files: vec![source],
            rattle_source_tree_sha256: "1".repeat(64),
            rattle_logic_inputs: logic_inputs,
            proof_binding,
            toolchain: ToolchainIdentity {
                reviewed_source_commit: REVIEWED_RATTLE_SOURCE_COMMIT.into(),
                compiler_source_commit: REVIEWED_COMPILER_SOURCE_COMMIT.into(),
                bootstrap_compiler_cache_key: BOOTSTRAP_COMPILER_CACHE_KEY.into(),
                build_id: RATTLE_BUILD_ID.into(),
                binary_sha256: EXPECTED_RATTLE_BINARY_SHA256.into(),
                identity_basis: TOOLCHAIN_IDENTITY_BASIS.into(),
            },
            checked_run: CheckedRun {
                entrypoint: "formal/rattle/verify.sh".into(),
                entrypoint_sha256: "2".repeat(64),
                timeout_seconds: RUN_TIMEOUT.as_secs(),
                commands: checked_commands(),
                sandbox: SandboxIdentity {
                    program: "bubblewrap".into(),
                    binary_sha256: "3".repeat(64),
                    version: "bubblewrap 0.0".into(),
                    argv_template: sandbox_argv_template(),
                },
                checker_output: CheckerOutput {
                    exit_code: 0,
                    pass_marker: "RATTLE_RESULT=PASS".into(),
                    logic_root_count: EXPECTED_LOGIC_ROOT_COUNT as u8,
                    logic_hashes_sha256: "d".repeat(64),
                    stdout_sha256: "4".repeat(64),
                    stderr_sha256: "5".repeat(64),
                    verdict_sha256: "6".repeat(64),
                },
            },
            limitations: RECEIPT_LIMITATIONS
                .iter()
                .map(|text| (*text).into())
                .collect(),
        };
        let receipt_value = serde_json::to_value(receipt).expect("receipt serializes");
        assert!(checked_commands().iter().all(|stage| {
            !stage
                .argv_template
                .iter()
                .any(|argument| argument == "--untracked")
        }));
        let schema_path =
            Path::new(env!("CARGO_MANIFEST_DIR")).join("schema/rattle-receipt-v1.schema.json");
        let schema: serde_json::Value =
            serde_json::from_slice(&fs::read(&schema_path).expect("receipt schema exists"))
                .expect("receipt schema is valid JSON");

        let source_pins = schema
            .pointer("/properties/rattle_source_files/allOf")
            .and_then(serde_json::Value::as_array)
            .expect("Rattle source pins are an allOf array");
        for (path, expected_sha256) in [
            (
                "formal/rattle/src/library_gap.rt",
                EXPECTED_RATTLE_SOURCE_SHA256,
            ),
            ("formal/rattle/proofs/Lib.antt", EXPECTED_ANTT_PROOF_SHA256),
            ("formal/rattle/verify.sh", EXPECTED_RUNNER_SHA256),
        ] {
            let matching_pins = source_pins
                .iter()
                .filter(|pin| {
                    pin.pointer("/contains/properties/path/const")
                        .and_then(serde_json::Value::as_str)
                        == Some(path)
                })
                .collect::<Vec<_>>();
            assert_eq!(matching_pins.len(), 1, "schema pin count for {path}");
            assert_eq!(
                matching_pins[0]
                    .pointer("/contains/properties/sha256/const")
                    .and_then(serde_json::Value::as_str),
                Some(expected_sha256),
                "schema hash pin for {path}"
            );
        }

        assert_schema_required_matches(&schema, "", &receipt_value);
        assert_schema_required_matches(
            &schema,
            "/properties/rattle_logic_inputs",
            &receipt_value["rattle_logic_inputs"],
        );
        assert_schema_required_matches(
            &schema,
            "/$defs/logic_root",
            &receipt_value["rattle_logic_inputs"]["logic_roots"][0],
        );
        assert_schema_required_matches(
            &schema,
            "/properties/rattle_logic_inputs/properties/root_metadata_files/items",
            &receipt_value["rattle_logic_inputs"]["root_metadata_files"][0],
        );
        assert_schema_required_matches(
            &schema,
            "/properties/rattle_source_files/items",
            &receipt_value["rattle_source_files"][0],
        );
        assert_schema_required_matches(
            &schema,
            "/properties/proof_binding",
            &receipt_value["proof_binding"],
        );
        assert_eq!(
            receipt_value["proof_binding"]["contract_needs_types"],
            serde_json::json!(EXPECTED_PROOF_CONTRACT_NEEDS_TYPES)
        );
        assert_eq!(
            receipt_value["proof_binding"]["contract_goal_names"],
            serde_json::json!(EXPECTED_PROOF_CONTRACT_GOAL_NAMES)
        );
        assert_schema_required_matches(
            &schema,
            "/properties/checked_run/properties/checker_output",
            &receipt_value["checked_run"]["checker_output"],
        );
        let limitations_schema = schema
            .pointer("/properties/limitations")
            .expect("limitations schema");
        assert_eq!(limitations_schema["minItems"], RECEIPT_LIMITATIONS.len());
        assert_eq!(limitations_schema["maxItems"], RECEIPT_LIMITATIONS.len());
        assert_eq!(
            limitations_schema["prefixItems"][2]["const"],
            RECEIPT_LIMITATIONS[2]
        );
        assert_eq!(
            schema.pointer(
                "/properties/rattle_logic_inputs/properties/logic_roots/prefixItems/0/allOf/1/properties/source_origin/const"
            ),
            Some(&serde_json::Value::String(
                "rattle_workspace_symlink".into()
            ))
        );
        for (index, name) in EXPECTED_LOGIC_ROOT_NAMES.iter().enumerate() {
            let source_origin = if *name == "RattleCallTable" {
                "generated_bazel_external"
            } else if RATTLE_WORKSPACE_SYMLINK_ROOT_NAMES.contains(name) {
                "rattle_workspace_symlink"
            } else {
                "rattle_source_tree"
            };
            assert_eq!(
                schema.pointer(&format!(
                    "/properties/rattle_logic_inputs/properties/logic_roots/prefixItems/{index}/allOf/1/properties/name/const"
                )),
                Some(&serde_json::Value::String((*name).into()))
            );
            assert_eq!(
                schema.pointer(&format!(
                    "/properties/rattle_logic_inputs/properties/logic_roots/prefixItems/{index}/allOf/1/properties/source_origin/const"
                )),
                Some(&serde_json::Value::String(source_origin.into()))
            );
        }
        for (index, limitation) in RECEIPT_LIMITATIONS.iter().enumerate() {
            assert_eq!(
                limitations_schema["prefixItems"][index]["const"],
                *limitation
            );
        }
    }

    #[test]
    fn existing_receipt_path_is_rejected_without_overwrite() {
        let directory = tempfile::tempdir().expect("temporary directory");
        let output = directory.path().join("receipt.json");
        fs::write(&output, b"keep").expect("seed existing receipt");
        assert!(ensure_output_absent(&output).is_err());
        assert_eq!(fs::read(output).expect("existing output remains"), b"keep");
    }
}
