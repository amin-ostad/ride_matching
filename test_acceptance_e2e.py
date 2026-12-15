import pytest
from fastapi.testclient import TestClient
import database
from main import app
from map_loader import load_and_save_map
from ride_queue import ManualClock, queue_manager


@pytest.fixture
def e2e_env(tmp_path, monkeypatch):
    db_file = tmp_path / "e2e_acceptance.db"
    load_and_save_map("sample-map.json", db_path=db_file)
    monkeypatch.setattr(database, "DB_PATH", db_file)

    clock = ManualClock(0.0)
    queue_manager.reset(clock=clock)
    client = TestClient(app)
    return client, clock, db_file


def test_full_api_walkthrough_page_16(e2e_env):
    client, clock, db_file = e2e_env

    patch_res = client.patch("/edges/B/C", json={"trafficFactor": 3})
    assert patch_res.status_code == 200

    route_res = client.post(
        "/routes",
        json={"start": [8, 3], "destination": [297, 4], "optimize": "time"},
    )
    assert route_res.status_code == 200
    assert route_res.json() == {
        "from": "A",
        "to": "D",
        "path": ["A", "B", "E", "C", "D"],
        "distanceM": 450,
        "timeSec": 220,
    }

    reset_patch = client.patch("/edges/B/C", json={"trafficFactor": 1})
    assert reset_patch.status_code == 200

    stats_again = load_and_save_map("sample-map.json", db_path=db_file)
    assert stats_again == {"nodes_count": 5, "edges_count": 5}

    ride_res = client.post(
        "/rides",
        json={
            "riderId": "maryam",
            "start": [0, 0],
            "destination": [300, 0],
            "maxDetourPct": 25,
            "maxWaitSec": 30,
        },
    )
    assert ride_res.status_code == 201
    body = ride_res.json()
    assert body["status"] == "WAITING"
    assert "rideId" in body