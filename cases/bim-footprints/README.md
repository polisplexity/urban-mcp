# Which parts of two storeys overlap in plan?

In the [Estonian model](ATTRIBUTION.md), ten slabs assigned to the 0 mm storey project onto **968.24 m²** after merging overlaps. The slab assigned to 3,350 mm covers **908.86 m²**. They share **887.50 m²**. An analyst can locate changes in the projected outline before integrating BIM geometry into a site plan.

© Esplan, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Derived geometry. These are horizontal projections of modelled slabs grouped by IFC containment. Several objects assigned to the same storey have different placed elevations. The results cannot establish ground contact, usable floor area, parcel coverage or a municipal footprint.

## Run the read-only case

From this directory, build once and run the native and protocol checks. Use the last line as a local MCP client command.

```sh
docker compose build bim
docker compose run --rm --no-deps -T bim native
docker compose run --rm --no-deps -T bim test
docker compose run --rm --no-deps -T bim serve
```

| Tool | Example arguments | Result |
| --- | --- | --- |
| `bim_slab_inventory` | `{}` | All 15 slab and storey GlobalIds, assigned levels, Z ranges, void counts and native versus gridded areas |
| `bim_slab_plan` | `{"global_id":"1t7cRInv0dTcqfhYXi1$mk"}` | One part and 22 inner rings in local integer millimetres. Close each ring implicitly |
| `bim_level_overlap` | `{"left_mm":0,"right_mm":3350}` | Intersection and both directional differences in m² for the selected groups |
| `bim_plan_dxf` | `{"global_id":"1t7cRInv0dTcqfhYXi1$mk"}` | R2010 drawing text with closed OUTLINE and VOID polylines, part indices and attribution |

For an authorized polygon of your own, supply **either** the GlobalId **or** local XY pairs in mm to `bim_plan_dxf`. This synthetic 5 × 4 m rectangle with a 1 m² hole returns 19 m².

```json
{"outer_mm":[[0,0],[5000,0],[5000,4000],[0,4000]],"holes_mm":[[[1000,1000],[1000,2000],[2000,2000],[2000,1000]]]}
```

Use distinct integer vertices in each ring, within ±100,000,000 mm. Supply 3–256 outer vertices, at most 24 holes and at most 512 vertices overall. Omit the closing repeat. Intersections or misplaced holes that invalidate the polygon are rejected. Save the returned `dxf` string as UTF-8. Confirm intended units and layer visibility in your CAD application. No untrusted IFC files, server paths, editor session or external service are exposed.

## Trace a slab through conversion

1. [Preparation and rights](ATTRIBUTION.md) describe the original asset and reduced IFC2X3 file. Both the original model and the extract yield the same GlobalIds, containment, placed Z ranges, reported areas and normalized plan rings for all 15 slabs. The operator must provide rights, project units, valid product geometry, opening relationships, placements and stable GlobalIds to extend the case. STEP numbers change on extraction.
2. The original [IfcOpenShell geometry API](https://docs.ifcopenshell.org/ifcopenshell-python/geometry_processing.html) 0.9.0.post1 applies the placements and openings. The project scale is 0.001 m per mm. With world coordinates enabled, the vertices returned by the engine are already in metres. For the selected GlobalId, the storey elevation is 3,350 mm and placed model Z is 17.30–17.65 m.
3. Translate XY by subtracting (538460, 6591580) m. The sample lacks a verified map conversion. Site reference angles alone do not establish a projected CRS or vertical datum. A surveyed tie, orientation and reference systems are needed before overlaying external data.
4. Project triangles to XY, ignore projected faces of at most 10⁻¹² m² and union the rest using Shapely 2.1.2. Snap the resulting boundary to 1 mm and simplify within 0.1 mm while preserving topology. Compare against IfcOpenShell's native footprint calculation. The selected slab has 908.88003 m² natively and 908.85977 m² on the grid. The largest absolute difference across 15 slabs is below 0.024 m² for this fixture.
5. Union the snapped plans by assigned storey. Compute intersections and differences in floating precision. A first attempt also snapped newly created intersections and the left partition differed from its total by about 0.011 m². Retaining full precision for the overlay restores area balance within the reported rounding.
6. [ezdxf](https://github.com/mozman/ezdxf) 1.4.3 exports the plan in millimetres. The `URBAN_MCP` extended data retain source credit, GlobalId, links, local origin and part index for the sample. Preserve the side information when transferring drawings. CAD software can strip extended data. The drawing discards solids, Z, materials and IFC relationships. An opening relationship need not yield a distinct inner ring. The subset has 91 void relationships and 90 projected holes.

## Reproduce and compare

The committed subset suffices for offline checks. To reproduce extraction, download the [original LFS asset](ATTRIBUTION.md) outside Git. The raw Git URL returns a 133-byte pointer. In a POSIX shell, after building the case, use an absolute path in `IFC` and the following command from the repository root. The extractor verifies the original hash before loading the model.

```sh
docker compose -f cases/bim-footprints/compose.yaml run --rm --no-deps -T \
  -v "$IFC:/tmp/source.ifc:ro" --entrypoint python bim \
  -m urban_mcp_bim.prepare /tmp/source.ifc | cmp - cases/bim-footprints/slabs.ifc
python -m unittest discover -s tests -p test_bim.py
```

[IfcMCP](https://docs.ifcopenshell.org/ifcmcp.html) already exposes IFC queries and edits. This case uses the original IfcOpenShell library to add a fixed comparison of native and snapped geometry, storey unions and attributed DXF readback. [FreeCAD](https://github.com/FreeCAD/FreeCAD) is a candidate for desktop review. [IDS](https://github.com/buildingSMART/IDS) addresses information requirements and [BCF](https://github.com/buildingSMART/BCF-XML) can exchange review issues. [Speckle](https://github.com/specklesystems/specklepy) offers exchange through a separate service. Only the local libraries were exercised here.

[Protocol evidence](evidence/stdio.json) covers all slabs, 30 ordered level pairs, DXF readback with independent ring area sums, expected errors and recovery. DXF dates and handles may change. Tests compare geometry, units, layers and identity rather than volatile file bytes. A second client checked the original IFC, all emitted slab drawings, all pairs and 80 synthetic polygons. No external CAD application, model agent, site survey or independent operator was tested.
