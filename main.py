from contextlib import asynccontextmanager

from fastapi import FastAPI
from mcp.server.transport_security import TransportSecuritySettings

from mcp_server import mcp

# The MCP app answers POST /mcp. Stateless mode: every request stands alone,
# which suits serverless functions where two requests can hit different instances.
mcp_app = mcp.streamable_http_app(
    streamable_http_path="/mcp",
    stateless_http=True,
    json_response=True,
    # Host checks are for servers bound to localhost; the live site has its own domain.
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # The MCP session manager has to be running while the app serves requests.
    async with mcp.session_manager.run():
        yield


app = FastAPI(
    title="Twiggy Genie",
    description="Food ordering API, MCP server and AI agent for Twiggy.",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health")
def health():
    return {"status": "ok"}


# Mounted last: FastAPI's own routes match first, and /mcp falls through to the MCP app.
app.mount("/", mcp_app)
