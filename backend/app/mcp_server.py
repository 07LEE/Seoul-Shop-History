"""Expose the shop history data as MCP tools for LLMs.

- HTTP: mounted at /mcp on the API server (see app.main)
- stdio: python -m app.mcp_server
"""

from datetime import date
from typing import Any

from mcp.server.mcpserver import MCPServer

from app.services import cells, districts, shops, story
from app.config import GridSettings, StorySettings, settings

mcp = MCPServer(
    name="seoul-shop-history",
    title="골목 흥망사",
    instructions=(
        "Look up shop opening and closing history from Seoul license data (restaurants and cafes/snack bars). "
        "Neighborhoods are matched by the dong name in the address, such as '연남동' or '성수동2가'. "
        "Closures are often reported later than they happen, so recent closing counts may be low. "
        "District tools work on Seoul commercial district areas (상권) and business groups such as 카페, 한식, 주점; "
        "'전체' means all groups. Use find_districts first when a district name may be ambiguous. "
        "Cell tools work on H3 hexagon cells, which also cover businesses outside official districts; "
        "a cell is named after the gu and dong most of its businesses are in. "
        "Counts by business group are approximate: more new shops are licensed only as 기타, and those whose names "
        "give no hint stay in 기타, so a group's recent trend can read lower than it is (checked against Seoul's official "
        "store statistics, 2021-2025: 카페, 양식, 분식 differed in direction). Treat group trends as a rough direction "
        "and Seoul-wide totals ('전체') as the reliable figure. Closing dates are when a closure was processed, and shops "
        "that closed without reporting are cleared by gu offices years later, so recent survival rates read slightly high."
    ),
)


@mcp.tool()
def data_period() -> dict[str, Any]:
    """Period covered by the collected data (earliest license date, latest date) and the number of shops."""
    return shops.shop_period()


@mcp.tool()
def place_history(address: str, limit: int = 50) -> list[dict[str, Any]]:
    """Return shops that were at an address (partial match allowed), grouped by lot (jibun_key), in license date order.

    address examples: '용산동2가 45-9', '양재대로115길 45'
    """
    return shops.place_history(address, limit)


@mcp.tool()
def neighborhood_trend(area: str, start_year: int | None = None, end_year: int | None = None) -> dict[str, Any]:
    """Return yearly openings and closings in a neighborhood, and the business type mix of shops opened in that period.

    area examples: '연남동', '고척동'. Leave the years empty for the whole period.
    """
    return shops.neighborhood_trend(area, start_year, end_year)


@mcp.tool()
def compare_neighborhoods(areas: list[str]) -> list[dict[str, Any]]:
    """Compare two or three neighborhoods: total shops, open, closed, and average lifetime (years) of closed shops."""
    return [shops.area_summary(a) for a in areas]


@mcp.tool()
def shops_open_at(at: date) -> list[dict[str, Any]]:
    """Shops that were open on the given date (YYYY-MM-DD)."""
    features = shops.shops_at(at)["features"]
    return [{**f["properties"], "lon": f["geometry"]["coordinates"][0], "lat": f["geometry"]["coordinates"][1]} for f in features]


@mcp.tool()
def find_districts(query: str, limit: int = 20) -> list[dict[str, Any]]:
    """Find commercial districts by district name, gu or dong (partial match). Returns codes usable by the other district tools.

    query examples: '연남동', '가로수길', '마포구', '강남역'
    """
    return districts.find_districts(query, limit)


@mcp.tool()
def district_trend(
    district: str, group: str = "전체", start_year: int | None = None, end_year: int | None = None
) -> dict[str, Any]:
    """Yearly flow of one commercial district: businesses open at year end, openings, closings, net change,
    open/close rates, average age of open businesses, average lifetime of closed ones, and the district stage
    (다이나믹, 상권확장, 상권축소, 정체), with Seoul-wide rates for the same years.

    district: district code or name (partial match). group: business group, '전체' for all.
    Leave the years empty for the last ten full years.
    """
    return districts.district_flow(district, group, start_year, end_year, settings.mix_compare_years, settings.rate_min_base)


@mcp.tool()
def district_ranking(
    metric: str = "net", year: int | None = None, group: str = "전체", gu: str | None = None, limit: int = 10
) -> dict[str, Any]:
    """Districts with the highest and lowest value of one metric in one year. This is the ranking the map shows.

    metric: net, opened, closed, open_end, open_rate, close_rate, avg_age_open, avg_life_closed.
    Rates and ages are left out for districts with few businesses at the start of the year.
    Leave the year empty for the last full year. gu: limit to one gu such as '마포구'.
    """
    return districts.district_ranking(year, group, metric, limit, settings.rate_min_base, gu)


@mcp.tool()
def rising_districts(
    group: str = "전체",
    start_year: int | None = None,
    end_year: int | None = None,
    gu: str | None = None,
    by: str = "count",
    limit: int = 10,
) -> dict[str, Any]:
    """Districts that grew and shrank the most from the end of start_year to the end of end_year, by businesses open.

    by: 'count' ranks by change in number of businesses, 'pct' by percent change (small districts left out).
    gu: limit to one gu such as '마포구'. group: business group, '전체' for all.
    Leave the years empty for the last ten full years.
    """
    return districts.rising_districts(
        group, start_year, end_year, gu, by, limit, settings.mix_compare_years, settings.rate_min_base
    )


@mcp.tool()
def uptae_shift(district: str, start_year: int | None = None, end_year: int | None = None) -> dict[str, Any]:
    """How the business group mix of a district changed from the end of start_year to the end of end_year
    (e.g. 한식 down, 카페 up), with each group's share next to its Seoul-wide share. Use '서울' for all of Seoul.
    Shares exclude 기타, which is reported separately because more licenses use it over time.

    Leave the years empty for the last ten full years.
    """
    return districts.uptae_shift(district, start_year, end_year, settings.mix_compare_years)



def _coarse() -> int:
    return min(GridSettings().resolutions)


def _survival_args() -> tuple[int, int, int]:
    return settings.survival_window_years, settings.survival_min_opened, settings.survival_prior_min_opened


@mcp.tool()
def find_cells(query: str, res: int | None = None, limit: int = 20) -> list[dict[str, Any]]:
    """Find H3 cells by H3 index or gu/dong name (partial match), busiest first.

    Resolutions in use: the coarser one is about 530 m per side, the finer one about 200 m. query examples: '연남동', '마포구'.
    """
    return cells.find_cells(query, res, limit)


@mcp.tool()
def cell_trend(cell: str, group: str = "전체") -> dict[str, Any]:
    """Yearly businesses open at year end, net change and close rate of one cell. For group '전체' also the lots
    (jibun addresses) holding open businesses and the businesses on them: more lots means shops spread into new
    buildings and alleys, more businesses per lot means they stacked into the same buildings.

    cell: H3 index, or a dong name when one coarse cell carries it (otherwise candidates are returned).
    """
    found = cells.resolve_cell(cell, _coarse())
    if "cell" not in found:
        return {"error": f"no single cell matches '{cell}'", **found}
    return cells.cell_trend(found["cell"], group) or {"error": "cell not found"}


@mcp.tool()
def survival_ranking(group: str = "전체", area: str | None = None, limit: int = 10) -> dict[str, Any]:
    """Where businesses of a group last longest and shortest: the share still open after SURVIVAL_YEARS (3) years,
    per coarse cell, for businesses opened in the last ten followed years. This is what the survival map shows.

    area: limit to cells whose name contains it, such as '마포구' or '성수동'.
    Temporary licenses (closed within a month) and bulk closings by gu offices are left out.
    """
    return cells.survival_ranking(_coarse(), group, area, limit, *_survival_args())


@mcp.tool()
def cell_survival(cell: str) -> dict[str, Any]:
    """3-year survival of each business group in one coarse cell, next to the Seoul rate of that group.
    Use it to answer "how long does a 카페 last if opened here".

    cell: H3 index or a dong name (see find_cells).
    """
    found = cells.resolve_cell(cell, _coarse())
    if "cell" not in found:
        return {"error": f"no single cell matches '{cell}'", **found}
    return cells.cell_survival_detail(found["cell"], *_survival_args()) or {"error": "cell not found"}


@mcp.tool()
def cell_outlook(cell: str, group: str = "전체") -> dict[str, Any]:
    """Everything about one group in one place, each next to Seoul: businesses open now and ten years ago, the net
    change, the group's share of the place's businesses (share vs seoul_share: above means it is crowded with that
    group), the yearly close rate of the last three years, and the 3-year survival rate. Use it for
    "what if I open a 카페 in 연남동". Group trends since about 2021 are rough because new licenses often say '기타'.

    cell: H3 index or a dong name (see find_cells).
    """
    return _outlook(cell, group)


@mcp.tool()
def compare_cells(places: list[str], group: str = "전체") -> list[dict[str, Any]]:
    """cell_outlook for two or more places side by side, such as ['연남동', '성수동'] for '카페'."""
    return [_outlook(p, group) for p in places]


def _outlook(cell: str, group: str) -> dict[str, Any]:
    found = cells.resolve_cell(cell, _coarse())
    if "cell" not in found:
        return {"error": f"no single cell matches '{cell}'", **found}
    s = settings
    return cells.outlook(found["cell"], group, s.outlook_recent_years, s.outlook_close_years, *_survival_args()) or {"error": "cell not found"}


@mcp.tool()
def seoul_overview() -> dict[str, Any]:
    """The figures behind the story screen: Seoul's turn to decline, a neighborhood that spread and cooled,
    the growth of one group, where the new businesses found room (new lots versus more per lot; share is the part
    from new lots), 3-year survival by opening year, how survival differs by place, and cells that kept growing.
    Cell lists are [h3 index, value] pairs.
    """
    return story.story(StorySettings(), GridSettings().resolutions, settings.flow_default_start_year, settings.rate_min_base,
                       {"years": settings.survival_years, "window_years": settings.survival_window_years,
                        "prior_min_opened": settings.survival_prior_min_opened})


if __name__ == "__main__":
    mcp.run()
