"""Numbers behind the story slides. The frontend writes the sentences; every figure in them comes from here."""

from typing import Any

import h3
from sqlalchemy import text

from app.config import StorySettings
from app.db import engine
from app.services.cells import ALL, cell_survival, survival_window

SEOUL_YEARS = text(
    "SELECT year, net, open_end, close_rate FROM district_year WHERE trdar_cd = 'SEOUL' AND grp = :grp ORDER BY year"
)

CELL_YEAR = text(
    """
    SELECT y.cell, n.name, y.net, y.open_start, y.close_rate
    FROM cell_year y JOIN cell_name n USING (res, cell)
    WHERE y.res = :res AND y.year = :year AND y.grp = :grp
    """
)

CELL_GROWTH = text(
    """
    SELECT a.cell, n.name, a.open_end - coalesce(b.open_end, 0) AS gain
    FROM cell_year a
    JOIN cell_name n USING (res, cell)
    LEFT JOIN cell_year b ON b.res = a.res AND b.cell = a.cell AND b.grp = a.grp AND b.year = :start
    WHERE a.res = :res AND a.grp = :grp AND a.year = :end
    ORDER BY gain DESC LIMIT :limit
    """
)

# Cells that grew in every one of the years start..end, by total growth.
STEADY_GROWTH = text(
    """
    SELECT y.cell, n.name, sum(y.net)::int AS net
    FROM cell_year y JOIN cell_name n USING (res, cell)
    WHERE y.res = :res AND y.grp = :grp AND y.year BETWEEN :start AND :end
    GROUP BY y.cell, n.name
    HAVING count(*) = :end - :start + 1 AND min(y.net) > 0
    ORDER BY net DESC LIMIT :limit
    """
)

SEOUL_LOTS = text("SELECT year, lots, businesses FROM seoul_lots WHERE year BETWEEN :start AND :end ORDER BY year")

# Cells whose businesses grew by at least :min_gain, with the lots holding them at both ends.
CELL_SPACE = text(
    """
    SELECT a.cell, n.name, coalesce(b.lots, 0) AS l0, a.lots AS l1, coalesce(b.businesses, 0) AS b0, a.businesses AS b1
    FROM cell_lots a
    LEFT JOIN cell_lots b ON b.res = a.res AND b.cell = a.cell AND b.year = :start
    JOIN cell_name n ON n.res = a.res AND n.cell = a.cell
    WHERE a.res = :res AND a.year = :end AND a.businesses - coalesce(b.businesses, 0) >= :min_gain
    """
)

SPOTLIGHT_CELL = text(
    """
    SELECT cell FROM cell_name n JOIN cell_year y USING (res, cell)
    WHERE n.res = :res AND n.name LIKE '%' || :name AND y.grp = :grp AND y.year = :year
    ORDER BY y.open_end DESC LIMIT 1
    """
)

SPOTLIGHT_FRAMES = text(
    """
    SELECT year, cell, net FROM cell_year
    WHERE res = :res AND grp = :grp AND year BETWEEN :start AND :end AND cell = ANY(:cells)
    """
)


def new_lot_share(l0: int, l1: int, b0: int, b1: int) -> float:
    """Share of the growth in businesses that came from more lots rather than more businesses per lot.

    The new lots are counted at the old businesses per lot (one where there were none); the rest of the growth went
    into lots that already had shops. Clamped to 0..1.
    """
    if b1 <= b0:
        return 0.0
    spread = (l1 - l0) * (b0 / l0 if l0 else 1)
    return min(1.0, max(0.0, spread / (b1 - b0)))


def story(cfg: StorySettings, resolutions: list[int], start_year: int, rate_min_base: int, survival: dict[str, int]) -> dict[str, Any]:
    """start_year: the first year the slides show. Older records mostly kept the shops that lasted, so earlier years read too well."""
    coarse, fine = min(resolutions), max(resolutions)
    with engine.connect() as conn:
        seoul = [dict(r) for r in conn.execute(SEOUL_YEARS, {"grp": ALL}).mappings() if r["year"] >= start_year]
        focus = {r["year"]: r for r in conn.execute(SEOUL_YEARS, {"grp": cfg.story_focus_group}).mappings()}
        # The last full year: the latest year is still running.
        year = seoul[-1]["year"] - 1
        by_year = {r["year"]: r for r in seoul}

        # 1. Seoul turns to decline: first year after a run of growth in which Seoul shrank.
        first_down = next(y for y in range(year, seoul[0]["year"], -1) if by_year[y]["net"] < 0 and by_year[y - 1]["net"] >= 0)
        grow_from = first_down - 1
        while by_year.get(grow_from - 1, {"net": -1})["net"] > 0:
            grow_from -= 1
        cells_now = conn.execute(CELL_YEAR, {"res": coarse, "year": year, "grp": ALL}).mappings().all()
        decline = sorted(cells_now, key=lambda r: r["net"])[: cfg.story_top_cells]

        # 2. A neighborhood that rose and cooled: every year of the cells around it.
        center = conn.execute(SPOTLIGHT_CELL, {"res": coarse, "name": cfg.story_spotlight, "grp": ALL, "year": year}).scalar_one()
        ring = list(h3.grid_disk(h3.cell_to_center_child(center, fine), cfg.story_spotlight_rings))
        frames: dict[int, list[list[Any]]] = {}
        for y, cell, net in conn.execute(
            SPOTLIGHT_FRAMES, {"res": fine, "grp": ALL, "start": cfg.story_spotlight_from, "end": year, "cells": ring}
        ):
            frames.setdefault(y, []).append([cell, net])
        recent = sum(net for y, v in frames.items() if y > year - cfg.story_recent_years for _, net in v)

        # 3. One group's growth, and where it grew most.
        growth = conn.execute(
            CELL_GROWTH, {"res": coarse, "grp": cfg.story_focus_group, "start": cfg.story_growth_from, "end": year, "limit": cfg.story_top_cells}
        ).mappings().all()

        # 4. Newer businesses close sooner; where closings run high now.
        seoul_close = by_year[year]["close_rate"]
        high_close = [
            [r["cell"], r["close_rate"] - seoul_close] for r in cells_now
            if r["open_start"] >= rate_min_base and r["close_rate"] is not None and r["close_rate"] >= seoul_close * cfg.story_close_ratio
        ]
        start, end = survival_window(conn, survival["window_years"])
        rates = conn.execute(
            text("SELECT year, survived::float / opened FROM seoul_survival WHERE grp = :grp AND year >= :start ORDER BY year"),
            {"grp": ALL, "start": start_year},
        ).all()

        # 3b. Room for the new businesses: more lots (spreading into alleys) or more per lot (stacking in buildings).
        lots = conn.execute(SEOUL_LOTS, {"start": cfg.story_growth_from, "end": year}).all()
        space = []
        for r in conn.execute(CELL_SPACE, {"res": coarse, "start": cfg.story_growth_from, "end": year, "min_gain": cfg.story_space_min_gain}).mappings():
            gain = r["b1"] - r["b0"]
            spread = round(gain * new_lot_share(r["l0"], r["l1"], r["b0"], r["b1"]))
            space.append({"cell": r["cell"], "name": r["name"], "spread": spread, "stack": gain - spread})

        # 6. Cells that kept growing while Seoul shrank.
        steady = conn.execute(
            STEADY_GROWTH, {"res": fine, "grp": ALL, "start": year - cfg.story_next_years + 1, "end": year, "limit": cfg.story_next_count}
        ).mappings().all()

    # 5. The same group lasts longer in some places than others.
    place = cell_survival(coarse, cfg.story_focus_group, survival["window_years"], cfg.story_focus_min_opened, survival["prior_min_opened"])
    ranked = sorted(place["cells"], key=lambda c: c["rate"])
    q = lambda p: ranked[int(p * (len(ranked) - 1))]["rate"]  # noqa: E731
    best = max(rates, key=lambda r: r[1])

    return {
        "year": year,
        "coarse_res": coarse,
        "fine_res": fine,
        "decline": {
            "net": by_year[year]["net"], "grow_from": grow_from, "first_down": first_down,
            "covid": [cfg.story_covid_from, cfg.story_covid_to],
            "series": [[r["year"], r["net"]] for r in seoul if r["year"] <= year],
            "cells": [[r["cell"], r["net"]] for r in decline],
        },
        "spotlight": {
            "name": cfg.story_spotlight, "center": h3.cell_to_latlng(center)[::-1], "recent_years": cfg.story_recent_years,
            "recent_net": recent, "start": cfg.story_spotlight_from, "end": year,
            "frames": {str(y): v for y, v in sorted(frames.items())},
        },
        "growth": {
            "group": cfg.story_focus_group, "start": cfg.story_growth_from,
            "count_start": focus[cfg.story_growth_from]["open_end"], "count_end": focus[year]["open_end"],
            "series": [[y, r["open_end"]] for y, r in sorted(focus.items()) if cfg.story_growth_from <= y <= year],
            "top": [[r["name"], r["gain"]] for r in growth[:4]],
            "cells": [[r["cell"], r["gain"]] for r in growth],
        },
        "space": {
            "start": lots[0][0], "end": lots[-1][0],
            "lots_start": lots[0][1], "lots_end": lots[-1][1], "biz_start": lots[0][2], "biz_end": lots[-1][2],
            "share": new_lot_share(lots[0][1], lots[-1][1], lots[0][2], lots[-1][2]),
            "series": [[y, b / n] for y, n, b in lots],
            "spread": max(space, key=lambda c: c["spread"]) if space else None,
            "stack": max(space, key=lambda c: c["stack"]) if space else None,
            "cells": [[c["cell"], c["spread"] - c["stack"]] for c in space],
        },
        "survival": {
            "years": survival["years"], "series": [[y, r] for y, r in rates],
            "latest": list(rates[-1]), "best": list(best),
            "close_rate": seoul_close, "close_ratio": cfg.story_close_ratio, "cells": high_close,
        },
        "place": {
            "group": cfg.story_focus_group, "min_opened": cfg.story_focus_min_opened, "start": start, "end": end,
            "seoul_rate": place["seoul_rate"], "count": len(ranked),
            "low": {"name": ranked[0]["name"], "rate": ranked[0]["rate"]},
            "high": {"name": ranked[-1]["name"], "rate": ranked[-1]["rate"]},
            "p10": q(0.1), "p90": q(0.9),
            "cells": [[c["cell"], c["rate"] - place["seoul_rate"]] for c in ranked],
        },
        "next": {
            "start": year - cfg.story_next_years + 1, "end": year,
            "cells": [{"cell": r["cell"], "name": r["name"], "net": r["net"], "center": h3.cell_to_latlng(r["cell"])[::-1]} for r in steady],
        },
    }
