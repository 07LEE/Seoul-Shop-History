"""Aggregate businesses by district x business group x year into the district_year table.

- District code 'SEOUL' is all of Seoul (including businesses outside districts) and is the baseline for district stages.
- Business group '전체' (all) covers every business type except the '제외' (excluded) group.
- Openings and closings before the start year are put into the year before it (start_year - 1) so that
  the opening count of the start year comes out right.

Run: python -m app.metrics
"""

import csv
import logging
from datetime import date
from pathlib import Path

from sqlalchemy import Connection, text

from app.config import MetricSettings
from app.db import engine

log = logging.getLogger("metrics")

GROUPS_CSV = Path(__file__).with_name("uptae_groups.csv")
SEOUL = "SEOUL"
ALL = "전체"
EXCLUDED = "제외"

DDL = [
    "CREATE TABLE IF NOT EXISTS uptae_group (uptae text PRIMARY KEY, grp text NOT NULL)",
    """
    CREATE TABLE IF NOT EXISTS district_year (
        trdar_cd text NOT NULL,
        grp text NOT NULL,
        year int NOT NULL,
        open_start int NOT NULL,
        opened int NOT NULL,
        closed int NOT NULL,
        open_end int NOT NULL,
        net int NOT NULL,
        open_rate float,
        close_rate float,
        avg_age_open float,
        avg_life_closed float,
        stage text,
        PRIMARY KEY (trdar_cd, grp, year)
    )
    """,
    "CREATE INDEX IF NOT EXISTS district_year_year_idx ON district_year (year, grp)",
]

BUILD = [
    "DROP TABLE IF EXISTS biz_unit",
    # Put each business into four units: (district, group), (district, all), (Seoul, group), (Seoul, all).
    f"""
    CREATE TEMP TABLE biz_unit AS
    SELECT u.trdar_cd, u.grp,
           greatest(extract(year FROM b.opened_on)::int, :start_year - 1) AS oy,
           CASE WHEN b.closed_on IS NOT NULL
                THEN greatest(extract(year FROM b.closed_on)::int, :start_year - 1) END AS cy,
           (b.opened_on - DATE '1970-01-01') AS open_day,
           (b.closed_on - b.opened_on) AS life_days
    FROM business b
    JOIN uptae_group g ON g.uptae = coalesce(b.uptae, '')
    CROSS JOIN LATERAL (VALUES
        (b.trdar_cd, g.grp), (b.trdar_cd, '{ALL}'), ('{SEOUL}', g.grp), ('{SEOUL}', '{ALL}')
    ) AS u(trdar_cd, grp)
    WHERE g.grp <> '{EXCLUDED}'
      AND b.opened_on IS NOT NULL
      AND (b.closed_on IS NULL OR b.closed_on >= b.opened_on)
      AND u.trdar_cd IS NOT NULL
    """,
    "TRUNCATE district_year",
    # Each year, cumulative openings - cumulative closings = businesses open at year end. The average age of open businesses
    # comes from the cumulative sum of opening dates minus the opening dates of closed businesses.
    """
    INSERT INTO district_year
    WITH units AS (SELECT DISTINCT trdar_cd, grp FROM biz_unit),
    grid AS (
        SELECT u.trdar_cd, u.grp, y.year
        FROM units u CROSS JOIN generate_series(:start_year - 1, :end_year) AS y(year)
    ),
    o AS (
        SELECT trdar_cd, grp, oy AS year, count(*) AS n, sum(open_day) AS day_sum
        FROM biz_unit GROUP BY 1, 2, 3
    ),
    c AS (
        SELECT trdar_cd, grp, cy AS year, count(*) AS n, sum(open_day) AS day_sum, sum(life_days) AS life_sum
        FROM biz_unit WHERE cy IS NOT NULL GROUP BY 1, 2, 3
    ),
    t AS (
        SELECT g.trdar_cd, g.grp, g.year,
               coalesce(o.n, 0) AS opened, coalesce(c.n, 0) AS closed, c.life_sum,
               sum(coalesce(o.n, 0) - coalesce(c.n, 0))
                   OVER (PARTITION BY g.trdar_cd, g.grp ORDER BY g.year) AS open_end,
               sum(coalesce(o.day_sum, 0) - coalesce(c.day_sum, 0))
                   OVER (PARTITION BY g.trdar_cd, g.grp ORDER BY g.year) AS open_day_sum
        FROM grid g
        LEFT JOIN o USING (trdar_cd, grp, year)
        LEFT JOIN c USING (trdar_cd, grp, year)
    ),
    t2 AS (
        SELECT *, coalesce(lag(open_end) OVER (PARTITION BY trdar_cd, grp ORDER BY year), 0) AS open_start
        FROM t
    )
    SELECT trdar_cd, grp, year, open_start, opened, closed, open_end, opened - closed,
           opened::float / nullif(open_start, 0),
           closed::float / nullif(open_start, 0),
           CASE WHEN open_end > 0
                THEN ((make_date(year, 12, 31) - DATE '1970-01-01') - open_day_sum::float / open_end) / 365.25 END,
           life_sum::float / nullif(closed, 0) / 365.25,
           NULL
    FROM t2
    WHERE year >= :start_year
    """,
    # District stage: compare the average age of open businesses and the average lifetime of closed ones with the Seoul average of the same year.
    f"""
    UPDATE district_year d SET stage = CASE
        WHEN d.avg_age_open < s.avg_age_open AND d.avg_life_closed < s.avg_life_closed THEN '다이나믹'
        WHEN d.avg_age_open < s.avg_age_open THEN '상권확장'
        WHEN d.avg_life_closed < s.avg_life_closed THEN '상권축소'
        ELSE '정체' END
    FROM district_year s
    WHERE s.trdar_cd = '{SEOUL}' AND s.grp = d.grp AND s.year = d.year
      AND d.trdar_cd <> '{SEOUL}' AND d.grp = '{ALL}'
      AND d.open_end >= :stage_min_open AND d.closed >= :stage_min_closed
    """,
]


def load_groups(conn: Connection) -> None:
    with GROUPS_CSV.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    conn.execute(text("TRUNCATE uptae_group"))
    conn.execute(text("INSERT INTO uptae_group (uptae, grp) VALUES (:uptae, :grp)"), rows)
    unmapped = conn.execute(
        text("SELECT DISTINCT coalesce(uptae, '') FROM business EXCEPT SELECT uptae FROM uptae_group")
    ).scalars().all()
    if unmapped:
        log.warning("Business types missing from the group map (left out of metrics): %s", unmapped)


def build_metrics(conn: Connection, cfg: MetricSettings) -> None:
    for stmt in DDL:
        conn.execute(text(stmt))
    load_groups(conn)
    params = {
        "start_year": cfg.metric_start_year,
        "end_year": date.today().year,
        "stage_min_open": cfg.stage_min_open,
        "stage_min_closed": cfg.stage_min_closed,
    }
    for stmt in BUILD:
        conn.execute(text(stmt), params)
    conn.commit()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with engine.connect() as conn:
        build_metrics(conn, MetricSettings())
    log.info("District metrics aggregated")


if __name__ == "__main__":
    main()
