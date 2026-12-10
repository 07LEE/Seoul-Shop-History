from sqlalchemy import Connection, text

DDL = [
    "CREATE EXTENSION IF NOT EXISTS postgis",
    """
    CREATE TABLE IF NOT EXISTS license_raw (
        service text NOT NULL,
        mgtno text NOT NULL,
        data jsonb NOT NULL,
        fetched_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (service, mgtno)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS shop (
        service text NOT NULL,
        mgtno text NOT NULL,
        name text,
        uptae text,
        status text,
        opened_on date,
        closed_on date,
        jibun_addr text,
        road_addr text,
        area numeric,
        geom geometry(Point, 4326),
        PRIMARY KEY (service, mgtno)
    )
    """,
    # Lot address without floor or building name ("city gu dong lot"). Key for grouping shops at the same spot.
    "ALTER TABLE shop ADD COLUMN IF NOT EXISTS jibun_key text",
    "CREATE INDEX IF NOT EXISTS shop_geom_idx ON shop USING gist (geom)",
    "CREATE INDEX IF NOT EXISTS shop_jibun_key_idx ON shop (jibun_key)",
    "CREATE INDEX IF NOT EXISTS shop_period_idx ON shop (opened_on, closed_on)",
]


def create_tables(conn: Connection) -> None:
    for stmt in DDL:
        conn.execute(text(stmt))
