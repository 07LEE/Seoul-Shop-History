"""Expose the shop history data as MCP tools for LLMs.

- HTTP: mounted at /mcp on the API server (see app.main)
- stdio: python -m app.mcp_server
"""

from datetime import date
from typing import Any

from mcp.server.mcpserver import MCPServer

from app.services import districts, shops
from app.config import settings

mcp = MCPServer(
    name="seoul-shop-history",
    title="골목 흥망사",
    instructions=(
        "Look up shop opening and closing history from Seoul license data (restaurants and cafes/snack bars). "
        "Neighborhoods are matched by the dong name in the address, such as '연남동' or '성수동2가'. "
        "Closures are often reported later than they happen, so recent closing counts may be low. "
        "District tools work on Seoul commercial district areas (상권) and business groups such as 카페, 한식, 주점; "
        "'전체' means all groups. Use find_districts first when a district name may be ambiguous."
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


if __name__ == "__main__":
    mcp.run()
