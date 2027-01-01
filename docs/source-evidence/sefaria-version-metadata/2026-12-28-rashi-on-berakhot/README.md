# Rashi on Berakhot Sefaria metadata projections

The version snapshot is a selected-field projection of the official [Sefaria Versions API](https://developers.sefaria.org/reference/get-versions), captured at `2026-12-28T13:02:35Z` from [`/api/texts/versions/Rashi_on_Berakhot`](https://www.sefaria.org/api/texts/versions/Rashi_on_Berakhot). Freeform description and note fields are omitted. The original response-body hash is in the [projection policy and provenance index](../README.md); `SHA256SUMS` binds the projection, not the raw response.

## Minimal Index API snapshot

The selected-field index projection was captured at `2026-12-29T14:50:08Z` from the official [`/api/index/Rashi_on_Berakhot`](https://www.sefaria.org/api/index/Rashi_on_Berakhot) endpoint (HTTP 200, `application/json`; request window `14:50:08.164089Z`–`14:50:08.292256Z`). It retains the index title and structural `nodeType`, `depth`, `addressTypes`, `sectionNames`, and `lengths` fields. The first `lengths` entry is `127`, and its corresponding first section name is `Daf`. The original response-body SHA-256 is recorded in the [projection policy and provenance index](../README.md); the committed file is a minimized projection and contains no freeform description fields.

The Versions projection lists a `Vilna Edition` in Hebrew, marks it `Public Domain`, and gives NLI item `NNL_ALEPH001300957` as its source. This is a candidate lead only. The API label and source link do not establish exact layer-to-facsimile correspondence, completeness, mixed-language coverage, or suitability as held-out gold. See the [parent metadata notes](../2026-12-28/README.md) for the current boundary review and the [candidate source-edition register](../../../benchmark-source-candidates.md) for the wider candidate set.
