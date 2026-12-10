"""Fetch license data from Seoul Open Data Plaza, store it in license_raw and refine it into the shop table.

Run: python -m app.collect
"""

import json
import logging
import urllib.request

from sqlalchemy import Connection, text

from app.config import CollectSettings
from app.db import engine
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
               nullif(trim(data->>'SITEAREA'), '') AS area,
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
           CASE WHEN area ~ '^\\d+(\\.\\d+)?$' THEN area::numeric END,
           CASE WHEN x ~ '^\\d+(\\.\\d+)?$' AND y ~ '^\\d+(\\.\\d+)?$'
                THEN ST_Transform(ST_SetSRID(ST_MakePoint(x::float8, y::float8), :srid), 4326)
           END
    FROM src
    ON CONFLICT (service, mgtno) DO UPDATE SET
        name = EXCLUDED.name, uptae = EXCLUDED.uptae, status = EXCLUDED.status,
        opened_on = EXCLUDED.opened_on, closed_on = EXCLUDED.closed_on,
        jibun_addr = EXCLUDED.jibun_addr, jibun_key = EXCLUDED.jibun_key, road_addr = EXCLUDED.road_addr,
        area = EXCLUDED.area, geom = EXCLUDED.geom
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
    conn.execute(REFRESH_SHOP, {"service": service, "srid": cfg.source_srid})
    conn.commit()
    return saved


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    cfg = CollectSettings()
    with engine.connect() as conn:
        create_tables(conn)
        conn.commit()
        for service in cfg.services:
            saved = collect_service(conn, cfg, service)
            log.info("%s done: %d rows", service, saved)


if __name__ == "__main__":
    main()
