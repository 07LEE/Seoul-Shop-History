from contextlib import asynccontextmanager
from datetime import date
from typing import Any

from fastapi import FastAPI
from sqlalchemy import text

from app import services
from app.config import settings
from app.db import engine
from app.mcp_server import mcp
from app.schema import create_tables

mcp_app = mcp.streamable_http_app(streamable_http_path="/mcp")


@asynccontextmanager
async def lifespan(_: FastAPI):
    with engine.begin() as conn:
        create_tables(conn)
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="골목 흥망사", lifespan=lifespan)


@app.get("/api/health")
def health() -> dict[str, str]:
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}


@app.get("/api/config")
def config() -> dict[str, str]:
    return {"map_style_url": settings.map_style_url}


@app.get("/api/shops/period")
def shop_period() -> dict[str, Any]:
    return services.shop_period()


@app.get("/api/shops")
def shops_at(at: date) -> dict[str, Any]:
    """Return shops open on the date `at` as GeoJSON."""
    return services.shops_at(at)


@app.get("/api/places/history")
def place_history(key: str) -> list[dict[str, Any]]:
    """History of shops at the same lot. `key` is shop.jibun_key."""
    return services.spot_history(key)


# Of the requests not matched by an API route, the MCP server takes /mcp.
app.mount("/", mcp_app)
