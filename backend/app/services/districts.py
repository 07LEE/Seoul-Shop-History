"""Commercial district flow queries shared by the REST API and the MCP tools."""

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Connection, text

from app.db import engine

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

DISTRICT_YEAR_COLS = """
    trdar_cd, open_start, opened, closed, open_end, net,
    open_rate, close_rate, avg_age_open, avg_life_closed, stage
"""

METRICS_AT = text(
    f"SELECT {DISTRICT_YEAR_COLS} FROM district_year WHERE year = :year AND grp = :grp AND trdar_cd <> 'SEOUL'"
)

RANKING_ROWS = text(
    f"""
    SELECT {DISTRICT_YEAR_COLS}, d.name, d.kind_name AS kind, d.signgu_name AS gu
    FROM district_year y JOIN district d USING (trdar_cd)
    WHERE y.year = :year AND y.grp = :grp AND (CAST(:gu AS text) IS NULL OR d.signgu_name = :gu)
    """
)

# Rates and ages swing wildly where only a few businesses exist, so they are left empty below min_base.
NOISY_KEYS = ("open_rate", "close_rate", "avg_age_open", "avg_life_closed")
RANKABLE = ("net", "opened", "closed", "open_end", "open_rate", "close_rate", "avg_age_open", "avg_life_closed")


def mask_small(row: dict[str, Any], min_base: int) -> dict[str, Any]:
    if (row.get("open_start") or 0) >= min_base:
        return row
    return {**row, **{k: None for k in NOISY_KEYS if k in row}}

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

DISTRICT_TREND = text(
    f"""
    SELECT year, {DISTRICT_YEAR_COLS}
    FROM district_year WHERE trdar_cd IN (:cd, 'SEOUL') AND grp = :grp ORDER BY year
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


def metric_options() -> dict[str, Any]:
    with engine.connect() as conn:
        start, end = conn.execute(METRIC_YEARS).one()
        groups = conn.execute(GROUPS).scalars().all()
    return {"start_year": start, "end_year": end, "groups": ["전체", *groups]}


def district_metrics(year: int, grp: str, min_base: int) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        return [mask_small(dict(r), min_base) for r in conn.execute(METRICS_AT, {"year": year, "grp": grp}).mappings()]


def district_ranking(year: int | None, grp: str, metric: str, limit: int, min_base: int,
                     gu: str | None = None) -> dict[str, Any]:
    """Districts with the highest and lowest value of one metric in one year."""
    if metric not in RANKABLE:
        raise ValueError(f"metric must be one of {', '.join(RANKABLE)}")
    with engine.connect() as conn:
        _, year = _years(conn, year, year, 0)
        rows = [mask_small(dict(r), min_base)
                for r in conn.execute(RANKING_ROWS, {"year": year, "grp": grp, "gu": gu}).mappings()]
    rows = [_round(r) for r in rows if r[metric] is not None and r["trdar_cd"] != SEOUL]
    rows.sort(key=lambda r: (r[metric], r["open_end"]))
    pick = ("trdar_cd", "name", "kind", "gu", "open_end", metric)
    return {
        "year": year, "group": grp, "metric": metric, "gu": gu, "min_base": min_base,
        "districts_compared": len(rows),
        "top": [{k: r[k] for k in pick} for r in rows[::-1][:limit]],
        "bottom": [{k: r[k] for k in pick} for r in rows[:limit]],
    }


def district_trend(trdar_cd: str, grp: str, year: int, compare_years: int, min_base: int) -> dict[str, Any] | None:
    with engine.connect() as conn:
        info = conn.execute(DISTRICT_INFO, {"cd": trdar_cd}).mappings().one_or_none()
        if info is None:
            return None
        rows = [mask_small(dict(r), min_base) for r in conn.execute(DISTRICT_TREND, {"cd": trdar_cd, "grp": grp}).mappings()]
        base_year = year - compare_years
        mix = group_shift(conn, trdar_cd, base_year, year)
    return {
        "district": dict(info),
        "trend": [r for r in rows if r["trdar_cd"] == trdar_cd],
        "seoul": [r for r in rows if r["trdar_cd"] == SEOUL],
        "mix": {"year": year, "base_year": base_year, **mix},
    }


def district_shops_at(trdar_cd: str, at: date) -> dict[str, Any]:
    with engine.connect() as conn:
        return conn.execute(DISTRICT_SHOPS_AT, {"cd": trdar_cd, "at": at}).scalar_one()


SEOUL = "SEOUL"
SEOUL_NAMES = {"SEOUL", "서울", "서울시", "서울특별시"}
UNCLASSIFIED = "기타"
UNCLASSIFIED_NOTE = (
    "More and more restaurants register their business type as 기타 (5% of new licenses in 2005, over 30% after 2022), "
    "so group shares are computed among classified groups only and 기타 is reported separately."
)

FIND_DISTRICTS = text(
    """
    SELECT trdar_cd, name, kind_name AS kind, signgu_name AS gu, adstrd_name AS dong
    FROM district
    WHERE trdar_cd = :q OR name = :q OR name ILIKE :like OR signgu_name ILIKE :like OR adstrd_name ILIKE :like
    ORDER BY (trdar_cd = :q OR name = :q) DESC, (name ILIKE :like) DESC, name
    LIMIT :limit
    """
)

FLOW_ROWS = text(
    """
    SELECT trdar_cd, year, open_start, open_end, opened, closed, net, open_rate, close_rate,
           avg_age_open, avg_life_closed, stage
    FROM district_year
    WHERE trdar_cd IN (:cd, 'SEOUL') AND grp = :grp AND year BETWEEN :start AND :end
    ORDER BY year
    """
)

PERIOD_CHANGE = text(
    """
    SELECT y.trdar_cd, d.name, d.kind_name AS kind, d.signgu_name AS gu,
           min(y.open_end) FILTER (WHERE y.year = :start) AS start_count,
           min(y.open_end) FILTER (WHERE y.year = :end) AS end_count,
           coalesce(sum(y.opened) FILTER (WHERE y.year > :start), 0) AS opened,
           coalesce(sum(y.closed) FILTER (WHERE y.year > :start), 0) AS closed
    FROM district_year y JOIN district d USING (trdar_cd)
    WHERE y.grp = :grp AND y.year BETWEEN :start AND :end
      AND (CAST(:gu AS text) IS NULL OR d.signgu_name = :gu)
    GROUP BY y.trdar_cd, d.name, d.kind_name, d.signgu_name
    """
)

SEOUL_PERIOD = text(
    """
    SELECT min(open_end) FILTER (WHERE year = :start) AS start_count,
           min(open_end) FILTER (WHERE year = :end) AS end_count,
           coalesce(sum(opened) FILTER (WHERE year > :start), 0) AS opened,
           coalesce(sum(closed) FILTER (WHERE year > :start), 0) AS closed
    FROM district_year WHERE trdar_cd = 'SEOUL' AND grp = :grp AND year BETWEEN :start AND :end
    """
)

GROUP_SHIFT = text(
    """
    SELECT trdar_cd, grp,
           min(open_end) FILTER (WHERE year = :start) AS before,
           min(open_end) FILTER (WHERE year = :end) AS now,
           sum(opened) FILTER (WHERE year > :start) AS opened,
           sum(closed) FILTER (WHERE year > :start) AS closed
    FROM district_year
    WHERE trdar_cd IN (:cd, 'SEOUL') AND grp <> '전체' AND year BETWEEN :start AND :end
    GROUP BY trdar_cd, grp
    """
)


def _round(row: dict[str, Any]) -> dict[str, Any]:
    return {k: round(float(v), 2) if isinstance(v, (float, Decimal)) else v for k, v in row.items()}


def _years(conn: Connection, start: int | None, end: int | None, span: int) -> tuple[int, int]:
    first, last = conn.execute(METRIC_YEARS).one()
    end = min(end if end is not None else last - 1, last)
    start = max(start if start is not None else end - span, first)
    if start > end:
        raise ValueError(f"start_year {start} is after end_year {end}")
    return start, end


def find_districts(query: str, limit: int) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        rows = conn.execute(FIND_DISTRICTS, {"q": query, "like": f"%{query}%", "limit": limit}).mappings()
        return [dict(r) for r in rows]


def _resolve(conn: Connection, query: str) -> dict[str, Any]:
    """Return {"district": row} for one match, or {"candidates": [...]} when the query is ambiguous or unknown."""
    rows = [dict(r) for r in conn.execute(FIND_DISTRICTS, {"q": query, "like": f"%{query}%", "limit": 20}).mappings()]
    exact = [r for r in rows if query in (r["trdar_cd"], r["name"])]
    if len(exact) == 1:
        return {"district": exact[0]}
    named = [r for r in rows if query in r["name"]]
    if len(named) == 1:
        return {"district": named[0]}
    return {"candidates": named or rows}


def district_flow(query: str, grp: str, start: int | None, end: int | None, span: int, min_base: int) -> dict[str, Any]:
    with engine.connect() as conn:
        found = _resolve(conn, query)
        if "district" not in found:
            return {"error": f"no single district matches '{query}'", **found}
        cd = found["district"]["trdar_cd"]
        start, end = _years(conn, start, end, span)
        params = {"cd": cd, "grp": grp, "start": start, "end": end}
        rows = [_round(mask_small(dict(r), min_base)) for r in conn.execute(FLOW_ROWS, params).mappings()]
    seoul_keys = ("year", "open_rate", "close_rate", "avg_age_open", "avg_life_closed")
    return {
        "district": found["district"],
        "group": grp,
        "years": [{k: v for k, v in r.items() if k != "trdar_cd"} for r in rows if r["trdar_cd"] == cd],
        "seoul": [{k: r[k] for k in seoul_keys} for r in rows if r["trdar_cd"] == SEOUL],
    }


def rising_districts(grp: str, start: int | None, end: int | None, gu: str | None, by: str,
                     limit: int, span: int, min_base: int) -> dict[str, Any]:
    if by not in ("count", "pct"):
        raise ValueError("by must be 'count' or 'pct'")
    with engine.connect() as conn:
        start, end = _years(conn, start, end, span)
        params = {"grp": grp, "start": start, "end": end, "gu": gu}
        rows = [dict(r) for r in conn.execute(PERIOD_CHANGE, params).mappings() if r["trdar_cd"] != SEOUL]
        seoul = dict(conn.execute(SEOUL_PERIOD, params).mappings().one())
    for r in [*rows, seoul]:
        r["change"] = r["end_count"] - r["start_count"]
        r["change_pct"] = round(100 * r["change"] / r["start_count"], 1) if r["start_count"] else None
    if by == "pct":
        rows = [r for r in rows if r["start_count"] >= min_base]
    key = "change" if by == "count" else "change_pct"
    rows.sort(key=lambda r: (r[key], r["end_count"]))
    return {
        "group": grp, "start_year": start, "end_year": end, "gu": gu, "ranked_by": key,
        "min_start_count": min_base if by == "pct" else None,
        "districts_compared": len(rows),
        "seoul": seoul,
        "rising": rows[::-1][:limit],
        "falling": rows[:limit],
    }


def uptae_shift(query: str, start: int | None, end: int | None, span: int) -> dict[str, Any]:
    with engine.connect() as conn:
        if query.strip() in SEOUL_NAMES:
            district: dict[str, Any] = {"trdar_cd": SEOUL, "name": "서울 전체"}
        else:
            found = _resolve(conn, query)
            if "district" not in found:
                return {"error": f"no single district matches '{query}'", **found}
            district = found["district"]
        start, end = _years(conn, start, end, span)
        shift = group_shift(conn, district["trdar_cd"], start, end)
    return {"district": district, "start_year": start, "end_year": end, **shift}


def group_shift(conn: Connection, cd: str, start: int, end: int) -> dict[str, Any]:
    """Business group mix at the end of start vs the end of end, next to Seoul's mix.

    Shares are taken among classified groups only; 기타 is reported separately (see UNCLASSIFIED_NOTE).
    """
    rows = [dict(r) for r in conn.execute(GROUP_SHIFT, {"cd": cd, "start": start, "end": end}).mappings()]

    def counts(r: dict[str, Any]) -> dict[str, int]:
        return {k: r.get(k) or 0 for k in ("before", "now", "opened", "closed")}

    def shares(code: str) -> dict[str, dict[str, Any]]:
        mine = [r for r in rows if r["trdar_cd"] == code and r["grp"] != UNCLASSIFIED]
        total_before = sum(r["before"] or 0 for r in mine) or 1
        total_now = sum(r["now"] or 0 for r in mine) or 1
        return {
            r["grp"]: {
                **counts(r), "change": (r["now"] or 0) - (r["before"] or 0),
                "share_before_pct": round(100 * (r["before"] or 0) / total_before, 1),
                "share_now_pct": round(100 * (r["now"] or 0) / total_now, 1),
            }
            for r in mine
        }

    def unclassified(code: str) -> dict[str, Any]:
        mine = [r for r in rows if r["trdar_cd"] == code]
        other = next((counts(r) for r in mine if r["grp"] == UNCLASSIFIED), counts({}))
        total_before = sum(r["before"] or 0 for r in mine) or 1
        total_now = sum(r["now"] or 0 for r in mine) or 1
        return {**other, "of_all_before_pct": round(100 * other["before"] / total_before, 1),
                "of_all_now_pct": round(100 * other["now"] / total_now, 1)}

    mine, city = shares(cd), shares(SEOUL)
    groups = [
        {"group": g, **v, "seoul_share_before_pct": city.get(g, {}).get("share_before_pct"),
         "seoul_share_now_pct": city.get(g, {}).get("share_now_pct")}
        for g, v in mine.items()
    ]
    groups.sort(key=lambda x: x["share_now_pct"] - x["share_before_pct"], reverse=True)
    return {
        "groups": groups,
        "unclassified": {"group": UNCLASSIFIED, **unclassified(cd), "seoul": unclassified(SEOUL), "note": UNCLASSIFIED_NOTE},
    }
