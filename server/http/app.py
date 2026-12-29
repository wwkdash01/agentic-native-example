"""Loopback-only demo. The identity switcher is not a production login."""
import asyncio
import json
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from demo.client import run
from server.domain.checklist import (
    Checklist, Conflict, Draft, Input, OperationId, OperationMissing, ROOT, User, Version,
    initialize, open_session, session_user, transaction,
)


@asynccontextmanager
async def lifespan(app):
    initialize()
    yield


app = FastAPI(lifespan=lifespan)
COOKIE = "checklist_demo"


class Switch(Input):
    user: User


class Save(Draft):
    version: Version | None = None


class Action(Input):
    version: Version


class Demo(Input):
    mode: Literal["query", "preview", "create"]
    operation_id: OperationId


async def domain_error(request, exc):
    status = {PermissionError: 403, OperationMissing: 404, Conflict: 409}[type(exc)]
    return JSONResponse({"detail": str(exc)}, status_code=status)


for error in (PermissionError, Conflict, OperationMissing):
    app.add_exception_handler(error, domain_error)


def current(request: Request):
    token = request.cookies.get(COOKIE)
    with transaction() as db:
        user = session_user(db, token)
    if request.method == "POST" and request.headers.get("X-Demo-User") != user:
        raise PermissionError("当前页面身份已改变，请刷新")
    return Checklist(user, token)


def start(response, user, previous=None):
    token = open_session(user, previous)
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", path="/api")
    return Checklist(user, token)


@app.get("/api/state")
def state(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        return current(request).snapshot()
    except PermissionError:
        return start(response, "alice").snapshot()


@app.post("/api/switch")
def switch(body: Switch, response: Response, store=Depends(current)):
    return start(response, body.user, store.session).snapshot()


async def snapshots(store):
    previous = None
    while True:
        try:
            snapshot = await asyncio.to_thread(store.snapshot)
        except PermissionError:
            return
        if snapshot != previous:
            yield "data: " + json.dumps(snapshot, ensure_ascii=False) + "\n\n"
            previous = snapshot
        await asyncio.sleep(0.35)


@app.get("/api/events")
def events(store=Depends(current)):
    return StreamingResponse(snapshots(store), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.post("/api/items")
def create(body: Save, store=Depends(current)):
    return store.create(body, body.version)


@app.post("/api/operations/{operation_id}/{action}")
def decide(operation_id: OperationId, action: Literal["confirm", "takeover", "cancel"],
           body: Action, store=Depends(current)):
    return store.transition(operation_id, action, body.version)


@app.get("/api/operations/{operation_id}")
def get_operation(operation_id: OperationId, response: Response, store=Depends(current)):
    response.headers["Cache-Control"] = "no-store"
    return store.receipt(operation_id)


@app.post("/api/demo")
async def demo(body: Demo, store=Depends(current)):
    try:
        async with asyncio.timeout(15):
            result = await run(store.owner, body.mode, body.operation_id, store.session)
    except TimeoutError:
        raise HTTPException(504, "调用超时，请按原操作号查证") from None
    if body.mode == "query":
        return {"message": f"查到 {len(result['items'])} 条清单记录，未写入数据。"}
    status = result["status"]
    return {"message": {"pending": "已准备预览，请确认或接手。", "taken": "已交由本人编辑。",
                        "committed": "已保存到个人清单。", "cancelled": "已取消。"}[status]}


web = ROOT / "web" / "dist"
if web.is_dir():
    app.mount("/", StaticFiles(directory=web, html=True))
