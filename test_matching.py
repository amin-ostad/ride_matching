import pytest
from map_loader import load_and_save_map
from ride_matcher import RiderInput, evaluate_shared_ride


@pytest.fixture
def sample_map_db(tmp_path):
    db_file = tmp_path / "matching_test.db"
    load_and_save_map("sample-map.json", db_path=db_file)
    return db_file


def test_sample_shared_ride_page_11_detour_25_vs_20(sample_map_db):
    rider1_25 = RiderInput("rider1", (0, 0), (300, 0), max_detour_pct=25)
    rider2_25 = RiderInput("rider2", (150, 100), (300, 0), max_detour_pct=25)

    match = evaluate_shared_ride(rider1_25, rider2_25, db_path=sample_map_db)
    assert match is not None
    assert match["stops"] == ["A", "E", "D", "D"]
    assert match["path"] == ["A", "B", "E", "C", "D"]
    assert match["totalDrivingTimeSec"] == 220
    assert match["savedTimeSec"] == 70
    assert match["sharedSegmentTimeSec"] == 110

    r1_report, r2_report = match["riders"]
    assert r1_report["soloTimeSec"] == 180
    assert r1_report["inCarTimeSec"] == 220
    assert r1_report["extraTimeSec"] == 40
    assert r1_report["detourPct"] == 22.22

    assert r2_report["soloTimeSec"] == 110
    assert r2_report["inCarTimeSec"] == 110
    assert r2_report["extraTimeSec"] == 0

    rider1_20 = RiderInput("rider1", (0, 0), (300, 0), max_detour_pct=20)
    rejected = evaluate_shared_ride(rider1_20, rider2_25, db_path=sample_map_db)
    assert rejected is None


def test_maryam_navid_and_sara_scores_page_14(sample_map_db):
    maryam = RiderInput("maryam", (0, 0), (300, 0), max_detour_pct=25)
    navid = RiderInput("navid", (200, 0), (300, 0), max_detour_pct=25)
    sara = RiderInput("sara", (0, 0), (300, 0), max_detour_pct=25)

    match_mn = evaluate_shared_ride(maryam, navid, db_path=sample_map_db)
    assert match_mn is not None
    assert match_mn["savedTimeSec"] == 60
    assert match_mn["totalDrivingTimeSec"] == 180

    match_ms = evaluate_shared_ride(maryam, sara, db_path=sample_map_db)
    assert match_ms is not None
    assert match_ms["savedTimeSec"] == 180
    assert match_ms["totalDrivingTimeSec"] == 180


def test_reject_when_no_shared_edge(sample_map_db):
    r1 = RiderInput("r1", (0, 0), (100, 0), max_detour_pct=25)
    r2 = RiderInput("r2", (100, 0), (200, 0), max_detour_pct=25)

    assert evaluate_shared_ride(r1, r2, db_path=sample_map_db) is None