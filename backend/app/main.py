from contextlib import asynccontextmanager
from datetime import date
from typing import Any

from fastapi import FastAPI, HTTPException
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
def config() -> dict[str, Any]:
    return {
        "map_style_url": settings.map_style_url,
        "flow_default_start_year": settings.flow_default_start_year,
        **services.metric_options(),
    }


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


@app.get("/api/region/geo")
def region_geo() -> dict[str, Any]:
    """Seoul outline, a mask covering everything outside Seoul, gu boundaries and the map pan bounds."""
    geo = services.region_geo(settings.district_simplify_tolerance, settings.map_bounds_padding)
    if geo is None:
        raise HTTPException(status_code=404, detail="Administrative boundaries are not loaded")
    return geo


@app.get("/api/districts/geo")
def district_geo() -> dict[str, Any]:
    """District boundaries as GeoJSON. The feature id is the numeric district code, so the map can recolor via feature-state."""
    return services.district_geo(settings.district_simplify_tolerance)


@app.get("/api/districts/metrics")
def district_metrics(year: int, grp: str = "전체") -> list[dict[str, Any]]:
    """Per-district metrics for `year` and business group `grp`."""
    return services.district_metrics(year, grp)


@app.get("/api/districts/{trdar_cd}/trend")
def district_trend(trdar_cd: str, year: int, grp: str = "전체") -> dict[str, Any]:
    """Yearly metrics of one district, Seoul-wide values for the same years, and the group mix in `year` versus some years earlier."""
    result = services.district_trend(trdar_cd, grp, year, settings.mix_compare_years)
    if result is None:
        raise HTTPException(status_code=404, detail="District not found")
    return result


@app.get("/api/districts/{trdar_cd}/shops")
def district_shops(trdar_cd: str, at: date) -> dict[str, Any]:
    """Shops in the district that were open on the date `at`."""
    return services.district_shops_at(trdar_cd, at)


# Of the requests not matched by an API route, the MCP server takes /mcp.
app.mount("/", mcp_app)
