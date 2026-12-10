"""Administrative boundary queries used to focus the map on Seoul."""

from typing import Any

from sqlalchemy import text

from app.db import engine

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


def region_geo(tolerance: float, padding: float) -> dict[str, Any] | None:
    with engine.connect() as conn:
        if conn.execute(text("SELECT NOT EXISTS (SELECT 1 FROM region)")).scalar_one():
            return None
        return conn.execute(REGION_GEO, {"tolerance": tolerance, "padding": padding}).scalar_one()
