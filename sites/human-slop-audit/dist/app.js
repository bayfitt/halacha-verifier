(() => {
  "use strict";

  const allowedStatuses = new Set(["supported", "conditional", "logical_gap", "contradiction", "internal_inconsistency"]);
  const issueStatuses = new Set(["logical_gap", "contradiction", "internal_inconsistency"]);
  const labels = {
    en: { all: "All findings", supported: "Supported", conditional: "Conditional", logical_gap: "Logical gap", contradiction: "Contradiction", internal_inconsistency: "Internal inconsistency", finding: "Finding", claim: "CLAIM", claimDownload: "Download the proof package for claim", source: "Sources", download: "Download the proof package", noMatches: "No checked audits match that search.", loadFailure: "The audits could not be verified and are not being shown." },
    he: { all: "כל הממצאים", supported: "נתמך", conditional: "מותנה", logical_gap: "פער לוגי", contradiction: "סתירה", internal_inconsistency: "חוסר עקביות פנימי", finding: "ממצא", claim: "טענה", claimDownload: "להורדת חבילת ההוכחות לטענה", source: "מקורות", download: "להורדת חבילת ההוכחות", noMatches: "לא נמצאו בדיקות מתאימות לחיפוש.", loadFailure: "לא ניתן לאמת את הבדיקות ולכן הן אינן מוצגות." }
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
  const langParam = new URLSearchParams(location.search).get("lang");
  let language = langParam === "he" ? "he" : "en";
  let itemsByLanguage = { en: [], he: [] };
  let items = [];
  let loadError = false;
  const filter = document.getElementById("outcome-filter");
  const query = document.getElementById("query");
  const cards = document.getElementById("audit-cards");
  const emptyState = document.getElementById("empty-state");
  const errorState = document.getElementById("error-state");
  const resultCount = document.getElementById("result-count");
  const toggle = document.getElementById("language-toggle");
  const weeklyFeed = document.getElementById("weekly-feed-link");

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
    if (!dataset || dataset.schema_version !== 1 || !Array.isArray(dataset.items)) throw new Error("Unsupported audit list");
    if (typeof dataset.generated_at !== "string" || !hasTimezone(dataset.generated_at) || Number.isNaN(Date.parse(dataset.generated_at))) throw new Error("Invalid feed date");
    const seenAudits = new Set();
    for (const item of dataset.items) {
      if (!item || typeof item.id !== "string" || !/^[a-z][a-z0-9_-]{0,79}$/.test(item.id) || seenAudits.has(item.id)) throw new Error("Invalid audit ID");
      seenAudits.add(item.id);
      if (typeof item.published_at !== "string" || !hasTimezone(item.published_at) || Number.isNaN(Date.parse(item.published_at))) throw new Error("Invalid audit date");
      for (const field of ["title", "author", "work", "summary"]) if (typeof item[field] !== "string" || !item[field].trim()) throw new Error("Missing translated field");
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
      for (const source of item.sources) {
        if (!source || typeof source.title !== "string" || !source.title.trim() || typeof source.url !== "string" || !source.url.startsWith("https://") || !validHref(source.url)) throw new Error("Invalid source link");
        if (source.author !== undefined && typeof source.author !== "string") throw new Error("Invalid source author");
        if (source.reference !== undefined && typeof source.reference !== "string") throw new Error("Invalid source reference");
      }
      const packageUrl = item.package && typeof item.package.url === "string" ? new URL(item.package.url,location.origin) : null;
      if (!item.package || !validHref(item.package.url) || !packageUrl || packageUrl.origin !== location.origin || !packageUrl.pathname.startsWith("/packages/") || !packageUrl.pathname.toLowerCase().endsWith(".zip") || !/^[a-f0-9]{64}$/.test(item.package.sha256 || "") || !Number.isSafeInteger(item.package.size_bytes) || item.package.size_bytes <= 0) throw new Error("Invalid proof package");
    }
    return dataset.items;
  }
  function languageShape(list) {
    return JSON.stringify(list.map(item => ({ id:item.id, date:item.published_at, findings:item.findings.map(f=>[f.id,f.status,f.claim_type,f.first_issue_link_id||"",f.first_issue_summary||null]), sources:item.sources.map(s=>[s.title,s.url,s.author||"",s.reference||""]), notice:item.source_notice, digest:item.package.sha256, url:item.package.url, size:item.package.size_bytes })));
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
    for (const option of filter.options) option.textContent = labels[lang][option.value];
    filter.value = "all";
    weeklyFeed.href = lang === "he" ? "/feed-he.xml" : "/feed.xml";
    items = itemsByLanguage[lang];
    draw();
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
    return (status === "all" || item.findings.some(finding => finding.status === status)) &&
      (!needle || [item.title,item.author,item.work,item.summary,...item.topics,...item.findings.map(f=>f.summary[language])].join(" ").toLocaleLowerCase(language).includes(needle));
  }
  function drawCard(item) {
    const card = el("article","audit-card");
    card.id = "audit-" + item.id;
    const meta = el("div","audit-meta");
    const time = el("time","",formatDate(item.published_at,language));
    time.dateTime = item.published_at;
    meta.append(time,el("span","",item.work));
    const title = el("h3","",item.title);
    title.id = "title-" + item.id;
    card.setAttribute("aria-labelledby",title.id);
    card.append(meta,title,el("p","audit-author",item.author),el("p","audit-summary",item.summary));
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
    const pkg = el("a","package-link");
    pkg.href = item.package.url;
    pkg.download = "";
    pkg.setAttribute("aria-label",labels[language].download + ": " + item.title + ", SHA-256 " + item.package.sha256);
    pkg.append(el("span","",labels[language].download),el("span","package-details","SHA-256 " + item.package.sha256));
    card.append(findings,sourceSection,pkg);
    return card;
  }
  function draw() {
    if (!cards) return;
    cards.replaceChildren();
    errorState.hidden = !loadError;
    emptyState.hidden = loadError || items.length !== 0;
    cards.hidden = loadError || items.length === 0;
    resultCount.textContent = "";
    if (loadError) { resultCount.textContent = labels[language].loadFailure; return; }
    if (items.length === 0) return;
    const visible = items.filter(item=>matches(item,query.value.trim().toLocaleLowerCase(language),filter.value||"all"));
    for (const item of visible) cards.append(drawCard(item));
    resultCount.textContent = visible.length === 0 ? labels[language].noMatches : visible.length + " " + (language==="he"?"בדיקות":"audits");
    if (location.hash.startsWith("#audit-")) document.getElementById(location.hash.slice(1))?.scrollIntoView({block:"center"});
  }
  toggle.addEventListener("click",()=>{
    const url = new URL(location.href);
    url.searchParams.set("lang",language==="en"?"he":"en");
    history.replaceState(null,"",url);
    query.value = "";
    showLanguage(language==="en"?"he":"en");
  });
  document.getElementById("filters").addEventListener("submit",event=>{
    event.preventDefault();
    draw();
  });
  query.addEventListener("input",draw);
  filter.addEventListener("change",draw);
  Promise.all([
    fetch("./audits-en.json",{cache:"no-cache"}).then(response=>{if(!response.ok)throw new Error("English feed unavailable");return response.json();}),
    fetch("./audits-he.json",{cache:"no-cache"}).then(response=>{if(!response.ok)throw new Error("Hebrew feed unavailable");return response.json();})
  ]).then(([en,he])=>{
    itemsByLanguage={en:validDataset(en),he:validDataset(he)};
    if(languageShape(itemsByLanguage.en)!==languageShape(itemsByLanguage.he))throw new Error("Translated audits do not match");
    showLanguage(language);
  }).catch(()=>{
    loadError=true;
    itemsByLanguage={en:[],he:[]};
    items=[];
    draw();
  });
  showLanguage(language);
})();
