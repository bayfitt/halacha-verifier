(() => {
  "use strict";

  const allowedStatuses = new Set(["supported", "conditional", "logical_gap", "contradiction", "internal_inconsistency"]);
  const issueStatuses = new Set(["logical_gap", "contradiction", "internal_inconsistency"]);
  const labels = {
    en: { all: "All findings", supported: "Supported", conditional: "Conditional", logical_gap: "Logical gap", contradiction: "Contradiction", internal_inconsistency: "Internal inconsistency", finding: "Finding", claim: "CLAIM", download: "Download the proof package", claimDownload: "Download the proof package for claim", source: "Sources", coverage: "Coverage of the full work", coverageNotice: "The unit list, completion assertion, and unit statuses are supplied by the editor; the logic checker does not confirm that every unit is present or audited.", claimInventory: "Material-claim inventory: editor attested complete. The verifier checks submitted claims only and cannot prove that none were omitted.", sourceAnalysis: "Automated source analysis", sourceAnalysisLimit: "The trace and hashes are checked; they do not prove that the reading is correct.", unitCount: "units", noMatches: "No checked audits match that search.", loadFailure: "The audits could not be verified and are not being shown.", errorTitle: "THE FEED COULD NOT BE VERIFIED", errorHeading: "The audits are unavailable right now.", errorBody: "No audit has been shown because its data could not be checked.", queued: "Queued", in_review: "In review", audited: "Editor marked audited", excluded: "Excluded", sourceId: "Publisher source ID", parentUnit: "Parent unit" },
    he: { all: "כל הממצאים", supported: "נתמך", conditional: "מותנה", logical_gap: "פער לוגי", contradiction: "סתירה", internal_inconsistency: "חוסר עקביות פנימי", finding: "ממצא", claim: "טענה", download: "להורדת חבילת ההוכחות", claimDownload: "להורדת חבילת ההוכחות לטענה", source: "מקורות", coverage: "יחידות החיבור", coverageNotice: "רשימת היחידות, הצהרת השלמות ומצבי היחידות נמסרו בידי העורך; בודק ההיגיון אינו מאשר שכל היחידות כלולות או שנבדקו.", claimInventory: "מלאי הטענות המהותיות: העורך הצהיר שהוא שלם. המאמת בודק רק את הטענות שהוגשו ואינו יכול להוכיח שלא הושמטה טענה.", sourceAnalysis: "ניתוח מקורות אוטומטי", sourceAnalysisLimit: "העקבה והגיבובים נבדקו; אין בכך הוכחה שהקריאה נכונה.", unitCount: "יחידות", noMatches: "לא נמצאו בדיקות מתאימות לחיפוש.", loadFailure: "לא ניתן לאמת את הבדיקות ולכן הן אינן מוצגות.", errorTitle: "לא ניתן לאמת את העדכון", errorHeading: "הבדיקות אינן זמינות כעת.", errorBody: "בדיקות לא הוצגו משום שלא ניתן לבדוק את הנתונים שלהן.", queued: "בתור", in_review: "בבדיקה", audited: "סומנה כנבדקת בידי העורך", excluded: "הוחרגה", sourceId: "מזהה המקור אצל המוציא לאור", parentUnit: "יחידת אב" }
  };
  const reviewBundleLabels = {
    en: {
      link: "Signed review bundle",
      linkAria: "Download the signed review bundle JSON. Manifest-listed SHA-256",
      digest: "Bundle SHA-256 (manifest)",
      loading: "Checking the public review manifest…",
      manifestFailure: "Signed review bundle unavailable: the public review manifest is missing or invalid.",
      noMatch: "No signed review bundle matches this audit package."
    },
    he: {
      link: "חבילת ביקורת חתומה",
      linkAria: "הורדת קובץ JSON של חבילת הביקורת החתומה. גיבוב SHA-256 לפי המניפסט",
      digest: "SHA-256 של חבילת הביקורת לפי המניפסט",
      loading: "בודק את מניפסט הביקורות הציבורי…",
      manifestFailure: "חבילת ביקורת חתומה אינה זמינה: מניפסט הביקורות הציבורי חסר או אינו תקין.",
      noMatch: "לא נמצאה במניפסט חבילת ביקורת חתומה התואמת לחבילת בדיקה זו."
    }
  };
  const queueLabels = {
    en: { all: "All queue statuses", queued: "Queued", in_review: "In review", audited: "Published audit", excluded: "Excluded", units: "publication units", authorPending: "No publisher-checked author or institution", publishedItem: "Open published item", auditResult: "Open checked audit", noMatches: "No publication units match this search.", loadFailure: "The review queue could not be verified.", emptyTitle: "NO QUEUE ITEMS MATCH", emptyBody: "Try another title, author or queue status.", errorTitle: "THE QUEUE COULD NOT BE VERIFIED", errorBody: "Queue metadata is unavailable because its inventory, author evidence, unit boundaries or source links failed validation.", contributorRoles: { author: "Author", publisher: "Publisher", editor: "Editor", translator: "Translator", commentator: "Commentator", source_text_author: "Source text author", source_text_provider: "Source text provider", unknown: "Unknown role" }, contributorEntities: { human: "person", institution: "institution", system: "system", unknown: "unknown entity" }, evidenceStates: { publisher_page_checked: "publisher page checked", feed_observed: "feed metadata only", unverified: "unverified" }, boundaryKinds: { publisher_contents_entry: "Publisher contents entry", page_range: "Page range", section_heading: "Section heading", reply_letter: "Reply letter", whole_document: "Whole document", editorial_boundary: "Editorial boundary", other: "Other boundary" }, attributionEvidence: "Attribution evidence", boundaryEvidence: "Unit boundary evidence", evidenceLink: "Open evidence page", bylineText: "Publisher byline record", boundaryText: "Recorded unit boundary" },
    he: { all: "כל מצבי התור", queued: "בתור", in_review: "בבדיקה", audited: "ביקורת שפורסמה", excluded: "הוחרגה", units: "יחידות פרסום", authorPending: "טרם נבדק מחבר או מוסד בדף המוציא לאור", publishedItem: "לפתיחת הפרסום", auditResult: "לפתיחת הביקורת שנבדקה", noMatches: "לא נמצאו יחידות פרסום מתאימות לחיפוש.", loadFailure: "לא ניתן לאמת את תור הבדיקה.", emptyTitle: "אין פריטים מתאימים בתור", emptyBody: "נסו כותרת, מחבר או מצב אחר.", errorTitle: "לא ניתן לאמת את התור", errorBody: "מטא־נתוני התור אינם זמינים משום שרשימת הפריטים, ראיות הייחוס, גבולות היחידה או קישורי המקור לא עברו בדיקה.", contributorRoles: { author: "מחבר/ת", publisher: "מוציא/ה לאור", editor: "עורך/ת", translator: "מתרגם/ת", commentator: "פרשן/נית", source_text_author: "מחבר/ת המקור", source_text_provider: "ספק הטקסט המקורי", unknown: "תפקיד לא ידוע" }, contributorEntities: { human: "אדם", institution: "מוסד", system: "מערכת", unknown: "ישות לא ידועה" }, evidenceStates: { publisher_page_checked: "נבדק בדף המוציא לאור", feed_observed: "מטא־נתוני הזנה בלבד", unverified: "לא אומת" }, boundaryKinds: { publisher_contents_entry: "רשומת תוכן אצל המוציא לאור", page_range: "טווח עמודים", section_heading: "כותרת סעיף", reply_letter: "מכתב תשובה", whole_document: "המסמך כולו", editorial_boundary: "גבול עריכתי", other: "גבול אחר" }, attributionEvidence: "ראיות לייחוס", boundaryEvidence: "ראיות לגבולות היחידה", evidenceLink: "פתיחת דף הראיות", bylineText: "רשומת הייחוס של המוציא לאור", boundaryText: "גבול היחידה המתועד" }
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
  const graphLabels = {
    en: {
      summary: "Claim graph · derived evidence view",
      authority: "Derived evidence view. It has no halakhic ruling authority.",
      loading: "Loading graph evidence…",
      openToLoad: "Open to load the graph evidence.",
      manifestFailure: "Claim graph unavailable: the graph manifest could not be verified.",
      bindingFailure: "Claim graph unavailable: its manifest row does not bind uniquely to this audit package.",
      loadFailure: "Claim graph unavailable: its data or digest checks failed.",
      graphTitle: "Claim evidence graph",
      graphDescription: "A visual view of the claim, premises, passages, formula atoms, finding, and their recorded links. The ordered premise list follows.",
      textualView: "Textual evidence view",
      nodes: "Graph records",
      premiseOrder: "Ordered inference premises",
      noPremises: "No premise records were listed for this inference.",
      packageDigest: "Source package SHA-256",
      reportDigest: "Verifier report SHA-256",
      graphDigest: "Graph projection SHA-256",
      graphFileDigest: "Graph JSON file SHA-256",
      mermaidDownload: "Download Mermaid source",
      claimNode: "Claim",
      findingNode: "Finding",
      premiseNode: "Premise",
      passageNode: "Passage",
      atomNode: "Formula atom",
      inference: "Inference",
      findingForClaim: "Finding for claim",
      passageSupportsPremise: "Passage supports premise",
      formulaUsesAtom: "Formula uses atom"
    },
    he: {
      summary: "גרף הטענה · תצוגת ראיות נגזרת",
      authority: "תצוגת ראיות נגזרת. אין לה סמכות פסיקה הלכתית.",
      loading: "טוען את ראיות הגרף…",
      openToLoad: "פתחו כדי לטעון את ראיות הגרף.",
      manifestFailure: "גרף הטענה אינו זמין: לא ניתן לאמת את רשימת הגרפים.",
      bindingFailure: "גרף הטענה אינו זמין: רשומת המניפסט אינה קשורה באופן ייחודי לחבילת הבדיקה הזו.",
      loadFailure: "גרף הטענה אינו זמין: נתוניו או בדיקות הגיבוב שלו נכשלו.",
      graphTitle: "גרף ראיות הטענה",
      graphDescription: "תצוגה חזותית של הטענה, הנחות, מובאות, אטומי נוסחה, ממצא והקשרים המתועדים ביניהם. אחריה מופיעה רשימת ההנחות לפי הסדר.",
      textualView: "תצוגת ראיות טקסטואלית",
      nodes: "רשומות הגרף",
      premiseOrder: "הנחות ההיסק לפי הסדר",
      noPremises: "לא נרשמו הנחות להיסק זה.",
      packageDigest: "SHA-256 של חבילת המקור",
      reportDigest: "SHA-256 של דוח המאמת",
      graphDigest: "SHA-256 של גרף ההיטל",
      graphFileDigest: "SHA-256 של קובץ JSON של הגרף",
      mermaidDownload: "הורדת מקור Mermaid",
      claimNode: "טענה",
      findingNode: "ממצא",
      premiseNode: "הנחה",
      passageNode: "מובאה",
      atomNode: "אטום נוסחה",
      inference: "היסק",
      findingForClaim: "ממצא עבור טענה",
      passageSupportsPremise: "מובאה תומכת בהנחה",
      formulaUsesAtom: "נוסחה משתמשת באטום"
    }
  };
  const claimIdPattern = /^[a-z][a-z0-9_-]{0,79}(?![\s\S])/;
  const linkIdPattern = /^[a-z][a-z0-9_-]{0,79}$/;
  const maxGraphRecords = 500;
  const maxGraphSourceIdsPerEdge = 128;
  const maxGraphSourceReferences = 4096;
  const maxGraphLabelBytes = 4096;
  const maxGraphTotalLabelBytes = 128 * 1024;
  const maxGraphArtifactBytes = 2 * 1024 * 1024;
  const maxGraphManifestBytes = 256 * 1024;
  const maxReviewManifestBytes = 256 * 1024;
  const maxGraphCacheBytes = 8 * 1024 * 1024;
  const maxConcurrentGraphLoads = 4;
  const unitKinds = new Set(["whole_work","complete_siman","complete_teshuvah","self_contained_chapter","standalone_essay"]);
  const queueKinds = new Set(["biographical_essay","complete_siman","complete_teshuvah","correction","editorial","editorial_notices","eulogy","historical_essay","research_essay","response","self_contained_chapter","standalone_essay","textual_study","whole_work"]);
  const completeQueueKinds = new Set(["complete_siman","complete_teshuvah","self_contained_chapter","standalone_essay","whole_work"]);
  const contributorRoles = new Set(["author","publisher","editor","translator","commentator","source_text_author","source_text_provider","unknown"]);
  const contributorEntityKinds = new Set(["human","institution","system","unknown"]);
  const contributorStates = new Set(["publisher_page_checked","feed_observed","unverified"]);
  const boundaryKinds = new Set(["publisher_contents_entry","page_range","section_heading","reply_letter","whole_document","editorial_boundary","other"]);
  const unitStatuses = new Set(["queued","in_review","audited","excluded"]);
  const langParam = new URLSearchParams(location.search).get("lang");
  let language = langParam === "he" ? "he" : "en";
  let itemsByLanguage = { en: [], he: [] };
  let items = [];
  let loadError = false;
  let auditDataLoaded = false;
  let visualizationManifest = null;
  let visualizationReady = false;
  let visualizationError = false;
  let reviewManifest = null;
  let reviewManifestReady = false;
  let reviewManifestError = false;
  const graphLoadCache = new Map();
  let graphCacheBytes = 0;
  let activeGraphLoads = 0;
  const graphLoadWaiters = [];
  let activeGraphDetails = null;
  let graphRenderCounter = 0;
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
  const topNav = document.querySelector(".top-nav");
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
  function validPublicHttpsUrl(value) {
    if (typeof value !== "string" || !value || value.length > 2048 || /[\\\u0000-\u001f]/.test(value)) return false;
    try {
      const url = new URL(value);
      return url.protocol === "https:" && Boolean(url.hostname) && !url.username && !url.password;
    } catch (_) {
      return false;
    }
  }
  function validSourceId(value) {
    return typeof value === "string" && /^[a-z0-9][a-z0-9_-]{0,79}$/.test(value);
  }
  function canonicalValue(value) {
    if (Array.isArray(value)) return value.map(canonicalValue);
    if (value && typeof value === "object") return Object.fromEntries(Object.keys(value).sort().map(key => [key, canonicalValue(value[key])]));
    return value;
  }
  function sameJson(left, right) {
    return JSON.stringify(canonicalValue(left)) === JSON.stringify(canonicalValue(right));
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
        if (unit.source_id != null && !validSourceId(unit.source_id)) throw new Error("Invalid work coverage source ID");
        if (completeQueueKinds.has(unit.kind) && !validSourceId(unit.source_id)) throw new Error("Complete work coverage unit needs an explicit source ID");
        if (completeQueueKinds.has(unit.kind) && (!unit.boundary || unit.boundary.state !== "publisher_page_checked")) throw new Error("Complete work coverage unit needs a publisher-checked boundary");
        if (unit.boundary !== undefined) {
          if (!unit.boundary || !boundaryKinds.has(unit.boundary.kind) || !unit.boundary.description || typeof unit.boundary.description.en !== "string" || !unit.boundary.description.en.trim() || typeof unit.boundary.description.he !== "string" || !unit.boundary.description.he.trim() || !contributorStates.has(unit.boundary.state) || !validPublicHttpsUrl(unit.boundary.evidence_url)) throw new Error("Invalid work coverage boundary evidence");
        }
        if (unit.parent_id != null && (typeof unit.parent_id !== "string" || !claimIdPattern.test(unit.parent_id))) throw new Error("Invalid work coverage parent ID");
        unitIds.add(unit.id);
        if (unit.id === coverage.current_unit_id) currentUnit = unit;
      }
      const coverageUnitsById = new Map(coverage.units.map(unit => [unit.id, unit]));
      const completedCoverageParents = new Set();
      for (const unit of coverage.units) {
        if (unit.parent_id == null) continue;
        const parent = coverageUnitsById.get(unit.parent_id);
        if (!parent || parent === unit || !validSourceId(unit.source_id) || !validSourceId(parent.source_id) || unit.source_id !== parent.source_id) throw new Error("Invalid work coverage parent source mapping");
      }
      for (const startUnit of coverage.units) {
        const chain = new Set();
        let current = startUnit;
        while (current && !completedCoverageParents.has(current.id)) {
          if (chain.has(current.id)) throw new Error("Work coverage parent links contain a cycle");
          chain.add(current.id);
          current = current.parent_id == null ? null : coverageUnitsById.get(current.parent_id);
        }
        for (const id of chain) completedCoverageParents.add(id);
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
      const queueSourceIds = new Set();
      for (const source of item.sources) {
        if (!source || typeof source.id !== "string" || !claimIdPattern.test(source.id) || sourceIds.has(source.id) || typeof source.title !== "string" || !source.title.trim() || typeof source.url !== "string" || !source.url.startsWith("https://") || !validHref(source.url)) throw new Error("Invalid source link");
        sourceIds.add(source.id);
        if (source.queue_source_id !== undefined) {
          if (!validSourceId(source.queue_source_id) || queueSourceIds.has(source.queue_source_id)) throw new Error("Invalid or duplicate citation queue source ID");
          queueSourceIds.add(source.queue_source_id);
        }
        if (source.reference !== undefined && typeof source.reference !== "string") throw new Error("Invalid source reference");
        if (!Array.isArray(source.contributors) || source.contributors.length === 0) throw new Error("Source needs typed contributor evidence");
        for (const contributor of source.contributors) {
          if (!contributor || typeof contributor.name !== "string" || !contributor.name.trim() || contributor.name.length > 512 || !contributorRoles.has(contributor.role) || !contributorEntityKinds.has(contributor.entity_kind) || !contributorStates.has(contributor.state) || typeof contributor.byline_evidence !== "string" || !contributor.byline_evidence.trim() || !validPublicHttpsUrl(contributor.evidence_url)) throw new Error("Invalid typed source contributor evidence");
        }
      }
      const sourceAnalysis = item.source_analysis;
      if (!sourceAnalysis || typeof sourceAnalysis.engine_id !== "string" || !sourceAnalysis.engine_id.trim() || typeof sourceAnalysis.engine_version !== "string" || !sourceAnalysis.engine_version.trim() || typeof sourceAnalysis.model_id !== "string" || !sourceAnalysis.model_id.trim() || ![sourceAnalysis.adapter_sha256,sourceAnalysis.model_sha256,sourceAnalysis.prompt_sha256,sourceAnalysis.input_sha256,sourceAnalysis.output_sha256].every(digest=>typeof digest === "string" && /^[a-f0-9]{64}$/.test(digest)) || sourceAnalysis.deterministic_decode !== true || sourceAnalysis.temperature_milli !== 0 || !Number.isSafeInteger(sourceAnalysis.seed) || sourceAnalysis.seed < 0 || typeof sourceAnalysis.completed_at !== "string" || !hasTimezone(sourceAnalysis.completed_at) || Number.isNaN(Date.parse(sourceAnalysis.completed_at)) || Date.parse(sourceAnalysis.completed_at) > Date.parse(item.published_at)) throw new Error("Invalid automated source-analysis record");
      if (new Set(coverage.inventory_source_ids).size !== coverage.inventory_source_ids.length || coverage.inventory_source_ids.some(id=>!sourceIds.has(id))) throw new Error("Work inventory source IDs must resolve to listed sources");
      if (coverage.units.some(unit => unit.source_id != null && !queueSourceIds.has(unit.source_id))) throw new Error("Coverage source ID does not resolve to a source citation queue_source_id");
      const packageUrl = item.package && typeof item.package.url === "string" ? new URL(item.package.url,location.origin) : null;
      if (!item.package || !validHref(item.package.url) || !packageUrl || packageUrl.origin !== location.origin || !packageUrl.pathname.startsWith("/packages/") || !packageUrl.pathname.toLowerCase().endsWith(".zip") || !/^[a-f0-9]{64}$/.test(item.package.sha256 || "") || !Number.isSafeInteger(item.package.size_bytes) || item.package.size_bytes <= 0) throw new Error("Invalid proof package");
    }
    return dataset.items;
  }
  function validQueueData(dataset) {
    if (!dataset || dataset.schema_version !== 2 || !Array.isArray(dataset.issues)) throw new Error("Unsupported review queue");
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
        const sourceId = unit.source_id;
        const queryId = sourceUrl.searchParams.get("id");
        if (sourceId != null && !validSourceId(sourceId)) throw new Error("Invalid queue source ID");
        if (completeQueueKinds.has(unit.kind) && !validSourceId(sourceId)) throw new Error("Complete queue work unit needs an explicit source ID");
        if (typeof sourceId === "string" && (queryId !== null || /^\d+$/.test(sourceId)) && queryId !== sourceId) throw new Error("Queue unit URL does not match its source ID");
        if (!Array.isArray(unit.contributors)) throw new Error("Queue unit needs typed contributor evidence");
        let hasCheckedAuthor = false;
        for (const contributor of unit.contributors) {
          if (!contributor || typeof contributor.name !== "string" || !contributor.name.trim() || contributor.name.length > 240 || !contributorRoles.has(contributor.role) || !contributorEntityKinds.has(contributor.entity_kind) || !contributorStates.has(contributor.state) || typeof contributor.byline_evidence !== "string" || !contributor.byline_evidence.trim() || !validPublicHttpsUrl(contributor.evidence_url)) throw new Error("Invalid typed queue contributor evidence");
          if (contributor.role === "author" && ["human", "institution"].includes(contributor.entity_kind) && contributor.state === "publisher_page_checked") hasCheckedAuthor = true;
        }
        if (["queued", "audited"].includes(unit.status) && !hasCheckedAuthor) throw new Error("Queued and audited units need a publisher-checked human or institutional author");
        const boundary = unit.boundary;
        if (boundary !== undefined) {
          if (!boundary || !boundaryKinds.has(boundary.kind) || !boundary.description || typeof boundary.description.en !== "string" || !boundary.description.en.trim() || typeof boundary.description.he !== "string" || !boundary.description.he.trim() || !contributorStates.has(boundary.state) || !validPublicHttpsUrl(boundary.evidence_url)) throw new Error("Invalid queue unit boundary evidence");
        }
        if (completeQueueKinds.has(unit.kind) && (!boundary || boundary.state !== "publisher_page_checked")) throw new Error("Complete work unit needs a publisher-checked boundary");
        if (unit.parent_id != null && (typeof unit.parent_id !== "string" || !/^[a-z0-9][a-z0-9_-]{0,79}$/.test(unit.parent_id))) throw new Error("Invalid queue parent");
        unitIds.add(unit.id);
      }
      const queueUnitsById = new Map(issue.units.map(unit => [unit.id, unit]));
      const completedParents = new Set();
      for (const unit of issue.units) {
        if (unit.parent_id == null) continue;
        const parent = queueUnitsById.get(unit.parent_id);
        if (!parent || parent === unit || !validSourceId(unit.source_id) || !validSourceId(parent.source_id) || unit.source_id !== parent.source_id) throw new Error("Invalid queue parent source mapping");
      }
      for (const startUnit of issue.units) {
        const chain = new Set();
        let current = startUnit;
        while (current && !completedParents.has(current.id)) {
          if (chain.has(current.id)) throw new Error("Queue parent links contain a cycle");
          chain.add(current.id);
          current = current.parent_id == null ? null : queueUnitsById.get(current.parent_id);
        }
        for (const id of chain) completedParents.add(id);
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
      const coverageUnits = item.coverage.units;
      if (coverageUnits.length !== entry.issue.units.length) throw new Error("Audit coverage does not match queue unit inventory");
      for (let index = 0; index < coverageUnits.length; index++) {
        const coverageUnit = coverageUnits[index];
        const queueUnit = entry.issue.units[index];
        if (coverageUnit.id !== queueUnit.id || coverageUnit.kind !== queueUnit.kind || coverageUnit.title.en !== queueUnit.title.en || coverageUnit.title.he !== queueUnit.title.he || coverageUnit.status !== queueUnit.status || (coverageUnit.source_id ?? null) !== (queueUnit.source_id ?? null) || (coverageUnit.parent_id ?? null) !== (queueUnit.parent_id ?? null) || !sameJson(coverageUnit.boundary ?? null, queueUnit.boundary ?? null)) throw new Error("Audit coverage unit does not match queue inventory");
      }
      const checkedAuthors = new Set(entry.unit.contributors.filter(contributor => contributor.role === "author" && ["human", "institution"].includes(contributor.entity_kind) && contributor.state === "publisher_page_checked").map(contributor => contributor.name));
      if (!checkedAuthors.has(item.author)) throw new Error("Audit author does not match a publisher-checked queue contributor");
      const matchingSources = item.sources.filter(candidate => candidate.queue_source_id === entry.unit.source_id);
      const source = matchingSources[0];
      if (matchingSources.length !== 1 || !source || source.contributors.length !== entry.unit.contributors.length || source.contributors.some((contributor,index) => {
        const queued = entry.unit.contributors[index];
        return ["name","role","entity_kind","evidence_url","byline_evidence","state"].some(field => contributor[field] !== queued[field]);
      })) throw new Error("Typed source citation contributors do not match queue evidence");
      referenced.add(key);
    }
    for (const [key,{issue,unit}] of queueUnits) {
      if (unit.status !== "audited") continue;
      const item = audits.get(unit.audit_id);
      if (!item || item.coverage.queue_ref.inventory_id !== issue.id || item.coverage.queue_ref.unit_id !== unit.id) throw new Error("Queue audit link does not resolve to this unit");
    }
  }
  function languageShape(list) {
    return JSON.stringify(list.map(item => ({ id:item.id, date:item.published_at, author:item.author, work:item.work, topics:item.topics, material_claim_inventory_complete:item.material_claim_inventory_complete, coverage:item.coverage, source_analysis:item.source_analysis, findings:item.findings.map(f=>[f.id,f.status,f.claim_type,f.first_issue_link_id||"",f.first_issue_summary||null]), sources:item.sources.map(s=>[s.id,s.title,s.url,s.reference||"",s.queue_source_id||null,s.contributors]), notice:item.source_notice, digest:item.package.sha256, url:item.package.url, size:item.package.size_bytes })));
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
    topNav.setAttribute("aria-label", lang === "he" ? "ניווט באתר" : "Site navigation");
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
  function isSha256(value) {
    return typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
  }
  function hasExactObjectKeys(value, expectedKeys) {
    if (!value || typeof value !== "object" || Array.isArray(value)) return false;
    const keys = Object.keys(value);
    return keys.length === expectedKeys.length && expectedKeys.every(key => Object.prototype.hasOwnProperty.call(value, key));
  }
  function isReviewAuditId(value) {
    return typeof value === "string" && claimIdPattern.test(value);
  }
  function isSafeGraphAssetUrl(value, origin) {
    if (typeof value !== "string" || value.length > 512 || !value.startsWith("/graphs/") || /[%\\?#\u0000-\u0020\u007f]/.test(value)) return false;
    const segments = value.slice(1).split("/");
    if (segments.some(segment => !segment || segment === "." || segment === ".." || !/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(segment))) return false;
    try {
      const url = new URL(value, origin);
      return url.origin === origin && url.pathname === value && !url.search && !url.hash && !url.username && !url.password;
    } catch (_) {
      return false;
    }
  }
  function validVisualizationManifest(manifest) {
    if (!manifest || manifest.schema_version !== 1 || !Array.isArray(manifest.graphs) || manifest.graphs.length > 100) throw new Error("Invalid graph manifest");
    const identities = new Set();
    for (const row of manifest.graphs) {
      if (!row || !claimIdPattern.test(row.audit_id || "") || !claimIdPattern.test(row.claim_id || "") || !claimIdPattern.test(row.finding_id || "")) throw new Error("Invalid graph identity");
      for (const field of ["source_package_sha256", "verifier_report_sha256", "graph_sha256", "graph_json_sha256", "graph_mermaid_sha256"]) if (!isSha256(row[field])) throw new Error("Invalid graph digest");
      if (!isSafeGraphAssetUrl(row.graph_json_url, location.origin) || !isSafeGraphAssetUrl(row.graph_mermaid_url, location.origin)) throw new Error("Unsafe graph artifact URL");
      const identity = row.audit_id + "\u0000" + row.claim_id + "\u0000" + row.finding_id;
      if (identities.has(identity)) throw new Error("Duplicate graph identity");
      identities.add(identity);
    }
    return manifest;
  }
  function validReviewManifest(manifest) {
    if (!hasExactObjectKeys(manifest, ["schema_version", "record_type", "audits"]) || manifest.schema_version !== 1 || manifest.record_type !== "public_review_manifest" || !Array.isArray(manifest.audits) || manifest.audits.length > 1000) throw new Error("Invalid review manifest");
    const auditIds = new Set();
    let previousAuditId = "";
    for (const row of manifest.audits) {
      if (!hasExactObjectKeys(row, ["audit_id", "package_sha256", "reviewer_registry_sha256", "bundle_url", "bundle_sha256"]) || !isReviewAuditId(row.audit_id) || auditIds.has(row.audit_id)) throw new Error("Invalid or duplicate review audit ID");
      if (previousAuditId && row.audit_id <= previousAuditId) throw new Error("Review manifest audit rows are not sorted");
      if (!isSha256(row.package_sha256) || !isSha256(row.reviewer_registry_sha256) || !isSha256(row.bundle_sha256)) throw new Error("Invalid review manifest digest");
      if (row.bundle_url !== "/reviews/" + row.audit_id + ".json") throw new Error("Invalid review bundle URL");
      auditIds.add(row.audit_id);
      previousAuditId = row.audit_id;
    }
    return manifest;
  }
  function findVisualizationMatch(rows, item, finding) {
    const matches = rows.filter(row => row.audit_id === item.id && row.finding_id === finding.id);
    if (matches.length === 0) return { row: null, reason: "missing" };
    if (matches.length !== 1) return { row: null, reason: "duplicate" };
    if (matches[0].source_package_sha256 !== item.package.sha256) return { row: null, reason: "package" };
    return { row: matches[0], reason: "matched" };
  }
  function findReviewManifestMatch(rows, item) {
    const matches = rows.filter(row => row.audit_id === item.id);
    if (matches.length === 0) return { row: null, reason: "missing" };
    if (matches.length !== 1) return { row: null, reason: "duplicate" };
    if (matches[0].package_sha256 !== item.package.sha256) return { row: null, reason: "package" };
    return { row: matches[0], reason: "matched" };
  }
  function validateReviewManifestAuditBindings(manifest, audits) {
    if (!manifest || !Array.isArray(manifest.audits) || !Array.isArray(audits)) throw new Error("Review manifest audit binding inputs are invalid");
    const feedIds = audits.map(item => item.id).sort();
    const manifestIds = manifest.audits.map(row => row.audit_id);
    if (feedIds.length !== manifestIds.length || feedIds.some((id, index) => id !== manifestIds[index])) throw new Error("Review manifest audit IDs do not match the public audit feed");
    for (const item of audits) {
      if (findReviewManifestMatch(manifest.audits, item).reason !== "matched") throw new Error("Review manifest package digest does not match the public audit feed");
    }
    return manifest;
  }
  function bindReviewManifestToLoadedAudits() {
    if (!auditDataLoaded || !reviewManifestReady || reviewManifestError || !reviewManifest) return;
    try {
      validateReviewManifestAuditBindings(reviewManifest, itemsByLanguage.en);
    } catch (_) {
      reviewManifest = null;
      reviewManifestError = true;
    }
  }
  function graphBindingMatches(graph, row, item, finding) {
    return Boolean(graph && graph.schema_version === 1 && graph.audit_id === item.id && graph.audit_id === row.audit_id && graph.claim_id === row.claim_id && graph.finding_id === finding.id && graph.finding_id === row.finding_id && graph.source_package_sha256 === item.package.sha256 && graph.source_package_sha256 === row.source_package_sha256 && graph.verifier_report_sha256 === row.verifier_report_sha256 && graph.graph_sha256 === row.graph_sha256);
  }
  function graphLoadCacheKey(row, item, finding) {
    return JSON.stringify([
      row.graph_json_url,
      row.graph_json_sha256,
      row.audit_id,
      row.claim_id,
      row.finding_id,
      row.source_package_sha256,
      row.verifier_report_sha256,
      row.graph_sha256,
      item.id,
      item.package.sha256,
      finding.id
    ]);
  }
  function getGraphCacheEntry(cacheKey) {
    const entry = graphLoadCache.get(cacheKey);
    if (!entry) return null;
    graphLoadCache.delete(cacheKey);
    graphLoadCache.set(cacheKey, entry);
    return entry;
  }
  function deleteGraphCacheEntry(cacheKey, expectedEntry) {
    const entry = graphLoadCache.get(cacheKey);
    if (!entry || (expectedEntry && entry !== expectedEntry)) return false;
    graphLoadCache.delete(cacheKey);
    graphCacheBytes -= entry.size || 0;
    return true;
  }
  function retainGraphCacheEntry(cacheKey, entry, byteLength) {
    if (!Number.isSafeInteger(byteLength) || byteLength < 0 || byteLength > maxGraphCacheBytes) {
      deleteGraphCacheEntry(cacheKey, entry);
      return false;
    }
    if (graphLoadCache.get(cacheKey) !== entry) return false;
    graphCacheBytes -= entry.size || 0;
    entry.size = 0;
    while (graphCacheBytes + byteLength > maxGraphCacheBytes) {
      let oldestReadyKey = null;
      for (const [candidateKey, candidate] of graphLoadCache) {
        if (candidateKey !== cacheKey && candidate.size > 0) {
          oldestReadyKey = candidateKey;
          break;
        }
      }
      if (oldestReadyKey === null) break;
      deleteGraphCacheEntry(oldestReadyKey);
    }
    if (graphCacheBytes + byteLength > maxGraphCacheBytes) return false;
    entry.size = byteLength;
    graphCacheBytes += byteLength;
    getGraphCacheEntry(cacheKey);
    return true;
  }
  async function withGraphLoadSlot(load) {
    if (activeGraphLoads >= maxConcurrentGraphLoads) {
      await new Promise(resolve => graphLoadWaiters.push(resolve));
    } else {
      activeGraphLoads += 1;
    }
    try {
      return await load();
    } finally {
      const next = graphLoadWaiters.shift();
      if (next) next();
      else activeGraphLoads -= 1;
    }
  }
  function addGraphLabelBytes(label, budget) {
    if (!label || typeof label.en !== "string" || typeof label.he !== "string") throw new Error("Invalid bilingual graph label");
    for (const value of [label.en, label.he]) {
      const byteLength = new TextEncoder().encode(value).byteLength;
      if (byteLength > maxGraphLabelBytes) throw new Error("Graph label exceeds its size limit");
      budget.total += byteLength;
      if (budget.total > maxGraphTotalLabelBytes) throw new Error("Graph labels exceed their total size limit");
    }
  }
  function orderedInferencePremises(edge, nodeById) {
    return edge.from.map(id => nodeById.get(id));
  }
  function graphDigestContents(graph) {
    const nodes = graph.nodes.map(node => {
      const value = { id: node.id, kind: node.kind, label: { en: node.label.en, he: node.label.he }, canonical_ref: node.canonical_ref };
      if (Object.prototype.hasOwnProperty.call(node, "passage")) value.passage = { claim_id: node.passage.claim_id, premise_id: node.passage.premise_id, source_id: node.passage.source_id, locator: node.passage.locator, language: node.passage.language, excerpt_sha256: node.passage.excerpt_sha256 };
      if (Object.prototype.hasOwnProperty.call(node, "atom")) value.atom = { id: node.atom.id, modality: node.atom.modality };
      if (Object.prototype.hasOwnProperty.call(node, "finding_status")) value.finding_status = node.finding_status;
      if (Object.prototype.hasOwnProperty.call(node, "first_issue_link_id")) value.first_issue_link_id = node.first_issue_link_id;
      return value;
    });
    const edges = graph.edges.map(edge => {
      const value = { id: edge.id, kind: edge.kind, from: edge.from, to: edge.to };
      if (Object.prototype.hasOwnProperty.call(edge, "relation")) value.relation = edge.relation;
      if (Object.prototype.hasOwnProperty.call(edge, "status")) value.status = edge.status;
      if (Object.prototype.hasOwnProperty.call(edge, "source_assessment")) value.source_assessment = edge.source_assessment;
      if (Object.prototype.hasOwnProperty.call(edge, "label")) value.label = { en: edge.label.en, he: edge.label.he };
      value.canonical_ref = edge.canonical_ref;
      return value;
    });
    return {
      schema_version: graph.schema_version,
      projection_id: graph.projection_id,
      audit_id: graph.audit_id,
      claim_id: graph.claim_id,
      finding_id: graph.finding_id,
      source_package_sha256: graph.source_package_sha256,
      verifier_report_sha256: graph.verifier_report_sha256,
      nodes,
      edges
    };
  }
  function validateGraphShape(graph, row, item, finding) {
    if (!graphBindingMatches(graph, row, item, finding) || !isSha256(graph.graph_sha256) || typeof graph.projection_id !== "string" || !/^g_[a-f0-9]{64}$/.test(graph.projection_id)) throw new Error("Graph binding mismatch");
    const allowedRootKeys = ["schema_version", "projection_id", "audit_id", "claim_id", "finding_id", "source_package_sha256", "verifier_report_sha256", "nodes", "edges", "graph_sha256"];
    if (Object.keys(graph).some(key => !allowedRootKeys.includes(key))) throw new Error("Unknown graph projection field");
    if (!Array.isArray(graph.nodes) || graph.nodes.length > maxGraphRecords || !Array.isArray(graph.edges) || graph.edges.length > maxGraphRecords) throw new Error("Invalid graph record lists");
    const nodeById = new Map();
    const nodeKinds = new Set(["claim", "finding", "premise", "passage", "atom"]);
    const labelBudget = { total: 0 };
    let claimCount = 0;
    let findingCount = 0;
    for (const node of graph.nodes) {
      if (!node || typeof node.id !== "string" || !/^[a-z]_[a-f0-9]{64}$/.test(node.id) || nodeById.has(node.id) || !nodeKinds.has(node.kind) || !node.label || typeof node.label.en !== "string" || typeof node.label.he !== "string" || typeof node.canonical_ref !== "string") throw new Error("Invalid graph node");
      if (Object.keys(node).some(key => !["id", "kind", "label", "canonical_ref", "passage", "atom", "finding_status", "first_issue_link_id"].includes(key))) throw new Error("Unknown graph node field");
      addGraphLabelBytes(node.label, labelBudget);
      nodeById.set(node.id, node);
      if (node.kind === "claim") claimCount += 1;
      if (node.kind === "finding") findingCount += 1;
    }
    const edgeKinds = new Set(["finding_for_claim", "passage_supports_premise", "formula_uses_atom", "inference"]);
    const edgeIds = new Set();
    const passageEdgeSources = new Map();
    const atomEdgeTargets = new Set();
    let findingEdgeCount = 0;
    let inferenceCount = 0;
    let totalSourceReferences = 0;
    for (const edge of graph.edges) {
      if (!edge || typeof edge.id !== "string" || !/^e_[a-f0-9]{64}$/.test(edge.id) || !edgeKinds.has(edge.kind) || !Array.isArray(edge.from) || edge.from.length === 0 || typeof edge.to !== "string" || typeof edge.canonical_ref !== "string") throw new Error("Invalid graph edge");
      if (edgeIds.has(edge.id)) throw new Error("Duplicate graph edge ID");
      edgeIds.add(edge.id);
      if (edge.from.length > maxGraphSourceIdsPerEdge || new Set(edge.from).size !== edge.from.length) throw new Error("Invalid graph source list");
      totalSourceReferences += edge.from.length;
      if (totalSourceReferences > maxGraphSourceReferences) throw new Error("Graph exceeds its total source reference limit");
      if (edge.from.includes(edge.to)) throw new Error("Graph edge cannot target one of its sources");
      if (edge.kind !== "inference" && edge.from.length !== 1) throw new Error("Non-inference edge must have one source");
      if (edge.kind === "inference" && (!edge.label || typeof edge.label.en !== "string" || typeof edge.label.he !== "string")) throw new Error("Inference edge has no bilingual reason");
      if (Object.keys(edge).some(key => !["id", "kind", "from", "to", "relation", "status", "source_assessment", "label", "canonical_ref"].includes(key))) throw new Error("Unknown graph edge field");
      if (Object.prototype.hasOwnProperty.call(edge, "label")) addGraphLabelBytes(edge.label, labelBudget);
      if (edge.from.some(id => !nodeById.has(id)) || !nodeById.has(edge.to)) throw new Error("Graph edge references a missing node");
      const sourceKinds = edge.from.map(id => nodeById.get(id).kind);
      const targetKind = nodeById.get(edge.to).kind;
      const endpointsMatch = edge.kind === "finding_for_claim"
        ? sourceKinds.length === 1 && sourceKinds[0] === "claim" && targetKind === "finding"
        : edge.kind === "passage_supports_premise"
          ? sourceKinds.length === 1 && sourceKinds[0] === "passage" && targetKind === "premise"
          : edge.kind === "formula_uses_atom"
            ? sourceKinds.length === 1 && ["claim", "premise"].includes(sourceKinds[0]) && targetKind === "atom"
            : sourceKinds.every(kind => ["claim", "premise"].includes(kind)) && ["claim", "premise"].includes(targetKind);
      if (!endpointsMatch) throw new Error("Graph edge endpoint kinds do not match its kind");
      if (edge.kind === "finding_for_claim") findingEdgeCount += 1;
      if (edge.kind === "passage_supports_premise") {
        const passageId = edge.from[0];
        passageEdgeSources.set(passageId, (passageEdgeSources.get(passageId) || 0) + 1);
      }
      if (edge.kind === "formula_uses_atom") atomEdgeTargets.add(edge.to);
      if (edge.kind === "inference") inferenceCount += 1;
    }
    for (const node of graph.nodes) {
      if (node.kind === "passage" && passageEdgeSources.get(node.id) !== 1) throw new Error("Passage node must have exactly one premise edge");
      if (node.kind === "atom" && !atomEdgeTargets.has(node.id)) throw new Error("Formula atom node is not used by any formula");
    }
    if (claimCount !== 1 || findingCount !== 1 || findingEdgeCount !== 1 || inferenceCount < 1) throw new Error("Incomplete graph projection");
    return nodeById;
  }
  async function sha256Hex(bytes) {
    const digest = await crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
  }
  async function readGraphBytes(response, maxBytes = maxGraphArtifactBytes, artifactName = "Graph artifact") {
    if (!response.body || typeof response.body.getReader !== "function") throw new Error("Graph response streaming is unavailable");
    const reader = response.body.getReader();
    const chunks = [];
    let total = 0;
    try {
      while (true) {
        const part = await reader.read();
        if (part.done) break;
        total += part.value.byteLength;
        if (total > maxBytes) {
          await reader.cancel();
          throw new Error(artifactName + " exceeds its size limit");
        }
        chunks.push(part.value);
      }
    } finally {
      reader.releaseLock();
    }
    const bytes = new Uint8Array(total);
    let offset = 0;
    for (const chunk of chunks) {
      bytes.set(chunk, offset);
      offset += chunk.byteLength;
    }
    return bytes;
  }
  async function readGraphManifest(response) {
    const bytes = await readGraphBytes(response, maxGraphManifestBytes, "Graph manifest");
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
  }
  async function readReviewManifest(response) {
    const bytes = await readGraphBytes(response, maxReviewManifestBytes, "Review manifest");
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
  }
  async function loadGraphProjection(row, item, finding) {
    const cacheKey = graphLoadCacheKey(row, item, finding);
    const cached = getGraphCacheEntry(cacheKey);
    if (cached) return cached.promise;
    const entry = { promise: null, size: 0 };
    graphLoadCache.set(cacheKey, entry);
    entry.promise = withGraphLoadSlot(async () => {
      try {
        const response = await fetch(row.graph_json_url, { cache: "no-cache", credentials: "same-origin" });
        if (!response.ok) throw new Error("Graph JSON unavailable");
        const bytes = await readGraphBytes(response);
        if (await sha256Hex(bytes) !== row.graph_json_sha256) throw new Error("Graph JSON file digest mismatch");
        const graph = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
        const nodeById = validateGraphShape(graph, row, item, finding);
        if (await sha256Hex(new TextEncoder().encode(JSON.stringify(graphDigestContents(graph)))) !== row.graph_sha256) throw new Error("Graph projection digest mismatch");
        retainGraphCacheEntry(cacheKey, entry, bytes.byteLength);
        return { graph, nodeById };
      } catch (error) {
        deleteGraphCacheEntry(cacheKey, entry);
        throw error;
      }
    });
    return entry.promise;
  }
  function graphSvgElement(name, attributes) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [key, value] of Object.entries(attributes || {})) node.setAttribute(key, String(value));
    return node;
  }
  function graphNodeKindLabel(kind, lang) {
    const keys = { claim: "claimNode", finding: "findingNode", premise: "premiseNode", passage: "passageNode", atom: "atomNode" };
    return graphLabels[lang][keys[kind]];
  }
  function wrappedGraphLabel(value, width, maxLines) {
    const lineWidth = Math.max(1, Math.floor(width) || 1);
    const lineLimit = Math.max(1, Math.floor(maxLines) || 1);
    const iterator = String(value ?? "")[Symbol.iterator]();
    const maxScanCharacters = lineWidth * lineLimit;
    let prefix = "";
    let scannedCharacters = 0;
    let sourceEnded = false;
    while (scannedCharacters < maxScanCharacters) {
      const next = iterator.next();
      if (next.done) {
        sourceEnded = true;
        break;
      }
      prefix += next.value;
      scannedCharacters += 1;
    }
    const truncated = !sourceEnded && !iterator.next().done;
    const words = prefix.trim().split(/\s+/).filter(Boolean);
    const lines = [];
    let line = "";
    let needsEllipsis = truncated;
    for (const word of words) {
      const characters = Array.from(word);
      while (characters.length) {
        const lineCharacters = Array.from(line).length;
        const available = lineWidth - lineCharacters - (line ? 1 : 0);
        if (available <= 0) {
          lines.push(line);
          line = "";
          if (lines.length === lineLimit) {
            needsEllipsis = true;
            break;
          }
          continue;
        }
        if (characters.length <= available) {
          const piece = characters.splice(0).join("");
          line = line ? line + " " + piece : piece;
          break;
        }
        if (line) {
          lines.push(line);
          line = "";
          if (lines.length === lineLimit) {
            needsEllipsis = true;
            break;
          }
          continue;
        }
        lines.push(characters.splice(0, lineWidth).join(""));
        if (lines.length === lineLimit) {
          if (characters.length) needsEllipsis = true;
          break;
        }
      }
      if (lines.length === lineLimit) break;
    }
    if (line && lines.length < lineLimit) lines.push(line);
    if (needsEllipsis && lines.length) {
      const lastIndex = lines.length - 1;
      const last = Array.from(lines[lastIndex]);
      if (last.length >= lineWidth) last.length = lineWidth - 1;
      lines[lastIndex] = last.join("") + "…";
    }
    return lines.length ? lines : [""];
  }
  function appendGraphSvgText(parent, x, y, text, className, lang, width, maxLines) {
    const node = graphSvgElement("text", { x, y, class: className, "text-anchor": "middle", "font-family": "system-ui, sans-serif", "font-size": "12", "direction": lang === "he" ? "rtl" : "ltr" });
    const lines = wrappedGraphLabel(text, width, maxLines);
    lines.forEach((line, index) => {
      const span = graphSvgElement("tspan", { x, dy: index === 0 ? "0" : "1.25em" });
      span.textContent = line;
      node.append(span);
    });
    parent.append(node);
    return node;
  }
  function renderGraphProjection(parent, graph, nodeById, row, item, lang) {
    parent.replaceChildren();
    parent.append(el("p", "claim-graph-authority", graphLabels[lang].authority));
    const digests = document.createElement("dl");
    digests.className = "claim-graph-digests";
    for (const [label, value] of [[graphLabels[lang].packageDigest, row.source_package_sha256], [graphLabels[lang].reportDigest, row.verifier_report_sha256], [graphLabels[lang].graphDigest, row.graph_sha256], [graphLabels[lang].graphFileDigest, row.graph_json_sha256]]) {
      const term = el("dt", "", label);
      const description = document.createElement("dd");
      const code = el("code", "", value);
      description.append(code);
      digests.append(term, description);
    }
    parent.append(digests);
    graphRenderCounter += 1;
    const titleId = "claim-graph-title-" + graphRenderCounter;
    const descriptionId = "claim-graph-description-" + graphRenderCounter;
    const svg = graphSvgElement("svg", { class: "claim-graph-svg", viewBox: "0 0 1030 420", role: "img", "aria-labelledby": titleId + " " + descriptionId, direction: lang === "he" ? "rtl" : "ltr" });
    const title = graphSvgElement("title", { id: titleId });
    title.textContent = graphLabels[lang].graphTitle;
    const description = graphSvgElement("desc", { id: descriptionId });
    description.textContent = graphLabels[lang].graphDescription;
    svg.append(title, description);
    const columns = { claim: 20, passage: 220, premise: 420, atom: 620, finding: 820 };
    const counts = { claim: 0, passage: 0, premise: 0, atom: 0, finding: 0 };
    const positions = new Map();
    const nodeWidth = 170;
    for (const node of graph.nodes) {
      const x = columns[node.kind];
      const y = 42 + counts[node.kind] * 105;
      counts[node.kind] += 1;
      positions.set(node.id, { x, y, cx: x + nodeWidth / 2, cy: y + 34 });
    }
    const visualHeight = Math.max(300, 42 + Math.max(...Object.values(counts)) * 105);
    svg.setAttribute("viewBox", "0 0 1030 " + visualHeight);
    const markerId = "claim-graph-arrow-" + graphRenderCounter;
    const defs = graphSvgElement("defs", {});
    const marker = graphSvgElement("marker", { id: markerId, markerWidth: "8", markerHeight: "8", refX: "7", refY: "4", orient: "auto", markerUnits: "strokeWidth" });
    marker.append(graphSvgElement("path", { d: "M0,0 L8,4 L0,8 z", class: "claim-graph-arrowhead" }));
    defs.append(marker);
    svg.append(defs);
    graph.edges.forEach((edge, index) => {
      const target = positions.get(edge.to);
      if (edge.kind === "inference") {
        const sources = orderedInferencePremises(edge, nodeById).map(node => positions.get(node.id));
        const hubX = (Math.max(...sources.map(source => source.x + nodeWidth)) + target.x) / 2;
        const hubY = sources.reduce((sum, source) => sum + source.cy, 0) / sources.length;
        for (const source of sources) svg.append(graphSvgElement("path", { d: "M" + (source.x + nodeWidth) + " " + source.cy + " L" + hubX + " " + hubY, class: "claim-graph-edge" }));
        svg.append(graphSvgElement("path", { d: "M" + hubX + " " + hubY + " L" + target.x + " " + target.cy, class: "claim-graph-edge", "marker-end": "url(#" + markerId + ")" }));
        svg.append(graphSvgElement("circle", { cx: hubX, cy: hubY, r: "11", class: "claim-graph-hub" }));
        appendGraphSvgText(svg, hubX, hubY + 4, String(index + 1), "claim-graph-hub-label", lang, 5, 1);
      } else {
        const source = positions.get(edge.from[0]);
        svg.append(graphSvgElement("path", { d: "M" + (source.x + nodeWidth) + " " + source.cy + " L" + target.x + " " + target.cy, class: "claim-graph-edge", "marker-end": "url(#" + markerId + ")" }));
      }
    });
    for (const node of graph.nodes) {
      const position = positions.get(node.id);
      const group = graphSvgElement("g", { class: "claim-graph-node claim-graph-node-" + node.kind });
      group.append(graphSvgElement("rect", { x: position.x, y: position.y, width: nodeWidth, height: "68", rx: "10", class: "claim-graph-node-box" }));
      appendGraphSvgText(group, position.cx, position.y + 17, graphNodeKindLabel(node.kind, lang), "claim-graph-node-kind", lang, 22, 1);
      appendGraphSvgText(group, position.cx, position.y + 38, node.label[lang], "claim-graph-node-label", lang, 23, 2);
      svg.append(group);
    }
    const visual = el("div", "claim-graph-visual");
    visual.append(svg);
    parent.append(visual);
    const textView = el("section", "claim-graph-text-view");
    textView.append(el("h5", "", graphLabels[lang].textualView));
    const nodeList = document.createElement("ul");
    nodeList.className = "claim-graph-node-list";
    for (const node of graph.nodes) nodeList.append(el("li", "", graphNodeKindLabel(node.kind, lang) + ": " + node.label[lang]));
    textView.append(el("h6", "", graphLabels[lang].nodes), nodeList);
    const inferenceList = document.createElement("ol");
    inferenceList.className = "claim-graph-inference-list";
    for (const edge of graph.edges.filter(candidate => candidate.kind === "inference")) {
      const entry = document.createElement("li");
      entry.append(el("p", "claim-graph-inference-label", graphLabels[lang].inference + ": " + edge.label[lang]));
      const premises = document.createElement("ol");
      premises.className = "claim-graph-premise-list";
      const ordered = orderedInferencePremises(edge, nodeById);
      for (const premise of ordered) premises.append(el("li", "", premise.label[lang]));
      if (ordered.length === 0) premises.append(el("li", "", graphLabels[lang].noPremises));
      entry.append(el("h6", "", graphLabels[lang].premiseOrder), premises);
      inferenceList.append(entry);
    }
    textView.append(inferenceList);
    parent.append(textView);
    if (isSafeGraphAssetUrl(row.graph_mermaid_url, location.origin)) {
      const download = el("a", "claim-graph-download", graphLabels[lang].mermaidDownload);
      download.href = row.graph_mermaid_url;
      download.download = "";
      parent.append(download);
    }
  }
  function createGraphFailure(text) {
    const failure = el("p", "claim-graph-status", text);
    failure.setAttribute("role", "status");
    failure.setAttribute("aria-live", "polite");
    return failure;
  }
  async function loadGraphInto(details, row, item, finding) {
    const body = details.querySelector(".claim-graph-content");
    if (!body || !details.open || activeGraphDetails !== details) return;
    body.replaceChildren(createGraphFailure(graphLabels[language].loading));
    try {
      const { graph, nodeById } = await loadGraphProjection(row, item, finding);
      if (!details.isConnected || !details.open || activeGraphDetails !== details) return;
      renderGraphProjection(body, graph, nodeById, row, item, language);
    } catch (_) {
      if (details.isConnected && details.open && activeGraphDetails === details) body.replaceChildren(createGraphFailure(graphLabels[language].loadFailure));
    }
  }
  function clearGraphDetails(details) {
    if (!details) return;
    const body = details.querySelector(".claim-graph-content");
    if (body) body.replaceChildren();
    if (activeGraphDetails === details) activeGraphDetails = null;
  }
  function activateGraphDetails(details) {
    if (activeGraphDetails && activeGraphDetails !== details) {
      const previous = activeGraphDetails;
      previous.open = false;
      clearGraphDetails(previous);
    }
    activeGraphDetails = details;
  }
  function graphUiForFinding(item, finding) {
    if (!visualizationReady) return createGraphFailure(graphLabels[language].loading);
    if (visualizationError || !visualizationManifest) return createGraphFailure(graphLabels[language].manifestFailure);
    const match = findVisualizationMatch(visualizationManifest.graphs, item, finding);
    if (match.reason === "missing") return null;
    if (!match.row) return createGraphFailure(graphLabels[language].bindingFailure);
    const details = document.createElement("details");
    details.className = "claim-graph-details";
    details.append(el("summary", "", graphLabels[language].summary + " · " + finding.id));
    const body = el("div", "claim-graph-content");
    body.append(createGraphFailure(graphLabels[language].openToLoad));
    details.append(body);
    details.addEventListener("toggle", () => {
      if (details.open) {
        activateGraphDetails(details);
        loadGraphInto(details, match.row, item, finding);
      } else {
        clearGraphDetails(details);
      }
    });
    return details;
  }
  function reviewBundleUiForAudit(item) {
    const status = (message) => {
      const node = el("p", "review-bundle-status", message);
      node.setAttribute("role", "status");
      return node;
    };
    if (!reviewManifestReady) return status(reviewBundleLabels[language].loading);
    if (reviewManifestError || !reviewManifest) return status(reviewBundleLabels[language].manifestFailure);
    const match = findReviewManifestMatch(reviewManifest.audits, item);
    if (!match.row) return status(reviewBundleLabels[language].noMatch);
    const link = el("a", "package-link review-bundle-link", reviewBundleLabels[language].link);
    link.href = match.row.bundle_url;
    link.download = "";
    link.setAttribute("aria-label", reviewBundleLabels[language].linkAria + ". SHA-256 " + match.row.bundle_sha256);
    const digest = el("p", "review-bundle-digest");
    digest.append(document.createTextNode(reviewBundleLabels[language].digest + ": "));
    const code = el("code", "", match.row.bundle_sha256);
    code.dir = "ltr";
    digest.append(code);
    const block = el("div", "review-bundle");
    block.append(link, digest);
    return block;
  }
  function matchesAllTerms(searchableText, queryText, lang = language) {
    const normalizedText = searchableText.toLocaleLowerCase(lang);
    const terms = queryText.toLocaleLowerCase(lang).trim().split(/\s+/).filter(Boolean);
    return terms.every(term => normalizedText.includes(term));
  }
  function matches(item, needle, status) {
    const coverage = item.coverage;
    if (status !== "all" && !item.findings.some(finding => finding.status === status)) return false;
    const searchable = [item.title,item.author,item.work,item.summary,coverage.work_title.en,coverage.work_title.he,
      ...coverage.units.flatMap(unit=>[unit.id,unit.kind,unit.status,unit.title.en,unit.title.he,unit.source_id||"",unit.parent_id||"",
        unit.boundary?.kind||"",unit.boundary?.description?.en||"",unit.boundary?.description?.he||"",unit.boundary?.evidence_url||""]),
      ...item.topics,...item.findings.map(f=>f.summary[language]),
      ...item.sources.flatMap(source=>[source.id,source.queue_source_id||"",source.title,source.url,source.reference||"",
        ...(source.contributors||[]).flatMap(contributor=>[contributor.name,contributor.role,contributor.entity_kind,contributor.state,contributor.byline_evidence,contributor.evidence_url])])
    ].join(" ");
    return !needle || matchesAllTerms(searchable, needle, language);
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
      if (unit.source_id) entry.append(el("p","coverage-unit-source-id",labels[language].sourceId + ": " + unit.source_id));
      if (unit.parent_id) {
        const parent = coverage.units.find(candidate => candidate.id === unit.parent_id);
        entry.append(el("p","coverage-unit-parent",labels[language].parentUnit + ": " + (parent ? parent.title[language] : unit.parent_id)));
      }
      if (unit.boundary) {
        entry.append(el("p","coverage-unit-boundary",queueLabels[language].boundaryKinds[unit.boundary.kind] + " · " + queueLabels[language].evidenceStates[unit.boundary.state] + ": " + unit.boundary.description[language]));
        const boundaryLink = el("a","queue-evidence-link",queueLabels[language].evidenceLink);
        boundaryLink.href = unit.boundary.evidence_url;
        boundaryLink.target = "_blank";
        boundaryLink.rel = "noreferrer";
        entry.append(boundaryLink);
      }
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
      const graphUi = graphUiForFinding(item, finding);
      if (graphUi) entry.append(graphUi);
      list.append(entry);
    }
    findings.append(list);
    const sourceSection = el("section","audit-sources");
    sourceSection.append(el("h4","",labels[language].source));
    const sourceList = document.createElement("ul");
    for (const source of item.sources) {
      const entry = document.createElement("li");
      const label = [source.title,source.reference].filter(Boolean).join(" · ");
      const link = el("a","",label);
      link.href = source.url;
      link.rel = "noreferrer";
      if (new URL(source.url,location.origin).origin !== location.origin) link.target = "_blank";
      entry.append(link);
      const contributorList = document.createElement("ul");
      contributorList.className = "source-contributors";
      for (const contributor of source.contributors) {
        const contributorEntry = document.createElement("li");
        contributorEntry.append(el("span","source-contributor-label",contributor.name + " · " + queueLabels[language].contributorRoles[contributor.role] + " · " + queueLabels[language].contributorEntities[contributor.entity_kind] + " · " + queueLabels[language].evidenceStates[contributor.state]));
        contributorEntry.append(el("p","source-contributor-evidence",queueLabels[language].bylineText + ": " + contributor.byline_evidence));
        const evidenceLink = el("a","queue-evidence-link",queueLabels[language].evidenceLink);
        evidenceLink.href = contributor.evidence_url;
        evidenceLink.target = "_blank";
        evidenceLink.rel = "noreferrer";
        contributorEntry.append(evidenceLink);
        contributorList.append(contributorEntry);
      }
      entry.append(contributorList);
      sourceList.append(entry);
    }
    sourceSection.append(sourceList);
    const sourceAnalysis = el("p","source-review-note",labels[language].sourceAnalysis + ": " + item.source_analysis.engine_id + " " + item.source_analysis.engine_version + " · " + item.source_analysis.model_id + " · " + formatDate(item.source_analysis.completed_at,language) + ". " + labels[language].sourceAnalysisLimit);
    const pkg = el("a","package-link");
    pkg.href = item.package.url;
    pkg.download = "";
    pkg.setAttribute("aria-label",labels[language].download + ": " + item.title + ", SHA-256 " + item.package.sha256);
    pkg.append(el("span","",labels[language].download),el("span","package-details","SHA-256 " + item.package.sha256));
    card.append(findings,sourceSection,sourceAnalysis,pkg,reviewBundleUiForAudit(item));
    return card;
  }
  function draw() {
    if (!cards) return;
    if (activeGraphDetails) {
      const previous = activeGraphDetails;
      previous.open = false;
      clearGraphDetails(previous);
    }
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
        const contributorText = (unit.contributors || []).flatMap(contributor => [contributor.name, contributor.role, contributor.entity_kind, contributor.state, contributor.byline_evidence, contributor.evidence_url]);
        const searchable = [issue.id, issue.title.en, issue.title.he, issue.publisher.en, issue.publisher.he,
          issue.issue_date_label.en, issue.issue_date_label.he, issue.inventory_basis.en, issue.inventory_basis.he,
          unit.id, unit.source_id || "", unit.parent_id || "", unit.source_url,
          unit.title.en, unit.title.he, unit.kind, unit.status, unit.reason.en, unit.reason.he, ...contributorText,
          unit.boundary?.kind || "", unit.boundary?.description?.en || "", unit.boundary?.description?.he || "",
          unit.boundary?.evidence_url || ""].join(" ");
        return !needle || matchesAllTerms(searchable, needle, language);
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
        if (unit.contributors.length) {
          const contributorList = el("ul", "queue-unit-contributors");
          for (const contributor of unit.contributors) {
            const contributorEntry = el("li", "queue-unit-contributor");
            contributorEntry.append(el("span", "queue-unit-attribution", contributor.name + " · " + queueLabels[language].contributorRoles[contributor.role] + " · " + queueLabels[language].contributorEntities[contributor.entity_kind] + " · " + queueLabels[language].evidenceStates[contributor.state]));
            contributorEntry.append(el("p", "queue-unit-evidence", queueLabels[language].bylineText + ": " + contributor.byline_evidence));
            const evidenceLink = el("a", "queue-evidence-link", queueLabels[language].evidenceLink);
            evidenceLink.href = contributor.evidence_url;
            evidenceLink.target = "_blank";
            evidenceLink.rel = "noreferrer";
            contributorEntry.append(evidenceLink);
            contributorList.append(contributorEntry);
          }
          entry.append(contributorList);
        } else {
          entry.append(el("p", "queue-unit-author", queueLabels[language].authorPending));
        }
        if (unit.boundary) {
          entry.append(el("p", "queue-unit-boundary-kind", queueLabels[language].boundaryKinds[unit.boundary.kind] + " · " + queueLabels[language].evidenceStates[unit.boundary.state]));
          entry.append(el("p", "queue-unit-boundary", queueLabels[language].boundaryText + ": " + unit.boundary.description[language]));
          const boundaryLink = el("a", "queue-evidence-link", queueLabels[language].evidenceLink);
          boundaryLink.href = unit.boundary.evidence_url;
          boundaryLink.target = "_blank";
          boundaryLink.rel = "noreferrer";
          entry.append(boundaryLink);
        }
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
    bindReviewManifestToLoadedAudits();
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
  fetch("./visualizations.json",{cache:"no-cache"}).then(response=>{
    if(!response.ok)throw new Error("Graph manifest unavailable");
    return readGraphManifest(response);
  }).then(manifest=>{
    visualizationManifest=validVisualizationManifest(manifest);
    visualizationReady=true;
    draw();
  }).catch(()=>{
    visualizationError=true;
    visualizationReady=true;
    draw();
  });
  fetch("./review-manifest.json",{cache:"no-cache",credentials:"same-origin"}).then(response=>{
    if(!response.ok)throw new Error("Review manifest unavailable");
    return readReviewManifest(response);
  }).then(manifest=>{
    reviewManifest=validReviewManifest(manifest);
    reviewManifestReady=true;
    bindReviewManifestToLoadedAudits();
    draw();
  }).catch(()=>{
    reviewManifestError=true;
    reviewManifestReady=true;
    draw();
  });
  showLanguage(language);
})();
