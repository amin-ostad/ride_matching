import pytest
from fastapi.testclient import TestClient
import database
from main import app
from map_loader import load_and_save_map
from routing import (
    NoPathFoundError,
    compute_route,
    find_nearest_node,
)


@pytest.fixture
def sample_db(tmp_path, monkeypatch):
    db_file = tmp_path / "routing_test.db"
    load_and_save_map("sample-map.json", db_path=db_file)
    monkeypatch.setattr(database, "DB_PATH", db_file)
    return db_file


def test_nearest_node_tie_breaker_alphabetical():
    nodes = [
        {"id": "B", "x": 100, "y": 0},
        {"id": "A", "x": 0, "y": 0},
    ]
    assert find_nearest_node((50, 0), nodes) == "A"
    assert find_nearest_node((50, 25), nodes) == "A"


def test_sample_map_shortest_path(sample_db):
    res = compute_route((8, 3), (297, 4), optimize="distance", db_path=sample_db)
    assert res == {
        "from": "A",
        "to": "D",
        "path": ["A", "B", "C", "D"],
        "distanceM": 380,
        "timeSec": 180,
    }


def test_same_nearest_node_zero_cost(sample_db):
    res = compute_route((95, 2), (104, -3), optimize="distance", db_path=sample_db)
    assert res == {
        "from": "B",
        "to": "B",
        "path": ["B"],
        "distanceM": 0,
        "timeSec": 0,
    }


def test_unreachable_destination(sample_db):
    with pytest.raises(NoPathFoundError, match="No route exists"):
        compute_route((300, 0), (0, 0), optimize="distance", db_path=sample_db)


def test_routes_api_endpoint(sample_db):
    client = TestClient(app)

    resp = client.post(
        "/routes",
        json={"start": [8, 3], "destination": [297, 4], "optimize": "distance"},
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "from": "A",
        "to": "D",
        "path": ["A", "B", "C", "D"],
        "distanceM": 380,
        "timeSec": 180,
    }

    resp_no_path = client.post(
        "/routes",
        json={"start": [300, 0], "destination": [0, 0], "optimize": "distance"},
    )
    assert resp_no_path.status_code == 404