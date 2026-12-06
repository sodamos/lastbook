# Receipts of the Dutch trial build

These are the slim receipts of the trial build described in [../MAP-NL.md](../MAP-NL.md) and proposed upstream in
Immortal-Protocols/lastbook#508: per province the `build.json` the builder writes, and the `bag-cells.json` it points
to, copied unchanged from `derived/regions/<code>/data/` on the build machine on 6 December 2026 (Utrecht and the
merge again after Utrecht's AEDs were asked again that morning). `NL/build.json` is
the merge of the twelve. The map files, address indexes and kept answers they describe are not here (about 4.5 GiB);
the SHA-256 of each is in `build.json`, so a rebuild can be compared file by file.

| Code | Built | BAG cells read | Addresses kept | AEDs | OSM data of the AED answer | Ferry terminals |
|---|---|---:|---:|---:|---|---:|
| `NL-GR` | 2026-11-26 | 352 | 379,059 | 157 | 2026-11-28 | 33 |
| `NL-FR` | 2026-11-26 | 528 | 415,126 | 149 | 2026-11-28 | 95 |
| `NL-DR` | 2026-11-26 | 273 | 299,633 | 108 | 2026-11-28 | 18 |
| `NL-OV` | 2026-11-26 | 432 | 691,268 | 332 | 2026-11-28 | 54 |
| `NL-FL` | 2026-11-26 | 280 | 238,815 | 47 | 2026-11-28 | 25 |
| `NL-GE` | 2026-11-26 | 646 | 1,250,394 | 651 | 2026-11-28 | 143 |
| `NL-UT` | 2026-11-26 | 198 | 801,372 | 318 | 2026-12-06 (see below) | 98 |
| `NL-NH` | 2026-11-26 | 418 | 1,879,854 | 473 | 2026-12-02 | 207 |
| `NL-ZH` | 2026-11-26 | 390 | 2,293,923 | 910 | 2026-11-28 | 199 |
| `NL-ZE` | 2026-11-26 | 273 | 291,893 | 109 | 2026-11-28 | 53 |
| `NL-NB` | 2026-11-26 | 507 | 1,556,918 | 821 | 2026-11-28 | 78 |
| `NL-LI` | 2026-11-26 | 308 | 700,384 | 219 | 2026-11-28 | 46 |
| **Sum of the rows** | | **4,605** | **10,798,639** | **4,294** | | **1,049** |

What each number counts:

- **BAG cells read** is per province: a 0.05° cell on a border is read, and its receipt kept, for every province it
  touches. The twelve add up to 4,605; there are 2,913 distinct cells. The addresses kept do not overlap, because each
  record is assigned by its own province field, so their sum is the national address count.
- **AEDs** are the points kept from that province's Overpass answer (`counts.aeds`). Each province was asked by its own
  ISO 3166-2 area, so they do not overlap either, and the merged map holds the same 4,294.
- **Ferry terminals** are the points in each province's map. Geofabrik's province extracts overlap at the borders, so
  133 terminals are in two provinces' maps and 28 in three, which is why the rows add up to 1,049. The merged map keeps
  each place once: 860. OpenStreetMap as a whole had 864 `amenity=ferry_terminal` objects in the Netherlands (taginfo,
  see the proposal).
- **Sizes** are not in this table. In the proposal, a province's size is its whole map folder (map, place finder and
  address index) in MiB, and "about 4.5 GB" is the twelve folders added up (4,835,153,154 bytes, 4.5 GiB), as if each
  province were downloaded on its own. The merged map's `national.sqlite`, 3,403,063,296 bytes (3.4 GB, 3.2 GiB), is
  one file: map and help points of all twelve, without the place finder (85 MB) and without the address indexes
  (1.3 GiB), which the merged set links to instead of copying. The merged set as a whole (`national.sqlite`,
  `places.sqlite` and the twelve address indexes it links to) is 4,912,288,025 bytes (4.6 GiB).

Dates, as the receipts record them:

- Every province was built on 26 November 2026 from Geofabrik's extracts with data up to 2026-11-24T21:21:23Z and the
  BAG as PDOK served it on 25 and 26 November. The BAG cells were fetched before served times were kept, so
  `served_at` is empty for all of them.
- The AED answers were asked again on 28 November, Noord-Holland's on 2 December (after one AED was added to
  OpenStreetMap from a survey) and Utrecht's on 6 December.
- **Why Utrecht was asked again.** On 28 November `overpass.private.coffee` answered for Utrecht with OpenStreetMap data
  of 2026-07-28T02:16:18Z, and the builder kept it (284 AEDs; the receipt as published at 30a78ef shows it). On
  6 December overpass-api.de answered with data of 2026-12-06T07:37:35Z: 318 AEDs. Since then the builder refuses an
  answer more than 2 days old and asks the next instance (`max_age_days` and `refused_as_stale` in later receipts;
  Utrecht's was fetched just before that change, so it has neither).
- The official boundaries were served at 2026-11-28T16:52:14Z.
