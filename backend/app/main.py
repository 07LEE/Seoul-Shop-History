from contextlib import asynccontextmanager
from datetime import date
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from sqlalchemy import text

from app import cache
from app.services import cells, districts, region, shops, story
from app.config import CollectSettings, GridSettings, MetricSettings, ScheduleSettings, StorySettings, settings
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

# Not tied to the loaded data.
UNCACHED = {"/api/health"}


@app.middleware("http")
async def revalidate(request: Request, call_next):
    """Data API answers change only when data is reloaded: answer 304 to a browser that already has this version."""
    path = request.url.path
    if request.method != "GET" or not path.startswith("/api/") or path in UNCACHED:
        return await call_next(request)
    tag = cache.etag(await run_in_threadpool(cache.version), f"{path}?{request.url.query}")
    headers = {"ETag": tag, "Cache-Control": "no-cache"}
    if cache.matches(request.headers.get("if-none-match"), tag):
        return Response(status_code=304, headers=headers)
    response = await call_next(request)
    if response.status_code == 200:
        response.headers.update(headers)
    return response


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
        **districts.metric_options(),
        "survival": {
            "years": settings.survival_years,
            "window_years": settings.survival_window_years,
            "min_opened": settings.survival_min_opened,
            "few_below": settings.survival_prior_min_opened,
        },
        "data": cache.memo("data_info", lambda: shops.data_info(ScheduleSettings().collect_tz)),
        # Counting rules the "how we counted" panel explains.
        "method": {
            "succession_max_gap_days": CollectSettings().succession_max_gap_days,
            "survival_min_days": MetricSettings().survival_min_days,
            "bulk_close_min": MetricSettings().bulk_close_min,
            "collect_every_days": ScheduleSettings().collect_every_days,
        },
    }


@app.get("/api/places/history")
def place_history(key: str) -> list[dict[str, Any]]:
    """History of shops at the same lot. `key` is shop.jibun_key."""
    return shops.spot_history(key)


@app.get("/api/region/geo")
def region_geo() -> dict[str, Any]:
    """Seoul outline, a mask covering everything outside Seoul, gu boundaries and the map pan bounds."""
    geo = cache.memo("region_geo", lambda: region.region_geo(settings.district_simplify_tolerance, settings.map_bounds_padding))
    if geo is None:
        raise HTTPException(status_code=404, detail="Administrative boundaries are not loaded")
    return geo


@app.get("/api/districts/geo")
def district_geo() -> dict[str, Any]:
    """District boundaries as GeoJSON. The feature id is the numeric district code, so the map can recolor via feature-state."""
    return cache.memo("district_geo", lambda: districts.district_geo(settings.district_simplify_tolerance))


@app.get("/api/districts/metrics")
def district_metrics(year: int, grp: str = "전체") -> list[dict[str, Any]]:
    """Per-district metrics for `year` and business group `grp`."""
    return districts.district_metrics(year, grp, settings.rate_min_base)


@app.get("/api/districts/{trdar_cd}/trend")
def district_trend(trdar_cd: str, year: int, grp: str = "전체") -> dict[str, Any]:
    """Yearly metrics of one district, Seoul-wide values for the same years, and the group mix in `year` versus some years earlier."""
    result = districts.district_trend(trdar_cd, grp, year, settings.mix_compare_years, settings.rate_min_base)
    if result is None:
        raise HTTPException(status_code=404, detail="District not found")
    return result


@app.get("/api/districts/{trdar_cd}/shops")
def district_shops(trdar_cd: str, at: date) -> dict[str, Any]:
    """Shops in the district that were open on the date `at`."""
    return districts.district_shops_at(trdar_cd, at)


SURVIVAL = {
    "years": settings.survival_years,
    "window_years": settings.survival_window_years,
    "prior_min_opened": settings.survival_prior_min_opened,
}


@app.get("/api/cells/metrics")
def cell_metrics(res: int, year: int, grp: str = "전체") -> list[dict[str, Any]]:
    """Per-cell metrics for one H3 resolution, `year` and business group `grp`, with each cell's name."""
    return cells.cell_metrics(res, year, grp, settings.rate_min_base)


@app.get("/api/cells/survival")
def cell_survival(grp: str = "전체") -> dict[str, Any]:
    """Share of businesses still open after SURVIVAL_YEARS, per cell of the coarsest resolution, for the recent opening years."""
    res = min(GridSettings().resolutions)
    return cells.cell_survival(res, grp, settings.survival_window_years, settings.survival_min_opened, settings.survival_prior_min_opened)


@app.get("/api/cells/search")
def cell_search(q: str) -> list[dict[str, Any]]:
    """Cells of the coarsest resolution whose gu/dong name contains `q`, busiest first."""
    q = q.strip()
    return cells.find_cells(q, min(GridSettings().resolutions), settings.search_limit) if q else []


@app.get("/api/cells/{cell}/trend")
def cell_trend(cell: str, grp: str = "전체") -> dict[str, Any]:
    result = cells.cell_trend(cell, grp)
    if result is None:
        raise HTTPException(status_code=404, detail="Cell not found")
    return result


@app.get("/api/cells/{cell}/outlook")
def cell_outlook(cell: str, grp: str = "전체") -> dict[str, Any]:
    result = cells.outlook(cell, grp, settings.outlook_recent_years, settings.outlook_close_years,
                           settings.survival_window_years, settings.survival_min_opened, settings.survival_prior_min_opened)
    if result is None:
        raise HTTPException(status_code=404, detail="cell not found")
    return result


@app.get("/api/cells/{cell}/survival")
def cell_survival_detail(cell: str) -> dict[str, Any]:
    """Survival rate of each business group in one cell, next to the Seoul rate of the group."""
    result = cells.cell_survival_detail(cell, settings.survival_window_years, settings.survival_min_opened, settings.survival_prior_min_opened)
    if result is None:
        raise HTTPException(status_code=404, detail="Cell not found")
    return result


@app.get("/api/seoul/flow")
def seoul_flow(grp: str = "전체") -> dict[str, Any]:
    """Yearly and monthly openings and closings of all of Seoul, and the survival rate of each opening year."""
    return cells.seoul_flow(grp)


@app.get("/api/story")
def story_numbers() -> dict[str, Any]:
    """Every figure the story slides quote."""
    return cache.memo("story", lambda: story.story(StorySettings(), GridSettings().resolutions, settings.flow_default_start_year, settings.rate_min_base, SURVIVAL))


# Of the requests not matched by an API route, the MCP server takes /mcp.
app.mount("/", mcp_app)
