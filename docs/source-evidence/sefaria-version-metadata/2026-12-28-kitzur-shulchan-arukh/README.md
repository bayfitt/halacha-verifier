# Kitzur Shulchan Arukh Sefaria metadata capture

Captured 2026-12-28 from the official Sefaria APIs. The committed JSON files are selected-field projections, not raw response bodies; freeform description and note fields were removed, and the index projection omits its top-level `alts` subtree. Their original response hashes are in the [snapshot projection policy and source-response provenance](../README.md). The files include metadata only, with no source passages or scan images.

| File | Official endpoint | Projection SHA-256 |
| --- | --- | --- |
| `kitzur_versions.json` | <https://www.sefaria.org/api/texts/versions/Kitzur_Shulchan_Arukh> | `30c962a69c5a6c7fdb6b10e516c91e082886867b2d6e87408916dcbea092fc74` |
| `kitzur_index.json` | <https://www.sefaria.org/api/index/Kitzur_Shulchan_Arukh> | `cab91fe1d4fffc7f40f67d61d90d5421e20143cea61517d39354f43ae48f2245` |

The Versions projection labels the Hebrew version `On Your Way` as Public Domain and records `http://tora.ws` as its source. It does not identify a print edition or a matching NLI item. Other versions have different licenses; use only the exact version whose terms were checked.

The Index projection identifies Shlomo Ganzfried, composition dates `[1844, 1864]`, and `Siman` / `Seif` address types. In the Index projection, the nested `schema.lengths` value is `[221, 2765]`; the top-level `lengths` field is `null`. Neither value establishes that a text version is complete or matched to a print witness.

Verify the projection manifest with `sha256sum -c docs/source-evidence/sefaria-version-metadata/2026-12-28-kitzur-shulchan-arukh/SHA256SUMS` from the repository root. The original response-body hashes and capture date are in the [projection policy and provenance index](../README.md). Sefaria documents exact-version selection in its [Versions API](https://developers.sefaria.org/reference/get-versions) and [Texts v3 API](https://developers.sefaria.org/reference/get-v3-texts). The version API documents metadata fields, not the print-edition lineage or completeness of a specific text.
