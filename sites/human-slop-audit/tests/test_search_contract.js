const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const appPath = path.resolve(__dirname, "../dist/app.js");
const app = fs.readFileSync(appPath, "utf8");
for (const limit of [
  /const maxGraphSourceIdsPerEdge = 128;/,
  /const maxGraphSourceReferences = 4096;/,
  /const maxGraphLabelBytes = 4096;/,
  /const maxGraphTotalLabelBytes = 128 \* 1024;/,
  /const maxGraphCacheBytes = 8 \* 1024 \* 1024;/,
  /const maxConcurrentGraphLoads = 4;/
]) assert.match(app, limit, "browser graph capacity limit is present");

function extractFunction(name) {
  let start = app.indexOf("  function " + name + "(");
  if (start === -1) start = app.indexOf("  async function " + name + "(");
  assert.notEqual(start, -1, "" + name + " helper exists");
  const boundary = /\n  }\n  (?:async )?function /.exec(app.slice(start));
  assert.ok(boundary, "" + name + " helper has a top-level closing brace");
  return app.slice(start, start + boundary.index + 4);
}

const matcherSource = extractFunction("matchesAllTerms");
const matchesAllTerms = new Function("language", `${matcherSource}; return matchesAllTerms;`)("en");
assert.equal(matchesAllTerms("Etzion Orach Chaim Siman 217", "siman etzion"), true);
assert.equal(matchesAllTerms("Etzion Orach Chaim Siman 217", "siman berakhot"), false);
assert.equal(matchesAllTerms("source author evidence", "  author   source "), true);
assert.equal(matchesAllTerms("הלכה תשובה סימן", "סימן הלכה", "he"), true);

const allTermsCallCount = app.match(/matchesAllTerms\(searchable, needle, language\)/g)?.length || 0;
assert.equal(allTermsCallCount, 2, "audit and queue searches both use the shared all-terms matcher");
assert.match(app, /source_text_provider: "Source text provider"/);
assert.match(app, /source_text_provider: "ספק הטקסט המקורי"/);

const sha = "a".repeat(64);
const item = { id: "audit_one", package: { sha256: sha } };
const finding = { id: "finding_one" };
const row = {
  audit_id: item.id,
  claim_id: "package_claim_217",
  finding_id: finding.id,
  source_package_sha256: sha,
  verifier_report_sha256: "b".repeat(64),
  graph_sha256: "c".repeat(64),
  graph_json_url: "/graphs/claim-one/graph.json",
  graph_json_sha256: "d".repeat(64),
  graph_mermaid_url: "/graphs/claim-one/graph.mmd",
  graph_mermaid_sha256: "e".repeat(64)
};
const safeUrl = new Function("", `${extractFunction("isSafeGraphAssetUrl")}; return isSafeGraphAssetUrl;`)();
assert.equal(safeUrl(row.graph_json_url, "https://site.example"), true);
assert.equal(safeUrl(row.graph_mermaid_url, "https://site.example"), true);
for (const url of [
  "https://evil.example/graphs/graph.json",
  "//evil.example/graphs/graph.json",
  "/graphs/%2e%2e/private.json",
  "/graphs/../private.json",
  "/graphs/graph.json?download=1",
  "/graphs/graph.json#fragment",
  "/graph/graph.json",
  "/graphs//graph.json"
]) assert.equal(safeUrl(url, "https://site.example"), false, "unsafe graph URL rejected: " + url);

const findMatch = new Function("", `${extractFunction("findVisualizationMatch")}; return findVisualizationMatch;`)();
assert.notEqual(row.claim_id, finding.id, "package claim ID can differ from the audit finding ID");
assert.deepEqual(findMatch([row], item, finding), { row, reason: "matched" });
assert.equal(findMatch([{ ...row, source_package_sha256: "f".repeat(64) }], item, finding).reason, "package");
assert.equal(findMatch([{ ...row, finding_id: "different_finding" }], item, finding).reason, "missing");
assert.equal(findMatch([row, { ...row, graph_json_url: "/graphs/claim-one/other.json" }], item, finding).reason, "duplicate");

const graph = {
  schema_version: 1,
  audit_id: item.id,
  claim_id: row.claim_id,
  finding_id: finding.id,
  source_package_sha256: sha,
  verifier_report_sha256: row.verifier_report_sha256,
  graph_sha256: row.graph_sha256
};
const bindingMatches = new Function("", `${extractFunction("graphBindingMatches")}; return graphBindingMatches;`)();
assert.equal(bindingMatches(graph, row, item, finding), true);
for (const [key, value] of [
  ["audit_id", "audit_two"],
  ["claim_id", "claim_two"],
  ["finding_id", "finding_two"],
  ["source_package_sha256", "f".repeat(64)],
  ["verifier_report_sha256", "f".repeat(64)],
  ["graph_sha256", "f".repeat(64)]
]) assert.equal(bindingMatches({ ...graph, [key]: value }, row, item, finding), false, "graph binding rejects " + key + " mismatch");

const graphCacheKey = new Function("", `${extractFunction("graphLoadCacheKey")}; return graphLoadCacheKey;`)();
const sameFileDifferentBinding = { ...row, claim_id: "package_claim_218" };
assert.equal(sameFileDifferentBinding.graph_json_url, row.graph_json_url);
assert.equal(sameFileDifferentBinding.graph_json_sha256, row.graph_json_sha256);
assert.notEqual(
  graphCacheKey(row, item, finding),
  graphCacheKey(sameFileDifferentBinding, item, finding),
  "same URL and file digest with different graph bindings cannot reuse a validated cache entry"
);

const isSha = new Function("", `${extractFunction("isSha256")}; return isSha256;`)();
const signedReviewRow = {
  audit_id: "audit_one",
  package_sha256: sha,
  reviewer_registry_sha256: "b".repeat(64),
  bundle_url: "/reviews/audit_one.json",
  bundle_sha256: "c".repeat(64)
};
const signedReviewManifest = {
  schema_version: 1,
  record_type: "public_review_manifest",
  audits: [signedReviewRow]
};
const isReviewAuditId = new Function(
  "claimIdPattern",
  `${extractFunction("isReviewAuditId")}; return isReviewAuditId;`
)(/^[a-z][a-z0-9_-]{0,79}(?![\s\S])/);
assert.equal(isReviewAuditId("audit_one"), true);
assert.equal(isReviewAuditId("audit_one\n"), false, "shared audit ID predicate rejects a trailing line terminator");
const validReviewManifest = new Function(
  "hasExactObjectKeys",
  "isReviewAuditId",
  "isSha256",
  `${extractFunction("validReviewManifest")}; return validReviewManifest;`
)(
  new Function("", `${extractFunction("hasExactObjectKeys")}; return hasExactObjectKeys;`)(),
  isReviewAuditId,
  isSha
);
assert.equal(validReviewManifest(signedReviewManifest), signedReviewManifest, "valid public review manifest is accepted");
for (const invalidManifest of [
  { ...signedReviewManifest, schema_version: 2 },
  { ...signedReviewManifest, record_type: "other" },
  { ...signedReviewManifest, extra: "unexpected" },
  { ...signedReviewManifest, audits: [{ ...signedReviewRow, bundle_url: "//evil.example/reviews/audit_one.json" }] },
  { ...signedReviewManifest, audits: [{ ...signedReviewRow, package_sha256: "not-a-digest" }] },
  { ...signedReviewManifest, audits: [{ ...signedReviewRow, extra: "unexpected" }] },
  { ...signedReviewManifest, audits: [{ ...signedReviewRow, audit_id: "audit_one\n", bundle_url: "/reviews/audit_one\n.json" }] },
  { ...signedReviewManifest, audits: [signedReviewRow, { ...signedReviewRow }] },
  { ...signedReviewManifest, audits: [{ ...signedReviewRow, audit_id: "audit_zero", bundle_url: "/reviews/audit_zero.json" }, { ...signedReviewRow, audit_id: "audit_two", bundle_url: "/reviews/audit_two.json" }] }
]) assert.throws(() => validReviewManifest(invalidManifest), /Invalid|not sorted/);
const findReviewManifestMatch = new Function("", `${extractFunction("findReviewManifestMatch")}; return findReviewManifestMatch;`)();
assert.deepEqual(findReviewManifestMatch([signedReviewRow], item), { row: signedReviewRow, reason: "matched" }, "review row binds to the exact audit and package digest");
assert.equal(findReviewManifestMatch([{ ...signedReviewRow, package_sha256: "d".repeat(64) }], item).reason, "package", "review row with a different package digest cannot match");
assert.equal(findReviewManifestMatch([{ ...signedReviewRow, audit_id: "audit_two" }], item).reason, "missing", "review row for another audit cannot match");
const validateReviewManifestAuditBindings = new Function(
  "findReviewManifestMatch",
  `${extractFunction("validateReviewManifestAuditBindings")}; return validateReviewManifestAuditBindings;`
)(findReviewManifestMatch);
assert.equal(validateReviewManifestAuditBindings(signedReviewManifest, [item]), signedReviewManifest, "manifest covers the exact public audit feed with matching package digest");
assert.throws(() => validateReviewManifestAuditBindings(signedReviewManifest, []), /do not match/);
assert.throws(() => validateReviewManifestAuditBindings(signedReviewManifest, [{ id: item.id, package: { sha256: "d".repeat(64) } }]), /package digest/);

const validateGraphShape = new Function(
  "graphBindingMatches",
  "isSha256",
  "maxGraphRecords",
  "maxGraphSourceIdsPerEdge",
  "maxGraphSourceReferences",
  "maxGraphLabelBytes",
  "maxGraphTotalLabelBytes",
  `${extractFunction("addGraphLabelBytes")}\n${extractFunction("validateGraphShape")}; return validateGraphShape;`
)(bindingMatches, isSha, 500, 128, 4096, 4096, 128 * 1024);
const claimNodeId = "n_" + "1".repeat(64);
const findingNodeId = "n_" + "2".repeat(64);
const premiseNodeId = "n_" + "3".repeat(64);
const secondPremiseNodeId = "n_" + "4".repeat(64);
const findingEdgeId = "e_" + "5".repeat(64);
const inferenceEdgeId = "e_" + "6".repeat(64);
const passageNodeId = "n_" + "7".repeat(64);
const atomNodeId = "n_" + "8".repeat(64);
const graphNode = (id, kind) => ({ id, kind, label: { en: kind, he: kind }, canonical_ref: "fixture:" + kind });
const graphProjection = {
  ...graph,
  projection_id: "g_" + "7".repeat(64),
  nodes: [
    graphNode(claimNodeId, "claim"),
    graphNode(findingNodeId, "finding"),
    graphNode(premiseNodeId, "premise"),
    graphNode(secondPremiseNodeId, "premise"),
    graphNode(passageNodeId, "passage"),
    graphNode(atomNodeId, "atom")
  ],
  edges: [
    { id: findingEdgeId, kind: "finding_for_claim", from: [claimNodeId], to: findingNodeId, canonical_ref: "fixture:finding" },
    { id: inferenceEdgeId, kind: "inference", from: [premiseNodeId, secondPremiseNodeId], to: claimNodeId, label: { en: "Together they support it", he: "יחד הם תומכים בכך" }, canonical_ref: "fixture:inference" },
    { id: "e_" + "9".repeat(64), kind: "passage_supports_premise", from: [passageNodeId], to: premiseNodeId, canonical_ref: "fixture:passage" },
    { id: "e_" + "a".repeat(64), kind: "formula_uses_atom", from: [premiseNodeId], to: atomNodeId, canonical_ref: "fixture:atom" }
  ]
};
assert.equal(validateGraphShape(graphProjection, row, item, finding).size, 6);
assert.throws(() => validateGraphShape({ ...graphProjection, nodes: [], edges: [] }, row, item, finding), /Incomplete graph projection/, "empty graph projection rejected");
assert.throws(() => validateGraphShape({ ...graphProjection, edges: graphProjection.edges.filter(edge => edge.kind !== "inference") }, row, item, finding), /Incomplete graph projection/, "projection without inference rejected");
assert.throws(() => validateGraphShape({ ...graphProjection, edges: graphProjection.edges.filter(edge => edge.kind !== "passage_supports_premise") }, row, item, finding), /exactly one premise edge/, "unbound passage node rejected");
assert.throws(() => validateGraphShape({ ...graphProjection, edges: graphProjection.edges.filter(edge => edge.kind !== "formula_uses_atom") }, row, item, finding), /not used by any formula/, "unused formula atom rejected");
assert.throws(() => validateGraphShape({
  ...graphProjection,
  edges: [graphProjection.edges[0], { ...graphProjection.edges[1], from: [premiseNodeId, premiseNodeId] }]
}, row, item, finding), /source list/, "repeated inference source rejected");
assert.throws(() => validateGraphShape({
  ...graphProjection,
  edges: [graphProjection.edges[0], { ...graphProjection.edges[1], from: [claimNodeId, ...Array(500).fill(premiseNodeId)] }]
}, row, item, finding), /source list/, "over-cardinality source list rejected");

function nodeId(number) {
  return "n_" + number.toString(16).padStart(64, "0");
}

function edgeId(number) {
  return "e_" + number.toString(16).padStart(64, "0");
}

function projectionWithInferenceSources(sourceCount, inferenceCount = 1, premiseLabel = null) {
  const claim = nodeId(0x101);
  const result = nodeId(0x102);
  const premiseIds = Array.from({ length: sourceCount }, (_, index) => nodeId(0x200 + index));
  const nodes = [graphNode(claim, "claim"), graphNode(result, "finding")];
  for (const [index, id] of premiseIds.entries()) {
    const premise = graphNode(id, "premise");
    if (premiseLabel) premise.label = { en: premiseLabel, he: premiseLabel };
    nodes.push(premise);
  }
  return {
    ...graphProjection,
    nodes,
    edges: [
      { id: edgeId(0x501), kind: "finding_for_claim", from: [claim], to: result, canonical_ref: "fixture:finding" },
      ...Array.from({ length: inferenceCount }, (_, index) => ({
        id: edgeId(0x600 + index),
        kind: "inference",
        from: premiseIds.slice(0, sourceCount),
        to: claim,
        label: { en: "Reason", he: "נימוק" },
        canonical_ref: "fixture:inference"
      }))
    ]
  };
}

assert.equal(validateGraphShape(projectionWithInferenceSources(128), row, item, finding).size, 130, "128 sources on one edge are accepted");
assert.throws(
  () => validateGraphShape(projectionWithInferenceSources(129), row, item, finding),
  /source list/,
  "more than 128 sources on one edge are rejected"
);
assert.throws(
  () => validateGraphShape(projectionWithInferenceSources(128, 32), row, item, finding),
  /total source reference limit/,
  "more than 4096 source references across edges are rejected"
);
assert.throws(() => validateGraphShape({
  ...graphProjection,
  nodes: graphProjection.nodes.map(node => node.id === claimNodeId
    ? { ...node, label: { en: "x".repeat(4097), he: "טענה" } }
    : node)
}, row, item, finding), /label exceeds its size limit/, "localized labels over 4096 UTF-8 bytes are rejected");
assert.throws(() => validateGraphShape({
  ...graphProjection,
  nodes: graphProjection.nodes.map(node => node.id === claimNodeId
    ? { ...node, label: { en: "א".repeat(2049), he: "טענה" } }
    : node)
}, row, item, finding), /label exceeds its size limit/, "multibyte labels are measured in UTF-8 bytes");
const exactLabelBudgetProjection = projectionWithInferenceSources(32, 1, "x".repeat(2048));
exactLabelBudgetProjection.nodes[0].label = { en: "", he: "" };
exactLabelBudgetProjection.nodes[1].label = { en: "", he: "" };
exactLabelBudgetProjection.edges[1].label = { en: "", he: "" };
assert.equal(
  validateGraphShape(exactLabelBudgetProjection, row, item, finding).size,
  34,
  "exactly 128 KiB of localized label bytes are accepted"
);
const overLabelBudgetProjection = {
  ...exactLabelBudgetProjection,
  edges: exactLabelBudgetProjection.edges.map((edge, index) => index === 1
    ? { ...edge, label: { en: "x", he: "" } }
    : edge)
};
assert.throws(
  () => validateGraphShape(overLabelBudgetProjection, row, item, finding),
  /labels exceed their total size limit/,
  "128 KiB plus one UTF-8 byte is rejected"
);
assert.throws(() => validateGraphShape({
  ...graphProjection,
  edges: [{ ...graphProjection.edges[0], from: [claimNodeId, premiseNodeId] }, graphProjection.edges[1]]
}, row, item, finding), /one source/, "non-inference edge with multiple sources rejected");
assert.throws(() => validateGraphShape({
  ...graphProjection,
  edges: [{ ...graphProjection.edges[0], to: claimNodeId }, graphProjection.edges[1]]
}, row, item, finding), /target one of its sources/, "self-targeting edge rejected");
assert.throws(() => validateGraphShape({
  ...graphProjection,
  edges: [graphProjection.edges[0], { ...graphProjection.edges[1], id: findingEdgeId }]
}, row, item, finding), /Duplicate graph edge ID/, "duplicate edge IDs rejected");
for (const invalidEdge of [
  { ...graphProjection.edges[0], from: [premiseNodeId] },
  { ...graphProjection.edges[0], kind: "passage_supports_premise", from: [claimNodeId], to: premiseNodeId },
  { ...graphProjection.edges[0], kind: "formula_uses_atom", from: [claimNodeId], to: findingNodeId },
  { ...graphProjection.edges[1], from: [findingNodeId] }
]) {
  assert.throws(() => validateGraphShape({ ...graphProjection, edges: [invalidEdge, graphProjection.edges[1]] }, row, item, finding), /endpoint kinds/, "edge-kind endpoint mismatch rejected");
}

const orderedPremises = new Function("", `${extractFunction("orderedInferencePremises")}; return orderedInferencePremises;`)();
const first = { id: "n_first", label: { en: "First supplied premise", he: "הנחה ראשונה" } };
const second = { id: "n_second", label: { en: "Second supplied premise", he: "הנחה שנייה" } };
const nodeById = new Map([[first.id, first], [second.id, second]]);
const hyperedge = { kind: "inference", from: [second.id, first.id], to: "n_target" };
assert.deepEqual(orderedPremises(hyperedge, nodeById).map(node => node.label.en), ["Second supplied premise", "First supplied premise"]);
assert.match(app, /edge\.kind === "inference"[\s\S]*orderedInferencePremises\(edge, nodeById\)/);
assert.match(app, /claim-graph-hub/);

assert.match(app, /Derived evidence view\. It has no halakhic ruling authority\./);
assert.match(app, /תצוגת ראיות נגזרת\. אין לה סמכות פסיקה הלכתית\./);
assert.match(app, /Ordered inference premises/);
assert.match(app, /הנחות ההיסק לפי הסדר/);
assert.doesNotMatch(app, /innerHTML/);

const svgHelpersStart = app.indexOf("  function graphSvgElement(");
const svgHelpersEnd = app.indexOf("\n  function renderGraphProjection(", svgHelpersStart);
assert.notEqual(svgHelpersStart, -1);
assert.notEqual(svgHelpersEnd, -1);
const svgHelpers = app.slice(svgHelpersStart, svgHelpersEnd);
const created = [];
const fakeDocument = {
  createElementNS(namespace, name) {
    const node = {
      namespace,
      name,
      attributes: {},
      children: [],
      textContent: "",
      setAttribute(key, value) { this.attributes[key] = value; },
      append(...children) { this.children.push(...children); }
    };
    created.push(node);
    return node;
  }
};
const svgRenderer = new Function("document", "graphLabels", `${svgHelpers}; return appendGraphSvgText;`)(fakeDocument, { en: {}, he: {} });
const svgRoot = { children: [], append(...children) { this.children.push(...children); } };
const attackLabel = "<img src=x onerror=alert(1)>";
svgRenderer(svgRoot, 10, 20, attackLabel, "label", "en", 80, 3);
assert.equal(created.some(node => node.name === "img"), false, "untrusted label never creates an HTML element");
assert.equal(svgRoot.children[0].children[0].textContent.replace(/…$/, ""), attackLabel.replace(/…$/, ""));

const wrappedGraphLabel = new Function("document", "graphLabels", `${svgHelpers}; return wrappedGraphLabel;`)(fakeDocument, { en: {}, he: {} });
const longUnspacedLabel = "x".repeat(1_000_000);
const boundedLabelLines = wrappedGraphLabel(longUnspacedLabel, 23, 2);
assert.equal(boundedLabelLines.length, 2, "long unspaced labels stay within the SVG line limit");
assert.ok(boundedLabelLines.every(line => Array.from(line).length <= 23), "long unspaced labels stay within the per-line character limit");
assert.ok(boundedLabelLines[1].endsWith("…"), "truncated long unspaced labels end with an ellipsis");

const graphCacheHarnessSource = [
  extractFunction("getGraphCacheEntry"),
  extractFunction("deleteGraphCacheEntry"),
  extractFunction("retainGraphCacheEntry")
].join("\n");
const makeGraphCacheHarness = new Function("maxGraphCacheBytes", `
  const graphLoadCache = new Map();
  let graphCacheBytes = 0;
  ${graphCacheHarnessSource}
  return {
    graphLoadCache,
    getGraphCacheEntry,
    retainGraphCacheEntry,
    size: () => graphCacheBytes
  };
`);
const cache = makeGraphCacheHarness(8);
const cacheA = { size: 0 };
const cacheB = { size: 0 };
const cacheC = { size: 0 };
cache.graphLoadCache.set("a", cacheA);
cache.retainGraphCacheEntry("a", cacheA, 4);
cache.graphLoadCache.set("b", cacheB);
cache.retainGraphCacheEntry("b", cacheB, 4);
assert.equal(cache.getGraphCacheEntry("a"), cacheA, "cache hits update LRU order");
cache.graphLoadCache.set("c", cacheC);
cache.retainGraphCacheEntry("c", cacheC, 4);
assert.equal(cache.graphLoadCache.has("b"), false, "the least recently used graph is evicted first");
assert.equal(cache.graphLoadCache.has("a"), true);
assert.equal(cache.graphLoadCache.has("c"), true);
assert.equal(cache.size(), 8, "retained serialized graph bytes stay within the cache budget");
assert.match(app, /entry\.promise = withGraphLoadSlot\(/, "graph fetches use the concurrency limit");
assert.match(app, /retainGraphCacheEntry\(cacheKey, entry, bytes\.byteLength\)/, "graph cache is charged by the fetched artifact size");

const loadSlotSource = extractFunction("withGraphLoadSlot");
const makeGraphLoadSlotHarness = new Function("maxConcurrentGraphLoads", `
  let activeGraphLoads = 0;
  const graphLoadWaiters = [];
  ${loadSlotSource}
  return withGraphLoadSlot;
`);
async function verifyGraphLoadConcurrency() {
  const withGraphLoadSlot = makeGraphLoadSlotHarness(4);
  let active = 0;
  let peak = 0;
  await Promise.all(Array.from({ length: 9 }, () => withGraphLoadSlot(async () => {
    active += 1;
    peak = Math.max(peak, active);
    await new Promise(resolve => setTimeout(resolve, 2));
    active -= 1;
  })));
  assert.equal(peak, 4, "graph loads never exceed the configured concurrency limit");
}

const detailHelpers = [extractFunction("clearGraphDetails"), extractFunction("activateGraphDetails")].join("\n");
const makeGraphDetailsHarness = new Function(`
  let activeGraphDetails = null;
  ${detailHelpers}
  return { clearGraphDetails, activateGraphDetails, active: () => activeGraphDetails };
`);
const detailsHarness = makeGraphDetailsHarness();
function fakeGraphDetails() {
  const body = { children: ["rendered graph"], replaceChildren(...children) { this.children = children; } };
  return { open: true, body, querySelector() { return body; } };
}
const firstDetails = fakeGraphDetails();
const secondDetails = fakeGraphDetails();
detailsHarness.activateGraphDetails(firstDetails);
detailsHarness.activateGraphDetails(secondDetails);
assert.equal(firstDetails.open, false, "opening a graph closes the previous graph detail");
assert.deepEqual(firstDetails.body.children, [], "closing a graph clears its rendered DOM");
assert.equal(detailsHarness.active(), secondDetails);
detailsHarness.clearGraphDetails(secondDetails);
assert.deepEqual(secondDetails.body.children, [], "closing the active graph clears its rendered DOM");
assert.equal(detailsHarness.active(), null);
assert.match(app, /if \(!details\.isConnected \|\| !details\.open \|\| activeGraphDetails !== details\) return;/, "late graph loads do not render after close");
assert.match(app, /activateGraphDetails\(details\);\s+loadGraphInto\(details, match\.row, item, finding\);/, "opening a graph activates one detail before loading it");
assert.match(app, /else \{\s+clearGraphDetails\(details\);\s+\}/, "closing a graph clears its detail content");

function byteStream(parts) {
  let index = 0;
  return {
    getReader() {
      return {
        async read() {
          if (index >= parts.length) return { done: true };
          return { done: false, value: Uint8Array.from(parts[index++]) };
        },
        async cancel() {},
        releaseLock() {}
      };
    }
  };
}

async function verifyGraphReadLimit() {
  const readGraphBytesSource = extractFunction("readGraphBytes");
  const readGraphManifestSource = extractFunction("readGraphManifest");
  const readReviewManifestSource = extractFunction("readReviewManifest");
  const readHelpers = new Function(
    "maxGraphArtifactBytes",
    "maxGraphManifestBytes",
    "maxReviewManifestBytes",
    `${readGraphBytesSource}\n${readGraphManifestSource}\n${readReviewManifestSource}; return { readGraphBytes, readGraphManifest, readReviewManifest };`
  )(4, 4, 16);
  const readGraphBytes = readHelpers.readGraphBytes;
  const readGraphManifest = readHelpers.readGraphManifest;
  const readReviewManifest = readHelpers.readReviewManifest;
  const bytes = await readGraphBytes({ body: byteStream([[1, 2], [3, 4]]) });
  assert.deepEqual(Array.from(bytes), [1, 2, 3, 4]);
  await assert.rejects(
    readGraphBytes({ body: byteStream([[1, 2, 3], [4, 5]]) }),
    /size limit/
  );
  const oversizedInvalidJson = Array.from(Buffer.from("not json"));
  await assert.rejects(
    readGraphManifest({ body: byteStream([oversizedInvalidJson]) }),
    /Graph manifest exceeds its size limit/,
    "manifest bytes are capped before JSON parsing"
  );
  assert.deepEqual(await readReviewManifest({ body: byteStream([[123, 34, 111, 107, 34, 58, 49, 125]]) }), { ok: 1 }, "review manifest bytes are bounded before parsing");
  await assert.rejects(
    readReviewManifest({ body: byteStream([Array.from(Buffer.from("{" + "x".repeat(20)))]) }),
    /Review manifest exceeds its size limit/,
    "oversized review manifest is rejected"
  );
}

Promise.all([verifyGraphReadLimit(), verifyGraphLoadConcurrency()]).then(() => {
  console.log("browser search, review manifest, and claim graph contracts passed");
}).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
