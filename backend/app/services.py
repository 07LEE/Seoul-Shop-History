"""Query functions shared by the REST API and the MCP tools."""

from datetime import date
from typing import Any

from sqlalchemy import text

from app.db import engine

# Neighborhoods have no admin boundary yet, so match the dong name inside the address string.
AREA_FILTER = "(jibun_addr ILIKE :pattern OR road_addr ILIKE :pattern)"

PERIOD = text("SELECT min(opened_on), max(greatest(opened_on, closed_on)), count(*) FROM shop")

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


# ---- District flow ----

DISTRICT_GEO = text(
    """
    SELECT json_build_object(
        'type', 'FeatureCollection',
        'features', coalesce(json_agg(json_build_object(
            'type', 'Feature',
            'id', trdar_cd::bigint,
            'geometry', ST_AsGeoJSON(ST_SimplifyPreserveTopology(geom, :tolerance), 6)::json,
            'properties', json_build_object(
                'trdar_cd', trdar_cd, 'name', name, 'kind', kind_name, 'gu', signgu_name
            )
        )), '[]'::json)
    )
    FROM district
    """
)

REGION_GEO = text(
    """
    WITH gu AS (
        SELECT sgg_name, ST_Union(geom) AS geom FROM region GROUP BY sgg_name
    ), city AS (
        SELECT ST_Union(geom) AS geom FROM gu
    ), box AS (
        SELECT ST_Expand(ST_Envelope(geom), :padding) AS geom FROM city
    )
    SELECT json_build_object(
        'outline', ST_AsGeoJSON(ST_SimplifyPreserveTopology(city.geom, :tolerance), 6)::json,
        'mask', ST_AsGeoJSON(ST_Difference(
            ST_MakeEnvelope(-180, -85, 180, 85, 4326),
            ST_SimplifyPreserveTopology(city.geom, :tolerance)), 6)::json,
        'gu', (SELECT json_build_object('type', 'FeatureCollection', 'features', json_agg(json_build_object(
                  'type', 'Feature',
                  'geometry', ST_AsGeoJSON(ST_SimplifyPreserveTopology(ST_Boundary(gu.geom), :tolerance), 6)::json,
                  'properties', json_build_object('name', gu.sgg_name)))) FROM gu),
        'bounds', json_build_array(ST_XMin(box.geom), ST_YMin(box.geom), ST_XMax(box.geom), ST_YMax(box.geom))
    )
    FROM city, box
    """
)

DISTRICT_YEAR_COLS = """
    trdar_cd, open_start, opened, closed, open_end, net,
    open_rate, close_rate, avg_age_open, avg_life_closed, stage
"""

METRICS_AT = text(
    f"SELECT {DISTRICT_YEAR_COLS} FROM district_year WHERE year = :year AND grp = :grp AND trdar_cd <> 'SEOUL'"
)

METRIC_YEARS = text("SELECT min(year), max(year) FROM district_year")

# Order business groups by Seoul-wide business count in the latest year.
GROUPS = text(
    """
    SELECT grp FROM district_year
    WHERE trdar_cd = 'SEOUL' AND grp <> '전체' AND year = (SELECT max(year) FROM district_year)
    ORDER BY open_end DESC
    """
)

DISTRICT_INFO = text(
    "SELECT trdar_cd, name, kind_name AS kind, signgu_name AS gu, adstrd_name AS dong, area_m2 FROM district WHERE trdar_cd = :cd"
)

TREND = text(
    f"""
    SELECT year, {DISTRICT_YEAR_COLS}
    FROM district_year WHERE trdar_cd IN (:cd, 'SEOUL') AND grp = :grp ORDER BY year
    """
)

GROUP_MIX = text(
    """
    SELECT grp, year, open_end FROM district_year
    WHERE trdar_cd = :cd AND grp <> '전체' AND year IN (:year, :base_year)
    """
)

DISTRICT_SHOPS_AT = text(
    """
    SELECT json_build_object(
        'type', 'FeatureCollection',
        'features', coalesce(json_agg(json_build_object(
            'type', 'Feature',
            'geometry', ST_AsGeoJSON(s.geom)::json,
            'properties', json_build_object(
                'id', s.service || ':' || s.mgtno, 'name', s.name, 'uptae', s.uptae, 'status', s.status,
                'opened_on', s.opened_on, 'closed_on', s.closed_on,
                'address', coalesce(s.road_addr, s.jibun_addr), 'jibun_key', s.jibun_key
            )
        )), '[]'::json)
    )
    FROM shop s JOIN business b ON b.business_id = s.business_id
    WHERE b.trdar_cd = :cd AND s.geom IS NOT NULL
      AND s.opened_on <= :at AND (s.closed_on IS NULL OR s.closed_on > :at)
    """
)


def district_geo(tolerance: float) -> dict[str, Any]:
    with engine.connect() as conn:
        return conn.execute(DISTRICT_GEO, {"tolerance": tolerance}).scalar_one()


def region_geo(tolerance: float, padding: float) -> dict[str, Any] | None:
    with engine.connect() as conn:
        if conn.execute(text("SELECT NOT EXISTS (SELECT 1 FROM region)")).scalar_one():
            return None
        return conn.execute(REGION_GEO, {"tolerance": tolerance, "padding": padding}).scalar_one()


def metric_options() -> dict[str, Any]:
    with engine.connect() as conn:
        start, end = conn.execute(METRIC_YEARS).one()
        groups = conn.execute(GROUPS).scalars().all()
    return {"start_year": start, "end_year": end, "groups": ["전체", *groups]}


def district_metrics(year: int, grp: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(METRICS_AT, {"year": year, "grp": grp}).mappings()]


def district_trend(trdar_cd: str, grp: str, year: int, compare_years: int) -> dict[str, Any] | None:
    with engine.connect() as conn:
        info = conn.execute(DISTRICT_INFO, {"cd": trdar_cd}).mappings().one_or_none()
        if info is None:
            return None
        rows = [dict(r) for r in conn.execute(TREND, {"cd": trdar_cd, "grp": grp}).mappings()]
        base_year = year - compare_years
        mix_rows = conn.execute(GROUP_MIX, {"cd": trdar_cd, "year": year, "base_year": base_year}).mappings().all()
    mix: dict[str, dict[str, int]] = {}
    for r in mix_rows:
        mix.setdefault(r["grp"], {"now": 0, "before": 0})["now" if r["year"] == year else "before"] = r["open_end"]
    return {
        "district": dict(info),
        "trend": [r for r in rows if r["trdar_cd"] == trdar_cd],
        "seoul": [r for r in rows if r["trdar_cd"] == "SEOUL"],
        "mix": {"year": year, "base_year": base_year,
                "groups": sorted(({"grp": g, **v} for g, v in mix.items()), key=lambda x: -x["now"])},
    }


def district_shops_at(trdar_cd: str, at: date) -> dict[str, Any]:
    with engine.connect() as conn:
        return conn.execute(DISTRICT_SHOPS_AT, {"cd": trdar_cd, "at": at}).scalar_one()
