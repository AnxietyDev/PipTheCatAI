import asyncio
import sqlite3
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from threading import Event, Thread
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from server import main as simulation
from server.core import config
from server.dashboard.state import StateHub
from server.memory.store import MemorySchemaError, MemoryStore


STATIC_DIR = config.ROOT_DIR / "dashboard"


def create_app(
    hub: StateHub | None = None,
    *,
    start_simulation: bool = True,
    memory_path: Path | None = None,
) -> FastAPI:
    state = hub if hub is not None else StateHub()
    database = memory_path if memory_path is not None else config.SAVE_FILE.with_suffix(".memory.sqlite3")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        stop = Event()
        worker = None
        if start_simulation:
            def run():
                try:
                    simulation.main(observer=state.publish, stop_event=stop, terminal=False)
                except Exception as error:
                    state.set_status("error", str(error))
                else:
                    state.set_status("stopped")

            worker = Thread(target=run, name="pip-simulation")
            worker.start()
        try:
            yield
        finally:
            if worker is not None:
                stop.set()
                await asyncio.to_thread(worker.join)

    app = FastAPI(title="PipTheCat Developer Dashboard", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/api/state")
    def current_state():
        snapshot = state.snapshot()
        return JSONResponse(snapshot, headers={"Cache-Control": "no-store"})

    @app.websocket("/ws")
    async def live_state(websocket: WebSocket):
        origin = websocket.headers.get("origin")
        if origin is not None:
            parsed = urlparse(origin)
            if parsed.scheme not in ("http", "https") or parsed.netloc != websocket.headers.get("host"):
                await websocket.close(code=1008)
                return
        await websocket.accept()
        try:
            while True:
                # Send the latest snapshot, with no per-client event backlog.
                await websocket.send_json(state.snapshot())
                try:
                    message = await asyncio.wait_for(websocket.receive(), timeout=0.25)
                    if message["type"] == "websocket.disconnect":
                        return
                except TimeoutError:
                    pass
        except (WebSocketDisconnect, RuntimeError):
            pass

    @app.get("/api/memory")
    def memories(
        limit: int = Query(30, ge=1, le=100),
        offset: int = Query(0, ge=0),
        action: str | None = None,
        location: str | None = None,
        outcome: str | None = None,
        important: bool = False,
    ):
        try:
            store = MemoryStore(database, read_only=True)
            episodes = store.episodes(
                limit=limit + 1, offset=offset, action=action, location=location,
                outcome=outcome, most_important=important,
            )
            return {
                "episodes": [asdict(event) for event in episodes[:limit]],
                "offset": offset,
                "has_more": len(episodes) > limit,
                "facts": [asdict(fact) for fact in store.facts()[:100]],
                "associations": [asdict(item) for item in store.associations()[:100]],
                "stats": asdict(store.stats()),
            }
        except (sqlite3.Error, MemorySchemaError, OSError) as error:
            raise HTTPException(status_code=503, detail=f"Memory unavailable: {error}") from error

    @app.get("/api/memory/{event_id}")
    def memory_detail(event_id: str):
        try:
            store = MemoryStore(database, read_only=True)
            event = store.episode_by_id(event_id, before_world_seconds=float("inf"))
        except (sqlite3.Error, MemorySchemaError, OSError) as error:
            raise HTTPException(status_code=503, detail=f"Memory unavailable: {error}") from error
        if event is None:
            raise HTTPException(status_code=404, detail="Memory not found")
        return asdict(event)

    return app
