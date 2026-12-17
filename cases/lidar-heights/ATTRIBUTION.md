# Swiss LiDAR extract

© swisstopo. Source: Federal Office of Topography swisstopo.

The [swissSURFACE3D classified cloud](https://www.swisstopo.admin.ch/en/height-model-swisssurface3d) is available for reuse and redistribution with mandatory source acknowledgement under the [swisstopo open geodata terms](https://www.swisstopo.admin.ch/en/terms-of-use-free-geodata-and-geoservices). Keep the credit with the extract, derived results and visualizations. The repository code license does not replace the geodata terms.

- [STAC item](https://data.geo.admin.ch/api/stac/v0.9/collections/ch.swisstopo.swisssurface3d/items/swisssurface3d_2018_2683-1247), Zürich, nominal 2018 vintage. The item timestamp is not an individual flight date.
- [Original ZIP](https://data.geo.admin.ch/ch.swisstopo.swisssurface3d/swisssurface3d_2018_2683-1247/swisssurface3d_2018_2683-1247_2056_5728.las.zip), retrieved 17 December 2026, 160,644,916 bytes. SHA-256 `70058da637d95e9a2212ed61a8da5eb82e75b7396990c5287c4a514e26869e68` matches the STAC multihash. The archive and original LAS stay outside Git.
- Derived [CSV](points.csv), SHA-256 `b28fa947a475882d80529b74c990bd9365d9053b5352861030a043d40dfd0521` with LF endings. LAS 1.2 point format 1. Class 2 ground and class 6 building in the older classification. Do not apply the newer roof-only interpretation. Coordinates in integer centimetres relative to LV95 (EPSG:2056) E 2,683,520 m, N 1,247,760 m and LN02 (EPSG:5728) height 0 m.
- The [extractor](../../urban_mcp_lidar/prepare.py) keeps source order and excludes withheld returns. Building extent is [0, 20) m on both axes. Ground extent is [−5, 25) m on both axes. No reprojection, thinning, vertical transformation or inferred classification.
