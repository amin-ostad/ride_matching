from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
import database
from main import app
from map_loader import load_and_save_map
from ride_queue import ManualClock, queue_manager


@pytest.fixture
def env_setup(tmp_path, monkeypatch):
    db_file = tmp_path / "queue_test.db"
    load_and_save_map("sample-map.json", db_path=db_file)
    monkeypatch.setattr(database, "DB_PATH", db_file)

    clock = ManualClock(0.0)
    queue_manager.reset(clock=clock)
    client = TestClient(app)
    return client, clock


def test_scenario_1_maryam_navid_sara_page_14(env_setup):
    client, clock = env_setup

    r_maryam = client.post(
        "/rides",
        json={
            "riderId": "maryam",
            "start": [0, 0],
            "destination": [300, 0],
            "maxDetourPct": 25,
            "maxWaitSec": 30,
        },
    ).json()
    assert r_maryam["status"] == "WAITING"

    clock.set_time(5.0)
    r_navid = client.post(
        "/rides",
        json={
            "riderId": "navid",
            "start": [200, 0],
            "destination": [300, 0],
            "maxDetourPct": 25,
            "maxWaitSec": 30,
        },
    ).json()
    assert r_navid["status"] == "WAITING"
    assert client.get(f"/rides/{r_maryam['rideId']}").json()["status"] == "WAITING"

    clock.set_time(15.0)
    r_sara = client.post(
        "/rides",
        json={
            "riderId": "sara",
            "start": [0, 0],
            "destination": [300, 0],
            "maxDetourPct": 25,
            "maxWaitSec": 30,
        },
    ).json()
    assert r_sara["status"] == "MATCHED"

    maryam_status = client.get(f"/rides/{r_maryam['rideId']}").json()
    sara_status = client.get(f"/rides/{r_sara['rideId']}").json()
    assert maryam_status["status"] == "MATCHED"
    assert maryam_status["matchId"] == sara_status["matchId"]
    assert maryam_status["sharedRide"]["savedTimeSec"] == 180

    assert client.get(f"/rides/{r_navid['rideId']}").json()["status"] == "WAITING"

    clock.set_time(35.0)
    queue_manager.process_queue()
    navid_status = client.get(f"/rides/{r_navid['rideId']}").json()
    assert navid_status["status"] == "EXPIRED"


def test_scenario_2_maryam_and_navid_without_sara_page_14(env_setup):
    client, clock = env_setup

    r_maryam = client.post(
        "/rides",
        json={
            "riderId": "maryam",
            "start": [0, 0],
            "destination": [300, 0],
            "maxDetourPct": 25,
            "maxWaitSec": 30,
        },
    ).json()

    clock.set_time(5.0)
    r_navid = client.post(
        "/rides",
        json={
            "riderId": "navid",
            "start": [200, 0],
            "destination": [300, 0],
            "maxDetourPct": 25,
            "maxWaitSec": 30,
        },
    ).json()

    clock.set_time(15.0)
    queue_manager.process_queue()
    assert client.get(f"/rides/{r_maryam['rideId']}").json()["status"] == "WAITING"
    assert client.get(f"/rides/{r_navid['rideId']}").json()["status"] == "WAITING"

    clock.set_time(20.0)
    matched_count = queue_manager.process_queue()
    assert matched_count == 1

    m_state = client.get(f"/rides/{r_maryam['rideId']}").json()
    n_state = client.get(f"/rides/{r_navid['rideId']}").json()
    assert m_state["status"] == "MATCHED"
    assert n_state["status"] == "MATCHED"
    assert m_state["matchId"] == n_state["matchId"]
    assert m_state["sharedRide"]["savedTimeSec"] == 60


def test_exact_expiration_boundary(env_setup):
    client, clock = env_setup

    res = client.post(
        "/rides",
        json={
            "riderId": "solo_rider",
            "start": [0, 0],
            "destination": [300, 0],
            "maxDetourPct": 25,
            "maxWaitSec": 20,
        },
    ).json()
    ride_id = res["rideId"]

    clock.set_time(19.99)
    assert client.get(f"/rides/{ride_id}").json()["status"] == "WAITING"

    clock.set_time(20.0)
    assert client.get(f"/rides/{ride_id}").json()["status"] == "EXPIRED"


def test_invalid_or_unreachable_ride_rejected(env_setup):
    client, _ = env_setup

    unreachable = client.post(
        "/rides",
        json={
            "riderId": "r1",
            "start": [300, 0],
            "destination": [0, 0],
            "maxDetourPct": 25,
            "maxWaitSec": 30,
        },
    )
    assert unreachable.status_code == 400

    zero_time = client.post(
        "/rides",
        json={
            "riderId": "r2",
            "start": [0, 0],
            "destination": [2, 1],
            "maxDetourPct": 25,
            "maxWaitSec": 30,
        },
    )
    assert zero_time.status_code == 400


def test_concurrent_requests_no_double_matching(env_setup):
    _, clock = env_setup

    r1 = queue_manager.submit_ride("maryam", (0, 0), (300, 0), 25, 30)
    assert r1["status"] == "WAITING"

    def submit_rider(name: str):
        return queue_manager.submit_ride(name, (0, 0), (300, 0), 25, 30)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(submit_rider, "sara")
        f2 = pool.submit(submit_rider, "ali")
        res_sara = f1.result()
        res_ali = f2.result()

    all_rides = [
        queue_manager.get_ride(r1["rideId"]),
        queue_manager.get_ride(res_sara["rideId"]),
        queue_manager.get_ride(res_ali["rideId"]),
    ]

    matched = [r for r in all_rides if r["status"] == "MATCHED"]
    waiting = [r for r in all_rides if r["status"] == "WAITING"]

    assert len(matched) == 2
    assert matched[0]["matchId"] == matched[1]["matchId"]
    assert len(waiting) == 1