import pytest
from fastapi.testclient import TestClient
import database
from main import app
from map_loader import load_and_save_map


@pytest.fixture
def client_with_sample_map(tmp_path, monkeypatch):
    db_file = tmp_path / "traffic_test.db"
    load_and_save_map("sample-map.json", db_path=db_file)
    monkeypatch.setattr(database, "DB_PATH", db_file)
    return TestClient(app)


def test_traffic_factor_impact_on_time_vs_distance(client_with_sample_map):
    client = client_with_sample_map

    res_base = client.post(
        "/routes",
        json={"start": [8, 3], "destination": [297, 4], "optimize": "time"},
    )
    assert res_base.status_code == 200
    assert res_base.json() == {
        "from": "A",
        "to": "D",
        "path": ["A", "B", "C", "D"],
        "distanceM": 380,
        "timeSec": 180,
    }

    patch_res = client.patch("/edges/B/C", json={"trafficFactor": 3})
    assert patch_res.status_code == 200
    assert patch_res.json()["trafficFactor"] == 3

    res_time = client.post(
        "/routes",
        json={"start": [8, 3], "destination": [297, 4], "optimize": "time"},
    )
    assert res_time.status_code == 200
    assert res_time.json() == {
        "from": "A",
        "to": "D",
        "path": ["A", "B", "E", "C", "D"],
        "distanceM": 450,
        "timeSec": 220,
    }

    res_dist = client.post(
        "/routes",
        json={"start": [8, 3], "destination": [297, 4], "optimize": "distance"},
    )
    assert res_dist.status_code == 200
    assert res_dist.json() == {
        "from": "A",
        "to": "D",
        "path": ["A", "B", "C", "D"],
        "distanceM": 380,
        "timeSec": 300,
    }


def test_patch_edge_validation_and_not_found(client_with_sample_map):
    client = client_with_sample_map

    bad_factor = client.patch("/edges/B/C", json={"trafficFactor": 0.5})
    assert bad_factor.status_code == 422

    missing_edge = client.patch("/edges/C/B", json={"trafficFactor": 2})
    assert missing_edge.status_code == 404