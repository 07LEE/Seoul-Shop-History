"""Expose the shop history data as MCP tools for LLMs.

- HTTP: mounted at /mcp on the API server (see app.main)
- stdio: python -m app.mcp_server
"""

from datetime import date
from typing import Any

from mcp.server.mcpserver import MCPServer

from app import services

mcp = MCPServer(
    name="seoul-shop-history",
    title="골목 흥망사",
    instructions=(
        "Look up shop opening and closing history from Seoul license data (restaurants and cafes/snack bars). "
        "Neighborhoods are matched by the dong name in the address, such as '연남동' or '성수동2가'. "
        "Closures are often reported later than they happen, so recent closing counts may be low."
    ),
)


@mcp.tool()
def data_period() -> dict[str, Any]:
    """Period covered by the collected data (earliest license date, latest date) and the number of shops."""
    return services.shop_period()


@mcp.tool()
def place_history(address: str, limit: int = 50) -> list[dict[str, Any]]:
    """Return shops that were at an address (partial match allowed), grouped by lot (jibun_key), in license date order.

    address examples: '용산동2가 45-9', '양재대로115길 45'
    """
    return services.place_history(address, limit)


@mcp.tool()
def neighborhood_trend(area: str, start_year: int | None = None, end_year: int | None = None) -> dict[str, Any]:
    """Return yearly openings and closings in a neighborhood, and the business type mix of shops opened in that period.

    area examples: '연남동', '고척동'. Leave the years empty for the whole period.
    """
    return services.neighborhood_trend(area, start_year, end_year)


@mcp.tool()
def compare_neighborhoods(areas: list[str]) -> list[dict[str, Any]]:
    """Compare two or three neighborhoods: total shops, open, closed, and average lifetime (years) of closed shops."""
    return [services.area_summary(a) for a in areas]


@mcp.tool()
def shops_open_at(at: date) -> list[dict[str, Any]]:
    """Shops that were open on the given date (YYYY-MM-DD)."""
    features = services.shops_at(at)["features"]
    return [{**f["properties"], "lon": f["geometry"]["coordinates"][0], "lat": f["geometry"]["coordinates"][1]} for f in features]


if __name__ == "__main__":
    mcp.run()
