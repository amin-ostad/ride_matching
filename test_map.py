import json
import pytest
from map_loader import MapValidationError, get_map_stats, load_and_save_map


def test_load_sample_map_and_persistence(tmp_path):
    db_file = tmp_path / "test.db"
    stats = load_and_save_map("sample-map.json", db_path=db_file)

    assert stats["nodes_count"] == 5
    assert stats["edges_count"] == 5

    persisted = get_map_stats(db_path=db_file)
    assert persisted["nodes_count"] == 5
    assert persisted["edges_count"] == 5


def test_idempotent_reimport(tmp_path):
    db_file = tmp_path / "test.db"
    load_and_save_map("sample-map.json", db_path=db_file)
    stats_second = load_and_save_map("sample-map.json", db_path=db_file)

    assert stats_second["nodes_count"] == 5
    assert stats_second["edges_count"] == 5


@pytest.mark.parametrize(
    "invalid_data",
    [
        {"nodes": [{"id": "A", "x": 0, "y": 0}, {"id": "A", "x": 1, "y": 1}], "edges": []},
        {
            "nodes": [{"id": "A", "x": 0, "y": 0}, {"id": "B", "x": 1, "y": 0}],
            "edges": [
                {"from": "A", "to": "B", "distanceM": 10, "baseTimeSec": 5, "trafficFactor": 1},
                {"from": "A", "to": "B", "distanceM": 20, "baseTimeSec": 8, "trafficFactor": 1},
            ],
        },
        {
            "nodes": [{"id": "A", "x": 0, "y": 0}],
            "edges": [{"from": "A", "to": "Z", "distanceM": 10, "baseTimeSec": 5, "trafficFactor": 1}],
        },
        {
            "nodes": [{"id": "A", "x": 0, "y": 0}, {"id": "B", "x": 1, "y": 0}],
            "edges": [{"from": "A", "to": "B", "distanceM": 0, "baseTimeSec": 5, "trafficFactor": 1}],
        },
        {
            "nodes": [{"id": "A", "x": 0, "y": 0}, {"id": "B", "x": 1, "y": 0}],
            "edges": [{"from": "A", "to": "B", "distanceM": 10, "baseTimeSec": -2, "trafficFactor": 1}],
        },
        {
            "nodes": [{"id": "A", "x": 0, "y": 0}, {"id": "B", "x": 1, "y": 0}],
            "edges": [{"from": "A", "to": "B", "distanceM": 10, "baseTimeSec": 5, "trafficFactor": 0.9}],
        },
    ],
)
def test_validation_errors(tmp_path, invalid_data):
    db_file = tmp_path / "test.db"
    bad_json = tmp_path / "bad.json"
    bad_json.write_text(json.dumps(invalid_data), encoding="utf-8")

    with pytest.raises(MapValidationError):
        load_and_save_map(bad_json, db_path=db_file)