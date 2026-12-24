"""Genie's chat page, its streamed replies, and live order tracking."""

import asyncio
import json

from anyio import to_thread
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlmodel import Session

from auth import optional_user, require_user, token_user
from commerce import orders as order_service
from commerce.cart import cart_view
from commerce.errors import CommerceError
from commerce.simulator import sim_speed
from database import get_engine
from genie import memory
from genie.agent import run_turn
from models import User

router = APIRouter(tags=["genie"])
templates = Jinja2Templates(directory="templates")

SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
TRACK_SECONDS = 50  # one tracking stream; the browser reconnects after it (serverless time limits)
KEEP_ALIVE_SECONDS = 10  # while the model thinks nothing else is sent, and phones cut a silent connection
KEEP_ALIVE = ": keep-alive\n\n"  # an SSE comment line: browsers and the page's reader skip it


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, separators=(',', ':'))}\n\n"


async def with_keep_alive(source, every: float = KEEP_ALIVE_SECONDS):
    """Pass through each item of an async generator, and yield KEEP_ALIVE whenever `every` seconds go by
    without one. One task runs the whole generator and hands items over a queue, so the generator keeps
    its own context (the user id the MCP tools read) from start to end. Waiting on the queue is what
    times out, never the generator itself."""
    queue: asyncio.Queue = asyncio.Queue()
    finished = object()

    async def pump():
        try:
            async for item in source:
                await queue.put(item)
        except Exception as exc:  # hand it to the reader, which re-raises it in the stream
            await queue.put(exc)
        await queue.put(finished)

    worker = asyncio.create_task(pump())
    try:
        while True:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=every)
            except asyncio.TimeoutError:
                yield KEEP_ALIVE
                continue
            if item is finished:
                return
            if isinstance(item, Exception):
                raise item
            yield item
    finally:
        if not worker.done():
            worker.cancel()


@router.get("/genie", response_class=HTMLResponse)
def genie_page(request: Request, user: User | None = Depends(optional_user)):
    if user is None:
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(request, "genie.html", {"user": user})


@router.get("/genie/history")
def genie_history(user: User = Depends(require_user)):
    with Session(get_engine()) as s:
        try:
            cart = cart_view(s, user.id).model_dump()
        except CommerceError:
            cart = None
    state = memory.get_state(user.id)
    return {"messages": memory.visible_history(user.id), "cart": cart,
            "pending_preview": state["pending_preview"], "limit": memory.daily_limit(),
            "used": memory.messages_today(user.id)}


class ChatIn(BaseModel):
    message: str = Field(default="", max_length=2000)
    confirm_id: str | None = Field(default=None, max_length=64)


@router.post("/genie/chat")
async def genie_chat(body: ChatIn, user: User = Depends(require_user)):
    """One turn, streamed as server-sent events: text, tool cards, cart, preview, order, done."""
    async def events():
        try:
            async for event in with_keep_alive(run_turn(user.id, body.message, confirm_id=body.confirm_id)):
                yield event if event == KEEP_ALIVE else _sse(event)
        except Exception as exc:  # the stream has started, so report the failure inside it
            yield _sse({"type": "error", "message": "Something went wrong on our side.", "detail": type(exc).__name__})
            yield _sse({"type": "done"})
    return StreamingResponse(events(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.post("/api/agent/chat")
async def agent_chat(body: ChatIn, user: User = Depends(token_user)):
    """Genie without the page, for the eval script: the same turn, with a bearer token, all events at once."""
    events = [event async for event in run_turn(user.id, body.message, confirm_id=body.confirm_id)]
    return {"events": events}


@router.post("/genie/clear")
def genie_clear(user: User = Depends(require_user)):
    memory.clear_chat(user.id)
    return {"ok": True}


def _summary(user_id: int, order_id: int) -> dict:
    with Session(get_engine()) as s:
        return order_service.track_order(s, user_id, order_id).model_dump()


@router.get("/genie/track/{order_id}")
async def genie_track(order_id: int, user: User = Depends(require_user)):
    """Live tracking: a status event whenever the order moves, until it is delivered or cancelled."""
    async def events():
        yield "retry: 3000\n\n"
        last, waited = None, 0.0
        while waited <= TRACK_SECONDS:
            try:
                summary = await to_thread.run_sync(_summary, user.id, order_id)
            except CommerceError as exc:
                yield _sse({"type": "error", **exc.to_dict()})
                return
            if summary["status"] != last:
                last = summary["status"]
                yield _sse({"type": "status", "order": summary})
            if last in ("DELIVERED", "CANCELLED"):
                yield _sse({"type": "end"})
                return
            step = max(1.0, 5.0 / sim_speed())
            await asyncio.sleep(step)
            waited += step
    return StreamingResponse(events(), media_type="text/event-stream", headers=SSE_HEADERS)
