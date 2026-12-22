"""Talk to /mcp with the MCP SDK's own client, inside the test process.

The SDK client speaks HTTP through an httpx2 AsyncClient. This transport hands each
request to FastAPI's TestClient instead of the network, so the tests go through the
real app: BearerAuth, the MCP route, the tools and the database.
"""

from contextlib import asynccontextmanager

import anyio
import httpx2
from mcp.client.client import Client
from mcp.client.streamable_http import streamable_http_client


class TestClientTransport(httpx2.AsyncBaseTransport):
    def __init__(self, test_client):
        self.test_client = test_client

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        body = await request.aread()
        r = await anyio.to_thread.run_sync(lambda: self.test_client.request(
            request.method, str(request.url), headers=dict(request.headers), content=body,
        ))
        return httpx2.Response(r.status_code, headers=r.headers.multi_items(), content=r.content)


@asynccontextmanager
async def mcp_session(test_client, token: str | None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    http = httpx2.AsyncClient(transport=TestClientTransport(test_client), headers=headers)
    async with http, Client(streamable_http_client("http://testserver/mcp", http_client=http)) as client:
        yield client
