import json
import sys
from pathlib import Path
from pydantic import ValidationError
import database
from models import MapPayload


class MapValidationError(Exception):
    pass


def load_and_save_map(file_path: str | Path, db_path: Path = database.DB_PATH) -> dict:
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Map file not found: {path}")

    try:
        raw_data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise MapValidationError(f"Invalid JSON format: {e}") from e

    try:
        validated_map = MapPayload.model_validate(raw_data)
    except ValidationError as e:
        raise MapValidationError(f"Map validation failed:\n{e}") from e

    database.init_db(db_path)

    with database.get_connection(db_path) as conn:
        conn.execute("DELETE FROM edges;")
        conn.execute("DELETE FROM nodes;")

        conn.executemany(
            "INSERT INTO nodes (id, x, y) VALUES (?, ?, ?);",
            [(n.id, n.x, n.y) for n in validated_map.nodes],
        )
        conn.executemany(
            """
            INSERT INTO edges (from_node, to_node, distance_m, base_time_sec, traffic_factor)
            VALUES (?, ?, ?, ?, ?);
            """,
            [
                (e.from_node, e.to_node, e.distanceM, e.baseTimeSec, e.trafficFactor)
                for e in validated_map.edges
            ],
        )

    return {
        "nodes_count": len(validated_map.nodes),
        "edges_count": len(validated_map.edges),
    }


def get_map_stats(db_path: Path = database.DB_PATH) -> dict:
    database.init_db(db_path)
    with database.get_connection(db_path) as conn:
        nodes = conn.execute("SELECT id, x, y FROM nodes ORDER BY id;").fetchall()
        edges = conn.execute(
            "SELECT from_node, to_node, distance_m, base_time_sec, traffic_factor FROM edges;"
        ).fetchall()

    return {
        "nodes_count": len(nodes),
        "edges_count": len(edges),
        "nodes": [dict(row) for row in nodes],
        "edges": [dict(row) for row in edges],
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python map_loader.py <path_to_map.json>")
        sys.exit(1)

    try:
        result = load_and_save_map(sys.argv[1])
        print(
            f"Map loaded successfully: {result['nodes_count']} nodes, {result['edges_count']} edges."
        )
    except (FileNotFoundError, MapValidationError) as err:
        print(f"Error: {err}", file=sys.stderr)
        sys.exit(1)