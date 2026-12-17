# Where does the cloud support a height estimate?

In a 20 × 20 m Zürich sample, 1,589 of 2,465 building returns have a unique ground neighbour within 3 m. The 95th percentile of their height differences is **18.79 m**. The other 876 lack support at this radius. A municipal analyst can locate gaps and see how a wider search changes the points being summarized.

Source: swissSURFACE3D 2018, © swisstopo. See [rights, exact asset, coordinates and extraction](ATTRIBUTION.md). The sample was selected for a mix of ground and building points. It cannot estimate neighbourhood coverage, individual building height, floors, compliance or change over time.

## Run the read-only tools

From this directory, build once, then run the offline checks. The last command starts a server for an MCP stdio client.

```sh
docker compose build lidar
docker compose run --rm --no-deps -T lidar native
docker compose run --rm --no-deps -T lidar test
docker compose run --rm --no-deps -T lidar serve
```

| Tool | Example arguments | Result |
| --- | --- | --- |
| `lidar_height_summary` | `{"radius_m":3}` | Signed range, nearest-rank P95, support, missing and negative counts |
| `lidar_height_grid` | `{"radius_m":1}` | Same measures by 5 m cell, starting at the southwest corner |
| `lidar_height_strip` | `{"north_m":0,"offset":0}` | Building profile in [0,1) m north. Follow next_offset through all pages of up to 100 points |
| `lidar_sample_heights` | `{"points":[[0,0,100,2],[300,0,400,6],[301,0,400,6]]}` | Synthetic example at the default 3 m. One height of 300 cm and one unsupported return |

For supplied points, send 1–500 authorized [east, north, elevation, classification] rows with integer centimetres in a common projected frame (absolute values at most one billion). Use a local origin if needed. Only class 2 ground and class 6 building are accepted. The caller must confirm data rights, acquisition date, return flags, class semantics, units, shared vertical datum and adequate ground coverage including the search buffer. Remove withheld or unreliable points before submitting. Coordinates alone cannot verify these conditions. No caller paths, URLs or executable pipelines are accepted.

## Method and checks

Find the closest ground return by squared horizontal distance within an inclusive integer radius of 1–5 m. Subtract its elevation from the building return. The search crosses grid boundaries and includes a 5 m ground buffer. Exclude equidistant nearest neighbours and out-of-range points. Keep signed values, including one −3 cm result. P95 is the value at one-based rank ceil(0.95 × matched count), or null with no matches. Points carry equal weight regardless of scan density. Ground obstruction, slopes, classification errors and tiny samples can bias the estimate.

| Radius in m | Matched | Outside | P95 in m |
| ---: | ---: | ---: | ---: |
| 1 | 1,093 | 1,372 | 18.25 |
| 2 | 1,355 | 1,110 | 18.51 |
| 3 | 1,589 | 876 | 18.79 |
| 4 | 1,809 | 656 | 18.94 |
| 5 | 1,970 | 495 | 18.94 |

Derived from © swisstopo. No ties within 5 m. For example, at local (4, 1029) cm the building elevation is 42,437 cm. The nearest ground point at (−1, 1016) cm is in the west buffer at 41,257 cm. The difference is 1,180 cm.

From the repository root, use the original [PDAL nearest-ground filter](https://pdal.io/en/stable/stages/filters.hag_nn.html) with count 1. This pipe compares all supported points at all five radii against PDAL 2.10.2. The CSV uses cm on all three axes. PDAL calculates unrestricted nearest heights. The adapter adds distance limits, explicit ties, summaries, cells and pages. The offline runtime uses exact integer arithmetic and spatial buckets. PDAL runs separately as a numerical reference.

```sh
docker run --rm --network none --read-only --mount "type=bind,src=$PWD/cases/lidar-heights,dst=/sample,readonly" --entrypoint pdal pdal/pdal@sha256:5f3422384a131d519a58f22ffb301db6c442388277f25bd5bdc92b4efc500a1b pipeline /sample/pdal.json | python -m urban_mcp_lidar.verify
python -m unittest discover -s tests -p test_lidar.py
```

Optional re-extraction in an isolated Python environment with laspy 2.6.1 and NumPy 2.2.6, using the [original ZIP](ATTRIBUTION.md) outside the checkout. Use a binary-safe shell for redirection.

```sh
python -m urban_mcp_lidar.prepare "$ZIP" > "$TMPDIR/points.csv"
cmp cases/lidar-heights/points.csv "$TMPDIR/points.csv"
```

## Alternatives and evidence

- [PDAL](https://github.com/PDAL/PDAL) reads LAS directly and supports configurable filter pipelines. Its [Python binding](https://github.com/PDAL/python) is a candidate for larger incoming clouds with the native library installed. This fixed case exposes neither arbitrary stages nor filesystem access.
- [Open3D](https://github.com/isl-org/Open3D) offers spatial queries but requires a separate LAS class and datum contract. [CloudCompare](https://github.com/CloudCompare/CloudCompare) suits visual inspection and cloud distances. A generic 3D distance would change the vertical question. [Potree](https://github.com/potree/potree) supports browser inspection of larger clouds.
- The documented [geospatial MCP](https://github.com/ystoneman/geospatial-mcp) terrain tools do not establish a classified LAS height or support rule for this case. No external server or agent was invoked.
- [Recorded stdio checks](evidence/stdio.json) cover all tools, pages, expected errors and subsequent recovery. A separate client used laspy and SciPy 1.15.3 cKDTree on the original LAS to compare all 12,325 point results and 80 cell summaries. This is computational agreement on one historical crop. Calibration, current conditions, host workflows and independent third-city review remain open.
