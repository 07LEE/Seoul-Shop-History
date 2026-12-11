"""Fetch license data from Seoul Open Data Plaza, store it in license_raw and refine it into the shop table.

Run: python -m app.collect
Refine again without fetching: python -m app.collect --refresh-only
"""

import argparse
import json
import logging
import urllib.request

from sqlalchemy import Connection, text

from app.config import CollectSettings, GridSettings, MetricSettings
from app.db import engine
from app.grid import assign_cells
from app.metrics import build_metrics
from app.schema import create_tables

log = logging.getLogger("collect")

UPSERT_RAW = text(
    """
    INSERT INTO license_raw (service, mgtno, data, fetched_at)
    VALUES (:service, :mgtno, CAST(:data AS jsonb), now())
    ON CONFLICT (service, mgtno) DO UPDATE
    SET data = EXCLUDED.data, fetched_at = EXCLUDED.fetched_at
    """
)

# Source strings come with trailing spaces, so trim them and turn empty values into NULL.
REFRESH_SHOP = text(
    """
    WITH src AS (
        SELECT service, mgtno,
               nullif(trim(data->>'BPLCNM'), '') AS name,
               nullif(trim(data->>'UPTAENM'), '') AS uptae,
               nullif(trim(data->>'TRDSTATENM'), '') AS status,
               nullif(trim(data->>'APVPERMYMD'), '') AS opened,
               nullif(trim(data->>'DCBYMD'), '') AS closed,
               nullif(trim(data->>'SITEWHLADDR'), '') AS jibun_addr,
               nullif(trim(data->>'RDNWHLADDR'), '') AS road_addr,
               nullif(replace(trim(data->>'SITEAREA'), ',', ''), '') AS area,
               nullif(trim(data->>'X'), '') AS x,
               nullif(trim(data->>'Y'), '') AS y
        FROM license_raw
        WHERE service = :service
    )
    INSERT INTO shop (service, mgtno, name, uptae, status, opened_on, closed_on,
                      jibun_addr, jibun_key, road_addr, area, geom)
    SELECT service, mgtno, name, uptae, status,
           CASE WHEN opened ~ '^\\d{4}-\\d{2}-\\d{2}$' THEN opened::date END,
           CASE WHEN closed ~ '^\\d{4}-\\d{2}-\\d{2}$' THEN closed::date END,
           jibun_addr,
           substring(jibun_addr FROM '^(\\S+ \\S+ \\S+ (산 ?)?\\d+(?:-\\d+)?)'),
           road_addr,
           CASE WHEN area ~ '^\\d*\\.?\\d+$' THEN area::numeric END,
           CASE WHEN x ~ '^\\d+(\\.\\d+)?$' AND y ~ '^\\d+(\\.\\d+)?$'
                THEN ST_Transform(ST_SetSRID(ST_MakePoint(x::float8, y::float8), :srid), 4326)
           END
    FROM src
    ON CONFLICT (service, mgtno) DO UPDATE SET
        name = EXCLUDED.name, uptae = EXCLUDED.uptae, status = EXCLUDED.status,
        opened_on = EXCLUDED.opened_on, closed_on = EXCLUDED.closed_on,
        jibun_addr = EXCLUDED.jibun_addr, jibun_key = EXCLUDED.jibun_key, road_addr = EXCLUDED.road_addr,
        area = EXCLUDED.area, geom = EXCLUDED.geom
    -- An update writes a new row version, so rows that did not change are left alone and the table does not bloat.
    WHERE (shop.name, shop.uptae, shop.status, shop.opened_on, shop.closed_on, shop.jibun_addr, shop.jibun_key,
           shop.road_addr, shop.area, shop.geom)
          IS DISTINCT FROM (EXCLUDED.name, EXCLUDED.uptae, EXCLUDED.status, EXCLUDED.opened_on, EXCLUDED.closed_on,
           EXCLUDED.jibun_addr, EXCLUDED.jibun_key, EXCLUDED.road_addr, EXCLUDED.area, EXCLUDED.geom)
    """
)


def fetch_page(cfg: CollectSettings, service: str, start: int, end: int) -> tuple[int, list[dict]]:
    url = f"{cfg.seoul_api_url.rstrip('/')}/{cfg.seoul_api_key}/json/{service}/{start}/{end}/"
    with urllib.request.urlopen(url, timeout=60) as res:
        body = json.loads(res.read().decode("utf-8"))
    if service not in body:
        result = body.get("RESULT", {})
        if result.get("CODE") == "INFO-200":
            return 0, []
        raise RuntimeError(f"{service} {start}-{end}: {result.get('CODE')} {result.get('MESSAGE')}")
    data = body[service]
    code = data["RESULT"]["CODE"]
    if code != "INFO-000":
        raise RuntimeError(f"{service} {start}-{end}: {code} {data['RESULT']['MESSAGE']}")
    return int(data["list_total_count"]), data["row"]


def collect_service(conn: Connection, cfg: CollectSettings, service: str) -> int:
    start, saved, total = 1, 0, None
    while True:
        end = start + cfg.seoul_api_page_size - 1
        if cfg.seoul_api_max_rows is not None:
            end = min(end, cfg.seoul_api_max_rows)
        if end < start or (total is not None and start > total):
            break
        total, rows = fetch_page(cfg, service, start, end)
        if not rows:
            break
        conn.execute(
            UPSERT_RAW,
            [{"service": service, "mgtno": r["MGTNO"], "data": json.dumps(r, ensure_ascii=False)} for r in rows],
        )
        conn.commit()
        saved += len(rows)
        log.info("%s saved %d-%d (total %d)", service, start, end, total)
        start = end + 1
    refresh_service(conn, cfg, service)
    return saved


# Commercial district containing a business location. Where districts overlap, pick the smaller (more specific) one.
DISTRICT_OF = """(
    SELECT d.trdar_cd FROM district d
    WHERE ST_Contains(d.geom, {geom})
    ORDER BY d.area_m2 NULLS LAST
    LIMIT 1
)"""

# After districts are reloaded. Only businesses whose district changed are rewritten.
ASSIGN_DISTRICT = f"""
    UPDATE business b SET trdar_cd = n.trdar_cd
    FROM (SELECT business_id, {DISTRICT_OF.format(geom="geom")} AS trdar_cd FROM business WHERE geom IS NOT NULL) n
    WHERE b.business_id = n.business_id AND b.trdar_cd IS DISTINCT FROM n.trdar_cd
"""

# At the same lot with the same business type, the next shop got its license right after the previous one closed (within :gap days)
# and, if the area or the name also matches, only the owner changed. Large buildings hold many shops on one lot,
# so without the area/name condition most pairs would be coincidental matches.
# An area of 0 or a meaningless name such as "." is not evidence even when equal.
# Each shop links to at most one predecessor and one successor (closest date first).
# Shops whose links form a cycle with no starting point stay unmerged, each as its own business.
LINK_SUCCESSION = [
    "DROP TABLE IF EXISTS succession_edge",
    """
    CREATE TEMP TABLE succession_edge AS
    WITH cand AS (
        SELECT a.service || ':' || a.mgtno AS pred, b.service || ':' || b.mgtno AS succ,
               abs(b.opened_on - a.closed_on) AS gap, coalesce(a.area = b.area, false) AS same_area
        FROM shop a
        JOIN shop b ON a.jibun_key = b.jibun_key AND a.uptae = b.uptae
         AND a.closed_on IS NOT NULL
         AND b.opened_on BETWEEN a.closed_on - 1 AND a.closed_on + :gap
         AND ((a.area > 0 AND a.area = b.area)
              OR (length(regexp_replace(a.name, '[^[:alnum:]가-힣]', '', 'g')) >= 2 AND a.name = b.name))
         AND (a.service, a.mgtno) <> (b.service, b.mgtno)
    ),
    best_pred AS (
        SELECT DISTINCT ON (succ) pred, succ, gap, same_area
        FROM cand ORDER BY succ, gap, same_area DESC, pred
    )
    SELECT DISTINCT ON (pred) pred, succ
    FROM best_pred ORDER BY pred, gap, same_area DESC, succ
    """,
    """
    WITH RECURSIVE chain AS (
        SELECT s.service || ':' || s.mgtno AS id, s.service || ':' || s.mgtno AS root, 0 AS depth
        FROM shop s
        WHERE NOT EXISTS (SELECT 1 FROM succession_edge e WHERE e.succ = s.service || ':' || s.mgtno)
        UNION ALL
        SELECT e.succ, c.root, c.depth + 1
        FROM chain c JOIN succession_edge e ON e.pred = c.id
        WHERE c.depth < 100
    )
    -- A shop no chain reaches (in a cycle) is its own business. Only shops whose business changed are rewritten.
    UPDATE shop SET business_id = n.business_id
    FROM (
        SELECT s.service, s.mgtno, coalesce(c.root, s.service || ':' || s.mgtno) AS business_id
        FROM shop s LEFT JOIN chain c ON c.id = s.service || ':' || s.mgtno
    ) n
    WHERE shop.service = n.service AND shop.mgtno = n.mgtno AND shop.business_id IS DISTINCT FROM n.business_id
    """,
    "TRUNCATE business",
    f"""
    INSERT INTO business (business_id, name, uptae, opened_on, closed_on, jibun_key, geom, shops, trdar_cd)
    SELECT m.*, {DISTRICT_OF.format(geom="m.geom")}
    FROM (
        SELECT business_id,
               (array_agg(name ORDER BY opened_on DESC))[1] AS name,
               (array_agg(uptae ORDER BY opened_on DESC))[1] AS uptae,
               min(opened_on) AS opened_on,
               CASE WHEN bool_or(closed_on IS NULL) THEN NULL ELSE max(closed_on) END AS closed_on,
               (array_agg(jibun_key ORDER BY opened_on DESC))[1] AS jibun_key,
               (array_agg(geom ORDER BY opened_on DESC) FILTER (WHERE geom IS NOT NULL))[1] AS geom,
               count(*) AS shops
        FROM shop
        GROUP BY business_id
    ) m
    """,
]


def link_businesses(conn: Connection, cfg: CollectSettings) -> None:
    for stmt in LINK_SUCCESSION:
        conn.execute(text(stmt), {"gap": cfg.succession_max_gap_days})
    conn.commit()


def refresh_service(conn: Connection, cfg: CollectSettings, service: str) -> None:
    conn.execute(REFRESH_SHOP, {"service": service, "srid": cfg.source_srid})
    conn.commit()


def run(refresh_only: bool = False) -> None:
    """Fetch (unless refresh_only), refine, merge businesses, put them into cells and aggregate the metrics."""
    cfg = CollectSettings()
    with engine.connect() as conn:
        create_tables(conn)
        conn.commit()
        for service in cfg.services:
            if refresh_only:
                refresh_service(conn, cfg, service)
                log.info("%s refined", service)
                continue
            saved = collect_service(conn, cfg, service)
            log.info("%s done: %d rows", service, saved)
        link_businesses(conn, cfg)
        log.info("Businesses merged")
        assign_cells(conn, GridSettings())
        log.info("Businesses put into grid cells")
        build_metrics(conn, MetricSettings())
        log.info("District, cell and survival metrics aggregated")


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect and refine license data")
    parser.add_argument("--refresh-only", action="store_true", help="Skip fetching and only rebuild shop from license_raw")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    run(args.refresh_only)


if __name__ == "__main__":
    main()
