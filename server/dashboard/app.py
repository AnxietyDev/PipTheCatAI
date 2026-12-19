import asyncio
import hmac
import json
import sqlite3
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from threading import Event, Thread
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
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
    share_token: str | None = None,
    share_origin: str | None = None,
) -> FastAPI:
    if share_token is not None and not share_token:
        raise ValueError("The viewer token must not be empty")
    if share_origin is not None and share_token is None:
        raise ValueError("Remote viewer access requires a token")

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
    if share_origin:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[share_origin],
            allow_methods=["GET"],
            allow_headers=["Authorization"],
        )
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    def valid_token(candidate: str | None) -> bool:
        return share_token is None or (
            isinstance(candidate, str)
            and hmac.compare_digest(candidate.encode("utf-8"), share_token.encode("utf-8"))
        )

    def require_viewer(authorization: str | None = Header(default=None)):
        if share_token is None:
            return
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not valid_token(token):
            raise HTTPException(status_code=401, detail="A valid viewer link is required")

    api = APIRouter(prefix="/api", dependencies=[Depends(require_viewer)])

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(
            STATIC_DIR / "index.html",
            headers={"Cache-Control": "no-cache", "Referrer-Policy": "no-referrer"},
        )

    @api.get("/state")
    def current_state():
        snapshot = state.snapshot()
        return JSONResponse(snapshot, headers={"Cache-Control": "no-store"})

    @app.websocket("/ws")
    async def live_state(websocket: WebSocket):
        origin = websocket.headers.get("origin")
        if origin is not None:
            parsed = urlparse(origin)
            same_origin = (
                parsed.scheme in ("http", "https")
                and parsed.netloc == websocket.headers.get("host")
            )
            if not same_origin and origin != share_origin:
                await websocket.close(code=1008)
                return
        await websocket.accept()
        try:
            if share_token is not None:
                try:
                    authentication = await asyncio.wait_for(websocket.receive_json(), timeout=5)
                except (TimeoutError, ValueError, KeyError):
                    await websocket.close(code=4401)
                    return
                if not isinstance(authentication, dict) or not valid_token(authentication.get("token")):
                    await websocket.close(code=4401)
                    return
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

    @api.get("/memory")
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
            return JSONResponse({
                "episodes": [asdict(event) for event in episodes[:limit]],
                "offset": offset,
                "has_more": len(episodes) > limit,
                "facts": [asdict(fact) for fact in store.facts()[:100]],
                "associations": [asdict(item) for item in store.associations()[:100]],
                "stats": asdict(store.stats()),
            }, headers={"Cache-Control": "no-store"})
        except (sqlite3.Error, MemorySchemaError, OSError) as error:
            raise HTTPException(status_code=503, detail=f"Memory unavailable: {error}") from error

    @api.get("/memory/{event_id}")
    def memory_detail(event_id: str):
        try:
            store = MemoryStore(database, read_only=True)
            event = store.episode_by_id(event_id, before_world_seconds=float("inf"))
        except (sqlite3.Error, MemorySchemaError, OSError) as error:
            raise HTTPException(status_code=503, detail=f"Memory unavailable: {error}") from error
        if event is None:
            raise HTTPException(status_code=404, detail="Memory not found")
        return JSONResponse(asdict(event), headers={"Cache-Control": "no-store"})

    app.include_router(api)
    return app
