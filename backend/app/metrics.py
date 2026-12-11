"""Aggregate businesses by district x business group x year into district_year, by H3 cell into cell_year,
by month for all of Seoul into seoul_month, the lots holding open businesses into seoul_lots and cell_lots, and the survival of each opening year into seoul_survival and cell_survival.

- District code 'SEOUL' is all of Seoul (including businesses outside districts) and is the baseline for district stages.
- Business group '전체' (all) covers every business type except the '제외' (excluded) group.
- A business whose license type only says 기타 is put into a group by keywords in its name
  (name_group_rules.csv, first match wins). Most names have no such keyword and stay in 기타.
- Lots: how many lots (jibun_key) hold at least one open business at year end. Growth in businesses splits into
  new lots taking shops (spreading along alleys) and more businesses per lot (stacking in large buildings).
- Survival: of the businesses opened in a year, how many were still open :survival_years later. Only opening years
  that have been followed that long are counted. Businesses closed within :survival_min_days (event booths and other
  temporary licenses) and businesses closed in a bulk closing (whose closing date is the office's, not the shop's) are left out.
- Openings and closings before the start year are put into the year before it (start_year - 1) so that
  the opening count of the start year comes out right.

Run: python -m app.metrics
"""

import csv
import logging
from datetime import date
from pathlib import Path

from sqlalchemy import Connection, text

from app.cache import bump
from app.config import MetricSettings
from app.db import engine

log = logging.getLogger("metrics")

GROUPS_CSV = Path(__file__).with_name("uptae_groups.csv")
NAME_RULES_CSV = Path(__file__).with_name("name_group_rules.csv")
OTHER = "기타"
OUTSIDE = "서울 밖"
SEOUL = "SEOUL"
ALL = "전체"
EXCLUDED = "제외"

METRIC_COLUMNS = """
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
"""

DDL = [
    "CREATE TABLE IF NOT EXISTS uptae_group (uptae text PRIMARY KEY, grp text NOT NULL)",
    "CREATE TABLE IF NOT EXISTS name_group_rule (priority int PRIMARY KEY, grp text NOT NULL, pattern text NOT NULL)",
    "CREATE TABLE IF NOT EXISTS business_group (business_id text PRIMARY KEY, grp text NOT NULL)",
    f"""
    CREATE TABLE IF NOT EXISTS district_year (
        trdar_cd text NOT NULL,
        grp text NOT NULL,
        year int NOT NULL,
        {METRIC_COLUMNS}
        PRIMARY KEY (trdar_cd, grp, year)
    )
    """,
    "CREATE INDEX IF NOT EXISTS district_year_year_idx ON district_year (year, grp)",
    # Same metrics per H3 hexagon cell, for every resolution in business_cell.
    f"""
    CREATE TABLE IF NOT EXISTS cell_year (
        res smallint NOT NULL,
        cell text NOT NULL,
        grp text NOT NULL,
        year int NOT NULL,
        {METRIC_COLUMNS}
        PRIMARY KEY (res, cell, grp, year)
    )
    """,
    "CREATE INDEX IF NOT EXISTS cell_year_year_idx ON cell_year (res, year, grp)",
    # Name of each cell: the most common gu and dong of its businesses.
    "CREATE TABLE IF NOT EXISTS cell_name (res smallint NOT NULL, cell text NOT NULL, name text NOT NULL, PRIMARY KEY (res, cell))",
    """
    CREATE TABLE IF NOT EXISTS seoul_survival (
        grp text NOT NULL,
        year int NOT NULL,
        opened int NOT NULL,
        survived int NOT NULL,
        PRIMARY KEY (grp, year)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cell_survival (
        res smallint NOT NULL,
        cell text NOT NULL,
        grp text NOT NULL,
        year int NOT NULL,
        opened int NOT NULL,
        survived int NOT NULL,
        PRIMARY KEY (res, cell, grp, year)
    )
    """,
    "CREATE TABLE IF NOT EXISTS seoul_lots (year int PRIMARY KEY, lots int NOT NULL, businesses int NOT NULL)",
    """
    CREATE TABLE IF NOT EXISTS cell_lots (
        res smallint NOT NULL,
        cell text NOT NULL,
        year int NOT NULL,
        lots int NOT NULL,
        businesses int NOT NULL,
        PRIMARY KEY (res, cell, year)
    )
    """,
    # Monthly flow of all of Seoul. bulk_closed counts closings that a gu office processed in bulk on one day.
    """
    CREATE TABLE IF NOT EXISTS seoul_month (
        grp text NOT NULL,
        month date NOT NULL,
        opened int NOT NULL,
        closed int NOT NULL,
        bulk_closed int NOT NULL,
        open_end int NOT NULL,
        PRIMARY KEY (grp, month)
    )
    """,
]

# Business fields shared by every unit. Openings and closings before the start year go into start_year - 1.
BIZ_FIELDS = """
    greatest(extract(year FROM b.opened_on)::int, :start_year - 1) AS oy,
    CASE WHEN b.closed_on IS NOT NULL
         THEN greatest(extract(year FROM b.closed_on)::int, :start_year - 1) END AS cy,
    (b.opened_on - DATE '1970-01-01') AS open_day,
    (b.closed_on - b.opened_on) AS life_days
"""
BIZ_FILTER = f"""
    g.grp <> '{EXCLUDED}'
    AND b.opened_on IS NOT NULL
    AND (b.closed_on IS NULL OR b.closed_on >= b.opened_on)
"""


# Closing days on which a gu closed :bulk_close_min or more businesses at once.
BULK = """bulk AS (
        SELECT split_part(jibun_key, ' ', 2) AS gu, closed_on
        FROM business WHERE closed_on IS NOT NULL
        GROUP BY 1, 2 HAVING count(*) >= :bulk_close_min
    )"""


def aggregate(table: str, keys: str) -> str:
    """Yearly metrics of the units in temp table biz_unit (unit columns `keys` + grp) into `table`.

    Each year, cumulative openings - cumulative closings = businesses open at year end. The average age of open businesses
    comes from the cumulative sum of opening dates minus the opening dates of closed businesses.
    """
    return f"""
    INSERT INTO {table}
    WITH units AS (SELECT DISTINCT {keys}, grp FROM biz_unit),
    grid AS (
        SELECT u.*, y.year
        FROM units u CROSS JOIN generate_series(:start_year - 1, :end_year) AS y(year)
    ),
    o AS (
        SELECT {keys}, grp, oy AS year, count(*) AS n, sum(open_day) AS day_sum
        FROM biz_unit GROUP BY {keys}, grp, oy
    ),
    c AS (
        SELECT {keys}, grp, cy AS year, count(*) AS n, sum(open_day) AS day_sum, sum(life_days) AS life_sum
        FROM biz_unit WHERE cy IS NOT NULL GROUP BY {keys}, grp, cy
    ),
    t AS (
        SELECT grid.*,
               coalesce(o.n, 0) AS opened, coalesce(c.n, 0) AS closed, c.life_sum,
               sum(coalesce(o.n, 0) - coalesce(c.n, 0))
                   OVER (PARTITION BY {keys}, grp ORDER BY year) AS open_end,
               sum(coalesce(o.day_sum, 0) - coalesce(c.day_sum, 0))
                   OVER (PARTITION BY {keys}, grp ORDER BY year) AS open_day_sum
        FROM grid
        LEFT JOIN o USING ({keys}, grp, year)
        LEFT JOIN c USING ({keys}, grp, year)
    ),
    t2 AS (
        SELECT *, coalesce(lag(open_end) OVER (PARTITION BY {keys}, grp ORDER BY year), 0) AS open_start
        FROM t
    )
    SELECT {keys}, grp, year, open_start, opened, closed, open_end, opened - closed,
           opened::float / nullif(open_start, 0),
           closed::float / nullif(open_start, 0),
           CASE WHEN open_end > 0
                THEN ((make_date(year, 12, 31) - DATE '1970-01-01') - open_day_sum::float / open_end) / 365.25 END,
           life_sum::float / nullif(closed, 0) / 365.25,
           NULL
    FROM t2
    WHERE year >= :start_year
    """


def assign_stage(table: str, where: str) -> str:
    """Unit stage: compare the average age of open businesses and the average lifetime of closed ones
    with the Seoul average of the same year."""
    return f"""
    UPDATE {table} d SET stage = CASE
        WHEN d.avg_age_open < s.avg_age_open AND d.avg_life_closed < s.avg_life_closed THEN '다이나믹'
        WHEN d.avg_age_open < s.avg_age_open THEN '상권확장'
        WHEN d.avg_life_closed < s.avg_life_closed THEN '상권축소'
        ELSE '정체' END
    FROM district_year s
    WHERE s.trdar_cd = '{SEOUL}' AND s.grp = d.grp AND s.year = d.year
      AND {where} AND d.grp = '{ALL}'
      AND d.open_end >= :stage_min_open AND d.closed >= :stage_min_closed
    """


BUILD = [
    # Group of each business: from its license type, or from its name when the type only says 기타.
    "TRUNCATE business_group",
    f"""
    INSERT INTO business_group (business_id, grp)
    SELECT b.business_id, CASE WHEN g.grp = '{OTHER}' THEN coalesce(
        (SELECT r.grp FROM name_group_rule r WHERE lower(coalesce(b.name, '')) ~ r.pattern ORDER BY r.priority LIMIT 1),
        g.grp) ELSE g.grp END
    FROM business b JOIN uptae_group g ON g.uptae = coalesce(b.uptae, '')
    """,
    "DROP TABLE IF EXISTS biz_unit",
    # Put each business into four units: (district, group), (district, all), (Seoul, group), (Seoul, all).
    f"""
    CREATE TEMP TABLE biz_unit AS
    SELECT u.trdar_cd, u.grp, {BIZ_FIELDS}
    FROM business b
    JOIN business_group g ON g.business_id = b.business_id
    CROSS JOIN LATERAL (VALUES
        (b.trdar_cd, g.grp), (b.trdar_cd, '{ALL}'), ('{SEOUL}', g.grp), ('{SEOUL}', '{ALL}')
    ) AS u(trdar_cd, grp)
    WHERE {BIZ_FILTER} AND u.trdar_cd IS NOT NULL
    """,
    "TRUNCATE district_year",
    aggregate("district_year", "trdar_cd"),
    assign_stage("district_year", f"d.trdar_cd <> '{SEOUL}'"),
    # Cells: each business goes into (cell, group) and (cell, all) at every resolution.
    "DROP TABLE biz_unit",
    f"""
    CREATE TEMP TABLE biz_unit AS
    SELECT c.res, c.cell, u.grp, {BIZ_FIELDS}
    FROM business b
    JOIN business_cell c USING (business_id)
    JOIN business_group g ON g.business_id = b.business_id
    CROSS JOIN LATERAL (VALUES (g.grp), ('{ALL}')) AS u(grp)
    WHERE {BIZ_FILTER}
    """,
    "TRUNCATE cell_year",
    aggregate("cell_year", "res, cell"),
    assign_stage("cell_year", "true"),
    # Months: a gu closing :bulk_close_min or more businesses on one day is a bulk (administrative) closing,
    # which would show as a spike in a single month. Months before the start year go into the month before it.
    "DROP TABLE IF EXISTS biz_month",
    f"""
    CREATE TEMP TABLE biz_month AS
    WITH {BULK}
    SELECT u.grp,
           greatest(date_trunc('month', b.opened_on)::date, make_date(:start_year, 1, 1) - 1) AS om,
           CASE WHEN b.closed_on IS NOT NULL
                THEN greatest(date_trunc('month', b.closed_on)::date, make_date(:start_year, 1, 1) - 1) END AS cm,
           bulk.gu IS NOT NULL AS bulk
    FROM business b
    JOIN business_group g ON g.business_id = b.business_id
    CROSS JOIN LATERAL (VALUES (g.grp), ('{ALL}')) AS u(grp)
    LEFT JOIN bulk ON bulk.gu = split_part(b.jibun_key, ' ', 2) AND bulk.closed_on = b.closed_on
    WHERE {BIZ_FILTER}
    """,
    "TRUNCATE seoul_month",
    """
    INSERT INTO seoul_month
    WITH months AS (
        SELECT g.grp, m::date AS month
        FROM (SELECT DISTINCT grp FROM biz_month) g
        CROSS JOIN generate_series(make_date(:start_year - 1, 12, 1), make_date(:end_year, 12, 1), interval '1 month') AS m
    ),
    o AS (SELECT grp, date_trunc('month', om)::date AS month, count(*) AS n FROM biz_month GROUP BY 1, 2),
    c AS (SELECT grp, date_trunc('month', cm)::date AS month, count(*) AS n, count(*) FILTER (WHERE bulk) AS bulk_n
          FROM biz_month WHERE cm IS NOT NULL GROUP BY 1, 2),
    t AS (
        SELECT m.grp, m.month, coalesce(o.n, 0) AS opened, coalesce(c.n, 0) AS closed, coalesce(c.bulk_n, 0) AS bulk_closed,
               sum(coalesce(o.n, 0) - coalesce(c.n, 0)) OVER (PARTITION BY m.grp ORDER BY m.month) AS open_end
        FROM months m
        LEFT JOIN o USING (grp, month)
        LEFT JOIN c USING (grp, month)
    )
    SELECT grp, month, opened, closed, bulk_closed, open_end FROM t
    WHERE month >= make_date(:start_year, 1, 1) AND month <= current_date
    """,
    "DROP TABLE IF EXISTS biz_lot",
    f"""
    CREATE TEMP TABLE biz_lot AS
    SELECT b.business_id, b.jibun_key, extract(year FROM b.opened_on)::int AS oy, extract(year FROM b.closed_on)::int AS cy
    FROM business b JOIN business_group g ON g.business_id = b.business_id
    WHERE {BIZ_FILTER} AND b.jibun_key IS NOT NULL
    """,
    "TRUNCATE seoul_lots",
    """
    INSERT INTO seoul_lots
    SELECT y, count(DISTINCT b.jibun_key), count(*)
    FROM biz_lot b JOIN generate_series(CAST(:start_year AS int), CAST(:end_year AS int)) AS y ON b.oy <= y AND (b.cy IS NULL OR b.cy > y)
    GROUP BY y
    """,
    "TRUNCATE cell_lots",
    """
    INSERT INTO cell_lots
    SELECT c.res, c.cell, y, count(DISTINCT b.jibun_key), count(*)
    FROM biz_lot b
    JOIN business_cell c USING (business_id)
    JOIN generate_series(CAST(:start_year AS int), CAST(:end_year AS int)) AS y ON b.oy <= y AND (b.cy IS NULL OR b.cy > y)
    GROUP BY c.res, c.cell, y
    """,
    "TRUNCATE cell_name",
    """
    INSERT INTO cell_name (res, cell, name)
    SELECT c.res, c.cell, mode() WITHIN GROUP (ORDER BY split_part(b.jibun_key, ' ', 2) || ' ' || split_part(b.jibun_key, ' ', 3))
    FROM business_cell c JOIN business b USING (business_id)
    WHERE b.jibun_key IS NOT NULL
    GROUP BY c.res, c.cell
    """,
    # Cells with no lot address hold only businesses geocoded outside Seoul (Jeju, Gyeonggi and so on).
    f"""
    INSERT INTO cell_name (res, cell, name)
    SELECT DISTINCT res, cell, '{OUTSIDE}' FROM business_cell c
    WHERE NOT EXISTS (SELECT 1 FROM cell_name n WHERE n.res = c.res AND n.cell = c.cell)
    """,
    "DROP TABLE IF EXISTS biz_survival",
    f"""
    CREATE TEMP TABLE biz_survival AS
    WITH {BULK}
    SELECT b.business_id, u.grp, extract(year FROM b.opened_on)::int AS year,
           (b.closed_on IS NULL OR b.closed_on >= b.opened_on + make_interval(years => :survival_years)) AS survived
    FROM business b
    JOIN business_group g ON g.business_id = b.business_id
    CROSS JOIN LATERAL (VALUES (g.grp), ('{ALL}')) AS u(grp)
    LEFT JOIN bulk ON bulk.gu = split_part(b.jibun_key, ' ', 2) AND bulk.closed_on = b.closed_on
    WHERE {BIZ_FILTER}
      AND bulk.gu IS NULL
      AND (b.closed_on IS NULL OR b.closed_on > b.opened_on + :survival_min_days)
      AND b.opened_on >= make_date(:start_year, 1, 1)
      AND make_date(extract(year FROM b.opened_on)::int + :survival_years, 12, 31) <= current_date
    """,
    "TRUNCATE seoul_survival",
    """
    INSERT INTO seoul_survival
    SELECT grp, year, count(*), count(*) FILTER (WHERE survived) FROM biz_survival GROUP BY grp, year
    """,
    "TRUNCATE cell_survival",
    """
    INSERT INTO cell_survival
    SELECT c.res, c.cell, s.grp, s.year, count(*), count(*) FILTER (WHERE s.survived)
    FROM biz_survival s JOIN business_cell c USING (business_id)
    GROUP BY c.res, c.cell, s.grp, s.year
    """,
]


def load_groups(conn: Connection) -> None:
    with GROUPS_CSV.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    conn.execute(text("TRUNCATE uptae_group"))
    conn.execute(text("INSERT INTO uptae_group (uptae, grp) VALUES (:uptae, :grp)"), rows)
    with NAME_RULES_CSV.open(encoding="utf-8") as f:
        rules = [{"priority": i, **r} for i, r in enumerate(csv.DictReader(f))]
    conn.execute(text("TRUNCATE name_group_rule"))
    conn.execute(text("INSERT INTO name_group_rule (priority, grp, pattern) VALUES (:priority, :grp, :pattern)"), rules)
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
        "bulk_close_min": cfg.bulk_close_min,
        "survival_years": cfg.survival_years,
        "survival_min_days": cfg.survival_min_days,
    }
    for stmt in BUILD:
        conn.execute(text(stmt), params)
    bump(conn)
    conn.commit()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with engine.connect() as conn:
        build_metrics(conn, MetricSettings())
    log.info("District, cell and survival metrics aggregated")


if __name__ == "__main__":
    main()
