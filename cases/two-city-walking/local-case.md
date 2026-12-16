# Check a local walking package

Use this check before preparing a new school-to-library study. It verifies a local package against its own file list and hashes. Keep the [November recipe](recipe.json) and [snapshot lock](snapshot.lock.json) unchanged. Both historical manifests refer to the exact bytes of the shared recipe, so even adding a city to that file invalidates both identities.

## Try the synthetic example

The [synthetic grid](fixtures/synthetic-grid/) contains five invented nodes, ten directed edges, three school points and one library point. Each edge has an artificial length of 445 m. Coordinates, names, timestamps and identifiers are test values. The project supplies these files under its [MIT license](../../LICENSE). No municipality or external data provider supplied observations for this example.

From the repository root, use the local walking image with the current package mounted read-only. This command uses an existing image and needs no network, provider account or download.

```sh
docker run --rm --pull=never --network=none --read-only --cap-drop=ALL \
  --security-opt=no-new-privileges --tmpfs /tmp:rw,noexec,nosuid,size=128m \
  --mount "type=bind,source=$PWD/urban_mcp_walking,target=/opt/urban-mcp/urban_mcp_walking,readonly" \
  --mount "type=bind,source=$PWD/cases/two-city-walking/fixtures/synthetic-grid,target=/data/local-case,readonly" \
  urban-mcp-walking:dev verify-local --city synthetic-grid
```

With the walking dependencies already installed outside Docker, the equivalent command is `python -B -m urban_mcp_walking verify-local --city synthetic-grid` with `URBAN_MCP_DATA` set to a workspace containing a real `local-case/` directory. The directory must contain the five files directly. The command does not search other directories.

The receipt identifies the city, case, kind, recipe and manifest hashes, both file sizes and hashes, and the scope of verification. A successful example has `kind="synthetic"`, `integrity_verified=true` and `product_qualified=false`. Historical commands keep their original city restrictions.

## Check whether the inputs can be used

Keep the same mounts, image and offline settings. Replace `verify-local --city synthetic-grid` with `preflight-local --city synthetic-grid`. The preflight repeats the identity check before opening the graph and features. The CLI prints a JSON receipt and exits with 0 for a pass or 1 for blocked inputs. Incorrect command syntax exits with 2.

For an MCP client, use the following stdio command from the repository root. Replace shell variables with absolute paths when configuring a client that launches Docker directly.

```sh
docker run -i --rm --pull=never --network=none --read-only --cap-drop=ALL \
  --security-opt=no-new-privileges --cpus=2 --memory=3g --pids-limit=128 \
  --tmpfs /tmp:rw,noexec,nosuid,size=128m \
  --mount "type=bind,source=$PWD/urban_mcp_walking,target=/opt/urban-mcp/urban_mcp_walking,readonly" \
  --mount "type=bind,source=$PWD/cases/two-city-walking/fixtures/synthetic-grid,target=/data/local-case,readonly" \
  urban-mcp-walking:dev serve-local
```

Call `walking_local_preflight` with `{"city":"synthetic-grid"}`. The separate server exposes only this read-only tool. It accepts no source URL or file path. With the local Python environment the command is `python -B -m urban_mcp_walking serve-local`. The regular two-city server and its acquisition tools are separate.

Read `input_checks_passed` on every response. A successful MCP call can return a blocked study. Read each `blockers[].action` and check the source records before preparing another version. A package can pass its hashes and fail the study checks. For instance, marking the only library private in a separately locked test copy gives `no_destinations`. Review rejected access tags and connectors. Preserve the source access rules.

The unchanged example has three accepted schools, one accepted library and three connected schools. The library's access is unknown. Its inclusion follows the experimental rule that excludes `no` and `private`. Other access tags do not establish public availability. A synthetic receipt has no real observation period. Its artificial edges are defined in metres by the fixture.

| Check | What to inspect |
| --- | --- |
| Identity | Exact package key, hashes, declared files, attribution and license consistency. Check the trusted lock separately. |
| Place and time | Centre, country and geographic ID, local projected EPSG code with metre axes, centre in the CRS area of use, time zone and observation window. |
| Walking assumptions | Positive metres for radii, threshold and connector limit. The buffer must cover the threshold plus the maximum connector. Assumed speed must be positive and at most 10 km/h. |
| Graph and features | Actual node, directed edge and feature counts, positive edge lengths, coordinates, graph overlap with the buffer, distinct feature keys and service categories. |
| Connectors | Core school objects, excluded library access, rejected snaps, invalid geometry and out-of-buffer points. Review unknown access even when the check passes. |
| Connectivity | At least one accepted school must be able to reach an accepted library following directed links. A graph search checks connectivity only. No distances, threshold coverage or route files are produced. |

## Supply another municipality

1. Use a new private workspace with an empty `local-case/` directory. Keep the source records, rights review, original data, preparation steps and rejected inputs separately. Mount only the reviewed package. Never pass a path in the city key.
2. Choose a distinct key such as `example-district`. Use up to 48 lowercase ASCII letters, digits and single internal hyphens, starting with a letter. Helsinki and Amsterdam are reserved. Set the case ID to `local-` followed by the key. Set the kind to `municipal_candidate` for a real study. Reserve `synthetic-*` keys and the kind `synthetic` for invented examples.
3. Write a new [recipe](fixtures/synthetic-grid/recipe.json) with the exact field names shown. Include only the selected city in `cities`. Supply actual municipality identifiers, centre in WGS84 longitude and latitude, a local metric analysis CRS, study radius, network buffer, distance assumptions, limitations and rights. Use independently sourced inputs for that municipality. Renaming the example would not supply them.
4. Place the prepared `network.graphml` and `features.geojson` directly in the directory. The target format is a directed WGS84 walking graph readable by OSMnx with integer node IDs, longitude and latitude in `x` and `y`, a matching graph `city`, a `snapshot_model` description and edge lengths in metres. The feature collection uses WGS84 coordinates, stable `element` and `id`, `amenity` values of `school` or `library`, and optional names and access tags. Preserve missing access as unknown.
5. Write a separate [manifest](fixtures/synthetic-grid/manifest.json) with the case ID, city key, kind, retrieval timestamp, counts, attribution and license, the exact SHA-256 of the recipe and the byte count and SHA-256 of each prepared file. For a municipal candidate also include the two study declarations described below. The two filenames are fixed. This compact format expects consistent rights information across the recipe and manifest. Keep distinct original license and acquisition records. If the rights cannot be represented faithfully, stop before using the package.
6. After reviewing the inputs, record the identities and exact recipe and manifest SHA-256 values in [case.lock.json](fixtures/synthetic-grid/case.lock.json). Use lowercase hexadecimal SHA-256 of the original bytes, including line endings. Preserve a trusted copy of the lock separately. Treat any refresh as a different version.
7. Mount the new directory at `/data/local-case` and repeat the command with the chosen key. If verification fails, inspect the source of the mismatch. Restore the intended files or prepare a separately reviewed version. Never update the lock merely to accept unexpected changes.

The verifier accepts regular files at fixed paths and rejects symbolic links, duplicate metadata keys, undeclared file entries and inconsistent identities. Each metadata file is limited to 1 MiB. The verifier only reads the defined files. Keep any additional material outside this mount.

### Municipal declarations

Supply `edge_length_unit` with value `"m"` after confirming the source units and any documented conversion. Supply `observation_period` as an object with `start` and `end` using ISO 8601 timestamps with explicit time zones, as for `retrieved_at`. Cover the actual observation dates of both inputs. Start and end may be equal for an instantaneous observation. Both must be at or before retrieval. Preserve the source-specific dates separately. If observation dates or units are unknown, keep the study blocked pending source review. The earlier five-file identity check remains available without these declarations.

Use a local EPSG code such as the one appropriate to the study zone. Keep PROJ networking off and use a local projection database. Supply a self-contained GeoJSON FeatureCollection of points, polygons or multipolygons with WGS84 coordinates. Use text for `element` and text or integers for `id`, with no slashes. The pair identifies each object. Review missing and invalid geometries separately. The same representative-point and nearest-node methods are used for the reference cities and the local check. Neither verifies an entrance.

## Running a checked study

Use the [offline study walkthrough and agent guide](local-study.md) to run a baseline, close a link, compare the scenarios and inspect the evidence. Creating outputs requires the separate study commands or `serve-study`. The `serve-local` command remains read-only.

## Boundaries of the check

The supplied lock establishes internal consistency. Someone replacing both the package and its lock could create a different consistent package. Use only locally approved files. Review provenance independently. Preflight checks declarations and geometric plausibility. It cannot verify original measurement units, legal rights, full service coverage, network completeness, public access, field accuracy or calibration. It does not run a municipal analysis or add a case to the qualification register. The [independent reproduction policy](../../docs/product-qualification.md) applies separately.
