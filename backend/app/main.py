from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI
from sqlalchemy import text

from app.config import settings
from app.db import engine
from app.schema import create_tables


@asynccontextmanager
async def lifespan(_: FastAPI):
    with engine.begin() as conn:
        create_tables(conn)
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
def shop_period() -> dict[str, date | int | None]:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT min(opened_on), max(greatest(opened_on, closed_on)), count(*) FROM shop")
        ).one()
    return {"start": row[0], "end": row[1], "total": row[2]}


SHOPS_AT = text(
    """
    SELECT json_build_object(
        'type', 'FeatureCollection',
        'features', coalesce(json_agg(json_build_object(
            'type', 'Feature',
            'geometry', ST_AsGeoJSON(geom)::json,
            'properties', json_build_object(
                'id', service || ':' || mgtno,
                'name', name,
                'uptae', uptae,
                'status', status,
                'opened_on', opened_on,
                'closed_on', closed_on,
                'address', coalesce(road_addr, jibun_addr)
            )
        )), '[]'::json)
    )
    FROM shop
    WHERE geom IS NOT NULL
      AND opened_on <= :at
      AND (closed_on IS NULL OR closed_on > :at)
    """
)


@app.get("/api/shops")
def shops_at(at: date) -> dict:
    """Return shops open on the date `at` as GeoJSON."""
    with engine.connect() as conn:
        return conn.execute(SHOPS_AT, {"at": at}).scalar_one()
