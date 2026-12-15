import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple
import database
from ride_matcher import RiderInput, evaluate_shared_ride
from routing import (
    NoPathFoundError,
    _format_num,
    find_nearest_node,
    load_graph_from_db,
    shortest_path_between_nodes,
)


class InvalidRideRequestError(Exception):
    pass


class RideNotFoundError(Exception):
    pass


class Clock:
    def now(self) -> float:
        return time.monotonic()


class ManualClock(Clock):
    def __init__(self, initial_time: float = 0.0):
        self._current = float(initial_time)

    def now(self) -> float:
        return self._current

    def advance(self, seconds: float) -> float:
        if seconds < 0:
            raise ValueError("Cannot move clock backwards")
        self._current += float(seconds)
        return self._current

    def set_time(self, timestamp: float) -> float:
        self._current = float(timestamp)
        return self._current


@dataclass
class RideEntry:
    ride_id: str
    rider_id: str
    start: Tuple[float, float]
    destination: Tuple[float, float]
    max_detour_pct: float
    max_wait_sec: float
    created_at: float
    expires_at: float
    status: str = "WAITING"
    match_id: Optional[str] = None
    shared_ride: Optional[dict] = None


class RideQueueManager:
    IMMEDIATE_SCORE_THRESHOLD: float = 90.0
    URGENT_REMAINING_SEC: float = 10.0

    def __init__(
        self,
        clock: Optional[Clock] = None,
        db_path_provider: Optional[Callable[[], Path]] = None,
    ):
        self.clock: Clock = clock or Clock()
        self._db_path_provider = db_path_provider or (lambda: database.DB_PATH)
        self._lock = threading.RLock()
        self._rides: Dict[str, RideEntry] = {}

    def _get_db_path(self) -> Path:
        return self._db_path_provider()

    def reset(self, clock: Optional[Clock] = None) -> None:
        with self._lock:
            self._rides.clear()
            if clock is not None:
                self.clock = clock

    def submit_ride(
        self,
        rider_id: str,
        start: Tuple[float, float],
        destination: Tuple[float, float],
        max_detour_pct: float = 25.0,
        max_wait_sec: float = 30.0,
    ) -> dict:
        if max_detour_pct < 0:
            raise InvalidRideRequestError("maxDetourPct must be non-negative.")
        if max_wait_sec <= 0:
            raise InvalidRideRequestError("maxWaitSec must be positive.")

        db_path = self._get_db_path()
        nodes, adj, edge_lookup = load_graph_from_db(db_path)

        start_node = find_nearest_node(start, nodes)
        end_node = find_nearest_node(destination, nodes)

        if start_node == end_node:
            raise InvalidRideRequestError(
                "Start and destination map to the same node (zero solo travel time)."
            )

        try:
            _, _, solo_time = shortest_path_between_nodes(
                start_node, end_node, adj, edge_lookup, "time"
            )
        except NoPathFoundError as e:
            raise InvalidRideRequestError(str(e)) from e

        if solo_time <= 0:
            raise InvalidRideRequestError("Solo travel time must be positive.")

        with self._lock:
            now = self.clock.now()
            self.process_queue(now)

            ride_id = uuid.uuid4().hex[:12]
            entry = RideEntry(
                ride_id=ride_id,
                rider_id=rider_id,
                start=start,
                destination=destination,
                max_detour_pct=max_detour_pct,
                max_wait_sec=max_wait_sec,
                created_at=now,
                expires_at=now + max_wait_sec,
            )
            self._rides[ride_id] = entry

            self.process_queue(now)

            return {
                "rideId": entry.ride_id,
                "status": entry.status,
                "createdAtSec": _format_num(entry.created_at),
                "expiresAtSec": _format_num(entry.expires_at),
            }

    def get_ride(self, ride_id: str) -> dict:
        with self._lock:
            now = self.clock.now()
            self.process_queue(now)

            entry = self._rides.get(ride_id)
            if entry is None:
                raise RideNotFoundError(f"Ride '{ride_id}' not found.")

            return {
                "rideId": entry.ride_id,
                "riderId": entry.rider_id,
                "status": entry.status,
                "createdAtSec": _format_num(entry.created_at),
                "expiresAtSec": _format_num(entry.expires_at),
                "matchId": entry.match_id,
                "sharedRide": entry.shared_ride,
            }

    def process_queue(self, current_time: Optional[float] = None) -> int:
        with self._lock:
            now = self.clock.now() if current_time is None else current_time
            eps = 1e-9

            for entry in self._rides.values():
                if entry.status == "WAITING" and now + eps >= entry.expires_at:
                    entry.status = "EXPIRED"

            db_path = self._get_db_path()
            matches_created = 0

            while True:
                waiting_list: List[RideEntry] = [
                    r for r in self._rides.values() if r.status == "WAITING"
                ]
                if len(waiting_list) < 2:
                    break

                best_pair: Optional[Tuple[RideEntry, RideEntry, dict]] = None
                best_pair_key = None

                for i in range(len(waiting_list)):
                    for j in range(i + 1, len(waiting_list)):
                        r1 = waiting_list[i]
                        r2 = waiting_list[j]

                        if now + eps >= r1.expires_at or now + eps >= r2.expires_at:
                            continue

                        candidate = evaluate_shared_ride(
                            RiderInput(
                                rider_id=r1.rider_id,
                                start=r1.start,
                                destination=r1.destination,
                                max_detour_pct=r1.max_detour_pct,
                            ),
                            RiderInput(
                                rider_id=r2.rider_id,
                                start=r2.start,
                                destination=r2.destination,
                                max_detour_pct=r2.max_detour_pct,
                            ),
                            db_path=db_path,
                        )
                        if candidate is None:
                            continue

                        score = float(candidate["score"])
                        min_remaining = min(
                            r1.expires_at - now, r2.expires_at - now
                        )

                        is_immediate = score + eps >= self.IMMEDIATE_SCORE_THRESHOLD
                        is_urgent = min_remaining <= self.URGENT_REMAINING_SEC + eps

                        if not (is_immediate or is_urgent):
                            continue

                        pair_key = (
                            score,
                            -round(min_remaining, 6),
                            -round(r1.created_at, 6),
                            -round(r2.created_at, 6),
                        )

                        if best_pair_key is None or pair_key > best_pair_key:
                            best_pair_key = pair_key
                            best_pair = (r1, r2, candidate)

                if best_pair is None:
                    break

                r1, r2, match_details = best_pair
                match_id = f"match-{uuid.uuid4().hex[:10]}"
                enriched_details = {
                    "matchId": match_id,
                    "matchedAtSec": _format_num(now),
                    "rideIds": [r1.ride_id, r2.ride_id],
                    **match_details,
                }

                r1.status = "MATCHED"
                r1.match_id = match_id
                r1.shared_ride = enriched_details

                r2.status = "MATCHED"
                r2.match_id = match_id
                r2.shared_ride = enriched_details

                matches_created += 1

            return matches_created


queue_manager = RideQueueManager()