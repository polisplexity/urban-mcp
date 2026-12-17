# Does this building survive a change in level of detail?

Delft building **4167** has a 57.84 m² modelled roof at LoD 1.2 and 100.41 m² over four roof polygons at LoD 2.2. Its converted mesh volume falls from 781.42 to 726.62 m³. A municipal analyst choosing geometry for a roof inventory can inspect this sensitivity before handing a model to a viewer. All levels represent the same building. These figures do not establish construction changes, usable floor space or solar potential.

© 3DBAG by tudelft3d and 3DGI. [CC BY 4.0, source, coverage and changes](ATTRIBUTION.md). The sample includes three single-part buildings from the first page in central Delft with all three solid levels. It illustrates both usable conversions and failures. The four-digit keys are local aliases for the full identifiers in each response.

## Run locally

In this directory, build the pinned Linux container and check the native API and MCP. Use the last command as the stdio client command.

```sh
docker compose build models
docker compose run --rm --no-deps -T models native
docker compose run --rm --no-deps -T models test
docker compose run --rm --no-deps -T models serve
```

| Tool | Example arguments | Use |
| --- | --- | --- |
| `city_model_compare` | `{"building":"4167"}` | Compare all three levels against the publisher's volume fields and inspect failed meshes |
| `city_model_surfaces` | `{"building":"2194","lod":"2.2"}` | Measure source roof, wall and ground groups even where triangulation fails |
| `city_model_obj` | `{"building":"4163","lod":"2.2"}` | Return the complete attributed OBJ text of a screened mesh, without writing files |
| `city_mesh_check` | `{"vertices_mm":[[0,0,0],[1000,0,0],[0,2000,0],[0,0,3000]],"triangles":[[0,2,1],[0,1,3],[1,2,3],[2,0,3]]}` | Check a supplied triangle mesh. The synthetic tetrahedron encloses 1 m³ |

Supply 3–256 unique integer XYZ vertices in millimetres (absolute value ≤ 1,000,000,000) and 1–512 outward triangles with zero-based indices. Convert metre coordinates and one-based OBJ indices explicitly. The operator must confirm permission, projected coordinate system, shared vertical datum, units, orientation and the intended solid. No arbitrary paths, uploads, external services or database connections are exposed.

## What crosses the conversion boundary?

[CityJSON 2.0](https://www.cityjson.org/specs/2.0.0/) preserves the parent, part, semantic polygons, integer vertices and transform. The extract keeps the provider header and selected features. Recreate it from a retained copy of the exact API response using `python -m urban_mcp_city.prepare "$PAGE" > "$OUTPUT"` from the repository root in a binary-safe shell. Compare the resulting bytes with [the committed extract](delft.city.jsonl). Changed upstream bytes require review.

1. [cjio 0.10.1](https://github.com/cityjson/cjio) loads the header and one feature with `add_cityjsonfeature`. Its `filter_lod` selects a single representation, removes unused vertices and retains the part identifier. Its `export2obj(sloppy=True)` uses mapbox-earcut 2.0.0. The option selects the fast triangulator. The screen below is required even for apparently closed output.
2. Coordinates are transformed into EPSG:7415 metres using the provider offset and 0.001 scale. OBJ vertices are written to three decimals. Keep the metadata and source alongside the export. OBJ object names and comments alone cannot preserve the semantic hierarchy, attributes, surface classes or a machine-readable CRS.
3. Source groups use the magnitude of each simple ring's vector area. These nine single-shell solids have no interior rings. The measure can differ from triangulated area on non-planar faces. Wall totals include shared or unexposed walls.
4. Convert the OBJ to integer millimetres. Check indices, duplicate faces, vertex uniqueness, zero-area triangles, shared edge incidence, winding, edge connectivity and positive signed volume. Compute volume by summing signed tetrahedra and report it in m³ to six decimals. A failed mesh has a null volume and cannot be exported. This screen does not rule out self-intersections or certify manifold vertices. Tiny positive volumes can round to zero.

| Building | LoD 1.2 m³ | LoD 1.3 m³ | LoD 2.2 m³ |
| --- | ---: | ---: | ---: |
| 4167 | 781.424 | 762.543 | 726.622 |
| 4163 | 785.216 | blocked | blocked |
| 2194 | 1,093.685 | blocked | 1,021.600 |

Derived from © 3DBAG by tudelft3d and 3DGI. The six available volumes differ from the corresponding publisher values by at most 0.140 m³. Precision and triangulation matter. These residuals are observations for this sample, without a universal tolerance. The three blocked conversions each include a collinear triangle despite closed edge counts and empty publisher val3dity reports on the source. For example, 2194 at LoD 1.3 has a triangle with constant east 84,350.487 m and north 447,571.641 m. All three points differ only in elevation. The adapter preserves this failure and does not repair or substitute another level.

### Why pin a numerical kernel?

The first branch check failed at the expected blocked set even though a different runner passed. The native projection uses floating-point dot products before triangulation. Replaying identical input with different OpenBLAS kernels changed the triangulation of some faces with collinear vertices. SkylakeX rejected 2194 at 1.3 and 2.2 and 4163 at 1.3. Haswell rejected 2194 at 2.2, 4163 at 2.2 and 4167 at 1.3 and 2.2.

The Linux amd64 container fixes the OpenBLAS kernel to Katmai with one thread. The stdio test passes those numerical settings explicitly because the default SDK child environment omitted them in the first pinned test. The table above refers only to this recipe. Both client and server retain the geometry screen. Recheck hashes and all levels when changing the runtime. A different triangulation requires review even if the source coordinates do not change.

## Alternatives and evidence

- [CityJSON MCP](https://github.com/Yarroudh/cityjson-mcp) already documents `cityjson_filter_lod`, `cityjson_validate` and `cityjson_export`. This case reuses the same native cjio API in a restricted process and adds a per-level comparison with publisher values, semantic area totals and rejection of degenerate output. No general file session, model or database is needed.
- [citygml-tools](https://github.com/citygml4j/citygml-tools) and [citygml4j](https://github.com/citygml4j/citygml4j) suit CityGML interchange. [3DCityDB](https://github.com/3dcitydb/3dcitydb) supports persistent model management. Neither XML conversion nor a city database is required for three CityJSONFeatures. These alternatives were reviewed, not executed.
- The original loader and exporter were exercised before the protocol suite. The first probe assumed two return streams. Without materials this call returns one. [Recorded stdio checks](evidence/stdio.json) compare full outputs, preserve failures and test recovery. A separate client compared the extracts against the original response, surface groups against a triangle fan sum and the six usable meshes against trimesh 4.9.0. Its volume flag alone accepted even the three collapsed-face cases. Direct face-area checks identified all three.
- This is computational reproduction on one city sample. No survey comparison, calibration, agent assessment or independent third-city validation was performed.
