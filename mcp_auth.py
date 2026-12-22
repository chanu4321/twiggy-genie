"""The bearer-token check in front of /mcp. No valid token, no tool runs.

It wraps the MCP app as plain ASGI middleware: it reads the Authorization header,
looks the token's hash up in api_tokens, and either answers 401 itself or passes
the request on with the user's id attached. The tools never see a token.
"""

import json
from contextvars import ContextVar

from anyio import to_thread
from sqlmodel import Session

from auth import user_from_api_token
from database import get_engine

# The user whose token came with the current /mcp request. Set here, read by the tools.
current_user_id: ContextVar[int | None] = ContextVar("current_user_id", default=None)


def _user_id_for(token: str) -> int | None:
    with Session(get_engine()) as session:
        user = user_from_api_token(session, token)
        return user.id if user else None


def bearer_token(headers: list[tuple[bytes, bytes]]) -> str | None:
    """The token from 'Authorization: Bearer <token>', or None."""
    for name, value in headers:
        if name.lower() == b"authorization":
            scheme, _, token = value.decode("latin-1").partition(" ")
            if scheme.lower() == "bearer" and token.strip():
                return token.strip()
    return None


async def _unauthorized(send) -> None:
    body = json.dumps({
        "error": "UNAUTHORIZED",
        "message": "Send 'Authorization: Bearer <token>'. Get a token from POST /api/eval/token or your profile page.",
    }).encode()
    await send({
        "type": "http.response.start",
        "status": 401,
        "headers": [
            (b"content-type", b"application/json"),
            (b"www-authenticate", b'Bearer realm="twiggy-mcp"'),
        ],
    })
    await send({"type": "http.response.body", "body": body})


class BearerAuth:
    """ASGI middleware: every request under /mcp needs a valid, unrevoked API token."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/mcp"):
            await self.app(scope, receive, send)
            return

        token = bearer_token(scope["headers"])
        # The database lookup is blocking, so it runs on a worker thread.
        user_id = await to_thread.run_sync(_user_id_for, token) if token else None
        if user_id is None:
            await _unauthorized(send)
            return

        reset = current_user_id.set(user_id)
        try:
            await self.app(scope, receive, send)
        finally:
            current_user_id.reset(reset)
