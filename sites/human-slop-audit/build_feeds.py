#!/usr/bin/env python3
"""Validate the bilingual public-audit contract and render two RSS 2.0 feeds."""
from __future__ import annotations
import argparse
import email.utils
import hashlib
import json
import re
import stat
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
import xml.etree.ElementTree as ET

DIST = Path(__file__).resolve().parent / "dist"
STATUSES = {"supported", "conditional", "logical_gap", "contradiction", "internal_inconsistency"}
ISSUE_STATUSES = {"logical_gap", "contradiction", "internal_inconsistency"}
ISSUE_LABELS = {
    "logical_gap": {"en": "First logical gap", "he": "הפער הלוגי הראשון"},
    "contradiction": {"en": "First contradiction", "he": "הסתירה הראשונה"},
    "internal_inconsistency": {"en": "First internal inconsistency", "he": "חוסר העקביות הפנימי הראשון"},
}
CLAIM_TYPES = {"descriptive", "interpretive", "deontic"}
CLAIM_TYPE_LABELS = {
    "descriptive": {"en": "Descriptive", "he": "תיאורי"},
    "interpretive": {"en": "Interpretive", "he": "פרשני"},
    "deontic": {"en": "Deontic", "he": "נורמטיבי"},
}
AUDIT_ID = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
CLAIM_ID = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
LINK_ID = re.compile(r"^[a-z][a-z0-9_-]{0,79}$")
SHA256 = re.compile(r"^[a-f0-9]{64}$")
SOURCE_NOTICE = {
    "en": "Quotations come from my personal database. Sefaria links are provided for reference. I cannot guarantee that every letter matches.",
    "he": "הציטוטים לקוחים ממסד הנתונים האישי שלי. קישורים לספריא מובאים לעיון. איני יכול להבטיח התאמה של כל אות ואות.",
}
ATOM = "http://www.w3.org/2005/Atom"
DC = "http://purl.org/dc/elements/1.1/"
ET.register_namespace("atom", ATOM)
ET.register_namespace("dc", DC)


def check_url(value: object, base: str, *, local_ok: bool = True) -> str:
    if not isinstance(value, str) or not value or len(value) > 2048 or "\\" in value or any(ord(ch) < 32 for ch in value):
        raise ValueError("invalid URL")
    parsed_input = urlsplit(value)
    if parsed_input.scheme or parsed_input.netloc:
        if parsed_input.scheme != "https" or not parsed_input.netloc or parsed_input.username is not None or parsed_input.password is not None:
            raise ValueError("only public HTTPS links are accepted")
    elif not local_ok or value.startswith("//"):
        raise ValueError("relative URL is not allowed")
    resolved = urljoin(base, value)
    resolved_parts = urlsplit(resolved)
    if resolved_parts.scheme != "https" or not resolved_parts.netloc or resolved_parts.username is not None or resolved_parts.password is not None:
        raise ValueError("link could not be resolved to HTTPS")
    return resolved


def parse_time(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("timestamp must be a string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("timestamp must be ISO 8601") from error
    if parsed.tzinfo is None:
        raise ValueError("timestamps must include a timezone")
    return parsed.astimezone(timezone.utc)


def check_status(value: object) -> str:
    if not isinstance(value, str) or value not in STATUSES:
        raise ValueError("unpublished or unsupported finding status")
    return value


def validate_first_issue(finding: dict, audit_id: str) -> None:
    status = finding["status"]
    if status in ISSUE_STATUSES:
        link_id = finding.get("first_issue_link_id")
        summary = finding.get("first_issue_summary")
        if not isinstance(link_id, str) or not LINK_ID.fullmatch(link_id):
            raise ValueError(f"{audit_id}: issue finding needs a valid first_issue_link_id")
        if not isinstance(summary, dict) or any(not isinstance(summary.get(lang), str) or not summary[lang].strip() for lang in ("en", "he")):
            raise ValueError(f"{audit_id}: issue finding needs a bilingual first_issue_summary")
    elif "first_issue_link_id" in finding or "first_issue_summary" in finding:
        raise ValueError(f"{audit_id}: supported or conditional finding must not name a first issue")


def validate_claim_document(raw: bytes, finding: dict) -> dict:
    try:
        claim = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError(f"claim {finding['id']} JSON is invalid") from error
    if not isinstance(claim, dict) or claim.get("schema_version") != 1 or not isinstance(claim.get("id"), str) or not LINK_ID.fullmatch(claim["id"]) or claim.get("finding_id") != finding["id"]:
        raise ValueError(f"claim {finding['id']} JSON has an incompatible identity or schema")
    if not isinstance(claim.get("proposition"), dict) or any(not isinstance(claim["proposition"].get(lang), str) or not claim["proposition"][lang].strip() for lang in ("en", "he")):
        raise ValueError(f"claim {finding['id']} needs a bilingual proposition")
    if not isinstance(claim.get("conclusion"), dict) or not isinstance(claim.get("premises"), list) or not claim["premises"]:
        raise ValueError(f"claim {finding['id']} is missing its formal formulas")
    premise_ids: set[str] = set()
    for premise in claim["premises"]:
        if not isinstance(premise, dict) or not isinstance(premise.get("id"), str) or not LINK_ID.fullmatch(premise["id"]) or premise["id"] in premise_ids or not isinstance(premise.get("formula"), dict):
            raise ValueError(f"claim {finding['id']} has an invalid premise formula")
        premise_ids.add(premise["id"])
        statement = premise.get("statement")
        if not isinstance(statement, dict) or any(not isinstance(statement.get(lang), str) or not statement[lang].strip() for lang in ("en", "he")):
            raise ValueError(f"claim {finding['id']} has a premise without a bilingual statement")
    chain = claim.get("argument_chain")
    if not isinstance(chain, list) or not chain:
        raise ValueError(f"claim {finding['id']} has no ordered argument chain")
    seen_links: set[str] = set()
    for link in chain:
        if not isinstance(link, dict) or not isinstance(link.get("id"), str) or not LINK_ID.fullmatch(link["id"]) or link["id"] in seen_links:
            raise ValueError(f"claim {finding['id']} has an invalid or duplicate link ID")
        seen_links.add(link["id"])
        if not isinstance(link.get("from"), list) or not all(isinstance(node, str) and LINK_ID.fullmatch(node) for node in link["from"]) or not isinstance(link.get("to"), str) or not LINK_ID.fullmatch(link["to"]):
            raise ValueError(f"claim {finding['id']} has a link with an invalid node ID")
        known_nodes = premise_ids | {claim["id"]}
        if link["to"] not in known_nodes or any(node not in known_nodes for node in link["from"]):
            raise ValueError(f"claim {finding['id']} has a link without a matching formula node")
        if link.get("kind") not in {"supports", "interprets", "adds_premise", "applies_exception", "outranks", "challenges"}:
            raise ValueError(f"claim {finding['id']} has an unsupported argument link kind")
        check_status(link.get("status"))
        reason = link.get("reason")
        if not isinstance(reason, dict) or any(not isinstance(reason.get(lang), str) or not reason[lang].strip() for lang in ("en", "he")):
            raise ValueError(f"claim {finding['id']} has a link without a bilingual reason")
    lean_check = claim.get("lean_check")
    if not isinstance(lean_check, dict) or lean_check.get("solution_source") != f"claims/{finding['id']}.lean":
        raise ValueError(f"claim {finding['id']} does not point to its matching Lean proof")
    first_issue = next((link for link in chain if link["status"] in ISSUE_STATUSES), None)
    if first_issue is None:
        expected_status = "conditional" if any(link["status"] == "conditional" for link in chain) else "supported"
        if finding["status"] != expected_status:
            raise ValueError(f"claim {finding['id']} status does not match its argument chain")
    else:
        if finding["status"] != first_issue["status"]:
            raise ValueError(f"claim {finding['id']} status does not match its earliest issue")
        if finding.get("first_issue_link_id") != first_issue["id"] or finding.get("first_issue_summary") != first_issue["reason"]:
            raise ValueError(f"claim {finding['id']} first issue does not match the earliest issue in its argument chain")
    return claim


def verify_package(package: dict, findings: list, base: str, dist: Path) -> str:
    if not isinstance(package.get("size_bytes"), int) or isinstance(package["size_bytes"], bool) or package["size_bytes"] <= 0:
        raise ValueError("invalid archive size")
    href = check_url(package.get("url"), base)
    parsed = urlsplit(href)
    origin = urlsplit(base)
    if parsed.netloc != origin.netloc or not parsed.path.startswith("/packages/") or not parsed.path.lower().endswith(".zip") or parsed.query or parsed.fragment:
        raise ValueError("proof packages must be ZIP files hosted under this site's /packages/ path")
    site_root = dist.resolve()
    archive_path = (site_root / unquote(parsed.path).lstrip("/")).resolve(strict=True)
    try:
        relative_path = archive_path.relative_to(site_root)
    except ValueError as error:
        raise ValueError("proof package path escapes the static site") from error
    if not relative_path.parts or relative_path.parts[0] != "packages":
        raise ValueError("proof package path must remain under /packages/")
    if not archive_path.is_file():
        raise ValueError("proof package is not a regular file")
    digest = hashlib.sha256()
    with archive_path.open("rb") as content:
        for chunk in iter(lambda: content.read(1024 * 1024), b""):
            digest.update(chunk)
    if archive_path.stat().st_size != package["size_bytes"] or digest.hexdigest() != package.get("sha256"):
        raise ValueError("proof package size or SHA-256 does not match the archive")
    try:
        with zipfile.ZipFile(archive_path) as archive:
            names: set[str] = set()
            for member in archive.infolist():
                raw_name = member.filename
                parts = raw_name.rstrip("/").split("/")
                if (not raw_name or raw_name.startswith("/") or "\\" in raw_name or "\x00" in raw_name or ":" in raw_name
                        or any(part in {"", ".", ".."} for part in parts)):
                    raise ValueError("proof package contains an unsafe path")
                if raw_name in names:
                    raise ValueError("proof package contains duplicate paths")
                names.add(raw_name)
                if stat.S_ISLNK(member.external_attr >> 16):
                    raise ValueError("proof package contains a symbolic link")
            for finding in findings:
                claim_json_path = f"claims/{finding['id']}.json"
                claim_lean_path = f"claims/{finding['id']}.lean"
                for claim_path in (claim_json_path, claim_lean_path):
                    if claim_path not in names:
                        raise ValueError(f"proof package is missing {claim_path}")
                    if archive.getinfo(claim_path).file_size <= 0:
                        raise ValueError(f"proof package contains an empty {claim_path}")
                if archive.getinfo(claim_json_path).file_size > 10 * 1024 * 1024:
                    raise ValueError(f"claim {finding['id']} JSON is too large to validate")
                validate_claim_document(archive.read(claim_json_path), finding)
    except zipfile.BadZipFile as error:
        raise ValueError("proof package is not a valid ZIP archive") from error
    return href


def read_dataset(path: Path, base: str) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("items"), list):
        raise ValueError(f"{path.name}: unsupported schema")
    data["_generated"] = parse_time(data.get("generated_at"))
    seen: set[str] = set()
    for item in data["items"]:
        if not isinstance(item, dict) or not AUDIT_ID.fullmatch(str(item.get("id", ""))):
            raise ValueError(f"{path.name}: invalid audit ID")
        if item["id"] in seen:
            raise ValueError(f"{path.name}: duplicate audit ID")
        seen.add(item["id"])
        parse_time(item.get("published_at"))
        for field in ("title", "author", "work", "summary"):
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ValueError(f"{item['id']}: missing {field}")
        if not isinstance(item.get("topics"), list) or not all(isinstance(t, str) and t.strip() for t in item["topics"]):
            raise ValueError(f"{item['id']}: invalid topics")
        notice = item.get("source_notice")
        if notice != SOURCE_NOTICE:
            raise ValueError(f"{item['id']}: source notice does not match required bilingual text")
        findings = item.get("findings")
        if not isinstance(findings, list) or not findings:
            raise ValueError(f"{item['id']}: no verified findings")
        finding_ids: set[str] = set()
        for finding in findings:
            if not isinstance(finding, dict) or not CLAIM_ID.fullmatch(str(finding.get("id", ""))):
                raise ValueError(f"{item['id']}: invalid claim ID")
            if finding["id"] in finding_ids:
                raise ValueError(f"{item['id']}: duplicate claim ID")
            finding_ids.add(finding["id"])
            check_status(finding.get("status"))
            validate_first_issue(finding, item["id"])
            if finding.get("claim_type") not in CLAIM_TYPES:
                raise ValueError(f"{item['id']}: missing or unsupported claim type")
            summary = finding.get("summary")
            if not isinstance(summary, dict) or any(not isinstance(summary.get(lang), str) or not summary[lang].strip() for lang in ("en", "he")):
                raise ValueError(f"{item['id']}: incomplete bilingual finding summary")
        sources = item.get("sources")
        if not isinstance(sources, list) or not sources:
            raise ValueError(f"{item['id']}: no source links")
        for source in sources:
            if not isinstance(source, dict) or not isinstance(source.get("title"), str) or not source["title"].strip():
                raise ValueError(f"{item['id']}: invalid source title")
            check_url(source.get("url"), base, local_ok=False)
            for field in ("author", "reference"):
                if source.get(field) is not None and not isinstance(source[field], str):
                    raise ValueError(f"{item['id']}: invalid source {field}")
        package = item.get("package")
        if not isinstance(package, dict) or not SHA256.fullmatch(str(package.get("sha256", ""))):
            raise ValueError(f"{item['id']}: invalid archive checksum")
        try:
            package["_href"] = verify_package(package, findings, base, path.parent)
        except (OSError, ValueError) as error:
            raise ValueError(f"{item['id']}: {error}") from error
    return data


def parity(english: dict, hebrew: dict) -> None:
    en = {item["id"]: item for item in english["items"]}
    he = {item["id"]: item for item in hebrew["items"]}
    if en.keys() != he.keys():
        raise ValueError("English and Hebrew feeds contain different audits")
    for audit_id, item in en.items():
        other = he[audit_id]
        for field in ("published_at", "package", "source_notice"):
            if item.get(field) != other.get(field):
                raise ValueError(f"{audit_id}: {field} differs across languages")
        en_findings = [(f["id"], f["status"], f["claim_type"], f.get("first_issue_link_id"), f.get("first_issue_summary")) for f in item["findings"]]
        he_findings = [(f["id"], f["status"], f["claim_type"], f.get("first_issue_link_id"), f.get("first_issue_summary")) for f in other["findings"]]
        if en_findings != he_findings:
            raise ValueError(f"{audit_id}: claim IDs, statuses or types differ across languages")
        en_sources = [(s["title"], s["url"], s.get("reference"), s.get("author")) for s in item["sources"]]
        he_sources = [(s["title"], s["url"], s.get("reference"), s.get("author")) for s in other["sources"]]
        if en_sources != he_sources:
            raise ValueError(f"{audit_id}: source links differ across languages")


def item_link(base: str, audit_id: str, lang: str) -> str:
    return f"{base}/?lang={lang}#audit-{audit_id}"


def render(data: dict, lang: str, base: str) -> bytes:
    feed_path = "feed.xml" if lang == "en" else "feed-he.xml"
    channel = ET.Element("channel")
    ET.SubElement(channel, "title").text = "Human Slop Audit" if lang == "en" else "בדיקת הטיעון · Human Slop Audit"
    ET.SubElement(channel, "link").text = base
    ET.SubElement(channel, "description").text = (
        "Weekly formal checks of new halachic writing, with plain-language explanations, cited sources and downloadable proof packages."
        if lang == "en" else "בדיקות פורמליות שבועיות של כתיבה הלכתית חדשה, עם הסברים פשוטים, מקורות מצוטטים וחבילות הוכחה להורדה."
    )
    ET.SubElement(channel, "language").text = "en" if lang == "en" else "he"
    ET.SubElement(channel, "lastBuildDate").text = email.utils.format_datetime(data["_generated"], usegmt=True)
    self_link = ET.SubElement(channel, f"{{{ATOM}}}link")
    self_link.set("href", f"{base}/{feed_path}")
    self_link.set("rel", "self")
    self_link.set("type", "application/rss+xml")
    for item in sorted(data["items"], key=lambda x: (x["published_at"], x["id"]), reverse=True):
        entry = ET.SubElement(channel, "item")
        ET.SubElement(entry, "title").text = item["title"]
        ET.SubElement(entry, "link").text = item_link(base, item["id"], lang)
        identifier = ET.SubElement(entry, "guid")
        identifier.set("isPermaLink", "false")
        identifier.text = f"urn:halacha-audit:{item['id']}:{lang}"
        ET.SubElement(entry, "pubDate").text = email.utils.format_datetime(parse_time(item["published_at"]), usegmt=True)
        ET.SubElement(entry, f"{{{DC}}}creator").text = item["author"]
        description = [item["summary"]]
        for finding in item["findings"]:
            description.append(f"[{CLAIM_TYPE_LABELS[finding['claim_type']][lang]} · {finding['id']}] {finding['summary'][lang]}")
            if finding["status"] in ISSUE_STATUSES:
                issue_label = ISSUE_LABELS[finding["status"]][lang]
                description.append(f"[{issue_label} · {finding['first_issue_link_id']}] {finding['first_issue_summary'][lang]}")
        description.append(item["source_notice"][lang])
        ET.SubElement(entry, "description").text = " ".join(description)
        categories = list(item["topics"]) + [finding["status"].replace("_", " ") for finding in item["findings"]] + [finding["claim_type"] for finding in item["findings"]]
        for category in dict.fromkeys(categories):
            ET.SubElement(entry, "category").text = category
        enclosure = ET.SubElement(entry, "enclosure")
        enclosure.set("url", item["package"]["_href"])
        enclosure.set("length", str(item["package"]["size_bytes"]))
        enclosure.set("type", "application/zip")
        for source in item["sources"]:
            element = ET.SubElement(entry, "source")
            element.set("url", check_url(source["url"], base, local_ok=False))
            element.text = source["title"]
    rss = ET.Element("rss", {"version": "2.0"})
    rss.append(channel)
    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)


def build(dist: Path, base_url: str) -> tuple[bytes, bytes]:
    parsed = urlsplit(base_url)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username is not None or parsed.password is not None or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("base URL must be a site-root HTTPS origin without credentials, query, or fragment")
    base = f"https://{parsed.netloc}"
    english = read_dataset(dist / "audits-en.json", base)
    hebrew = read_dataset(dist / "audits-he.json", base)
    parity(english, hebrew)
    return render(english, "en", base), render(hebrew, "he", base)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True, help="Published Site root, for example https://human-slop-audit.example.site")
    parser.add_argument("--dist", type=Path, default=DIST, help="Site static output directory")
    parser.add_argument("--check", action="store_true", help="Validate JSON, feeds and cross-language package parity without writing")
    args = parser.parse_args()
    try:
        feeds = build(args.dist, args.base_url)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        parser.error(str(error))
    if args.check:
        for name, content in zip(("feed.xml", "feed-he.xml"), feeds, strict=True):
            ET.fromstring(content)
            path = args.dist / name
            if not path.exists() or path.read_bytes() != content:
                parser.error(f"{name} differs from the deterministic feed generated from audit data")
            print(f"OK {name}: valid RSS 2.0, parity checked")
        return 0
    for name, content in zip(("feed.xml", "feed-he.xml"), feeds, strict=True):
        path = args.dist / name
        path.write_bytes(content)
        print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
