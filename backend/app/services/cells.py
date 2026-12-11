"""H3 cell queries: yearly flow per cell, Seoul-wide flow by month, and 3-year survival per cell."""

from statistics import fmean, pvariance
from typing import Any

from sqlalchemy import Connection, text

from app.db import engine

ALL = "전체"

CELL_METRICS = text(
    """
    SELECT y.cell, n.name, y.open_start, y.open_end, y.net, y.close_rate
    FROM cell_year y JOIN cell_name n USING (res, cell)
    WHERE y.res = :res AND y.year = :year AND y.grp = :grp
    """
)

CELL_TREND = text(
    """
    SELECT year, open_end, net, close_rate FROM cell_year
    WHERE res = :res AND cell = :cell AND grp = :grp ORDER BY year
    """
)

CELL_NAME = text("SELECT res, name FROM cell_name WHERE cell = :cell")

SEOUL_YEARS = text(
    """
    SELECT year, opened, closed, open_end, net, close_rate FROM district_year
    WHERE trdar_cd = 'SEOUL' AND grp = :grp ORDER BY year
    """
)

SEOUL_MONTHS = text(
    "SELECT to_char(month, 'YYYY-MM') AS month, opened, closed, bulk_closed FROM seoul_month WHERE grp = :grp ORDER BY month"
)

SEOUL_SURVIVAL = text("SELECT year, opened, survived FROM seoul_survival WHERE grp = :grp ORDER BY year")

SURVIVAL_YEARS = text("SELECT max(year) FROM seoul_survival")

# Businesses opened in the window, per cell and group.
CELL_SURVIVAL = text(
    """
    SELECT cell, grp, sum(opened)::int AS opened, sum(survived)::int AS survived
    FROM cell_survival
    WHERE res = :res AND year BETWEEN :start AND :end AND (CAST(:grp AS text) IS NULL OR grp = :grp)
      AND (CAST(:cell AS text) IS NULL OR cell = :cell)
    GROUP BY cell, grp
    """
)

SEOUL_SURVIVAL_WINDOW = text(
    """
    SELECT grp, sum(opened)::int AS opened, sum(survived)::int AS survived
    FROM seoul_survival WHERE year BETWEEN :start AND :end GROUP BY grp
    """
)


def cell_metrics(res: int, year: int, grp: str, min_base: int) -> list[dict[str, Any]]:
    """One row per cell. close_rate is left empty for cells with fewer than min_base businesses at the start of the year."""
    with engine.connect() as conn:
        rows = conn.execute(CELL_METRICS, {"res": res, "year": year, "grp": grp}).mappings()
        return [{**r, "close_rate": r["close_rate"] if r["open_start"] >= min_base else None} for r in rows]


def cell_trend(cell: str, grp: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        found = conn.execute(CELL_NAME, {"cell": cell}).one_or_none()
        if found is None:
            return None
        res, name = found
        years = [dict(r) for r in conn.execute(CELL_TREND, {"res": res, "cell": cell, "grp": grp}).mappings()]
    return {"cell": cell, "res": res, "name": name, "group": grp, "years": years}


def seoul_flow(grp: str) -> dict[str, Any]:
    """Yearly and monthly flow of all of Seoul, and the survival rate of each opening year."""
    with engine.connect() as conn:
        years = [dict(r) for r in conn.execute(SEOUL_YEARS, {"grp": grp}).mappings()]
        months = [dict(r) for r in conn.execute(SEOUL_MONTHS, {"grp": grp}).mappings()]
        survival = [{"year": y, "opened": o, "rate": s / o} for y, o, s in conn.execute(SEOUL_SURVIVAL, {"grp": grp})]
    return {"group": grp, "years": years, "months": months, "survival": survival}


def survival_window(conn: Connection, window_years: int) -> tuple[int, int]:
    """The last `window_years` opening years that have been followed long enough."""
    end = conn.execute(SURVIVAL_YEARS).scalar_one()
    return end - window_years + 1, end


def prior_weight(rows: list[tuple[int, int]], rate: float, min_opened: int) -> float:
    """How many businesses the Seoul rate counts for when a cell's rate is pulled toward it.

    Cells differ in rate partly by chance. The spread beyond chance (method of moments over cells with at least
    min_opened businesses) says how far real cells sit from Seoul; the less real spread, the stronger the pull.
    """
    big = [(o, s) for o, s in rows if o >= min_opened]
    if len(big) < 2 or not 0 < rate < 1:
        return float(min_opened)
    observed = pvariance([s / o for o, s in big])
    chance = fmean([rate * (1 - rate) / o for o, _ in big])
    real = observed - chance
    return rate * (1 - rate) / real if real > 0 else float(max(o for o, _ in big))


def shrink(opened: int, survived: int, rate: float, k: float) -> float:
    return (survived + k * rate) / (opened + k)


def priors(conn: Connection, res: int, start: int, end: int, prior_min_opened: int) -> dict[str, tuple[float, float]]:
    """Seoul rate and prior weight of every group, for opening years start..end."""
    seoul = {g: s / o for g, o, s in conn.execute(SEOUL_SURVIVAL_WINDOW, {"start": start, "end": end})}
    by_group: dict[str, list[tuple[int, int]]] = {}
    for r in conn.execute(CELL_SURVIVAL, {"res": res, "start": start, "end": end, "grp": None, "cell": None}):
        by_group.setdefault(r.grp, []).append((r.opened, r.survived))
    return {g: (rate, prior_weight(by_group.get(g, []), rate, prior_min_opened)) for g, rate in seoul.items()}


def cell_survival(res: int, grp: str, window_years: int, min_opened: int, prior_min_opened: int) -> dict[str, Any]:
    """Survival rate of every cell for one group, pulled toward the Seoul rate where a cell has few businesses."""
    with engine.connect() as conn:
        start, end = survival_window(conn, window_years)
        prior = priors(conn, res, start, end, prior_min_opened).get(grp)
        rows = conn.execute(CELL_SURVIVAL, {"res": res, "start": start, "end": end, "grp": grp, "cell": None}).mappings().all()
        names = dict(conn.execute(text("SELECT cell, name FROM cell_name WHERE res = :res"), {"res": res}).all())
    if prior is None:
        return {"group": grp, "start": start, "end": end, "seoul_rate": None, "prior": None, "cells": []}
    rate, k = prior
    cells = [
        {"cell": r["cell"], "name": names.get(r["cell"]), "opened": r["opened"], "rate": shrink(r["opened"], r["survived"], rate, k)}
        for r in rows if r["opened"] >= min_opened
    ]
    return {"group": grp, "start": start, "end": end, "seoul_rate": rate, "prior": k, "cells": cells}


def cell_survival_detail(cell: str, window_years: int, min_opened: int, prior_min_opened: int) -> dict[str, Any] | None:
    """Survival rate of each group in one cell, next to the Seoul rate of that group."""
    with engine.connect() as conn:
        found = conn.execute(CELL_NAME, {"cell": cell}).one_or_none()
        if found is None:
            return None
        res, name = found
        start, end = survival_window(conn, window_years)
        by_group = priors(conn, res, start, end, prior_min_opened)
        here = conn.execute(CELL_SURVIVAL, {"res": res, "start": start, "end": end, "grp": None, "cell": cell}).mappings().all()
    groups = []
    for r in here:
        if r["opened"] < min_opened or r["grp"] not in by_group:
            continue
        rate, k = by_group[r["grp"]]
        groups.append({"group": r["grp"], "opened": r["opened"], "rate": shrink(r["opened"], r["survived"], rate, k),
                       "seoul_rate": rate, "few": r["opened"] < prior_min_opened})
    groups.sort(key=lambda g: (g["group"] != ALL, -g["opened"]))
    return {"cell": cell, "res": res, "name": name, "start": start, "end": end, "groups": groups}
