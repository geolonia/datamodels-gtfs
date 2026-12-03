"""shapes.txt → Shape (models/transit/Shape in geolonia/datamodels).

One entity per shape_id: the points, in shape_pt_sequence order, become the LineString ``location``, and
their shape_dist_traveled values, in the same order, ``shapePtDistTraveled`` (notes.yaml: the
shape_pt_sequence values themselves are not kept, only their order).

The points of a shape may be anywhere in the file, so all points are kept in memory until the file is
read: memory grows with the number of points (a few hundred thousand in a large bus feed). Entities are
written in the order their shape_id first appears.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from ..ngsi import ordered
from ..problems import Problem
from .context import Context

TYPE = "Shape"
FILE = "shapes.txt"

KINDS = {"shapeId": "Property", "location": "GeoProperty", "shapePtDistTraveled": "JsonProperty"}


@dataclass(slots=True)
class _Point:
    sequence: int
    line: int
    lon: float
    lat: float
    distance: float | None
    distance_written: bool  # the cell was not empty (an invalid value was reported on its row)


def convert(ctx: Context) -> Iterator[dict]:
    if not ctx.feed.has(FILE):  # optional; a trip that names a shape reports the missing file
        return
    shapes: dict[str, list[_Point]] = {}
    first_line: dict[str, int] = {}
    seen: dict[tuple[str, int], int] = {}
    for row in ctx.feed.rows(FILE, ctx.problems):
        ctx.require(row, "shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence")
        shape_id = row.get("shape_id")
        lat = ctx.number(row, "shape_pt_lat", -90, 90)
        lon = ctx.number(row, "shape_pt_lon", -180, 180)
        sequence = ctx.integer(row, "shape_pt_sequence", minimum=0)
        if shape_id is None:
            continue
        first_line.setdefault(shape_id, row.line)
        points = shapes.setdefault(shape_id, [])
        if lat is None or lon is None or sequence is None:
            continue  # reported above; the point is left out
        if not ctx.unique(seen, (shape_id, sequence), row, "shape_id and shape_pt_sequence"):
            continue
        distance = ctx.number(row, "shape_dist_traveled", 0, float("inf"))
        points.append(_Point(sequence, row.line, lon, lat, distance, row.get("shape_dist_traveled") is not None))
    del seen
    for shape_id, points in shapes.items():
        yield _entity(ctx, shape_id, sorted(points, key=lambda p: p.sequence), first_line[shape_id])


def _entity(ctx: Context, shape_id: str, points: list[_Point], line: int) -> dict:
    # The id is urn:ngsi-ld:Shape:<feedKey>:<shape_id> (notes.yaml).
    entity: dict = {"id": ctx.id(TYPE, shape_id), "type": TYPE, "shapeId": shape_id}
    if len(points) < 2:
        ctx.problems.add(Problem(
            "too-few-points", f"shape {shape_id!r} has {len(points)} usable point(s); a line needs at least 2, "
            "so location is left out",
            f"形状 {shape_id!r} の使える点は {len(points)} 個です。線には 2 点以上が必要なため、location は書きません",
            file=FILE, line=line, column="shape_id"))
    else:
        entity["location"] = {"type": "LineString", "coordinates": [[p.lon, p.lat] for p in points]}
    distances = _distances(ctx, shape_id, points, line)
    if distances is not None:
        entity["shapePtDistTraveled"] = {"json": distances}
    return ordered(entity, KINDS)


def _distances(ctx: Context, shape_id: str, points: list[_Point], line: int) -> list[float | int] | None:
    """shape_dist_traveled of every point, or None (with a problem when only some are usable)."""
    if len(points) < 2 or not any(p.distance_written for p in points):
        return None
    if any(p.distance is None for p in points):
        # An invalid value was already reported on its row; an empty one is reported here.
        missing = next((p for p in points if not p.distance_written), None)
        if missing is not None:
            ctx.problems.add(Problem(
                "distance-incomplete", f"shape {shape_id!r} has shape_dist_traveled on some points only, so "
                "shapePtDistTraveled is left out",
                f"形状 {shape_id!r} の shape_dist_traveled は一部の点にしかないため、shapePtDistTraveled は書きません",
                file=FILE, line=missing.line, column="shape_dist_traveled", level="warning"))
        return None
    for before, after in zip(points, points[1:], strict=False):
        # The distance increases along the points; a repeated point may repeat its distance.
        same_point = (after.lon, after.lat) == (before.lon, before.lat)
        if after.distance < before.distance or (after.distance == before.distance and not same_point):
            ctx.problems.add(Problem(
                "out-of-range", f"shape_dist_traveled is not more than at the previous point on line "
                f"{before.line}; it increases along a shape, so shapePtDistTraveled is left out",
                f"shape_dist_traveled が {before.line} 行目の前の点より大きくありません。形状に沿って増えるため、"
                "shapePtDistTraveled は書きません", file=FILE, line=after.line, column="shape_dist_traveled"))
            return None
    return [int(p.distance) if p.distance.is_integer() else p.distance for p in points]
