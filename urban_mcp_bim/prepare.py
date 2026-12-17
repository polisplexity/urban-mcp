"""Offline extraction of the reviewed Esplan slab subset. No arbitrary server files."""
from hashlib import sha256
from pathlib import Path
import sys

RAW = "b97db10a2cb679a6543ccf4e34cfa8e77753f14e67f51b403e6cd9a819e3748f"


def extract(path):
    data = path.read_bytes()
    if sha256(data).hexdigest() != RAW:
        raise ValueError("Review changed Esplan source")
    import ifcopenshell as ifc

    source = ifc.file.from_string(data.decode("utf-8-sig"))
    out = ifc.file(schema="IFC2X3")
    # Synthetic provenance for the derivative. No original account or path metadata.
    header = out.header.file_name
    header.name = "slabs.ifc"
    header.time_stamp = "2026-12-17T00:00:00"
    header.author = ("Urban MCP",)
    header.organization = ("Urban MCP",)
    header.originating_system = "Urban MCP slab subset"
    header.authorization = "Derived from Esplan under CC BY 4.0"
    org = out.createIfcOrganization(None, "Urban MCP")
    person = out.createIfcPerson(None, "Extractor")
    who = out.createIfcPersonAndOrganization(person, org)
    app = out.createIfcApplication(org, "1", "Urban MCP extraction", "Subset")
    history = out.createIfcOwnerHistory(who, app, None, "ADDED", None, None, None, 1797465600)
    project, = source.by_type("IfcProject")
    root = out.createIfcProject(project.GlobalId, history, "Esplan slab subset", None, None, None, None,
                                [out.add(ctx) for ctx in project.RepresentationContexts],
                                out.add(project.UnitsInContext))
    spatial = {project.id(): root}
    slabs = sorted(source.by_type("IfcSlab"), key=lambda x: x.id())
    levels = {r.ContainedInStructure[0].RelatingStructure.id() for r in slabs}
    for kind in ("IfcSite", "IfcBuilding", "IfcBuildingStorey"):
        for obj in sorted(source.by_type(kind), key=lambda x: x.id()):
            if kind == "IfcBuildingStorey" and obj.id() not in levels:
                continue
            node = out.create_entity(kind, GlobalId=obj.GlobalId, OwnerHistory=history,
                                     ObjectPlacement=out.add(obj.ObjectPlacement),
                                     CompositionType=obj.CompositionType)
            if kind == "IfcBuildingStorey":
                node.Elevation = obj.Elevation
            spatial[obj.id()] = node
    for rel in sorted(source.by_type("IfcRelAggregates"), key=lambda x: x.id()):
        children = [spatial[x.id()] for x in rel.RelatedObjects if x.id() in spatial]
        if children:
            out.createIfcRelAggregates(rel.GlobalId, history, None, None,
                                       spatial[rel.RelatingObject.id()], children)
    products = {}
    for slab in slabs:
        obj = out.createIfcSlab(slab.GlobalId, history, None, None, None,
                                out.add(slab.ObjectPlacement), out.add(slab.Representation),
                                None, slab.PredefinedType)
        products[slab.id()] = obj
        for rel in sorted(slab.HasOpenings, key=lambda x: x.id()):
            op = rel.RelatedOpeningElement
            hole = out.createIfcOpeningElement(op.GlobalId, history, None, None, None,
                                               out.add(op.ObjectPlacement), out.add(op.Representation))
            out.createIfcRelVoidsElement(rel.GlobalId, history, None, None, obj, hole)
    for rel in sorted(source.by_type("IfcRelContainedInSpatialStructure"), key=lambda x: x.id()):
        members = [products[x.id()] for x in rel.RelatedElements if x.id() in products]
        if members:
            out.createIfcRelContainedInSpatialStructure(rel.GlobalId, history, None, None, members,
                                                       spatial[rel.RelatingStructure.id()])
    return out.to_string().encode("ascii")


if __name__ == "__main__":
    sys.stdout.buffer.write(extract(Path(sys.argv[1])))
