import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { once } from "node:events";
import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync, copyFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

const repo = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const dist = path.join(repo, "sites/human-slop-audit/dist");
const tempRoot = mkdtempSync(path.join(os.tmpdir(), "hsa-site-browser-"));
const chromeProfile = path.join(tempRoot, "chrome-profile");
const pageErrors = [];
const consoleErrors = [];
let chrome;
let chromeExitPromise;
let ws;
let chromeStderr = "";
const recentCdpMessages = [];

const sha256 = value => createHash("sha256").update(value).digest("hex");
const sleep = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
const exactSourceNotice = {
  en: "Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.",
  he: "הציטוטים לקוחים ממסד הנתונים האישי שלי. קישורים לספריא מובאים לעיון. איני יכול להבטיח התאמה של כל אות ואות."
};

function contributor() {
  return {
    name: "Fixture Author",
    role: "author",
    entity_kind: "human",
    evidence_url: "https://example.invalid/byline?id=fixture-source",
    byline_evidence: "Synthetic byline evidence used only by this browser test.",
    state: "publisher_page_checked"
  };
}

function makeAudit(packageRecord, language) {
  const unit = {
    id: "fixture-chapter",
    kind: "standalone_essay",
    title: { en: "Fixture Torah argument", he: "טיעון תורה לבדיקה" },
    status: "audited",
    source_id: "fixture-source",
    boundary: {
      kind: "whole_document",
      description: { en: "Synthetic complete unit boundary.", he: "גבול יחידה שלמה סינתטי." },
      evidence_url: "https://example.invalid/contents?id=fixture-source",
      state: "publisher_page_checked"
    }
  };
  return {
    id: "fixture-audit",
    published_at: "2026-12-20T12:00:00Z",
    title: language === "en" ? "Browser fixture: conditional rule" : "בדיקת דפדפן: כלל מותנה",
    author: "Fixture Author",
    work: "Synthetic test work",
    material_claim_inventory_complete: true,
    coverage: {
      work_id: "fixture-work",
      work_title: { en: "Fixture work", he: "חיבור בדיקה" },
      inventory_complete: true,
      inventory_source_ids: ["fixture-citation"],
      current_unit_id: unit.id,
      queue_ref: { inventory_id: "fixture-inventory", unit_id: unit.id },
      units: [unit]
    },
    source_analysis: {
      engine_id: "synthetic-browser-fixture",
      engine_version: "1",
      adapter_sha256: "a".repeat(64),
      model_id: "synthetic-fixture-only",
      model_sha256: "b".repeat(64),
      prompt_sha256: "c".repeat(64),
      input_sha256: "d".repeat(64),
      output_sha256: "e".repeat(64),
      deterministic_decode: true,
      temperature_milli: 0,
      seed: 0,
      completed_at: "2026-12-20T11:00:00Z"
    },
    topics: ["synthetic fixture"],
    summary: language === "en" ? "Synthetic input for browser acceptance only." : "קלט סינתטי לבדיקת דפדפן בלבד.",
    source_notice: exactSourceNotice,
    findings: [{
      id: "fixture-finding",
      status: "supported",
      claim_type: "interpretive",
      summary: {
        en: "The test conclusion follows from its listed premise.",
        he: "מסקנת הבדיקה נובעת מההנחה הרשומה."
      }
    }],
    sources: [{
      id: "fixture-citation",
      title: "Synthetic source citation",
      url: "https://example.invalid/fixture-source",
      queue_source_id: "fixture-source",
      contributors: [contributor()]
    }],
    package: packageRecord
  };
}

function makeGraph(packageSha) {
  const reportSha = "f".repeat(64);
  const claimId = "package-claim-217";
  const findingId = "fixture-finding";
  const nodeId = label => "n_" + sha256("hsa-browser-node:" + label);
  const edgeId = label => "e_" + sha256("hsa-browser-edge:" + label);
  const claimNode = nodeId("claim");
  const findingNode = nodeId("finding");
  const premiseNode = nodeId("premise");
  const graph = {
    schema_version: 1,
    projection_id: "",
    audit_id: "fixture-audit",
    claim_id: claimId,
    finding_id: findingId,
    source_package_sha256: packageSha,
    verifier_report_sha256: reportSha,
    nodes: [
      { id: claimNode, kind: "claim", label: { en: "Test claim", he: "טענה לבדיקה" }, canonical_ref: "claims/fixture.json#/proposition" },
      { id: findingNode, kind: "finding", label: { en: "Supported", he: "נתמך" }, canonical_ref: "audit.json#/findings/0", finding_status: "supported" },
      { id: premiseNode, kind: "premise", label: { en: "Listed premise", he: "הנחה רשומה" }, canonical_ref: "claims/fixture.json#/premises/0" }
    ],
    edges: [
      { id: edgeId("finding"), kind: "finding_for_claim", from: [claimNode], to: findingNode, canonical_ref: "audit.json#/findings/0" },
      { id: edgeId("inference"), kind: "inference", from: [premiseNode], to: claimNode, relation: "supports", status: "supported", label: { en: "The premise supports the claim.", he: "ההנחה תומכת בטענה." }, canonical_ref: "claims/fixture.json#/argument_chain/0" }
    ]
  };
  graph.projection_id = "g_" + sha256(JSON.stringify([
    graph.schema_version, graph.audit_id, graph.claim_id, graph.finding_id,
    graph.source_package_sha256, graph.verifier_report_sha256
  ]));
  const digestContents = {
    schema_version: graph.schema_version,
    projection_id: graph.projection_id,
    audit_id: graph.audit_id,
    claim_id: graph.claim_id,
    finding_id: graph.finding_id,
    source_package_sha256: graph.source_package_sha256,
    verifier_report_sha256: graph.verifier_report_sha256,
    nodes: graph.nodes.map(node => {
      const value = { id: node.id, kind: node.kind, label: { en: node.label.en, he: node.label.he }, canonical_ref: node.canonical_ref };
      if (Object.hasOwn(node, "finding_status")) value.finding_status = node.finding_status;
      return value;
    }),
    edges: graph.edges.map(edge => {
      const value = { id: edge.id, kind: edge.kind, from: edge.from, to: edge.to };
      if (Object.hasOwn(edge, "relation")) value.relation = edge.relation;
      if (Object.hasOwn(edge, "status")) value.status = edge.status;
      if (Object.hasOwn(edge, "label")) value.label = { en: edge.label.en, he: edge.label.he };
      value.canonical_ref = edge.canonical_ref;
      return value;
    })
  };
  graph.graph_sha256 = sha256(JSON.stringify(digestContents));
  return graph;
}

function writeFixture() {
  // Keep the production HTML, CSS, SVG and app logic in the fixture. Expose
  // swallowed feed validation errors so browser failures identify bad data.
  for (const file of ["index.html", "style.css", "pomegranate.svg"]) {
    copyFileSync(path.join(dist, file), path.join(tempRoot, file));
  }
  let diagnosticApp = readFileSync(path.join(dist, "app.js"), "utf8");
  for (const [needle, replacement] of [
    ["}).catch(()=>{\n    loadError=true;", "}).catch(error=>{\n    window.__hsaAuditLoadError=error?.message??String(error);\n    loadError=true;"],
    ["}).catch(()=>{\n    queueLoadError=true;", "}).catch(error=>{\n    window.__hsaQueueLoadError=error?.message??String(error);\n    queueLoadError=true;"],
    ["}).catch(()=>{\n    visualizationError=true;", "}).catch(error=>{\n    window.__hsaVisualizationLoadError=error?.message??String(error);\n    visualizationError=true;"]
  ]) {
    assert.ok(diagnosticApp.includes(needle), "site app contains the expected feed error handler for browser diagnostics");
    diagnosticApp = diagnosticApp.replace(needle, replacement);
  }
  // file:// has no HTTPS origin; use a synthetic deployment origin for the
  // app's same-origin package and graph URL checks while feeds stay local.
  diagnosticApp = diagnosticApp.replaceAll("location.origin", "window.__hsaFixtureOrigin");
  writeFileSync(path.join(tempRoot, "app.js"), diagnosticApp);
  mkdirSync(path.join(tempRoot, "packages"), { recursive: true });
  mkdirSync(path.join(tempRoot, "graphs", "fixture-graph"), { recursive: true });
  const packagePath = path.join(tempRoot, "packages", "fixture-package.zip");
  const python = spawnSync("python3", ["-c", "import sys,zipfile; z=zipfile.ZipFile(sys.argv[1], 'w', compression=zipfile.ZIP_DEFLATED); z.writestr('README.md', 'Synthetic browser acceptance fixture only.\\n'); z.close()", packagePath], { encoding: "utf8" });
  assert.equal(python.status, 0, "python3 must create the temporary valid fixture ZIP: " + python.stderr);
  const packageBytes = readFileSync(packagePath);
  const packageRecord = { url: "/packages/fixture-package.zip", sha256: sha256(packageBytes), size_bytes: packageBytes.byteLength };
  const en = { schema_version: 2, generated_at: "2026-12-20T13:00:00Z", items: [makeAudit(packageRecord, "en")] };
  const he = { schema_version: 2, generated_at: "2026-12-20T13:00:00Z", items: [makeAudit(packageRecord, "he")] };
  const checkedContributor = contributor();
  const boundary = {
    kind: "whole_document",
    description: { en: "Synthetic complete unit boundary.", he: "גבול יחידה שלמה סינתטי." },
    evidence_url: "https://example.invalid/contents?id=fixture-source",
    state: "publisher_page_checked"
  };
  const unit = {
    id: "fixture-chapter",
    source_id: "fixture-source",
    kind: "standalone_essay",
    title: { en: "Fixture Torah argument", he: "טיעון תורה לבדיקה" },
    contributors: [checkedContributor],
    boundary,
    source_url: "https://example.invalid/fixture-source?id=fixture-source",
    status: "audited",
    audit_id: "fixture-audit",
    reason: { en: "Synthetic queue item for browser acceptance.", he: "פריט תור סינתטי לבדיקת דפדפן." }
  };
  const queue = {
    schema_version: 2,
    issues: [{
      id: "fixture-inventory",
      title: { en: "Fixture publication", he: "פרסום בדיקה" },
      publisher: { en: "Fixture publisher", he: "מו״ל בדיקה" },
      issue_date_label: { en: "Test date", he: "תאריך בדיקה" },
      inventory_basis: { en: "Synthetic inventory used only for a browser test.", he: "מלאי סינתטי המשמש רק לבדיקת דפדפן." },
      queue_notice: { en: "Not a real publication or audit.", he: "אין מדובר בפרסום או ביקורת אמיתיים." },
      inventory_complete: true,
      contents_url: "https://example.invalid/fixture-contents",
      units: [unit]
    }]
  };
  writeFileSync(path.join(tempRoot, "audits-en.json"), JSON.stringify(en));
  writeFileSync(path.join(tempRoot, "audits-he.json"), JSON.stringify(he));
  writeFileSync(path.join(tempRoot, "review-queue.json"), JSON.stringify(queue));
  const graph = makeGraph(packageRecord.sha256);
  const graphBytes = Buffer.from(JSON.stringify(graph));
  const mermaidBytes = Buffer.from("flowchart LR\n  premise --> claim\n");
  const graphPath = path.join(tempRoot, "graphs", "fixture-graph", "graph.json");
  const mermaidPath = path.join(tempRoot, "graphs", "fixture-graph", "graph.mmd");
  writeFileSync(graphPath, graphBytes);
  writeFileSync(mermaidPath, mermaidBytes);
  const manifest = {
    schema_version: 1,
    graphs: [{
      audit_id: graph.audit_id,
      claim_id: graph.claim_id,
      finding_id: graph.finding_id,
      source_package_sha256: graph.source_package_sha256,
      verifier_report_sha256: graph.verifier_report_sha256,
      graph_sha256: graph.graph_sha256,
      graph_json_url: "/graphs/fixture-graph/graph.json",
      graph_json_sha256: sha256(graphBytes),
      graph_mermaid_url: "/graphs/fixture-graph/graph.mmd",
      graph_mermaid_sha256: sha256(mermaidBytes)
    }]
  };
  writeFileSync(path.join(tempRoot, "visualizations.json"), JSON.stringify(manifest));
  mkdirSync(path.join(tempRoot, "reviews"), { recursive: true });
  const reviewerRegistrySha = "9".repeat(64);
  const reviewBundleBytes = Buffer.from(JSON.stringify({
    schema_version: 1,
    record_type: "synthetic_signed_review_bundle",
    audit_id: "fixture-audit",
    package_sha256: packageRecord.sha256,
    reviewer_registry_sha256: reviewerRegistrySha,
    synthetic_fixture: true
  }));
  writeFileSync(path.join(tempRoot, "reviews", "fixture-audit.json"), reviewBundleBytes);
  const reviewManifest = {
    schema_version: 1,
    record_type: "public_review_manifest",
    audits: [{
      audit_id: "fixture-audit",
      package_sha256: packageRecord.sha256,
      reviewer_registry_sha256: reviewerRegistrySha,
      bundle_url: "/reviews/fixture-audit.json",
      bundle_sha256: sha256(reviewBundleBytes)
    }]
  };
  writeFileSync(path.join(tempRoot, "review-manifest.json"), JSON.stringify(reviewManifest));
}

let nextCommandId = 0;
const pendingCommands = new Map();
function connectCdp(websocketUrl) {
  assert.equal(typeof WebSocket, "function", "Node.js 22+ with built-in WebSocket is required");
  ws = new WebSocket(websocketUrl);
  ws.addEventListener("message", event => {
    const message = JSON.parse(String(event.data));
    recentCdpMessages.push(message.method ? { method: message.method, url: message.params?.request?.url ?? message.params?.response?.url } : { id: message.id, error: message.error?.message ?? null });
    if (recentCdpMessages.length > 30) recentCdpMessages.shift();
    if (message.id) {
      const pending = pendingCommands.get(message.id);
      if (!pending) return;
      pendingCommands.delete(message.id);
      if (message.error) pending.reject(new Error(message.error.message));
      else pending.resolve(message.result ?? {});
      return;
    }
    if (message.method === "Runtime.exceptionThrown") pageErrors.push(message.params.exceptionDetails?.text ?? "uncaught browser exception");
    if (message.method === "Log.entryAdded" && message.params.entry?.level === "error") consoleErrors.push(message.params.entry.text ?? "console error");
  });
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error("timed out connecting to Chrome DevTools")), 10000);
    ws.addEventListener("open", () => { clearTimeout(timeout); resolve(); }, { once: true });
    ws.addEventListener("error", () => { clearTimeout(timeout); reject(new Error("Chrome DevTools WebSocket failed")); }, { once: true });
  });
}

function cdp(method, params = {}) {
  const id = ++nextCommandId;
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => {
      pendingCommands.delete(id);
      reject(new Error("Chrome DevTools command timed out: " + method + "; recent messages=" + JSON.stringify(recentCdpMessages) + "; chrome stderr=" + chromeStderr));
    }, 10000);
    pendingCommands.set(id, {
      resolve: result => { clearTimeout(timeout); resolve(result); },
      reject: error => { clearTimeout(timeout); reject(error); }
    });
    ws.send(JSON.stringify({ id, method, params }));
  });
}

async function evaluate(expression) {
  const result = await cdp("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description ?? result.exceptionDetails.text ?? "browser evaluation failed");
  return result.result?.value;
}

async function waitFor(description, expression, timeoutMs = 10000) {
  const deadline = Date.now() + timeoutMs;
  let lastError;
  let lastValue;
  while (Date.now() < deadline) {
    try {
      const value = await evaluate(expression);
      lastValue = value;
      if (value) return value;
    } catch (error) {
      lastError = error;
    }
    await sleep(50);
  }
  let browserState;
  try { browserState = await evaluate("(()=>{const d=document.querySelector('details.claim-graph-details');return {href:location.href,origin:location.origin,ready:document.readyState,audits:document.querySelectorAll('#audit-cards .audit-card').length,queue:document.querySelectorAll('#queue-cards .queue-unit').length,fetches:window.__hsaFixtureFetches??null,auditLoadError:window.__hsaAuditLoadError,queueLoadError:window.__hsaQueueLoadError,visualizationLoadError:window.__hsaVisualizationLoadError,auditError:document.querySelector('#error-state')?.textContent,queueError:document.querySelector('#queue-error')?.textContent,graphNodes:d?.querySelectorAll('.claim-graph-node').length,graphList:d?.querySelector('.claim-graph-node-list')?.textContent,graphInference:d?.querySelector('.claim-graph-inference-list')?.textContent,graphStatus:d?.querySelector('.claim-graph-status')?.textContent,graphDetails:d?.outerHTML.slice(-1400)};})()"); } catch {}
  throw new Error("Timed out waiting for " + description + "; last value=" + JSON.stringify(lastValue) + (lastError ? "; last error=" + lastError.message : "") + "; browser state=" + JSON.stringify(browserState) + "; page errors=" + JSON.stringify(pageErrors) + "; console errors=" + JSON.stringify(consoleErrors));
}

async function setInput(selector, value, eventName = "input") {
  const expression = `(()=>{const n=document.querySelector(${JSON.stringify(selector)}); if(!n) throw new Error('missing '+${JSON.stringify(selector)}); n.value=${JSON.stringify(value)}; n.dispatchEvent(new Event(${JSON.stringify(eventName)},{bubbles:true})); return n.value;})()`;
  return evaluate(expression);
}

async function startChrome() {
  const chromePath = process.env.CHROME_BIN || ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"].find(command => {
    const result = spawnSync("which", [command], { encoding: "utf8" });
    return result.status === 0 && result.stdout.trim();
  });
  assert.ok(chromePath, "Google Chrome or Chromium is required for the browser acceptance test");
  const version = spawnSync(chromePath, ["--version"], { encoding: "utf8" });
  assert.equal(version.status, 0, "Chrome version command must succeed");
  console.log("Browser acceptance using " + version.stdout.trim() + " and Node " + process.version);
  const args = [
    "--headless=new", "--disable-gpu", "--disable-dev-shm-usage", "--disable-background-networking",
    "--disable-component-update", "--disable-sync", "--no-first-run", "--no-default-browser-check", "--no-proxy-server",
    "--noerrdialogs", "--ignore-certificate-errors", "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0",
    "--remote-allow-origins=*", "--user-data-dir=" + chromeProfile
  ];
  if (typeof process.getuid === "function" && process.getuid() === 0) args.push("--no-sandbox");
  args.push("about:blank");
  chrome = spawn(chromePath, args, {
    stdio: ["ignore", "ignore", "pipe"],
    detached: process.platform !== "win32"
  });
  chromeExitPromise = once(chrome, "exit").catch(() => {});
  chromeStderr = "";
  chrome.stderr.setEncoding("utf8");
  chrome.stderr.on("data", chunk => { chromeStderr = (chromeStderr + chunk).slice(-20000); });
  const portFile = path.join(chromeProfile, "DevToolsActivePort");
  const deadline = Date.now() + 15000;
  while (Date.now() < deadline) {
    try {
      const port = Number(readFileSync(portFile, "utf8").split(/\r?\n/)[0]);
      if (Number.isInteger(port) && port > 0) return { chromePath, version: version.stdout.trim(), port };
    } catch {
      if (chrome.exitCode !== null) throw new Error("Chrome exited before opening DevTools: " + chromeStderr);
    }
    await sleep(50);
  }
  throw new Error("Chrome did not publish DevToolsActivePort: " + chromeStderr);
}

async function main() {
  assert.ok(process.versions.node.split(".")[0] >= 22, "browser test requires Node.js 22 or newer");
  writeFixture();
  const chromeInfo = await startChrome();
  const targetsResponse = await fetch("http://127.0.0.1:" + chromeInfo.port + "/json/list");
  assert.equal(targetsResponse.status, 200, "Chrome target list is available");
  const targets = await targetsResponse.json();
  const page = targets.find(target => target.type === "page");
  assert.ok(page?.webSocketDebuggerUrl, "Chrome opened a page target");
  const expectedReviewBundleSha = sha256(readFileSync(path.join(tempRoot, "reviews", "fixture-audit.json")));
  await connectCdp(page.webSocketDebuggerUrl);
  await cdp("Page.enable");
  await cdp("Runtime.enable");
  await cdp("Log.enable");
  await cdp("Network.enable");
  await cdp("Network.setCacheDisabled", { cacheDisabled: true });
  await cdp("Emulation.setDeviceMetricsOverride", { width: 1365, height: 900, deviceScaleFactor: 1, mobile: false });
  const fixtureFiles = Object.fromEntries([
    "audits-en.json", "audits-he.json", "review-queue.json", "visualizations.json", "review-manifest.json",
    "graphs/fixture-graph/graph.json"
  ].map(file => [file, readFileSync(path.join(tempRoot, file), "utf8")]));
  await cdp("Page.addScriptToEvaluateOnNewDocument", { source: `(()=>{
    window.__hsaFixtureOrigin='https://fixture.invalid';
    const assets=${JSON.stringify(fixtureFiles)};
    const nativeFetch=window.fetch.bind(window);
    window.__hsaFixtureFetches=[];
    // Only API-style fixture fetches are shimmed. Built site assets load from disk.
    window.fetch=(input,options)=>{
      const url=new URL(typeof input==='string'?input:input.url,location.href);
      if(url.protocol==='file:'){
        const asset=Object.keys(assets).find(file=>url.pathname.endsWith('/'+file));
        if(asset){
          window.__hsaFixtureFetches.push(asset);
          if(asset==='review-manifest.json'){
            const reviewMode=new URLSearchParams(location.search).get('review-manifest');
            if(reviewMode==='missing') return Promise.resolve(new Response('',{status:404}));
            if(reviewMode==='invalid') return Promise.resolve(new Response('{',{status:200,headers:{'content-type':'application/json'}}));
          }
          return Promise.resolve(new Response(assets[asset],{status:200,headers:{'content-type':'application/json'}}));
        }
      }
      return nativeFetch(input,options);
    };
  })();` });
  const navigationId = ++nextCommandId;
  ws.send(JSON.stringify({ id: navigationId, method: "Page.navigate", params: { url: pathToFileURL(path.join(tempRoot, "index.html")).href } }));
  await waitFor("the real page and synthetic audit/queue feeds", "document.readyState === 'complete' && document.querySelectorAll('#audit-cards .audit-card').length === 1 && document.querySelectorAll('#queue-cards .queue-unit').length === 1 && document.querySelector('#error-state').hidden && document.querySelector('#queue-error').hidden");
  await waitFor("signed review bundle link", "Boolean(document.querySelector('#audit-cards .review-bundle-link'))");

  assert.equal(await evaluate("document.documentElement.lang === 'en' && document.documentElement.dir === 'ltr'"), true, "English page initializes in LTR");
  assert.equal(await evaluate("document.querySelectorAll('#audit-cards .audit-card').length"), 1, "one bilingual audit renders");
  assert.equal(await evaluate("document.querySelectorAll('#queue-cards .queue-unit').length"), 1, "matching review-queue unit renders");
  const signedReviewLink = await evaluate("(()=>{const link=document.querySelector('#audit-cards .review-bundle-link');return {text:link.textContent,href:link.getAttribute('href'),download:link.hasAttribute('download'),ariaLabel:link.getAttribute('aria-label'),digest:document.querySelector('#audit-cards .review-bundle-digest code')?.textContent}})()");
  assert.equal(signedReviewLink.text, "Signed review bundle", "English accessible link names the signed review bundle");
  assert.equal(signedReviewLink.href, "/reviews/fixture-audit.json", "signed review link uses the canonical audit URL");
  assert.equal(signedReviewLink.download, true, "signed review link is a download");
  assert.equal(signedReviewLink.digest, expectedReviewBundleSha, "shown bundle digest hashes the raw synthetic sidecar bytes");
  assert.ok(signedReviewLink.ariaLabel.includes(expectedReviewBundleSha), "accessible link label includes the bundle digest");

  await setInput("#query", "not-a-real-fixture");
  assert.equal(await evaluate("document.querySelectorAll('#audit-cards .audit-card').length"), 0, "audit search removes non-matches");
  assert.ok(await evaluate("document.querySelector('#result-count').textContent.trim().length > 0"), "audit search updates its live result count");
  await setInput("#query", "fixture browser");
  assert.equal(await evaluate("document.querySelectorAll('#audit-cards .audit-card').length"), 1, "all-term audit search is interactive");
  await setInput("#outcome-filter", "contradiction", "change");
  assert.equal(await evaluate("document.querySelectorAll('#audit-cards .audit-card').length"), 0, "finding filter composes with search");
  await setInput("#outcome-filter", "supported", "change");
  assert.equal(await evaluate("document.querySelectorAll('#audit-cards .audit-card').length"), 1, "supported filter returns matching audit");
  await setInput("#query", "");

  await setInput("#queue-query", "fixture inventory");
  assert.equal(await evaluate("document.querySelectorAll('#queue-cards .queue-unit').length"), 1, "queue search is interactive");
  await setInput("#queue-status", "queued", "change");
  assert.equal(await evaluate("document.querySelectorAll('#queue-cards .queue-unit').length"), 0, "queue status filter removes non-matches");
  await setInput("#queue-status", "audited", "change");
  assert.equal(await evaluate("document.querySelectorAll('#queue-cards .queue-unit').length"), 1, "audited queue filter returns the linked item");

  await evaluate("document.querySelector('#language-toggle').click(); true");
  await waitFor("Hebrew page state", "document.documentElement.lang === 'he' && document.documentElement.dir === 'rtl'");
  assert.equal(await evaluate("document.querySelector('#query').value === '' && document.querySelector('#queue-query').value === '' && document.querySelector('#outcome-filter').value === 'all' && document.querySelector('#queue-status').value === 'all'"), true, "language toggle clears searches and filters");
  assert.equal(await evaluate("document.querySelector('#audit-cards .audit-card h3').textContent"), "בדיקת דפדפן: כלל מותנה", "Hebrew audit title renders");
  assert.equal(await evaluate("document.querySelector('#audit-cards .review-bundle-link').textContent"), "חבילת ביקורת חתומה", "Hebrew accessible link names the signed review bundle");
  assert.equal(await evaluate("document.querySelector('#audit-cards .review-bundle-digest').textContent.includes('SHA-256 של חבילת הביקורת')"), true, "bundle digest label is localized in Hebrew");
  assert.equal(await evaluate("document.querySelector('#weekly-feed-link').getAttribute('href')"), "/feed-he.xml", "Hebrew toggle updates the RSS link");
  await setInput("#query", "טיעון תורה");
  assert.equal(await evaluate("document.querySelectorAll('#audit-cards .audit-card').length"), 1, "Hebrew search is interactive");
  await setInput("#query", "");

  const graphDetailsReady = "Boolean(document.querySelector('details.claim-graph-details > summary') && document.querySelector('details.claim-graph-details > summary').textContent.includes('גרף הטענה'))";
  await waitFor("verified graph manifest and details", graphDetailsReady);
  const graphRequests = () => evaluate("window.__hsaFixtureFetches.filter(file=>file==='graphs/fixture-graph/graph.json').length");
  assert.equal(await graphRequests(), 0, "graph JSON stays lazy while details are closed");
  await evaluate("document.querySelector('details.claim-graph-details > summary').click(); true");
  await waitFor("verified graph SVG and text view", "document.querySelector('details.claim-graph-details[open] .claim-graph-svg') && document.querySelector('details.claim-graph-details[open] .claim-graph-node-list') && document.querySelector('details.claim-graph-details[open] .claim-graph-inference-list li')");
  const hebrewGraph = await evaluate(`(()=>{const details=document.querySelector('details.claim-graph-details[open]'); const svg=details.querySelector('svg.claim-graph-svg'); return {title:svg.querySelector('title')?.textContent,desc:svg.querySelector('desc')?.textContent,nodeCount:svg.querySelectorAll('.claim-graph-node').length,text:details.querySelector('.claim-graph-text-view').textContent,premise:details.querySelector('.claim-graph-inference-list li')?.textContent,mermaid:details.querySelector('a.claim-graph-download')?.getAttribute('href'),direction:svg.getAttribute('direction')};})()`);
  assert.equal(hebrewGraph.title, "גרף ראיות הטענה", "Hebrew accessible SVG title renders");
  assert.ok(hebrewGraph.desc.includes("תצוגה חזותית"), "Hebrew accessible SVG description renders");
  assert.equal(hebrewGraph.nodeCount, 3, "graph has the expected SVG nodes");
  assert.ok(hebrewGraph.text.includes("הנחות ההיסק לפי הסדר"), "textual graph evidence renders");
  assert.ok(hebrewGraph.premise.includes("ההנחה תומכת בטענה"), "textual inference renders in Hebrew");
  assert.equal(hebrewGraph.mermaid, "/graphs/fixture-graph/graph.mmd", "Mermaid source link points at the verified fixture asset");
  assert.equal(hebrewGraph.direction, "rtl", "Hebrew graph SVG uses RTL direction");
  assert.equal(await graphRequests(), 1, "opening graph details loads graph JSON once");
  await evaluate("document.querySelector('details.claim-graph-details').open=false; true");
  await waitFor("graph details closing", "!document.querySelector('details.claim-graph-details').open");
  await evaluate("document.querySelector('#language-toggle').click(); true");
  await waitFor("English page state after switching back", "document.documentElement.lang === 'en' && document.documentElement.dir === 'ltr'");
  await waitFor("English graph details after rerender", "Boolean(document.querySelector('details.claim-graph-details > summary') && document.querySelector('details.claim-graph-details > summary').textContent.includes('Claim graph'))");
  await evaluate("document.querySelector('details.claim-graph-details > summary').click(); true");
  await waitFor("cached graph render after language switch", "document.querySelector('details.claim-graph-details[open] .claim-graph-svg')");
  assert.equal(await graphRequests(), 1, "validated graph cache is reused after language rerender");
  const mobileState = await (async () => {
    await cdp("Emulation.setDeviceMetricsOverride", { width: 375, height: 812, deviceScaleFactor: 1, mobile: false });
    return waitFor("mobile graph layout", "(()=>{const wrapper=document.querySelector('.claim-graph-visual'); return wrapper && wrapper.clientWidth > 0 && wrapper.scrollWidth >= wrapper.clientWidth})()");
  })();
  const globalOverflow = await evaluate("(()=>({innerWidth:window.innerWidth,documentWidth:document.documentElement.scrollWidth,grid:getComputedStyle(document.querySelector('#audit-cards')).gridTemplateColumns,main:Math.round(document.querySelector('main').getBoundingClientRect().width),offenders:Array.from(document.body.querySelectorAll('*')).map(e=>({tag:e.tagName,className:typeof e.className==='string'?e.className:'',right:Math.round(e.getBoundingClientRect().right),width:Math.round(e.getBoundingClientRect().width),scrollWidth:e.scrollWidth,text:e.textContent.trim().slice(0,80)})).filter(e=>e.right>window.innerWidth+1).sort((a,b)=>b.width-a.width).slice(0,16)}))()");
  assert.ok(globalOverflow.documentWidth <= globalOverflow.innerWidth + 1, "mobile page has no global horizontal overflow: " + JSON.stringify(globalOverflow));
  const mobileLayout = await evaluate("(()=>{const e=document.querySelector('.claim-graph-visual');return {overflowX:getComputedStyle(e).overflowX,clientWidth:e.clientWidth,scrollWidth:e.scrollWidth,svgWidth:e.querySelector('svg')?.getBoundingClientRect().width,viewport:window.innerWidth}})()");
  assert.equal(mobileLayout.overflowX, "auto", "graph wrapper uses horizontal scrolling on mobile: " + JSON.stringify(mobileLayout));
  assert.ok(mobileLayout.scrollWidth > mobileLayout.clientWidth, "wide graph overflows only within its mobile wrapper: " + JSON.stringify(mobileLayout));
  assert.ok(mobileState, "mobile graph wrapper has measurable layout");

  await sleep(100);
  assert.deepEqual(pageErrors, [], "page has no uncaught JavaScript exceptions");
  assert.deepEqual(consoleErrors, [], "browser console has no errors");
  assert.deepEqual(await evaluate("window.__hsaFixtureFetches.filter(file=>['audits-en.json','audits-he.json','review-queue.json','visualizations.json','review-manifest.json'].includes(file)).sort()"), ["audits-en.json", "audits-he.json", "review-manifest.json", "review-queue.json", "visualizations.json"], "browser fetched all fixture feeds through the test shim");
  assert.equal(await evaluate("document.querySelector('link[rel=stylesheet]').sheet !== null && document.querySelector('script[src*=app]').src.startsWith('file:')"), true, "real site CSS and JavaScript assets loaded from the isolated fixture tree");
  for (const mode of ["missing", "invalid"]) {
    const failureUrl = pathToFileURL(path.join(tempRoot, "index.html"));
    failureUrl.searchParams.set("lang", "he");
    failureUrl.searchParams.set("review-manifest", mode);
    await cdp("Page.navigate", { url: failureUrl.href });
    await waitFor("localized " + mode + " review manifest status", "document.documentElement.lang === 'he' && document.querySelectorAll('#audit-cards .audit-card').length === 1 && document.querySelector('#audit-cards .review-bundle-status')?.textContent.includes('חבילת ביקורת חתומה אינה זמינה')");
  }
  await sleep(100);
  assert.deepEqual(pageErrors, [], "page has no uncaught JavaScript exceptions");
  assert.deepEqual(consoleErrors, [], "browser console has no errors");
  console.log("Browser acceptance passed: bilingual review-bundle links and digests, invalid/missing manifest status, audit/queue interactions, lazy graph rendering, and mobile containment.");
}

function signalChrome(signal) {
  try {
    if (process.platform === "win32" || !chrome.pid) chrome.kill(signal);
    else process.kill(-chrome.pid, signal);
  } catch (error) {
    if (error.code !== "ESRCH") throw error;
  }
}

async function stopChrome() {
  if (!chrome || chrome.exitCode !== null || chrome.signalCode !== null) return;
  signalChrome("SIGTERM");
  await Promise.race([chromeExitPromise, sleep(4000)]);
  if (chrome.exitCode === null && chrome.signalCode === null) {
    signalChrome("SIGKILL");
    await Promise.race([chromeExitPromise, sleep(2000)]);
  }
}

async function removeTempRoot() {
  for (let attempt = 0; ; attempt += 1) {
    try {
      rmSync(tempRoot, { recursive: true, force: true });
      return;
    } catch (error) {
      if (!["ENOTEMPTY", "EBUSY", "EPERM"].includes(error.code) || attempt >= 30) throw error;
      await sleep(100);
    }
  }
}

try {
  await main();
} catch (error) {
  console.error(error.stack ?? error);
  process.exitCode = 1;
} finally {
  try { ws?.close(); } catch {}
  await stopChrome();
  await removeTempRoot();
}
