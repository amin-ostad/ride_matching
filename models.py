from typing import List, Literal, Optional, Tuple
from pydantic import BaseModel, Field, model_validator


class NodeSchema(BaseModel):
    id: str = Field(..., min_length=1)
    x: float
    y: float


class EdgeSchema(BaseModel):
    from_node: str = Field(..., alias="from", min_length=1)
    to_node: str = Field(..., alias="to", min_length=1)
    distanceM: float = Field(..., gt=0)
    baseTimeSec: float = Field(..., gt=0)
    trafficFactor: float = Field(..., ge=1)


class MapPayload(BaseModel):
    nodes: List[NodeSchema]
    edges: List[EdgeSchema]

    @model_validator(mode="after")
    def validate_graph_integrity(self) -> "MapPayload":
        seen_nodes = set()
        for node in self.nodes:
            if node.id in seen_nodes:
                raise ValueError(f"Duplicate node ID detected: '{node.id}'")
            seen_nodes.add(node.id)

        seen_edges = set()
        for edge in self.edges:
            if edge.from_node not in seen_nodes:
                raise ValueError(f"Unknown source node '{edge.from_node}' in edge")
            if edge.to_node not in seen_nodes:
                raise ValueError(f"Unknown destination node '{edge.to_node}' in edge")

            pair = (edge.from_node, edge.to_node)
            if pair in seen_edges:
                raise ValueError(
                    f"Duplicate directed edge detected: '{edge.from_node}' -> '{edge.to_node}'"
                )
            seen_edges.add(pair)

        return self


class TrafficUpdateRequest(BaseModel):
    trafficFactor: float = Field(..., ge=1)


class RouteRequest(BaseModel):
    start: Tuple[float, float]
    destination: Tuple[float, float]
    optimize: Literal["distance", "time"] = "time"


class RouteResponse(BaseModel):
    from_node: str = Field(..., serialization_alias="from")
    to_node: str = Field(..., serialization_alias="to")
    path: List[str]
    distanceM: float | int
    timeSec: float | int


class RideCreateRequest(BaseModel):
    riderId: str = Field(..., min_length=1)
    start: Tuple[float, float]
    destination: Tuple[float, float]
    maxDetourPct: float = Field(default=25.0, ge=0)
    maxWaitSec: float = Field(..., gt=0)


class RideCreateResponse(BaseModel):
    rideId: str
    status: Literal["WAITING", "MATCHED", "EXPIRED"]
    createdAtSec: float | int
    expiresAtSec: float | int


class RideStatusResponse(BaseModel):
    rideId: str
    riderId: str
    status: Literal["WAITING", "MATCHED", "EXPIRED"]
    createdAtSec: float | int
    expiresAtSec: float | int
    matchId: Optional[str] = None
    sharedRide: Optional[dict] = None