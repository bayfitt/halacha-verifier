(() => {
  "use strict";

  const allowedStatuses = new Set(["supported", "conditional", "logical_gap", "contradiction", "internal_inconsistency"]);
  const issueStatuses = new Set(["logical_gap", "contradiction", "internal_inconsistency"]);
  const labels = {
    en: { all: "All findings", supported: "Supported", conditional: "Conditional", logical_gap: "Logical gap", contradiction: "Contradiction", internal_inconsistency: "Internal inconsistency", finding: "Finding", claim: "CLAIM", download: "Download the proof package", claimDownload: "Download the proof package for claim", source: "Sources", coverage: "Coverage of the full work", coverageNotice: "The unit list, completion assertion, and unit statuses are supplied by the editor; the logic checker does not confirm that every unit is present or audited.", claimInventory: "Material-claim inventory: editor attested complete. The verifier checks submitted claims only and cannot prove that none were omitted.", sourceAnalysis: "Automated source analysis", sourceAnalysisLimit: "The trace and hashes are checked; they do not prove that the reading is correct.", unitCount: "units", noMatches: "No checked audits match that search.", loadFailure: "The audits could not be verified and are not being shown.", errorTitle: "THE FEED COULD NOT BE VERIFIED", errorHeading: "The audits are unavailable right now.", errorBody: "No audit has been shown because its data could not be checked.", queued: "Queued", in_review: "In review", audited: "Editor marked audited", excluded: "Excluded" },
    he: { all: "כל הממצאים", supported: "נתמך", conditional: "מותנה", logical_gap: "פער לוגי", contradiction: "סתירה", internal_inconsistency: "חוסר עקביות פנימי", finding: "ממצא", claim: "טענה", download: "להורדת חבילת ההוכחות", claimDownload: "להורדת חבילת ההוכחות לטענה", source: "מקורות", coverage: "יחידות החיבור", coverageNotice: "רשימת היחידות, הצהרת השלמות ומצבי היחידות נמסרו בידי העורך; בודק ההיגיון אינו מאשר שכל היחידות כלולות או שנבדקו.", claimInventory: "מלאי הטענות המהותיות: העורך הצהיר שהוא שלם. המאמת בודק רק את הטענות שהוגשו ואינו יכול להוכיח שלא הושמטה טענה.", sourceAnalysis: "ניתוח מקורות אוטומטי", sourceAnalysisLimit: "העקבה והגיבובים נבדקו; אין בכך הוכחה שהקריאה נכונה.", unitCount: "יחידות", noMatches: "לא נמצאו בדיקות מתאימות לחיפוש.", loadFailure: "לא ניתן לאמת את הבדיקות ולכן הן אינן מוצגות.", errorTitle: "לא ניתן לאמת את העדכון", errorHeading: "הבדיקות אינן זמינות כעת.", errorBody: "בדיקות לא הוצגו משום שלא ניתן לבדוק את הנתונים שלהן.", queued: "בתור", in_review: "בבדיקה", audited: "סומנה כנבדקת בידי העורך", excluded: "הוחרגה" }
  };
  const queueLabels = {
    en: { all: "All queue statuses", queued: "Queued", in_review: "In review", audited: "Published audit", excluded: "Excluded", units: "publication units", authorPending: "Author not listed on the contents page", publishedItem: "Open published item", auditResult: "Open checked audit", noMatches: "No publication units match this search.", loadFailure: "The review queue could not be verified.", emptyTitle: "NO QUEUE ITEMS MATCH", emptyBody: "Try another title, author or queue status.", errorTitle: "THE QUEUE COULD NOT BE VERIFIED", errorBody: "Queue metadata is unavailable because its inventory, audit link or source links failed validation." },
    he: { all: "כל מצבי התור", queued: "בתור", in_review: "בבדיקה", audited: "ביקורת שפורסמה", excluded: "הוחרגה", units: "יחידות פרסום", authorPending: "המחבר אינו מצוין בתוכן העניינים", publishedItem: "לפתיחת הפרסום", auditResult: "לפתיחת הביקורת שנבדקה", noMatches: "לא נמצאו יחידות פרסום מתאימות לחיפוש.", loadFailure: "לא ניתן לאמת את תור הבדיקה.", emptyTitle: "אין פריטים מתאימים בתור", emptyBody: "נסו כותרת, מחבר או מצב אחר.", errorTitle: "לא ניתן לאמת את התור", errorBody: "מטא־נתוני התור אינם זמינים משום שרשימת הפריטים, קישור הביקורת או קישורי המקור לא עברו בדיקה." }
  };
  const queueKindLabels = {
    en: { editorial: "Editorial", research_essay: "Research essay", historical_essay: "Historical essay", response: "Response", correction: "Correction", eulogy: "Eulogy", biographical_essay: "Biographical essay", textual_study: "Textual study", editorial_notices: "Editorial notices", complete_siman: "Complete siman", complete_teshuvah: "Complete teshuvah", self_contained_chapter: "Self-contained chapter", standalone_essay: "Standalone essay", whole_work: "Whole work" },
    he: { editorial: "דברי מערכת", research_essay: "מאמר מחקרי", historical_essay: "מאמר היסטורי", response: "תגובה", correction: "תיקון", eulogy: "הספד", biographical_essay: "מאמר ביוגרפי", textual_study: "מחקר טקסטואלי", editorial_notices: "הודעות מערכת", complete_siman: "סימן שלם", complete_teshuvah: "תשובה שלמה", self_contained_chapter: "פרק עצמאי", standalone_essay: "מאמר עצמאי", whole_work: "חיבור שלם" }
  };
  const unitKindLabels = {
    en: { whole_work: "Whole work", complete_siman: "Complete siman", complete_teshuvah: "Complete teshuvah", self_contained_chapter: "Self-contained chapter", standalone_essay: "Standalone essay" },
    he: { whole_work: "החיבור כולו", complete_siman: "סימן שלם", complete_teshuvah: "תשובה שלמה", self_contained_chapter: "פרק עצמאי", standalone_essay: "מאמר עצמאי" }
  };
  const claimTypeLabels = {
    en: { descriptive: "Descriptive", interpretive: "Interpretive", deontic: "Deontic" },
    he: { descriptive: "תיאורי", interpretive: "פרשני", deontic: "נורמטיבי" }
  };
  const firstIssueLabels = {
    en: { logical_gap: "First logical gap", contradiction: "First contradiction", internal_inconsistency: "First internal inconsistency" },
    he: { logical_gap: "הפער הלוגי הראשון", contradiction: "הסתירה הראשונה", internal_inconsistency: "חוסר העקביות הפנימי הראשון" }
  };
  const exactSourceNotice = {
    en: "Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.",
    he: "הציטוטים לקוחים ממסד הנתונים האישי שלי. קישורים לספריא מובאים לעיון. איני יכול להבטיח התאמה של כל אות ואות."
  };
  const claimIdPattern = /^[a-z][a-z0-9_-]{0,79}$/;
  const linkIdPattern = /^[a-z][a-z0-9_-]{0,79}$/;
  const unitKinds = new Set(["whole_work","complete_siman","complete_teshuvah","self_contained_chapter","standalone_essay"]);
  const queueKinds = new Set(["biographical_essay","complete_siman","complete_teshuvah","correction","editorial","editorial_notices","eulogy","historical_essay","research_essay","response","self_contained_chapter","standalone_essay","textual_study","whole_work"]);
  const unitStatuses = new Set(["queued","in_review","audited","excluded"]);
  const langParam = new URLSearchParams(location.search).get("lang");
  let language = langParam === "he" ? "he" : "en";
  let itemsByLanguage = { en: [], he: [] };
  let items = [];
  let loadError = false;
  let auditDataLoaded = false;
  let queueIssues = [];
  let queueLoadError = false;
  let queueLoaded = false;
  const filter = document.getElementById("outcome-filter");
  const query = document.getElementById("query");
  const cards = document.getElementById("audit-cards");
  const emptyState = document.getElementById("empty-state");
  const errorState = document.getElementById("error-state");
  const resultCount = document.getElementById("result-count");
  const toggle = document.getElementById("language-toggle");
  const weeklyFeed = document.getElementById("weekly-feed-link");
  const queueFilter = document.getElementById("queue-status");
  const queueQuery = document.getElementById("queue-query");
  const queueCards = document.getElementById("queue-cards");
  const queueEmpty = document.getElementById("queue-empty");
  const queueError = document.getElementById("queue-error");
  const queueResultCount = document.getElementById("queue-result-count");

  function validHref(value) {
    if (typeof value !== "string" || !value || value.length > 2048 || /[\\\u0000-\u001f]/.test(value)) return false;
    try {
      const url = new URL(value, location.origin);
      return url.protocol === "https:" && !url.username && !url.password;
    } catch (_) {
      return false;
    }
  }
  function hasTimezone(value) {
    return /(?:Z|[+-]\d{2}:\d{2})$/i.test(value);
  }
  function validDataset(dataset) {
    if (!dataset || dataset.schema_version !== 2 || !Array.isArray(dataset.items)) throw new Error("Unsupported audit list");
    if (typeof dataset.generated_at !== "string" || !hasTimezone(dataset.generated_at) || Number.isNaN(Date.parse(dataset.generated_at))) throw new Error("Invalid feed date");
    const seenAudits = new Set();
    const workMaps = new Map();
    for (const item of dataset.items) {
      if (!item || typeof item.id !== "string" || !/^[a-z][a-z0-9_-]{0,79}$/.test(item.id) || seenAudits.has(item.id)) throw new Error("Invalid audit ID");
      seenAudits.add(item.id);
      if (typeof item.published_at !== "string" || !hasTimezone(item.published_at) || Number.isNaN(Date.parse(item.published_at))) throw new Error("Invalid audit date");
      for (const field of ["title", "author", "work", "summary"]) if (typeof item[field] !== "string" || !item[field].trim()) throw new Error("Missing translated field");
      if (item.material_claim_inventory_complete !== true) throw new Error("Missing editor attestation that the material-claim inventory is complete");
      const coverage = item.coverage;
      if (!coverage || typeof coverage.work_id !== "string" || !claimIdPattern.test(coverage.work_id) || coverage.inventory_complete !== true || !Array.isArray(coverage.inventory_source_ids) || coverage.inventory_source_ids.length === 0 || !coverage.inventory_source_ids.every(id=>typeof id === "string" && claimIdPattern.test(id)) || typeof coverage.current_unit_id !== "string" || !claimIdPattern.test(coverage.current_unit_id) || !coverage.queue_ref || typeof coverage.queue_ref.inventory_id !== "string" || !claimIdPattern.test(coverage.queue_ref.inventory_id) || coverage.queue_ref.unit_id !== coverage.current_unit_id || !coverage.work_title || typeof coverage.work_title.en !== "string" || !coverage.work_title.en.trim() || typeof coverage.work_title.he !== "string" || !coverage.work_title.he.trim() || !Array.isArray(coverage.units) || coverage.units.length === 0 || coverage.units.length > 10000) throw new Error("Missing or invalid work coverage");
      const unitIds = new Set();
      let currentUnit = null;
      for (const unit of coverage.units) {
        if (!unit || typeof unit.id !== "string" || !claimIdPattern.test(unit.id) || unitIds.has(unit.id) || !unitKinds.has(unit.kind) || !unitStatuses.has(unit.status) || !unit.title || typeof unit.title.en !== "string" || !unit.title.en.trim() || typeof unit.title.he !== "string" || !unit.title.he.trim()) throw new Error("Invalid work coverage unit");
        unitIds.add(unit.id);
        if (unit.id === coverage.current_unit_id) currentUnit = unit;
      }
      if (!currentUnit || currentUnit.status !== "audited") throw new Error("Current work coverage unit must be audited");
      const workMap = JSON.stringify([coverage.work_title,coverage.inventory_complete,coverage.inventory_source_ids,coverage.units]);
      if (workMaps.has(coverage.work_id) && workMaps.get(coverage.work_id) !== workMap) throw new Error("Audit entries for one work must share the same coverage map");
      workMaps.set(coverage.work_id,workMap);
      if (!Array.isArray(item.topics) || !item.topics.every(topic=>typeof topic === "string" && topic.trim()) || !Array.isArray(item.findings) || item.findings.length === 0 || !Array.isArray(item.sources) || item.sources.length === 0) throw new Error("Missing audit evidence");
      if (!item.source_notice || item.source_notice.en !== exactSourceNotice.en || item.source_notice.he !== exactSourceNotice.he) throw new Error("Invalid provenance notice");
      const seenFindings = new Set();
      for (const finding of item.findings) {
        if (!finding || !claimIdPattern.test(finding.id || "") || seenFindings.has(finding.id)) throw new Error("Invalid or duplicate finding ID");
        seenFindings.add(finding.id);
        if (!allowedStatuses.has(finding.status) || !Object.hasOwn(claimTypeLabels.en,finding.claim_type) || !finding.summary || typeof finding.summary.en !== "string" || !finding.summary.en.trim() || typeof finding.summary.he !== "string" || !finding.summary.he.trim()) throw new Error("Unpublishable audit status, type or translation");
        const needsFirstIssue = issueStatuses.has(finding.status);
        const hasFirstIssueFields = Object.hasOwn(finding,"first_issue_link_id") || Object.hasOwn(finding,"first_issue_summary");
        if (needsFirstIssue) {
          if (typeof finding.first_issue_link_id !== "string" || !linkIdPattern.test(finding.first_issue_link_id) || !finding.first_issue_summary || typeof finding.first_issue_summary.en !== "string" || !finding.first_issue_summary.en.trim() || typeof finding.first_issue_summary.he !== "string" || !finding.first_issue_summary.he.trim()) throw new Error("Missing or invalid first issue");
        } else if (hasFirstIssueFields) throw new Error("Supported and conditional findings must not carry a first issue");
      }
      const sourceIds = new Set();
      for (const source of item.sources) {
        if (!source || typeof source.id !== "string" || !claimIdPattern.test(source.id) || sourceIds.has(source.id) || typeof source.title !== "string" || !source.title.trim() || typeof source.url !== "string" || !source.url.startsWith("https://") || !validHref(source.url)) throw new Error("Invalid source link");
        sourceIds.add(source.id);
        if (source.author !== undefined && typeof source.author !== "string") throw new Error("Invalid source author");
        if (source.reference !== undefined && typeof source.reference !== "string") throw new Error("Invalid source reference");
      }
      const sourceAnalysis = item.source_analysis;
      if (!sourceAnalysis || typeof sourceAnalysis.engine_id !== "string" || !sourceAnalysis.engine_id.trim() || typeof sourceAnalysis.engine_version !== "string" || !sourceAnalysis.engine_version.trim() || typeof sourceAnalysis.model_id !== "string" || !sourceAnalysis.model_id.trim() || ![sourceAnalysis.adapter_sha256,sourceAnalysis.model_sha256,sourceAnalysis.prompt_sha256,sourceAnalysis.input_sha256,sourceAnalysis.output_sha256].every(digest=>typeof digest === "string" && /^[a-f0-9]{64}$/.test(digest)) || sourceAnalysis.deterministic_decode !== true || sourceAnalysis.temperature_milli !== 0 || !Number.isSafeInteger(sourceAnalysis.seed) || sourceAnalysis.seed < 0 || typeof sourceAnalysis.completed_at !== "string" || !hasTimezone(sourceAnalysis.completed_at) || Number.isNaN(Date.parse(sourceAnalysis.completed_at)) || Date.parse(sourceAnalysis.completed_at) > Date.parse(item.published_at)) throw new Error("Invalid automated source-analysis record");
      if (new Set(coverage.inventory_source_ids).size !== coverage.inventory_source_ids.length || coverage.inventory_source_ids.some(id=>!sourceIds.has(id))) throw new Error("Work inventory source IDs must resolve to listed sources");
      const packageUrl = item.package && typeof item.package.url === "string" ? new URL(item.package.url,location.origin) : null;
      if (!item.package || !validHref(item.package.url) || !packageUrl || packageUrl.origin !== location.origin || !packageUrl.pathname.startsWith("/packages/") || !packageUrl.pathname.toLowerCase().endsWith(".zip") || !/^[a-f0-9]{64}$/.test(item.package.sha256 || "") || !Number.isSafeInteger(item.package.size_bytes) || item.package.size_bytes <= 0) throw new Error("Invalid proof package");
    }
    return dataset.items;
  }
  function validQueueData(dataset) {
    if (!dataset || dataset.schema_version !== 1 || !Array.isArray(dataset.issues)) throw new Error("Unsupported review queue");
    const issueIds = new Set();
    for (const issue of dataset.issues) {
      if (!issue || typeof issue.id !== "string" || !claimIdPattern.test(issue.id) || issueIds.has(issue.id)) throw new Error("Invalid queue issue ID");
      issueIds.add(issue.id);
      for (const field of ["title", "publisher", "issue_date_label", "inventory_basis", "queue_notice"]) {
        if (!issue[field] || typeof issue[field].en !== "string" || !issue[field].en.trim() || typeof issue[field].he !== "string" || !issue[field].he.trim()) throw new Error("Invalid bilingual queue issue field");
      }
      if (issue.inventory_complete !== true || !validHref(issue.contents_url) || !Array.isArray(issue.units) || issue.units.length === 0) throw new Error("Invalid queue issue inventory");
      const unitIds = new Set();
      for (const unit of issue.units) {
        if (!unit || typeof unit.id !== "string" || !claimIdPattern.test(unit.id) || unitIds.has(unit.id) || !queueKinds.has(unit.kind) || !unit.title || typeof unit.title.en !== "string" || !unit.title.en.trim() || typeof unit.title.he !== "string" || !unit.title.he.trim() || !unit.reason || typeof unit.reason.en !== "string" || !unit.reason.en.trim() || typeof unit.reason.he !== "string" || !unit.reason.he.trim() || !["queued", "in_review", "audited", "excluded"].includes(unit.status) || !validHref(unit.source_url)) throw new Error("Invalid queue unit");
        if (unit.status === "audited" ? typeof unit.audit_id !== "string" || !claimIdPattern.test(unit.audit_id) : Object.hasOwn(unit, "audit_id")) throw new Error("Invalid queue audit reference");
        const sourceUrl = new URL(unit.source_url, location.origin);
        const sourceId = unit.source_id === undefined ? unit.id : String(unit.source_id);
        const queryId = sourceUrl.searchParams.get("id");
        if (!/^[a-z0-9][a-z0-9_-]{0,79}$/.test(sourceId) || (queryId !== null && queryId !== sourceId) || (/^\d+$/.test(sourceId) && queryId !== sourceId)) throw new Error("Queue unit URL does not match its source ID");
        if (unit.author !== undefined && unit.author !== null && typeof unit.author !== "string") throw new Error("Invalid queue author");
        if (unit.authors !== undefined && (!Array.isArray(unit.authors) || !unit.authors.every(author=>typeof author === "string" && author.trim()))) throw new Error("Invalid queue authors");
        if (unit.parent_id !== undefined && (typeof unit.parent_id !== "string" || !/^[a-z0-9][a-z0-9_-]{0,79}$/.test(unit.parent_id))) throw new Error("Invalid queue parent");
        unitIds.add(unit.id);
      }
      for (const unit of issue.units) {
        if (!unit.parent_id) continue;
        const parent = issue.units.find(candidate=>candidate.id===unit.parent_id);
        if (!parent || parent === unit || String(parent.source_id ?? parent.id) !== String(unit.source_id ?? unit.id)) throw new Error("Invalid queue parent source mapping");
      }
    }
    return dataset.issues;
  }
  function validateQueueAuditParity() {
    const audits = new Map(itemsByLanguage.en.map(item=>[item.id,item]));
    const queueUnits = new Map();
    for (const issue of queueIssues) {
      for (const unit of issue.units) queueUnits.set(issue.id + "\u0000" + unit.id, {issue,unit});
    }
    const referenced = new Set();
    for (const [auditId,item] of audits) {
      const ref = item.coverage.queue_ref;
      const key = ref.inventory_id + "\u0000" + ref.unit_id;
      const entry = queueUnits.get(key);
      if (!entry || entry.unit.status !== "audited" || entry.unit.audit_id !== auditId || referenced.has(key)) throw new Error("Audit record and queue status do not match");
      referenced.add(key);
    }
    for (const [key,{issue,unit}] of queueUnits) {
      if (unit.status !== "audited") continue;
      const item = audits.get(unit.audit_id);
      if (!item || item.coverage.queue_ref.inventory_id !== issue.id || item.coverage.queue_ref.unit_id !== unit.id) throw new Error("Queue audit link does not resolve to this unit");
    }
  }
  function languageShape(list) {
    return JSON.stringify(list.map(item => ({ id:item.id, date:item.published_at, author:item.author, work:item.work, topics:item.topics, material_claim_inventory_complete:item.material_claim_inventory_complete, coverage:item.coverage, source_analysis:item.source_analysis, findings:item.findings.map(f=>[f.id,f.status,f.claim_type,f.first_issue_link_id||"",f.first_issue_summary||null]), sources:item.sources.map(s=>[s.id,s.title,s.url,s.author||"",s.reference||""]), notice:item.source_notice, digest:item.package.sha256, url:item.package.url, size:item.package.size_bytes })));
  }
  function showLanguage(lang) {
    language = lang;
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "he" ? "rtl" : "ltr";
    document.querySelectorAll("[data-en]").forEach(node => { node.hidden = lang !== "en"; });
    document.querySelectorAll("[data-he]").forEach(node => { node.hidden = lang !== "he"; });
    toggle.textContent = lang === "he" ? "English" : "עברית";
    toggle.setAttribute("aria-label", lang === "he" ? "Read in English" : "Read in Hebrew");
    toggle.setAttribute("aria-pressed", String(lang === "he"));
    document.title = lang === "he" ? "בדיקת הטיעון" : "Human Slop Audit";
    query.placeholder = lang === "he" ? "חיפוש בבדיקות" : "Search the checked library";
    Array.from(filter.options).forEach(option => { option.textContent = labels[lang][option.value]; });
    queueQuery.placeholder = lang === "he" ? "חיפוש בתור הפרסומים" : "Search the publication queue";
    Array.from(queueFilter.options).forEach(option => { option.textContent = queueLabels[lang][option.value]; });
    filter.value = "all";
    queueFilter.value = "all";
    weeklyFeed.href = lang === "he" ? "/feed-he.xml" : "/feed.xml";
    items = itemsByLanguage[lang];
    draw();
    drawQueue();
  }
  function formatDate(iso, lang) {
    return new Intl.DateTimeFormat(lang === "he" ? "he-IL" : "en-US", { year:"numeric", month:"short", day:"numeric", timeZone:"UTC" }).format(new Date(iso));
  }
  function el(name, className, text) {
    const node = document.createElement(name);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function matches(item, needle, status) {
    const coverage = item.coverage;
    return (status === "all" || item.findings.some(finding => finding.status === status)) &&
      (!needle || [item.title,item.author,item.work,item.summary,coverage.work_title.en,coverage.work_title.he,...coverage.units.flatMap(unit=>[unit.title.en,unit.title.he]),...item.topics,...item.findings.map(f=>f.summary[language])].join(" ").toLocaleLowerCase(language).includes(needle));
  }
  function drawCard(item) {
    const card = el("article","audit-card");
    card.id = "audit-" + item.id;
    const coverage = item.coverage;
    const currentUnit = coverage.units.find(unit=>unit.id===coverage.current_unit_id);
    const meta = el("div","audit-meta");
    const time = el("time","",formatDate(item.published_at,language));
    time.dateTime = item.published_at;
    meta.append(time,el("span","",coverage.work_title[language]));
    const title = el("h3","",item.title);
    title.id = "title-" + item.id;
    card.setAttribute("aria-labelledby",title.id);
    const scope = el("p","coverage-scope",unitKindLabels[language][currentUnit.kind] + " · " + currentUnit.title[language]);
    card.append(meta,title,el("p","audit-author",item.author),scope,el("p","audit-summary",item.summary),el("p","claim-inventory-note",labels[language].claimInventory));
    const coverageDetails = document.createElement("details");
    coverageDetails.className = "coverage-queue";
    coverageDetails.append(el("summary","",labels[language].coverage + " · " + coverage.units.length + " " + labels[language].unitCount));
    const coverageList = document.createElement("ul");
    for (const unit of coverage.units) {
      const entry = document.createElement("li");
      const unitLabel = unitKindLabels[language][unit.kind] + " · " + unit.title[language];
      entry.append(el("span","coverage-unit-title",unitLabel),el("span","coverage-unit-status status-"+unit.status,labels[language][unit.status]));
      coverageList.append(entry);
    }
    coverageDetails.append(el("p","coverage-note",labels[language].coverageNotice));
    coverageDetails.append(coverageList);
    card.append(coverageDetails);
    const findings = el("section","finding-block");
    findings.append(el("h4","",labels[language].finding));
    const list = el("ul","finding-list-card");
    for (const finding of item.findings) {
      const entry = document.createElement("li");
      const idLink = el("a","finding-id",labels[language].claim + " " + finding.id);
      idLink.href = item.package.url + "#claim=" + encodeURIComponent(finding.id);
      idLink.download = "";
      idLink.setAttribute("aria-label",labels[language].claimDownload + " " + finding.id);
      const pill = el("span","finding-tag");
      pill.append(el("span","tag-point"),document.createTextNode(labels[language][finding.status]));
      entry.append(idLink,pill,el("span","claim-type",claimTypeLabels[language][finding.claim_type]),el("span","finding-text",finding.summary[language]));
      if (issueStatuses.has(finding.status)) {
        const issue = el("p","first-issue");
        const link = el("a","first-issue-link",finding.first_issue_link_id);
        link.href = item.package.url + "#claim=" + encodeURIComponent(finding.id) + "&link=" + encodeURIComponent(finding.first_issue_link_id);
        link.download = "";
        link.setAttribute("aria-label",firstIssueLabels[language][finding.status] + ": " + finding.first_issue_link_id + ". " + labels[language].download);
        issue.append(el("strong","",firstIssueLabels[language][finding.status] + ":"),document.createTextNode(" " + finding.first_issue_summary[language] + " "),link);
        entry.append(issue);
      }
      list.append(entry);
    }
    findings.append(list);
    const sourceSection = el("section","audit-sources");
    sourceSection.append(el("h4","",labels[language].source));
    const sourceList = document.createElement("ul");
    for (const source of item.sources) {
      const entry = document.createElement("li");
      const label = [source.title,source.reference,source.author].filter(Boolean).join(" · ");
      const link = el("a","",label);
      link.href = source.url;
      link.rel = "noreferrer";
      if (new URL(source.url,location.origin).origin !== location.origin) link.target = "_blank";
      entry.append(link);
      sourceList.append(entry);
    }
    sourceSection.append(sourceList);
    const sourceAnalysis = el("p","source-review-note",labels[language].sourceAnalysis + ": " + item.source_analysis.engine_id + " " + item.source_analysis.engine_version + " · " + item.source_analysis.model_id + " · " + formatDate(item.source_analysis.completed_at,language) + ". " + labels[language].sourceAnalysisLimit);
    const pkg = el("a","package-link");
    pkg.href = item.package.url;
    pkg.download = "";
    pkg.setAttribute("aria-label",labels[language].download + ": " + item.title + ", SHA-256 " + item.package.sha256);
    pkg.append(el("span","",labels[language].download),el("span","package-details","SHA-256 " + item.package.sha256));
    card.append(findings,sourceSection,sourceAnalysis,pkg);
    return card;
  }
  function draw() {
    if (!cards) return;
    cards.replaceChildren();
    errorState.replaceChildren();
    errorState.hidden = !loadError;
    emptyState.hidden = loadError || items.length !== 0;
    cards.hidden = loadError || items.length === 0;
    resultCount.textContent = "";
    if (loadError) {
      errorState.append(el("p", "empty-label", labels[language].errorTitle), el("h3", "", labels[language].errorHeading), el("p", "", labels[language].errorBody));
      resultCount.textContent = labels[language].loadFailure;
      return;
    }
    if (items.length === 0) return;
    const visible = items.filter(item=>matches(item,query.value.trim().toLocaleLowerCase(language),filter.value||"all"));
    for (const item of visible) cards.append(drawCard(item));
    resultCount.textContent = visible.length === 0 ? labels[language].noMatches : visible.length + " " + (language==="he"?"בדיקות":"audits");
    if (location.hash.startsWith("#audit-")) document.getElementById(location.hash.slice(1))?.scrollIntoView({block:"center"});
  }
  function drawQueue() {
    if (!queueCards) return;
    queueCards.replaceChildren();
    queueCards.setAttribute("aria-busy", String(!queueLoaded && !queueLoadError));
    queueEmpty.replaceChildren();
    queueError.replaceChildren();
    queueError.hidden = !queueLoadError;
    queueEmpty.hidden = true;
    queueCards.hidden = true;
    queueResultCount.textContent = "";
    if (queueLoadError) {
      queueError.append(el("p", "empty-label", queueLabels[language].errorTitle), el("p", "", queueLabels[language].errorBody));
      queueResultCount.textContent = queueLabels[language].loadFailure;
      return;
    }
    if (!queueLoaded || !auditDataLoaded) return;
    if (loadError) {
      queueError.append(el("p", "empty-label", queueLabels[language].errorTitle), el("p", "", queueLabels[language].errorBody));
      queueError.hidden = false;
      queueResultCount.textContent = queueLabels[language].loadFailure;
      return;
    }
    try {
      validateQueueAuditParity();
    } catch (_) {
      queueError.append(el("p", "empty-label", queueLabels[language].errorTitle), el("p", "", queueLabels[language].errorBody));
      queueError.hidden = false;
      queueResultCount.textContent = queueLabels[language].loadFailure;
      return;
    }

    const needle = queueQuery.value.trim().toLocaleLowerCase(language);
    const status = queueFilter.value || "all";
    const visibleIssues = [];
    for (const issue of queueIssues) {
      const visibleUnits = issue.units.filter(unit => {
        if (status !== "all" && unit.status !== status) return false;
        const authorText = [unit.author, ...(unit.authors || [])].filter(Boolean).join(" ");
        const searchable = [issue.title.en, issue.title.he, issue.publisher.en, issue.publisher.he,
          issue.issue_date_label.en, issue.issue_date_label.he, issue.inventory_basis.en, issue.inventory_basis.he,
          unit.title.en, unit.title.he, unit.reason.en, unit.reason.he, authorText].join(" ").toLocaleLowerCase(language);
        return !needle || searchable.includes(needle);
      });
      if (visibleUnits.length) visibleIssues.push({ issue, units: visibleUnits });
    }
    const visibleCount = visibleIssues.reduce((count, group) => count + group.units.length, 0);
    if (visibleCount === 0) {
      queueEmpty.append(el("p", "empty-label", queueLabels[language].emptyTitle), el("p", "", queueLabels[language].emptyBody));
      queueEmpty.hidden = false;
      queueResultCount.textContent = queueLabels[language].noMatches;
      return;
    }

    queueCards.hidden = false;
    for (const { issue, units } of visibleIssues) {
      const card = el("article", "queue-issue");
      const head = el("header", "queue-issue-head");
      const heading = el("h3", "", issue.title[language]);
      card.setAttribute("aria-labelledby", "queue-title-" + issue.id);
      heading.id = "queue-title-" + issue.id;
      head.append(heading, el("p", "queue-issue-meta", issue.publisher[language] + " · " + issue.issue_date_label[language] + " · " + units.length + " " + queueLabels[language].units));
      head.append(el("p", "queue-issue-basis", issue.inventory_basis[language]));
      head.append(el("p", "queue-issue-notice", issue.queue_notice[language]));
      const contents = el("a", "", language === "he" ? "לתוכן העניינים של הגיליון" : "Open issue contents");
      contents.href = issue.contents_url;
      contents.target = "_blank";
      contents.rel = "noreferrer";
      head.append(contents);
      card.append(head);

      const grid = el("div", "queue-unit-grid");
      for (const unit of units) {
        const entry = el("section", "queue-unit");
        entry.setAttribute("aria-label", queueLabels[language][unit.status] + ": " + unit.title[language]);
        const kind = queueKindLabels[language][unit.kind] || unit.kind.replaceAll("_", " ");
        entry.append(el("span", "queue-status-tag status-" + unit.status, queueLabels[language][unit.status]));
        entry.append(el("h4", "", unit.title[language]));
        entry.append(el("p", "queue-unit-kind", kind));
        const authors = [unit.author, ...(unit.authors || [])].filter(Boolean);
        entry.append(el("p", "queue-unit-author", authors.length ? authors.join(" · ") : queueLabels[language].authorPending));
        if (unit.parent_id) {
          const parent = issue.units.find(candidate=>candidate.id===unit.parent_id);
          if (parent) entry.append(el("p", "queue-unit-parent", (language === "he" ? "חלק מתוך: " : "Part of: ") + parent.title[language]));
        }
        entry.append(el("p", "queue-unit-reason", unit.reason[language]));
        const link = el("a", "queue-unit-link", queueLabels[language].publishedItem);
        link.href = unit.source_url;
        link.target = "_blank";
        link.rel = "noreferrer";
        entry.append(link);
        if (unit.audit_id) {
          const auditLink = el("a", "queue-audit-link", queueLabels[language].auditResult);
          auditLink.href = "/?lang=" + language + "#audit-" + encodeURIComponent(unit.audit_id);
          entry.append(auditLink);
        }
        grid.append(entry);
      }
      card.append(grid);
      queueCards.append(card);
    }
    queueResultCount.textContent = visibleCount + " " + queueLabels[language].units;
  }
  toggle.addEventListener("click",()=>{
    const url = new URL(location.href);
    url.searchParams.set("lang",language==="en"?"he":"en");
    history.replaceState(null,"",url);
    query.value = "";
    queueQuery.value = "";
    showLanguage(language==="en"?"he":"en");
  });
  document.getElementById("filters").addEventListener("submit",event=>{
    event.preventDefault();
    draw();
  });
  query.addEventListener("input",draw);
  filter.addEventListener("change",draw);
  document.getElementById("queue-filters").addEventListener("submit",event=>{
    event.preventDefault();
    drawQueue();
  });
  queueQuery.addEventListener("input",drawQueue);
  queueFilter.addEventListener("change",drawQueue);
  Promise.all([
    fetch("./audits-en.json",{cache:"no-cache"}).then(response=>{if(!response.ok)throw new Error("English feed unavailable");return response.json();}),
    fetch("./audits-he.json",{cache:"no-cache"}).then(response=>{if(!response.ok)throw new Error("Hebrew feed unavailable");return response.json();})
  ]).then(([en,he])=>{
    itemsByLanguage={en:validDataset(en),he:validDataset(he)};
    if(languageShape(itemsByLanguage.en)!==languageShape(itemsByLanguage.he))throw new Error("Translated audits do not match");
    auditDataLoaded=true;
    showLanguage(language);
  }).catch(()=>{
    loadError=true;
    auditDataLoaded=true;
    itemsByLanguage={en:[],he:[]};
    items=[];
    draw();
    drawQueue();
  });
  fetch("./review-queue.json",{cache:"no-cache"}).then(response=>{
    if(!response.ok)throw new Error("Review queue unavailable");
    return response.json();
  }).then(dataset=>{
    queueIssues=validQueueData(dataset);
    queueLoaded=true;
    drawQueue();
  }).catch(()=>{
    queueLoadError=true;
    queueLoaded=true;
    queueIssues=[];
    drawQueue();
  });
  showLanguage(language);
})();
