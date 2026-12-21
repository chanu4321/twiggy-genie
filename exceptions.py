"""Error responses as structured JSON, so any client can explain a refusal."""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


async def validation_error_handler(request: Request, exc: RequestValidationError):
    """A bad request body is a 400 with the fields that failed, not FastAPI's default 422."""
    fields = [
        {"field": ".".join(str(p) for p in err["loc"] if p != "body"), "message": err["msg"]}
        for err in exc.errors()
    ]
    return JSONResponse(status_code=400, content={"error": "INVALID_REQUEST", "fields": fields})
