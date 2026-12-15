from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import database
from routing import (
    NoPathFoundError,
    _format_num,
    find_nearest_node,
    load_graph_from_db,
    shortest_path_between_nodes,
)


@dataclass
class RiderInput:
    rider_id: str
    start: Tuple[float, float]
    destination: Tuple[float, float]
    max_detour_pct: float = 25.0


def evaluate_shared_ride(
    rider1: RiderInput,
    rider2: RiderInput,
    db_path: Path = database.DB_PATH,
) -> Optional[dict]:
    if rider1.rider_id == rider2.rider_id:
        return None

    nodes, adj, edge_lookup = load_graph_from_db(db_path)

    s1 = find_nearest_node(rider1.start, nodes)
    d1 = find_nearest_node(rider1.destination, nodes)
    s2 = find_nearest_node(rider2.start, nodes)
    d2 = find_nearest_node(rider2.destination, nodes)

    if s1 == d1 or s2 == d2:
        return None

    try:
        _, _, solo1_time = shortest_path_between_nodes(s1, d1, adj, edge_lookup, "time")
        _, _, solo2_time = shortest_path_between_nodes(s2, d2, adj, edge_lookup, "time")
    except NoPathFoundError:
        return None

    if solo1_time <= 0 or solo2_time <= 0:
        return None

    pair_cache: Dict[Tuple[str, str], Optional[Tuple[List[str], float]]] = {}

    def get_leg(u: str, v: str) -> Optional[Tuple[List[str], float]]:
        if (u, v) not in pair_cache:
            try:
                p, _, t = shortest_path_between_nodes(u, v, adj, edge_lookup, "time")
                pair_cache[(u, v)] = (p, t)
            except NoPathFoundError:
                pair_cache[(u, v)] = None
        return pair_cache[(u, v)]

    permutations = [
        ([s1, s2, d1, d2], [f"PICKUP:{rider1.rider_id}", f"PICKUP:{rider2.rider_id}", f"DROPOFF:{rider1.rider_id}", f"DROPOFF:{rider2.rider_id}"], (0, 2), (1, 3)),
        ([s1, s2, d2, d1], [f"PICKUP:{rider1.rider_id}", f"PICKUP:{rider2.rider_id}", f"DROPOFF:{rider2.rider_id}", f"DROPOFF:{rider1.rider_id}"], (0, 3), (1, 2)),
        ([s2, s1, d1, d2], [f"PICKUP:{rider2.rider_id}", f"PICKUP:{rider1.rider_id}", f"DROPOFF:{rider1.rider_id}", f"DROPOFF:{rider2.rider_id}"], (1, 2), (0, 3)),
        ([s2, s1, d2, d1], [f"PICKUP:{rider2.rider_id}", f"PICKUP:{rider1.rider_id}", f"DROPOFF:{rider2.rider_id}", f"DROPOFF:{rider1.rider_id}"], (1, 3), (0, 2)),
    ]

    best_candidate = None
    best_rank_key = None

    max_allowed_1 = solo1_time * (1.0 + rider1.max_detour_pct / 100.0)
    max_allowed_2 = solo2_time * (1.0 + rider2.max_detour_pct / 100.0)

    for stops, stop_events, (r1_start_idx, r1_end_idx), (r2_start_idx, r2_end_idx) in permutations:
        leg0 = get_leg(stops[0], stops[1])
        leg1 = get_leg(stops[1], stops[2])
        leg2 = get_leg(stops[2], stops[3])

        if leg0 is None or leg1 is None or leg2 is None:
            continue

        leg_paths = [leg0[0], leg1[0], leg2[0]]
        leg_times = [leg0[1], leg1[1], leg2[1]]

        if len(leg_paths[1]) < 2 or leg_times[1] <= 0:
            continue

        in_car_1 = sum(leg_times[r1_start_idx:r1_end_idx])
        in_car_2 = sum(leg_times[r2_start_idx:r2_end_idx])
        total_shared_time = sum(leg_times)
        saved_time = (solo1_time + solo2_time) - total_shared_time

        eps = 1e-9
        if saved_time <= eps:
            continue
        if in_car_1 > max_allowed_1 + eps or in_car_2 > max_allowed_2 + eps:
            continue

        full_node_path = leg_paths[0] + leg_paths[1][1:] + leg_paths[2][1:]

        score = round(saved_time, 4)
        detour_pct_1 = ((in_car_1 - solo1_time) / solo1_time) * 100.0
        detour_pct_2 = ((in_car_2 - solo2_time) / solo2_time) * 100.0

        rank_key = (
            score,
            -round(detour_pct_1 + detour_pct_2, 4),
            tuple(stops),
        )

        if best_rank_key is None or rank_key > best_rank_key:
            best_rank_key = rank_key
            best_candidate = {
                "stops": stops,
                "stopEvents": stop_events,
                "path": full_node_path,
                "sharedSegmentTimeSec": _format_num(leg_times[1]),
                "totalDrivingTimeSec": _format_num(total_shared_time),
                "savedTimeSec": _format_num(saved_time),
                "score": _format_num(score),
                "riders": [
                    {
                        "riderId": rider1.rider_id,
                        "soloTimeSec": _format_num(solo1_time),
                        "inCarTimeSec": _format_num(in_car_1),
                        "extraTimeSec": _format_num(in_car_1 - solo1_time),
                        "detourPct": round(detour_pct_1, 2),
                    },
                    {
                        "riderId": rider2.rider_id,
                        "soloTimeSec": _format_num(solo2_time),
                        "inCarTimeSec": _format_num(in_car_2),
                        "extraTimeSec": _format_num(in_car_2 - solo2_time),
                        "detourPct": round(detour_pct_2, 2),
                    },
                ],
            }

    return best_candidate