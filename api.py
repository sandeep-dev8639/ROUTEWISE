"""FastAPI endpoints for ROUTEWISE."""

import sqlite3
from contextlib import closing
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictStr

import ai
import backend
import db


DATABASE_PATH = db.DB_PATH

app = FastAPI(title="ROUTEWISE API")


@app.exception_handler(RequestValidationError)
async def request_validation_error_response(
    _request: Request,
    _error: RequestValidationError,
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"detail": "Invalid request."},
    )


class RouteComparisonRequest(BaseModel):
    class Config:
        extra = "forbid"

    origin: StrictStr = Field(min_length=1)
    destination: StrictStr = Field(min_length=1)
    priority: Literal["fastest", "cheapest", "fewest_transfers"]


class ChatRequest(BaseModel):
    class Config:
        extra = "forbid"

    chat_id: StrictStr | None = None
    message: StrictStr = Field(min_length=1)
    origin: StrictStr | None = None
    destination: StrictStr | None = None
    priority: Literal["fastest", "cheapest", "fewest_transfers"] | None = None


@app.get("/health")
def health() -> dict[str, str]:
    try:
        db.initialize_database(DATABASE_PATH)
        with closing(db.get_connection(DATABASE_PATH)) as connection:
            connection.execute("SELECT 1").fetchone()
    except sqlite3.Error:
        raise HTTPException(
            status_code=503,
            detail="Database unavailable",
        ) from None

    return {"status": "ok", "database": "ok"}


@app.post("/routes/compare")
def compare_route_request(request: RouteComparisonRequest) -> dict[str, object]:
    if not request.origin.strip() or not request.destination.strip():
        raise HTTPException(status_code=422, detail="Journey fields must not be empty.")

    try:
        db.initialize_database(DATABASE_PATH)
        return backend.compare_routes(
            request.origin,
            request.destination,
            request.priority,
            DATABASE_PATH,
        )
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(
            status_code=500,
            detail="Route comparison failed.",
        ) from None


@app.post("/chat")
def chat(request: ChatRequest) -> dict[str, object]:
    if not request.message.strip():
        raise HTTPException(status_code=422, detail="message must not be empty.")

    route_values = (request.origin, request.destination, request.priority)
    has_route_values = any(value is not None for value in route_values)
    if has_route_values and not all(value is not None for value in route_values):
        raise HTTPException(
            status_code=422,
            detail=(
                "origin, destination, and priority are all required for route "
                "comparison."
            ),
        )

    try:
        db.initialize_database(DATABASE_PATH)
    except sqlite3.Error:
        raise HTTPException(
            status_code=500,
            detail="Chat service unavailable.",
        ) from None

    if request.chat_id is not None:
        try:
            backend.load_messages(request.chat_id, DATABASE_PATH)
        except ValueError as error:
            status_code = 404 if "Unknown chat ID" in str(error) else 422
            raise HTTPException(status_code=status_code, detail=str(error)) from None
        except sqlite3.Error:
            raise HTTPException(
                status_code=500,
                detail="Chat service unavailable.",
            ) from None

    routes: list[dict[str, object]] = []
    tool_used = False
    try:
        if has_route_values:
            route_result = backend.compare_routes(
                request.origin,
                request.destination,
                request.priority,
                DATABASE_PATH,
            )
            routes = route_result["routes"]
            answer = (
                f"{routes[0]['name']} is recommended. "
                f"{route_result['recommendation_reason']}"
            )
            tool_used = True
        else:
            answer, route_result = ai.ask_routewise_with_details(
                request.message,
                DATABASE_PATH,
            )
            if route_result is not None:
                routes = route_result["routes"]
                tool_used = True
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except (ai.AIConfigurationError, ai.AIProviderError):
        raise HTTPException(
            status_code=503,
            detail="AI provider unavailable.",
        ) from None
    except sqlite3.Error:
        raise HTTPException(
            status_code=500,
            detail="Chat service unavailable.",
        ) from None

    try:
        chat_id = request.chat_id
        if chat_id is None:
            chat_id = backend.create_chat(DATABASE_PATH)
        backend.save_message(chat_id, "user", request.message, DATABASE_PATH)
        backend.save_message(chat_id, "assistant", answer, DATABASE_PATH)
    except ValueError as error:
        status_code = 404 if "Unknown chat ID" in str(error) else 422
        raise HTTPException(status_code=status_code, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(
            status_code=500,
            detail="Chat history could not be saved.",
        ) from None

    return {
        "chat_id": chat_id,
        "answer": answer,
        "tool_used": tool_used,
        "routes": routes,
    }
