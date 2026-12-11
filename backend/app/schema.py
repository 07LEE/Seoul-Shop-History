from sqlalchemy import Connection, text

DDL = [
    "CREATE EXTENSION IF NOT EXISTS postgis",
    # When data was last loaded or aggregated; API caches follow it (see app/cache.py).
    "CREATE TABLE IF NOT EXISTS data_version (id smallint PRIMARY KEY, updated_at timestamptz NOT NULL)",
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
    # Nothing searches shops by location (businesses carry the location used for districts and cells).
    "DROP INDEX IF EXISTS shop_geom_idx",
    "CREATE INDEX IF NOT EXISTS shop_jibun_key_idx ON shop (jibun_key)",
    "CREATE INDEX IF NOT EXISTS shop_period_idx ON shop (opened_on, closed_on)",
    # Id that merges relicenses after an owner change into one business: the first shop's "service:mgtno".
    "ALTER TABLE shop ADD COLUMN IF NOT EXISTS business_id text",
    "CREATE INDEX IF NOT EXISTS shop_business_idx ON shop (business_id)",
    """
    CREATE TABLE IF NOT EXISTS business (
        business_id text PRIMARY KEY,
        name text,
        uptae text,
        opened_on date,
        closed_on date,
        jibun_key text,
        geom geometry(Point, 4326),
        shops int NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS business_geom_idx ON business USING gist (geom)",
    "CREATE INDEX IF NOT EXISTS business_period_idx ON business (opened_on, closed_on)",
    # Commercial district areas from the Seoul district analysis service (alley, developed, traditional market, tourist zone).
    """
    CREATE TABLE IF NOT EXISTS district (
        trdar_cd text PRIMARY KEY,
        name text NOT NULL,
        kind_cd text,
        kind_name text,
        signgu_cd text,
        signgu_name text,
        adstrd_cd text,
        adstrd_name text,
        area_m2 numeric,
        geom geometry(MultiPolygon, 4326) NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS district_geom_idx ON district USING gist (geom)",
    # Administrative dong boundaries, used to dim everything outside Seoul and draw gu boundaries.
    """
    CREATE TABLE IF NOT EXISTS region (
        adm_cd text PRIMARY KEY,
        name text NOT NULL,
        sgg_cd text NOT NULL,
        sgg_name text NOT NULL,
        geom geometry(MultiPolygon, 4326) NOT NULL
    )
    """,
    "ALTER TABLE business ADD COLUMN IF NOT EXISTS trdar_cd text",
    "CREATE INDEX IF NOT EXISTS business_trdar_idx ON business (trdar_cd)",
    # H3 hexagon cell of each business with a location, one row per resolution.
    """
    CREATE TABLE IF NOT EXISTS business_cell (
        business_id text NOT NULL,
        res smallint NOT NULL,
        cell text NOT NULL,
        PRIMARY KEY (business_id, res)
    )
    """,
    "CREATE INDEX IF NOT EXISTS business_cell_cell_idx ON business_cell (res, cell)",
]


def create_tables(conn: Connection) -> None:
    for stmt in DDL:
        conn.execute(text(stmt))
