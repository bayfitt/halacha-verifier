const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const appPath = path.resolve(__dirname, "../dist/app.js");
const app = fs.readFileSync(appPath, "utf8");
const start = app.indexOf("function matchesAllTerms(");
assert.notEqual(start, -1, "shared all-terms matcher exists");
const end = app.indexOf("\n  }", start);
assert.notEqual(end, -1, "shared all-terms matcher has a closing brace");
const matcherSource = app.slice(start, end + "\n  }".length);
const matchesAllTerms = new Function("language", `${matcherSource}; return matchesAllTerms;`)("en");

assert.equal(matchesAllTerms("Etzion Orach Chaim Siman 217", "siman etzion"), true);
assert.equal(matchesAllTerms("Etzion Orach Chaim Siman 217", "siman berakhot"), false);
assert.equal(matchesAllTerms("source author evidence", "  author   source "), true);
assert.equal(matchesAllTerms("הלכה תשובה סימן", "סימן הלכה", "he"), true);

const allTermsCallCount = app.match(/matchesAllTerms\(searchable, needle, language\)/g)?.length || 0;
assert.equal(allTermsCallCount, 2, "audit and queue searches both use the shared all-terms matcher");
assert.match(app, /source_text_provider: "Source text provider"/);
assert.match(app, /source_text_provider: "ספק הטקסט המקורי"/);

console.log("browser search contract passed");
