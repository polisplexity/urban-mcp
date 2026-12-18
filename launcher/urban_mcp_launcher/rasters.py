"""Bounded, single-file GeoTIFF imports and explicit same-CRS pixel windows."""
from functools import cache
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from . import datasets
from .layers import DatasetError, label, require
from .storage import directory, read_bytes

SAMPLES = 4194304
SIDE = 8192
OUTPUT_LIMIT = 48 * 1024 * 1024
BAND = dict(type="object", required=["role", "semantics"], additionalProperties=False,
            properties=dict(role=datasets.LABEL, semantics={"enum": ["categorical", "continuous"]}))
IMPORT = dict(type="object", required=[*datasets.REQUIRED, "bands"], additionalProperties=False,
              properties={**{k: datasets.PROPERTIES[k] for k in datasets.REQUIRED},
                          "filename": {"type": "string", "pattern": r"^[A-Za-z0-9][A-Za-z0-9_-]{0,95}\.tiff?$"},
                          "bands": dict(type="array", minItems=1, maxItems=8, items=BAND)})
SIZE = dict(type="integer", minimum=1, maximum=SIDE)
OFFSET = dict(type="integer", minimum=0, maximum=SIDE - 1)
CROP = dict(project_id=datasets.PROJECT, dataset_id=datasets.PROPERTIES["dataset_id"],
            band=dict(type="integer", minimum=1, maximum=8), col=OFFSET, row=OFFSET,
            width=SIZE, height=SIZE, method={"enum": ["none", "nearest", "bilinear"]})
TOOLS = [
    dict(name="import_raster",
         description="Import an authorized standalone GeoTIFF from inputs/staging (8 MiB maximum). "
                     "Declare role and semantics for every band in order. Inspect counts with list_project_layers.",
         annotations=dict(readOnlyHint=False, destructiveHint=False, openWorldHint=False), inputSchema=IMPORT),
    dict(name="crop_raster",
         description="Write a new single-band GeoTIFF from a one-based band and zero-based column and row. "
                     "Use method none for an aligned crop. For resizing supply out_width, out_height and "
                     "nearest or bilinear. Categorical resizing permits nearest only.",
         annotations=dict(readOnlyHint=False, destructiveHint=False, openWorldHint=False),
         inputSchema=dict(type="object", required=list(CROP), additionalProperties=False,
                          properties=dict(CROP, out_width=SIZE, out_height=SIZE))),
]


@cache
def available():
    try:
        import rasterio.warp
        import rasterio.io
    except (ImportError, OSError):
        return False
    return True


def grid(src):
    from pyproj import CRS

    require(1 <= src.count <= 8 and max(src.width, src.height) <= SIDE
            and src.width * src.height * src.count <= SAMPLES
            and all(h * w * src.count <= SAMPLES for h, w in src.block_shapes),
            "Use at most 8 bands, 8192 pixels per side and 4194304 total samples per file and block.")
    require(all(t in ("uint8", "uint16", "uint32", "int16", "int32", "float32", "float64")
                for t in src.dtypes), "Use supported real numeric raster types.")
    require(all(v == 1 for v in src.scales) and all(v == 0 for v in src.offsets),
            "Apply scale and offset before import.")
    tr = src.transform
    require(tr.a > 0 and tr.e < 0 and tr.b == tr.d == 0 and all(math.isfinite(v) for v in src.bounds),
            "Supply a finite north-up affine grid without rotation or shear.")
    code = src.crs.to_epsg(confidence_threshold=100) if src.crs else None
    require(code, "Supply an embedded EPSG CRS.")
    system = CRS.from_epsg(code)
    axes = system.axis_info
    require((system.is_geographic or system.is_projected) and len(axes) == 2
            and axes[0].unit_name == axes[1].unit_name, "Use a 2D CRS with consistent axis units.")
    return dict(width=src.width, height=src.height, pixel_count=src.width * src.height,
                crs=f"EPSG:{code}", resolution=list(src.res), resolution_unit=axes[0].unit_name,
                bounds=list(src.bounds), transform=list(tr)[:6])


def pixels(src, index):
    import numpy as np

    values = src.read(index)
    masked = src.read_masks(index) == 0
    nodata = src.nodatavals[index - 1]
    missing = ~np.isfinite(values)
    if nodata is not None:
        missing |= values == nodata
    return values, masked, missing


def describe(src, declarations):
    import numpy as np

    result = grid(src)
    require(isinstance(declarations, list) and len(declarations) == src.count,
            "Declare one role and one semantic type for every band, in file order.")
    bands = []
    for index, declaration in enumerate(declarations, 1):
        require(isinstance(declaration, dict) and set(declaration) == {"role", "semantics"}
                and declaration["semantics"] in ("categorical", "continuous"), "Check band declarations.")
        role = label(declaration["role"])
        values, masked, missing = pixels(src, index)
        valid = values[~(masked | missing)]
        nodata = src.nodatavals[index - 1]
        if nodata is not None and not math.isfinite(nodata):
            nodata = str(nodata)
        info = dict(index=index, role=role, semantics=declaration["semantics"], dtype=src.dtypes[index - 1],
                    nodata=nodata, mask_flags=[flag.name for flag in src.mask_flag_enums[index - 1]],
                    masked_pixels=int(masked.sum()), nodata_or_nonfinite_pixels=int(missing.sum()),
                    missing_pixels=values.size - valid.size, valid_pixels=valid.size,
                    valid_zero_pixels=int(np.count_nonzero(valid == 0)))
        if declaration["semantics"] == "categorical":
            require(values.dtype.kind in "iu", "Use integer class IDs for categorical bands.")
            codes, counts = np.unique(valid, return_counts=True)
            require(len(codes) <= 256, "Use at most 256 distinct valid class IDs per categorical band.")
            info["class_counts"] = {str(k): int(v) for k, v in zip(codes, counts)}
        bands.append(info)
    return dict(result, bands=bands)


def inspect(path, data, args):
    from rasterio.io import MemoryFile

    require(data[:4] in (b"II*\x00", b"MM\x00*"), "Supply a standalone classic GeoTIFF.")
    with MemoryFile(data) as file, file.open(driver="GTiff") as src:
        report = describe(src, args["bands"])
    return dict(schema_version=1, project_id=args["project_id"], dataset_id=args["dataset_id"],
                layer=args["dataset_id"], format=path.suffix[1:], source_id=args["source_id"],
                license=args["license"], sha256=sha256(data).hexdigest(), size_bytes=len(data), **report), None


def crop_grid(args, item):
    resized = args.get("method") in ("nearest", "bilinear")
    require(args.keys() == (CROP.keys() | ({"out_width", "out_height"} if resized else set()))
            and (resized or args["method"] == "none"), "Specify none or a method and both output dimensions.")
    keys = ["col", "row", "width", "height", "band"] + (["out_width", "out_height"] if resized else [])
    require(all(type(args[k]) is int for k in keys), "Use integer dimensions, offsets and band index.")
    require(1 <= args["band"] <= len(item["bands"]), "Check the one-based band index.")
    band = item["bands"][args["band"] - 1]
    require(band["semantics"] == "continuous" or args["method"] != "bilinear",
            "Categorical IDs cannot be interpolated. Use nearest for resizing.")
    for offset, size in (("col", "width"), ("row", "height")):
        require(args[offset] >= 0 and args[size] > 0 and args[offset] + args[size] <= item[size],
                "Use an aligned window entirely within the raster.")
    width, height = args.get("out_width", args["width"]), args.get("out_height", args["height"])
    require(1 <= min(width, height) and max(width, height) <= SIDE and width * height <= SAMPLES,
            "Reduce output dimensions.")
    return band, width, height


def extract(src, args, width, height):
    import numpy as np
    from rasterio import Affine
    from rasterio.warp import Resampling, reproject
    from rasterio.windows import Window

    window = Window(args["col"], args["row"], args["width"], args["height"])
    transform = src.window_transform(window)
    values, masked, missing = pixels(src, args["band"])
    selection = window.toslices()
    crop = values[selection]
    valid = ~(masked[selection] | missing[selection])
    if args["method"] == "none":
        return crop, valid, transform, src.nodatavals[args["band"] - 1]

    # Restrict the kernel to the crop and exclude the union of mask and NoData.
    target = transform * Affine.scale(window.width / width, window.height / height)
    work = np.where(valid, crop.astype("float64"), np.nan)
    result = np.empty((height, width), dtype="float64")
    reproject(work, result, src_transform=transform, dst_transform=target, src_crs=src.crs,
              dst_crs=src.crs, src_nodata=np.nan, dst_nodata=np.nan, resampling=Resampling[args["method"]])
    valid = np.isfinite(result)
    if args["method"] == "nearest":
        # Float64 represents all supported integer class codes exactly.
        return np.where(valid, result, 0).astype(crop.dtype), valid, target, None
    return result, valid, target, np.nan


def encode(data, args, band, width, height):
    import numpy as np
    from rasterio.io import MemoryFile

    with MemoryFile(data) as file, file.open(driver="GTiff") as src:
        grid(src)
        values, valid, transform, nodata = extract(src, args, width, height)
        crs = src.crs
    with MemoryFile() as output:
        with output.open(driver="GTiff", width=width, height=height, count=1, dtype=values.dtype,
                         transform=transform, crs=crs, nodata=nodata, compress="deflate") as dst:
            dst.write(values, 1)
            dst.write_mask(valid)
        encoded = output.read()
    require(len(encoded) <= OUTPUT_LIMIT, "Crop exceeds the output size limit.")
    with MemoryFile(encoded) as file, file.open(driver="GTiff") as result:
        check, masked, missing = pixels(result, 1)
        require(result.crs == crs and result.transform == transform and np.array_equal(valid, ~(masked | missing))
                and np.array_equal(check[valid], values[valid]), "GeoTIFF read-back mismatch.")
        report = describe(result, [dict(role=band["role"], semantics=band["semantics"])])
    return encoded, report


def crop(path, args, *, preview=False):
    import rasterio

    item, data, manifest_hash = datasets.load_snapshot(path, args.get("dataset_id"))
    require(item["format"] in ("tif", "tiff"), "Select a raster dataset.")
    band, width, height = crop_grid(args, item)
    encoded, report = encode(data, args, band, width, height)
    if preview:
        return dict(grid=report)
    root = directory(path / "prepared") / "rasters"
    root.mkdir(mode=0o700, exist_ok=True)
    key = uuid4().hex
    target = directory(root) / key
    receipt = dict(schema_version=1, request=args, source_sha256=item["sha256"], manifest_sha256=manifest_hash,
                   source_id=item["source_id"], license=item["license"], result=report,
                   rasterio_version=rasterio.__version__, gdal_version=rasterio.__gdal_version__,
                   output=f"prepared/rasters/{key}/crop.tif", output_sha256=sha256(encoded).hexdigest())
    with tempfile.TemporaryDirectory(dir=root, prefix=".crop-") as temp:
        staged = Path(temp) / "result"
        staged.mkdir(mode=0o700)
        (staged / "crop.tif").write_bytes(encoded)
        (staged / "receipt.json").write_bytes(json.dumps(receipt, sort_keys=True, allow_nan=False).encode())
        require(not os.path.lexists(target), "Crop ID collision.")
        staged.rename(target)
    return {"receipt": receipt}


def call(path, name, args, *, preview=False):
    import rasterio
    from rasterio.errors import RasterioError

    try:
        with rasterio.Env(GDAL_PAM_ENABLED="NO", GDAL_TIFF_INTERNAL_MASK=True,
                          GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", PROJ_NETWORK="OFF"):
            if name == "import_raster":
                return {"layer": datasets.save(directory(path / "inputs"), args, schema=IMPORT, inspector=inspect)}
            require(name == "crop_raster", "Unknown raster tool.")
            return crop(path, args, preview=preview)
    except RasterioError:
        raise DatasetError("Check the GeoTIFF, embedded grid and local raster libraries.") from None
