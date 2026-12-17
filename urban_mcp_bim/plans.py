"""Project the locked IFC geometry in its own frame. No map CRS is assumed."""
from functools import lru_cache
from hashlib import sha256
from io import StringIO
from pathlib import Path

DIGEST = "3a5587ff0c96ef67683162fec1b54f75b77c24635c84e6920d817b790c086eaf"
FILE = Path(__file__).resolve().parents[1] / "cases/bim-footprints/slabs.ifc"
ORIGIN = (538460, 6591580)
CREDIT = "© Esplan · CC BY 4.0 · modified IFC slab projection"
NOTICE = "Projected slab surfaces only. No verified CRS, parcel, ground contact or floor area."
SOURCE = "https://github.com/buildingsmart-community/Community-Sample-Test-Files/tree/9246c02f479e39f928ce11545f89c9b53023a932/IFC%202.3.0.1%20%28IFC%202x3%29/Esplanades"


def locked():
    raw = FILE.read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Check slab subset integrity")
    return raw.decode("ascii")


def rings(plan):
    import shapely as sh

    def points(ring):
        return [[round(x * 1000), round(y * 1000)] for x, y in ring.coords[:-1]]

    return [dict(outer_mm=points(poly.exterior), holes_mm=[points(r) for r in poly.interiors])
            for poly in sh.get_parts(plan)]


def project(model):
    import ifcopenshell.geom as geom
    from ifcopenshell.util import element, shape, unit
    import shapely as sh

    if model.schema != "IFC2X3" or unit.calculate_unit_scale(model) != 0.001:
        raise ValueError("Expected IFC2X3 millimetres")
    settings = geom.settings()
    settings.set("use-world-coords", True)
    records = {}
    for slab in sorted(model.by_type("IfcSlab"), key=lambda s: s.GlobalId):
        storey = element.get_container(slab)
        item = geom.create_shape(settings, slab)
        vertices = shape.get_vertices(item.geometry)
        faces = shape.get_faces(item.geometry)
        # IfcOpenShell already applied the millimetre-to-metre conversion.
        triangles = sh.polygons((vertices[:, :2] - ORIGIN)[faces])
        union = sh.union_all(triangles[sh.area(triangles) > 1e-12])
        plan = sh.normalize(sh.simplify(sh.set_precision(union, 0.001), 0.0001))
        if plan.is_empty or not plan.is_valid or plan.geom_type not in ("Polygon", "MultiPolygon"):
            raise ValueError("Invalid slab projection")
        if slab.GlobalId in records or not storey.is_a("IfcBuildingStorey"):
            raise ValueError("Review slab identity or containment")
        native = shape.get_footprint_area(item.geometry)
        info = dict(global_id=slab.GlobalId, storey_id=storey.GlobalId, storey_mm=int(storey.Elevation),
                    z_m=[round(float(fn()), 4) for fn in (vertices[:, 2].min, vertices[:, 2].max)],
                    void_relations=len(slab.HasOpenings), polygons=int(sh.get_num_geometries(plan)),
                    holes=sum(len(p.interiors) for p in sh.get_parts(plan)),
                    area_m2=round(plan.area, 5), native_m2=round(native, 5),
                    difference_m2=round(plan.area - native, 5))
        records[slab.GlobalId] = info, plan
    return records


@lru_cache(maxsize=1)
def reference():
    import ifcopenshell

    records = project(ifcopenshell.file.from_string(locked()))
    if len(records) != 15:
        raise ValueError("Expected 15 slabs")
    return records


def context():
    return dict(credit=CREDIT, source=SOURCE, schema="IFC2X3", length_scale_to_m=0.001,
                origin_m=list(ORIGIN), map_crs=None, limit=NOTICE)


def inventory():
    return dict(**context(), slabs=[r for r, _ in reference().values()])


def slab_plan(global_id):
    if global_id not in reference():
        raise ValueError("Choose a GlobalId from bim_slab_inventory")
    row, geometry = reference()[global_id]
    return dict(**context(), **row, parts=rings(geometry))


def level(storey_mm):
    import shapely as sh

    selected = [(k, plan) for k, (r, plan) in reference().items() if r["storey_mm"] == storey_mm]
    if not selected:
        raise ValueError("Unknown storey elevation")
    # Vertices are already on the mm grid. Do not snap new intersection points.
    merged = sh.union_all([sh.set_precision(p, 0) for _, p in selected])
    return dict(storey_mm=storey_mm, global_ids=[k for k, _ in selected],
                union_m2=round(merged.area, 5)), merged


def overlap(left_mm, right_mm):
    if left_mm == right_mm:
        raise ValueError("Choose different storeys")
    left, a = level(left_mm)
    right, b = level(right_mm)
    return dict(**context(), left=left, right=right, common_m2=round(a.intersection(b).area, 5),
                left_only_m2=round(a.difference(b).area, 5), right_only_m2=round(b.difference(a).area, 5),
                grid_m=0.001)


def custom(outer_mm, holes_mm):
    if not 3 <= len(outer_mm) <= 256 or len(holes_mm) > 24:
        raise ValueError("Check outer ring or hole count")
    all_rings = [outer_mm, *holes_mm]
    if sum(map(len, all_rings)) > 512:
        raise ValueError("Maximum 512 vertices")
    for ring in all_rings:
        if len(ring) < 3 or any(len(p) != 2 or any(type(v) is not int or abs(v) > 10**8 for v in p)
                                for p in ring):
            raise ValueError("Use bounded XY pairs in integer mm")
        if len({tuple(p) for p in ring}) != len(ring):
            raise ValueError("Use unique vertices without a closing repeat")
    from shapely import Polygon

    polygon = Polygon(outer_mm, holes_mm)
    if not polygon.is_valid or not polygon.area:
        raise ValueError("Check polygon crossings and hole placement")
    return dict(credit="Caller-supplied plan", map_crs=None, area_m2=round(polygon.area / 1e6, 7),
                parts=[dict(outer_mm=outer_mm, holes_mm=holes_mm)])


def drawing(global_id=None, outer_mm=None, holes_mm=None):
    if global_id is not None and (outer_mm is not None or holes_mm is not None):
        raise ValueError("Choose either a slab or your own rings")
    if global_id is None and outer_mm is None:
        raise ValueError("Provide a slab GlobalId or an outer ring")
    data = slab_plan(global_id) if global_id is not None else custom(outer_mm, holes_mm or [])
    import ezdxf

    doc = ezdxf.new("R2010", units=ezdxf.units.MM)
    doc.layers.add("OUTLINE", color=5)
    doc.layers.add("VOID", color=1)
    doc.appids.add("URBAN_MCP")
    tags = [(1000, data["credit"])]
    if global_id is not None:
        tags.extend([(1000, global_id), (1000, SOURCE), (1000, "https://creativecommons.org/licenses/by/4.0/"),
                     (1000, f"XY origin {ORIGIN} m in IFC model")])
    for index, part in enumerate(data["parts"]):
        for layer, ring in [("OUTLINE", part["outer_mm"]), *(("VOID", h) for h in part["holes_mm"])]:
            line = doc.modelspace().add_lwpolyline(ring, close=True, dxfattribs={"layer": layer})
            line.set_xdata("URBAN_MCP", [*tags, (1070, index)])
    target = StringIO()
    doc.write(target)
    return dict(credit=data["credit"], global_id=global_id, area_m2=data["area_m2"], units="mm",
                origin_m=data.get("origin_m"), dxf=target.getvalue(),
                loss="Local XY linework. No elevation, solid, map CRS, materials or IFC relationships.")
