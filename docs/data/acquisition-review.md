# Which municipal inputs can we reproduce?

Review for [issue #9](https://github.com/polisplexity/urban-mcp/issues/9) on 16 December 2026

For a historical result, use the locked archive from the relevant row below. For a new observation, save a new receipt and check coverage and terms again. The [registry](../../registry/sources.json) links 12 of 41 source IDs to nine admitted municipal cases. Those links describe the work already implemented. Every case uses the public archive channel, which preserves the original input licences. The other 29 entries include candidate channels, operator inputs and the synthetic example. The registry's historical review dates give no assurance of current service availability.

## Helsinki inventory

**Which population counts belong under the service locations?** The [recipe](../../cases/helsinki-service-inventory/recipe.json) selects residents on 31 December 2025. The Service Map observations were collected in November 2026. Keep both dates visible when reporting locations per 10,000 residents.

| Input | What the [harvest receipt](../../cases/helsinki-service-inventory/evidence/harvest.json) records | Reproduction checks |
| --- | --- | --- |
| Helsinki Service Map v2 | 12,455 units in 125 pages, 34 district boundaries in one page and 1,113 service categories in 12 pages | Follow each collection from its first URL to the terminal response. Check row IDs, totals, bytes and digests. Use 12,423 geolocated units and report excluded records separately. [Assign points](../../cases/helsinki-service-inventory/district-audit.md) using strict polygon interiors in EPSG:4326. Use EPSG:3067 for metric derivatives. |
| Helsinki PxWeb table `alu_vaerak_004r.px` | Metadata, saved POST selection and JSON-stat2 response. The 35 cells cover Helsinki and its 34 basic districts. | Derive the request from the metadata. Check the whole request, including `Ikä=ALL`, `Vuosi=2025` and `Tiedot=lkm`. Check full area codes before joining on the three-digit district keys. Follow the returned positions and preserve the municipal residual. |

The [lock](../../cases/helsinki-service-inventory/snapshot.lock.json) pins the 762,389-byte ZIP and the exact bytes of its receipt for `20261110T112344Z-500b5c`. The receipt records separate SHA-256 values for all three population files. Before this review, a copy with a rehashed 2024 query and the original 2025 response passed source verification. The [reader](../../urban_mcp_case/sources.py) now rejects that combination before activation. The same selection checks apply to new live harvests. A live receipt still depends on the provenance of its workspace.

**Access and limits.** Both municipal sources use public HTTPS without an API key. The [Helsinki PxWeb guide](https://stat.hel.fi/Resources/Images/PxWebAPI_Help_Helsinki_en.pdf) lists 120,000 cells per request. The client limits each Service Map collection to 200 pages and each live response to 12,000,000 bytes. The live client sets a 30-second timeout and allows up to three attempts on I/O errors. These local limits establish neither a provider rate allowance nor a price. Check current terms, rate limits and any charges before scheduling a refresh.

**Credits.** Retain CC BY 4.0, acknowledge [City of Helsinki Service Map](https://servicemap.hel.fi) and identify the field selection and spatial processing. The [city terms](https://www.hel.fi/palvelukarttaws/restpages/index_en.html) cover data use. The case excludes photographs. Credit City of Helsinki, Urban Research and Statistics, and Statistics Finland for the counts. The historical receipt points to the API guide. The recipe also provides [Statistics Finland's terms](https://stat.fi/en/about-us/get-to-know-statistics-finland/legislation/terms-of-use). Check the specific table and API version for any new use. Verification compares the named sources, licence identifiers and credits, allowing the historical documentation link to remain intact.

**Replay.** Follow the [Docker instructions](../../cases/helsinki-service-inventory/README.md) in a fresh workspace. If the ZIP is already available, place the verified copy at `$URBAN_MCP_WORKDIR/snapshot.zip` before snapshot restoration. Prepare again after updating the reader. On failure, retain the failed receipt from a live attempt, preserve the previous workspace and use a verified archive for historical work. If the requested date or coverage is missing, leave that analysis pending.

## Other locked assets

Each recipe links the processing rules and credits to a particular comparison. The locks give the package URL, byte length, SHA-256 and receipt digest for each city. This review checked those records offline against [the case declarations and archived receipts](../../tests/test_admission.py). It reran the Helsinki service inventory only.

| Question and assets | Sources, rights and critical transformations |
| --- | --- |
| [Walking](../../cases/two-city-walking/recipe.json) in central Helsinki and Amsterdam · [archives](../../cases/two-city-walking/snapshot.lock.json) | Overpass responses, © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL 1.0. Keep the 2 km study disk, additional 2 km graph buffer and 1,200 m threshold. School and library mapping can be incomplete. |
| [Vegetation](../../cases/two-city-vegetation/recipe.json) in Helsinki and Amsterdam · [archives](../../cases/two-city-vegetation/snapshot.lock.json) | ESA WorldCover 2021 v200, CC BY 4.0. Preserve the recipe's Copernicus credit and categorical nearest-neighbour sampling at 10 m. Retain Helsinki credits and CBS Wijken en Buurten 2025 via PDOK (CC0). Keep water, missing cells and unknown populations distinct. |
| [SUMO](../../cases/two-city-sumo/recipe.json) in Bologna and Ingolstadt · [archives](../../cases/two-city-sumo/snapshot.lock.json) | The recipe pins publisher revisions `79d2e18` (EPL-2.0) and `e0a95de` (Apache-2.0) respectively. Preserve notices, dated demand, vehicle attributes, signal order, seed and experiment windows. Check native warnings before interpreting a replay. |
| [SWMM](../../cases/two-city-swmm/recipe.json) in Odense and Utrecht · [archives](../../cases/two-city-swmm/snapshot.lock.json) | Bellinge and Tuindorp models carry CC BY 4.0. Keep the original author and rain credits, model versions, transformations and [72 hourly inputs](../../cases/two-city-swmm/evidence/rain-binding-20261216.json) per city. Regional rain leaves local variation unresolved. |

For Odense, the DMI climateData request selects station 06120 and hourly `acc_precip` under CC BY 4.0. Its `limit=1000` sizes a query. For Utrecht, the recipe pins content from KNMI's `uurgeg_260_2011-2020.zip` (CC0, credit KNMI, no endorsement). Convert interval ends to starts and retain the 0.025 mm trace assumption and its uncertainty. The content digests and Urban MCP package digests describe different bytes. Preserve both. These historical replays establish no new calibration.

## Where a new project must stop and check

- **Soil.** [ISRIC](https://isric.org/explore/soilgrids) still describes a temporary REST pause. The [access guide](https://docs.isric.org/globaldata/soilgrids/SoilGrids_faqs_02.html) lists a five-call-per-minute REST policy. For a numerical subset, evaluate [WCS or WebDAV](https://docs.isric.org/globaldata/soilgrids/index.html). Pin the coverage or tiles behind the VRT, property, depth, statistic, units, scale, CRS, extent, uncertainty and CC BY 4.0 attribution. A rendered map cannot supply these values. Local infiltration parameters need separate evidence.
- **Building weather.** The [earlier review](contracts.md) recorded a 404 for `energyplus.net/weather`. Its present status remains unverified. [Climate.OneBuilding](https://climate.onebuilding.org/) lists both full-period and 2011–2025 TMYx files for Luxembourg Airport, station 065900. Choose a period explicitly, check redistribution terms, hash both ZIP and member, and inspect the [EPW header and intervals](https://energyplus.readthedocs.io/en/v26.2.0/guides/interface-developer/6-weather-data.html). A typical year cannot reproduce a dated storm.
- **Gridded weather.** [ERA5-Land](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land?tab=overview) offers hourly reanalysis under the listed CC BY terms. Plan for registration. [NASA POWER](https://power.larc.nasa.gov/docs/services/api/) supports public requests and documents rate-limit responses. Check product-specific terms, variables, location, units, accumulation period, time convention and missing values. A change of source requires a new comparison.

No live dataset was acquired for this review. For each candidate, confirm access, price, quota, version, rights and local suitability before use. Cache permitted bytes with a dated receipt or request an authorized local extract. Keep credentials and temporary download signatures outside Git. The [validator](../../tools/validate.py) flags common credential parameters in registered URLs and checks claimed implementations against admitted cases. It cannot determine access rights or detect every secret.

Run the offline checks from the repository root.

```sh
python tools/validate.py
python -m unittest discover -s tests -p test_admission.py
python -m unittest discover -s tests -p test_harvesting.py
```
