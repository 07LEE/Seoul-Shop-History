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
    SELECT y.year, y.open_end, y.net, y.close_rate,
           CASE WHEN y.grp = '전체' THEN l.lots END AS lots, CASE WHEN y.grp = '전체' THEN l.businesses END AS lot_businesses
    FROM cell_year y LEFT JOIN cell_lots l USING (res, cell, year)
    WHERE y.res = :res AND y.cell = :cell AND y.grp = :grp ORDER BY y.year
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


# One group in one cell next to Seoul, for the outlook card. The last complete year is the latest one minus one.
OUTLOOK_YEARS = text(
    """
    SELECT c.year, c.open_start, c.closed, c.open_end, c.net, a.open_end AS all_open_end,
           s.open_start AS seoul_open_start, s.closed AS seoul_closed, s.open_end AS seoul_open_end,
           sa.open_end AS seoul_all_open_end
    FROM cell_year c
    JOIN cell_year a ON a.res = c.res AND a.cell = c.cell AND a.year = c.year AND a.grp = '전체'
    JOIN district_year s ON s.trdar_cd = 'SEOUL' AND s.year = c.year AND s.grp = c.grp
    JOIN district_year sa ON sa.trdar_cd = 'SEOUL' AND sa.year = c.year AND sa.grp = '전체'
    WHERE c.res = :res AND c.cell = :cell AND c.grp = :grp AND c.year < (SELECT max(year) FROM cell_year)
    ORDER BY c.year
    """
)


def outlook(cell: str, grp: str, recent_years: int, close_years: int,
            window_years: int, min_opened: int, prior_min_opened: int) -> dict[str, Any] | None:
    """What a group looks like in one cell, each figure next to Seoul's: businesses open and their change,
    the group's share of the cell's businesses, the yearly close rate and the survival rate."""
    with engine.connect() as conn:
        found = conn.execute(CELL_NAME, {"cell": cell}).one_or_none()
        if found is None:
            return None
        res, name = found
        rows = [dict(r) for r in conn.execute(OUTLOOK_YEARS, {"res": res, "cell": cell, "grp": grp}).mappings()]
    survival = cell_survival_detail(cell, window_years, min_opened, prior_min_opened)
    surv = next((g for g in survival["groups"] if g["group"] == grp), None) if survival else None
    base = {"cell": cell, "res": res, "name": name, "group": grp, "survival": surv,
            "survival_window": survival and [survival["start"], survival["end"]]}
    if not rows:
        return {**base, "year": None}
    last = rows[-1]
    before = next((r for r in rows if r["year"] == last["year"] - recent_years), None)
    closing = rows[-close_years:]
    rate = lambda closed, start: closed / start if start else None  # noqa: E731
    return {
        **base,
        "year": last["year"],
        "open_end": last["open_end"],
        "open_end_before": before and before["open_end"],
        "recent_from": last["year"] - recent_years,
        "recent_net": sum(r["net"] for r in rows if r["year"] > last["year"] - recent_years),
        "seoul_recent_change": before and rate(last["seoul_open_end"] - before["seoul_open_end"], before["seoul_open_end"]),
        "share": rate(last["open_end"], last["all_open_end"]),
        "seoul_share": rate(last["seoul_open_end"], last["seoul_all_open_end"]),
        "close_rate": rate(sum(r["closed"] for r in closing), sum(r["open_start"] for r in closing)),
        "seoul_close_rate": rate(sum(r["seoul_closed"] for r in closing), sum(r["seoul_open_start"] for r in closing)),
        "close_years": [closing[0]["year"], last["year"]],
        "years": [{"year": r["year"], "open_end": r["open_end"], "net": r["net"]} for r in rows],
    }


FIND_CELLS = text(
    """
    SELECT n.res, n.cell, n.name, y.open_end
    FROM cell_name n JOIN cell_year y USING (res, cell)
    WHERE (n.cell = :q OR n.name LIKE :like) AND (CAST(:res AS int) IS NULL OR n.res = :res)
      AND y.grp = :grp AND y.year = (SELECT max(year) - 1 FROM cell_year)
    ORDER BY n.res, y.open_end DESC LIMIT :limit
    """
)


def find_cells(query: str, res: int | None, limit: int) -> list[dict[str, Any]]:
    """Cells by H3 index or by gu/dong name (partial match), busiest first, with businesses open at the end of the last full year."""
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(FIND_CELLS, {"q": query, "like": f"%{query}%", "res": res, "grp": ALL, "limit": limit}).mappings()]


def resolve_cell(query: str, res: int) -> dict[str, Any]:
    """{"cell": h3 index} for an index or a name with one cell at `res`, else {"candidates": [...]}."""
    rows = find_cells(query, None, 50)
    exact = [r for r in rows if r["cell"] == query]
    if exact:
        return {"cell": query}
    at_res = [r for r in rows if r["res"] == res]
    if len(at_res) == 1:
        return {"cell": at_res[0]["cell"]}
    return {"candidates": at_res or rows}


def survival_ranking(res: int, grp: str, area: str | None, limit: int, window_years: int, min_opened: int,
                     prior_min_opened: int) -> dict[str, Any]:
    """Cells where `grp` lasted longest and shortest, optionally within cells whose name contains `area`."""
    result = cell_survival(res, grp, window_years, min_opened, prior_min_opened)
    cells = [c for c in result["cells"] if area is None or area in (c["name"] or "")]
    cells.sort(key=lambda c: c["rate"])
    pick = lambda c: {**c, "rate": round(c["rate"], 4)}  # noqa: E731
    return {
        "group": grp, "opened_from": result["start"], "opened_to": result["end"],
        "seoul_rate": result["seoul_rate"] and round(result["seoul_rate"], 4),
        "cells_compared": len(cells),
        "note": f"Rates of cells with few businesses are pulled toward the Seoul rate (prior weight {result['prior'] and round(result['prior'])}"
                f" businesses). Cells with under {min_opened} openings are left out.",
        "longest": [pick(c) for c in cells[::-1][:limit]],
        "shortest": [pick(c) for c in cells[:limit]],
    }
