import heapq
import math
from pathlib import Path
from typing import Dict, List, Literal, Tuple
import database


class RoutingError(Exception):
    pass


class NoPathFoundError(RoutingError):
    pass


class EmptyMapError(RoutingError):
    pass


class EdgeNotFoundError(RoutingError):
    pass


def _format_num(val: float) -> float | int:
    rounded = round(val, 6)
    return int(rounded) if rounded.is_integer() else rounded


def find_nearest_node(
    point: Tuple[float, float], nodes: List[Dict[str, float | str]]
) -> str:
    if not nodes:
        raise EmptyMapError("Map has no nodes loaded.")

    px, py = point
    nearest = min(
        nodes,
        key=lambda n: ((float(n["x"]) - px) ** 2 + (float(n["y"]) - py) ** 2, str(n["id"])),
    )
    return str(nearest["id"])


def update_edge_traffic(
    from_node: str,
    to_node: str,
    traffic_factor: float,
    db_path: Path = database.DB_PATH,
) -> dict:
    database.init_db(db_path)
    with database.get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE edges
            SET traffic_factor = ?
            WHERE from_node = ? AND to_node = ?;
            """,
            (traffic_factor, from_node, to_node),
        )
        if cursor.rowcount == 0:
            raise EdgeNotFoundError(f"Edge '{from_node}' -> '{to_node}' not found.")

        row = conn.execute(
            """
            SELECT from_node, to_node, distance_m, base_time_sec, traffic_factor
            FROM edges
            WHERE from_node = ? AND to_node = ?;
            """,
            (from_node, to_node),
        ).fetchone()

    return {
        "from": row["from_node"],
        "to": row["to_node"],
        "distanceM": _format_num(float(row["distance_m"])),
        "baseTimeSec": _format_num(float(row["base_time_sec"])),
        "trafficFactor": _format_num(float(row["traffic_factor"])),
    }


def load_graph_from_db(db_path: Path = database.DB_PATH):
    database.init_db(db_path)
    with database.get_connection(db_path) as conn:
        nodes_rows = conn.execute("SELECT id, x, y FROM nodes;").fetchall()
        edges_rows = conn.execute(
            "SELECT from_node, to_node, distance_m, base_time_sec, traffic_factor FROM edges;"
        ).fetchall()

    if not nodes_rows:
        raise EmptyMapError("No map data found in database.")

    nodes = [dict(r) for r in nodes_rows]
    adj: Dict[str, List[Tuple[str, float, float]]] = {n["id"]: [] for n in nodes}
    edge_lookup: Dict[Tuple[str, str], Tuple[float, float]] = {}

    for edge in edges_rows:
        u = edge["from_node"]
        v = edge["to_node"]
        dist = float(edge["distance_m"])
        travel_time = float(edge["base_time_sec"]) * float(edge["traffic_factor"])
        adj[u].append((v, dist, travel_time))
        edge_lookup[(u, v)] = (dist, travel_time)

    return nodes, adj, edge_lookup


def shortest_path_between_nodes(
    start_node: str,
    end_node: str,
    adj: Dict[str, List[Tuple[str, float, float]]],
    edge_lookup: Dict[Tuple[str, str], Tuple[float, float]],
    optimize: Literal["distance", "time"] = "time",
) -> Tuple[List[str], float, float]:
    if start_node == end_node:
        return [start_node], 0.0, 0.0

    costs: Dict[str, float] = {node_id: math.inf for node_id in adj}
    previous: Dict[str, str | None] = {node_id: None for node_id in adj}
    costs[start_node] = 0.0
    pq: List[Tuple[float, str]] = [(0.0, start_node)]

    while pq:
        current_cost, current_node = heapq.heappop(pq)
        if current_node == end_node:
            break
        if current_cost > costs[current_node]:
            continue

        for neighbor, dist, travel_time in adj[current_node]:
            step_cost = dist if optimize == "distance" else travel_time
            new_cost = current_cost + step_cost
            if new_cost < costs[neighbor]:
                costs[neighbor] = new_cost
                previous[neighbor] = current_node
                heapq.heappush(pq, (new_cost, neighbor))

    if costs[end_node] == math.inf:
        raise NoPathFoundError(
            f"No route exists from '{start_node}' to '{end_node}'."
        )

    path: List[str] = []
    curr: str | None = end_node
    while curr is not None:
        path.append(curr)
        curr = previous[curr]
    path.reverse()

    total_dist = 0.0
    total_time = 0.0
    for i in range(len(path) - 1):
        d, t = edge_lookup[(path[i], path[i + 1])]
        total_dist += d
        total_time += t

    return path, total_dist, total_time


def compute_route(
    start_point: Tuple[float, float],
    end_point: Tuple[float, float],
    optimize: Literal["distance", "time"] = "time",
    db_path: Path = database.DB_PATH,
) -> dict:
    nodes, adj, edge_lookup = load_graph_from_db(db_path)
    start_node = find_nearest_node(start_point, nodes)
    end_node = find_nearest_node(end_point, nodes)

    path, total_dist, total_time = shortest_path_between_nodes(
        start_node, end_node, adj, edge_lookup, optimize
    )

    return {
        "from": start_node,
        "to": end_node,
        "path": path,
        "distanceM": _format_num(total_dist),
        "timeSec": _format_num(total_time),
    }