"""Shop, lot and neighborhood queries shared by the REST API and the MCP tools."""

from datetime import date
from typing import Any

from sqlalchemy import text

from app.db import engine

# Neighborhoods have no admin boundary yet, so match the dong name inside the address string.
AREA_FILTER = "(jibun_addr ILIKE :pattern OR road_addr ILIKE :pattern)"

PERIOD = text("SELECT min(opened_on), max(greatest(opened_on, closed_on)), count(*) FROM shop")

DATA_INFO = text(
    """
    SELECT (SELECT (max(fetched_at) AT TIME ZONE :tz)::date FROM license_raw) AS fetched_on,
           (SELECT max(greatest(opened_on, closed_on)) FROM shop) AS last_record,
           (SELECT count(*) FROM shop) AS licenses,
           count(*) AS businesses,
           count(*) FILTER (WHERE geom IS NULL) AS unlocated
    FROM business
    """
)


def data_info(tz: str) -> dict[str, Any]:
    """When the data was fetched, its latest date, and how many licenses and businesses it holds."""
    with engine.connect() as conn:
        return dict(conn.execute(DATA_INFO, {"tz": tz}).mappings().one())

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
                'address', coalesce(road_addr, jibun_addr),
                'jibun_key', jibun_key
            )
        )), '[]'::json)
    )
    FROM shop
    WHERE geom IS NOT NULL
      AND opened_on <= :at
      AND (closed_on IS NULL OR closed_on > :at)
    """
)

PLACE_HISTORY = text(
    f"""
    SELECT jibun_key, name, uptae, status, opened_on, closed_on, jibun_addr, road_addr
    FROM shop
    WHERE {AREA_FILTER}
    ORDER BY jibun_key, opened_on
    LIMIT :limit
    """
)

SPOT_HISTORY = text(
    """
    SELECT service || ':' || mgtno AS id, name, uptae, status, opened_on, closed_on,
           jibun_addr, road_addr,
           CASE WHEN closed_on IS NOT NULL
                THEN round(((closed_on - opened_on) / 365.25)::numeric, 1)::float END AS years
    FROM shop
    WHERE jibun_key = :key
    ORDER BY opened_on
    """
)

TREND = text(
    f"""
    WITH events AS (
        SELECT extract(year FROM opened_on)::int AS year, 1 AS opened, 0 AS closed
        FROM shop WHERE {AREA_FILTER} AND opened_on IS NOT NULL
        UNION ALL
        SELECT extract(year FROM closed_on)::int, 0, 1
        FROM shop WHERE {AREA_FILTER} AND closed_on IS NOT NULL
    )
    SELECT year, sum(opened)::int AS opened, sum(closed)::int AS closed
    FROM events
    WHERE (CAST(:start_year AS int) IS NULL OR year >= :start_year)
      AND (CAST(:end_year AS int) IS NULL OR year <= :end_year)
    GROUP BY year
    ORDER BY year
    """
)

UPTAE_MIX = text(
    f"""
    SELECT uptae, count(*)::int AS shops
    FROM shop
    WHERE {AREA_FILTER}
      AND (CAST(:start_year AS int) IS NULL OR extract(year FROM opened_on) >= :start_year)
      AND (CAST(:end_year AS int) IS NULL OR extract(year FROM opened_on) <= :end_year)
    GROUP BY uptae
    ORDER BY shops DESC
    """
)

SUMMARY = text(
    f"""
    SELECT count(*)::int AS total,
           count(*) FILTER (WHERE closed_on IS NULL)::int AS open_now,
           count(*) FILTER (WHERE closed_on IS NOT NULL)::int AS closed,
           round(avg((closed_on - opened_on) / 365.25)
                 FILTER (WHERE closed_on IS NOT NULL), 1)::float AS avg_closed_years
    FROM shop
    WHERE {AREA_FILTER}
    """
)


def _pattern(area: str) -> str:
    return f"%{area.strip()}%"


def shop_period() -> dict[str, Any]:
    with engine.connect() as conn:
        start, end, total = conn.execute(PERIOD).one()
    return {"start": start, "end": end, "total": total}


def shops_at(at: date) -> dict[str, Any]:
    with engine.connect() as conn:
        return conn.execute(SHOPS_AT, {"at": at}).scalar_one()


def place_history(address: str, limit: int = 50) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(PLACE_HISTORY, {"pattern": _pattern(address), "limit": limit}).mappings()
        return [dict(r) for r in rows]


def spot_history(jibun_key: str) -> list[dict[str, Any]]:
    """Return shops that were at the same lot (jibun_key) in license date order."""
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(SPOT_HISTORY, {"key": jibun_key}).mappings()]


def neighborhood_trend(area: str, start_year: int | None = None, end_year: int | None = None) -> dict[str, Any]:
    params = {"pattern": _pattern(area), "start_year": start_year, "end_year": end_year}
    with engine.connect() as conn:
        years = [dict(r) for r in conn.execute(TREND, params).mappings()]
        mix = [dict(r) for r in conn.execute(UPTAE_MIX, params).mappings()]
    return {"area": area, "by_year": years, "uptae_mix": mix}


def area_summary(area: str) -> dict[str, Any]:
    with engine.connect() as conn:
        row = conn.execute(SUMMARY, {"pattern": _pattern(area)}).mappings().one()
    return {"area": area, **row}
