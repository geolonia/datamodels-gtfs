"""Shape: the points of each shape_id as one LineString."""

from __future__ import annotations

from datamodels_gtfs.feed import Feed
from datamodels_gtfs.problems import Problems
from datamodels_gtfs.static import convert
from datamodels_gtfs.validate import errors

from .conftest import FIXTURES

KEY = "8000020131016-kazaguruma"
HEADER = "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence,shape_dist_traveled\n"


def run(path, feed_key=KEY, normalized=False):
    problems = Problems()
    with Feed(path) as feed:
        entities = list(convert(feed, feed_key, ["Shape"], normalized, problems))
    return entities, problems


def found(problems):
    return [(p.code, p.line, p.column, p.level) for p in problems]


def test_shape(make_feed, schemas):
    # The catalog's example, with the rows out of order and another shape in between.
    path = make_feed({"shapes.txt": HEADER +
                      "2_1,35.69608,139.75224,1,0\n"
                      "2_1,35.69665,139.74936,30,421.5\n"
                      "9,35.0,139.0,1,\n"
                      "2_1,35.69633,139.75033,20,185.8\n"
                      "9,35.1,139.1,2,\n"})
    entities, problems = run(path)
    assert len(problems) == 0
    assert [e["shapeId"] for e in entities] == ["2_1", "9"]  # in order of first appearance
    assert entities[0] == {
        "id": f"urn:ngsi-ld:Shape:{KEY}:2_1", "type": "Shape", "shapeId": "2_1",
        "location": {"type": "LineString",
                     "coordinates": [[139.75224, 35.69608], [139.75033, 35.69633], [139.74936, 35.69665]]},
        "shapePtDistTraveled": {"json": [0, 185.8, 421.5]},
    }
    assert "shapePtDistTraveled" not in entities[1]
    assert all(errors(e, schemas) == [] for e in entities)
    norm = run(path, normalized=True)[0][0]
    assert norm["location"]["type"] == "GeoProperty"
    assert norm["shapePtDistTraveled"] == {"type": "JsonProperty", "json": [0, 185.8, 421.5]}
    assert errors(norm, schemas) == []


def test_toei_shapes(schemas):
    entities, problems = run(FIXTURES / "toei-bus", "8000020130001-toeibus")
    assert [(e["shapeId"], len(e["location"]["coordinates"])) for e in entities] == [
        ("00106-1", 68), ("04601-1", 33), ("08501-1", 68)]
    assert len(problems) == 0
    assert all(errors(e, schemas) == [] for e in entities)
    assert run(FIXTURES / "toei-train", "8000020130001-toeitrain")[0] == []  # no shapes.txt: nothing to say


def test_point_problems(make_feed):
    path = make_feed({"shapes.txt": HEADER +
                      "A,35.0,139.0,1,0\n"
                      "A,95.0,139.0,2,10\n"      # 3: latitude out of range: point left out
                      "A,35.0,x,3,20\n"          # 4: longitude not a number
                      "A,35.0,139.1,-1,30\n"     # 5: negative sequence
                      "A,35.0,139.2,1,40\n"      # 6: duplicate sequence
                      ",35.0,139.3,7,\n"         # 7: no shape_id
                      "A,35.0,139.4,8,50\n"})
    entities, problems = run(path)
    assert entities[0]["location"]["coordinates"] == [[139.0, 35.0], [139.4, 35.0]]
    assert entities[0]["shapePtDistTraveled"] == {"json": [0, 50]}
    assert found(problems) == [
        ("out-of-range", 3, "shape_pt_lat", "error"),
        ("not-number", 4, "shape_pt_lon", "error"),
        ("not-allowed", 5, "shape_pt_sequence", "error"),
        ("duplicate-id", 6, "shape_id and shape_pt_sequence", "error"),
        ("required-missing", 7, "shape_id", "error"),
    ]


def test_too_few_points(make_feed, schemas):
    entities, problems = run(make_feed({"shapes.txt": HEADER + "A,35.0,139.0,1,0\n" "B,95.0,139.0,1,\n"}))
    assert [("location" in e, "shapePtDistTraveled" in e) for e in entities] == [(False, False), (False, False)]
    assert found(problems) == [
        ("out-of-range", 3, "shape_pt_lat", "error"),
        ("too-few-points", 2, "shape_id", "error"),
        ("too-few-points", 3, "shape_id", "error"),
    ]
    assert errors(entities[0], schemas)  # location is required: the entity is written, but invalid


def test_distances(make_feed):
    path = make_feed({"shapes.txt": HEADER +
                      "A,35.0,139.0,1,0\n" "A,35.0,139.1,2,\n" "A,35.0,139.2,3,20\n"           # 3: missing
                      "B,35.0,139.0,1,0\n" "B,35.0,139.1,2,x\n" "B,35.0,139.2,3,20\n"          # 6: invalid
                      "C,35.0,139.0,1,0\n" "C,35.0,139.1,2,30\n" "C,35.0,139.2,3,20\n"         # 10: goes back
                      "D,35.0,139.0,1,0\n" "D,35.0,139.1,2,0\n"                                # 12: equal, moved
                      "E,35.0,139.0,1,0\n" "E,35.0,139.0,2,0\n" "E,35.0,139.1,3,15\n"})        # repeated point
    entities, problems = run(path)
    assert [e.get("shapePtDistTraveled") for e in entities] == [None, None, None, None, {"json": [0, 0, 15]}]
    assert found(problems) == [
        ("not-number", 6, "shape_dist_traveled", "error"),
        ("distance-incomplete", 3, "shape_dist_traveled", "warning"),
        ("out-of-range", 10, "shape_dist_traveled", "error"),
        ("out-of-range", 12, "shape_dist_traveled", "error"),
    ]


# From the self-review

def test_distance_values(make_feed):
    path = make_feed({"shapes.txt": HEADER +
                      "A,35.0,139.0,1,0.0\n" "A,35.0,139.1,2,100.0\n" "A,35.0,139.2,3,185.80\n"
                      "B,35.0,139.0,1,0\n" "B,35.0,139.1,2,x\n"                                # 6: invalid only
                      "C,35.0,139.0,1,-1\n" "C,35.0,139.1,2,10\n"})                            # 7: negative
    entities, problems = run(path)
    assert entities[0]["shapePtDistTraveled"] == {"json": [0, 100, 185.8]}
    assert [e.get("shapePtDistTraveled") for e in entities[1:]] == [None, None]
    assert found(problems) == [  # no distance-incomplete: the invalid values are reported on their rows
        ("not-number", 6, "shape_dist_traveled", "error"),
        ("out-of-range", 7, "shape_dist_traveled", "error"),
    ]
