# Sefaria Versions API metadata capture

Seven source responses were captured at `2026-12-27T05:09:45Z` and the Jerusalem Talmud Berakhot response at `2026-12-27T06:00:53Z`, all from the official Sefaria Versions API (https://developers.sefaria.org/api/texts/versions/{index}). The committed JSON files are selected-field projections, not raw response bodies. Each version object retains only `versionTitle`, `language`, `actualLanguage`, `license`, and `versionSource`, the fields used by the claims below. Original response-body hashes and per-file endpoints are in the [projection policy and source-response provenance](../README.md); `SHA256SUMS` hashes the projections. The raw bodies are omitted. These are version metadata snapshots only; they contain no text and do not select an edition or establish source-text fidelity, license compatibility, semantic quality, or held-out status.

The API language fields are reported as metadata. They do not establish the actual language distribution of a work or passage.

## Versions with Public Domain/PD or Creative Commons metadata

| Index | API language | actualLanguage | Version title | Reported license | Version source |
| --- | --- | --- | --- | --- | --- |
| Tractate Soferim | he | he | Talmud Bavli, Vilna 1883 ed. | Public Domain | https://www.nli.org.il/he/books/NNL_ALEPH001300957 |
| Tractate Semachot | he | he | Talmud Bavli, Vilna 1883 ed. | Public Domain | https://www.nli.org.il/he/books/NNL_ALEPH001300957 |
| Tractate Gerim | he | he | Talmud Bavli, Vilna 1883 ed. | Public Domain | https://www.nli.org.il/he/books/NNL_ALEPH001300957 |
| Avot DeRabbi Natan | he | he | Talmud Bavli, Vilna 1883 ed. | Public Domain | https://www.nli.org.il/he/books/NNL_ALEPH001300957 |
| Avot DeRabbi Natan | he | he | Schechter edition, Recension A, Vienna, 1887 | Public Domain | https://www.nli.org.il/he/books/NNL_ALEPH001063945/NLI |
| Mishnah Berakhot | he | he | Torat Emet 357 | CC-BY-NC | http://www.toratemetfreeware.com/index.html?downloads |
| Mishnah Berakhot | he | he | Mishnah, ed. Romm, Vilna 1913 | Public Domain | https://www.nli.org.il/he/books/NNL_ALEPH001741739 |
| Mishnah Berakhot | en | en | William Davidson Edition - English | CC-BY-NC | https://korenpub.com/collections/the-noe-edition-koren-talmud-bavli-1 |
| Mishnah Berakhot | en | fr | Le Talmud de Jérusalem, traduit par Moise Schwab, 1878-1890 [fr] | Public Domain | https://www.nli.org.il/he/books/NNL_ALEPH002182155/NLI |
| Mishnah Berakhot | en | de | Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de] | Public Domain | https://www.nli.org.il/he/books/NNL_ALEPH002378149/NLI |
| Mishnah Berakhot | en | de | Talmud Bavli. German. Lazarus Goldschmidt. 1929 [de] | Public Domain | https://www.nli.org.il/he/books/NNL_ALEPH001042448/NLI |
| Mishnah Berakhot | en | en | Open Mishnah | CC-BY-SA | http://en.wikisource.org/wiki/Mishnah |
| Mishnah Berakhot | en | en | Eighteen Treatises from the Mishna | Public Domain | http://www.sacred-texts.com/jud/etm/etm002.htm |
| Mishnah Berakhot | he | he | Mishnah based on the Kaufmann manuscript, edited by Dan Be'eri | PD | https://archive.org/details/MishnaCorrectedKaufman00WHOLE |
| Shulchan Arukh, Orach Chayim | he | he | Maginei Eretz: Shulchan Aruch Orach Chaim, Lemberg, 1893 | Public Domain | https://www.nli.org.il/he/books/NNL_ALEPH002084080 |
| Shulchan Arukh, Orach Chayim | he | he | Torat Emet 363 | CC-BY-NC | http://www.toratemetfreeware.com/index.html?downloads |
| Shulchan Arukh, Orach Chayim | en | en | Wikisource Shulchan Aruch | CC-BY-SA | https://en.wikisource.org/wiki/Translation:Shulchan_Aruch/Orach_Chaim |
| Shulchan Arukh, Orach Chayim | en | en | Wiki Translation | CC-BY-SA | https://en.wikisource.org/wiki/Translation:Shulchan_Aruch/Orach_Chaim/240 |
| Berakhot | he | he | William Davidson Edition - Vocalized Aramaic | CC-BY-NC | http://sefaria.org |
| Berakhot | en | en | William Davidson Edition - English | CC-BY-NC | https://korenpub.com/collections/the-noe-edition-koren-talmud-bavli-1 |
| Berakhot | he | he | William Davidson Edition - Aramaic | CC-BY-NC | https://www.korenpub.com/koren_en_usd/koren/talmud/koren-talmud-bavli-no/mskt-brkvt.html |
| Berakhot | en | en | Tractate Berakot by A. Cohen, Cambridge University Press, 1921 | Public Domain | https://www.nli.org.il/he/books/NNL_ALEPH002182132 |
| Berakhot | he | he | Wikisource Talmud Bavli | CC-BY-SA | http://he.wikisource.org/wiki/%D7%AA%D7%9C%D7%9E%D7%95%D7%93_%D7%91%D7%91%D7%9C%D7%99 |
| Berakhot | en | de | Talmud Bavli. German trans. by Lazarus Goldschmidt, 1929 [de] | Public Domain | https://www.nli.org.il/he/books/NNL_ALEPH001042448/NLI |
| Jerusalem Talmud Berakhot | he | he | The Jerusalem Talmud, edition by Heinrich W. Guggenheimer. Berlin, De Gruyter, 1999-2015 | CC-BY | https://www.nli.org.il/he/books/NNL_ALEPH001901012/NLI |

## Source-rights discrepancy

The Sefaria snapshot lists the Kaufmann-based Hebrew Mishnah edition by Dan Be'eri as Public Domain and points to [the Internet Archive item](https://archive.org/details/MishnaCorrectedKaufman00WHOLE). That item page identifies a 2017 edition by Dan Be'eri, describes editorial additions to the Kaufmann-based text, and lists usage as **Attribution-Share Alike 3.0**. The source-level terms conflict with Sefaria's Public Domain value. Treat the rights status as unresolved and do not use it as an unrestricted Public Domain source until the rights holder or Sefaria clarifies the discrepancy. The minimized five-field projection retains the documented version title, API language, actual language, reported license, and source URL fields. The Jerusalem Talmud Berakhot response lists the Guggenheimer edition as CC-BY; its linked NLI catalog record says the item is copyright-protected with no reuse license. The version-level CC-BY grant may be separate from the NLI item terms, so confirm its exact scope and license variant before using the text.

## Snapshots

| File | Projection SHA-256 |
| --- | --- |
| `tractate_soferim.json` | `74bbe73c1f959856cb5e6063bd4677a9a4d53ea17f31681ed6f03c3e0aac9c61` |
| `tractate_semachot.json` | `74bbe73c1f959856cb5e6063bd4677a9a4d53ea17f31681ed6f03c3e0aac9c61` |
| `tractate_gerim.json` | `ef4204d691bc956bb750823dbf55ac834db837b77ded51f2d1350656cf63941e` |
| `avot_derabbi_natan.json` | `52798d7eab42ba3f58156434734c83cfbb8a94658a60fec788814158a3d0ef2b` |
| `mishnah_berakhot.json` | `60437005f3d4c16978eeeb7db1c131896134cff3d55e1184bce781791ab245a5` |
| `shulchan_arukh_orach_chayim.json` | `7d96154869df25f3fbabd08ae4535de2aabda45f91de7e8b53469f88fab3ca32` |
| `berakhot.json` | `2ed9134e311a2881dba497fa3ec3be55d66d65e48438c04ab1d2cce8db84fe48` |
| `jerusalem_talmud_berakhot.json` | `be56c8cb8ae914798de977fbda34d9a64509e32dc04e72c6a76623cca4dd152f` |

Verify the projection hashes with `sha256sum -c SHA256SUMS` from this directory.
