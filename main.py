import asyncio
import json
import os
import tempfile
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
import database
from map_loader import MapValidationError, get_map_stats, load_and_save_map
from models import (
    MapPayload,
    RideCreateRequest,
    RideCreateResponse,
    RideStatusResponse,
    RouteRequest,
    RouteResponse,
    TrafficUpdateRequest,
)
from ride_queue import InvalidRideRequestError, RideNotFoundError, queue_manager
from routing import (
    EdgeNotFoundError,
    EmptyMapError,
    NoPathFoundError,
    compute_route,
    update_edge_traffic,
)


async def _background_queue_worker():
    while True:
        await asyncio.sleep(0.5)
        try:
            queue_manager.process_queue()
        except Exception:
            pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db(database.DB_PATH)
    startup_map = os.getenv("MAP_FILE")
    if startup_map:
        load_and_save_map(startup_map, db_path=database.DB_PATH)
    worker_task = asyncio.create_task(_background_queue_worker())
    try:
        yield
    finally:
        worker_task.cancel()


app = FastAPI(title="Route Planning & Ride Matching", lifespan=lifespan)


@app.post("/map/import")
def import_map_endpoint(payload: MapPayload):
    with tempfile.NamedTemporaryFile(
        "w", suffix=".json", delete=False, encoding="utf-8"
    ) as tmp:
        json.dump(payload.model_dump(by_alias=True), tmp)
        tmp_path = tmp.name

    try:
        stats = load_and_save_map(tmp_path, db_path=database.DB_PATH)
        return {"status": "imported", **stats}
    except MapValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


@app.get("/map")
def read_stored_map():
    return get_map_stats(db_path=database.DB_PATH)


@app.patch("/edges/{from_node}/{to_node}")
def patch_edge_traffic(
    from_node: str, to_node: str, payload: TrafficUpdateRequest
):
    try:
        return update_edge_traffic(
            from_node=from_node,
            to_node=to_node,
            traffic_factor=payload.trafficFactor,
            db_path=database.DB_PATH,
        )
    except EdgeNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/routes", response_model=RouteResponse)
def find_route(req: RouteRequest):
    try:
        result = compute_route(
            start_point=req.start,
            end_point=req.destination,
            optimize=req.optimize,
            db_path=database.DB_PATH,
        )
        return RouteResponse(
            from_node=result["from"],
            to_node=result["to"],
            path=result["path"],
            distanceM=result["distanceM"],
            timeSec=result["timeSec"],
        )
    except EmptyMapError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except NoPathFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/rides", response_model=RideCreateResponse, status_code=201)
def create_ride_request(req: RideCreateRequest):
    try:
        result = queue_manager.submit_ride(
            rider_id=req.riderId,
            start=req.start,
            destination=req.destination,
            max_detour_pct=req.maxDetourPct,
            max_wait_sec=req.maxWaitSec,
        )
        return RideCreateResponse(**result)
    except EmptyMapError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except InvalidRideRequestError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/rides/{ride_id}", response_model=RideStatusResponse)
def get_ride_status(ride_id: str):
    try:
        result = queue_manager.get_ride(ride_id)
        return RideStatusResponse(**result)
    except RideNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))