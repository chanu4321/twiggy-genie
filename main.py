from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy import func
from sqlmodel import Session, select

from database import get_engine
from commerce.errors import CommerceError
from exceptions import commerce_error_handler, validation_error_handler
from mcp_auth import BearerAuth
from mcp_server import mcp
from models import Dish, Restaurant
from routes import api, commerce, eval_token, genie, pages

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
app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(CommerceError, commerce_error_handler)
app.mount("/static", StaticFiles(directory="static"), name="static")

app.include_router(pages.router)
app.include_router(api.router)
app.include_router(commerce.router)
app.include_router(eval_token.router)
app.include_router(genie.router)


@app.get("/health")
def health():
    """Is the app up, and can it reach a seeded database? Shows counts only, never connection details."""
    try:
        with Session(get_engine()) as session:
            restaurants = session.exec(select(func.count()).select_from(Restaurant)).one()
            dishes = session.exec(select(func.count()).select_from(Dish)).one()
        return {"status": "ok", "database": "ok", "restaurants": restaurants, "dishes": dishes}
    except Exception as exc:  # the app is up even when the database isn't
        return {"status": "ok", "database": "error", "error": type(exc).__name__}


# Mounted last: FastAPI's own routes match first, and /mcp falls through to the MCP app,
# behind the bearer-token check.
app.mount("/", BearerAuth(mcp_app))
