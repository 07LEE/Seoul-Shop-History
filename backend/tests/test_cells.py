from sqlalchemy import text

from app.config import GridSettings, StorySettings
from app.services import cells, story


def test_shrink_pulls_small_cells_toward_seoul():
    # Same observed rate, fewer businesses: closer to the Seoul rate.
    small = cells.shrink(10, 3, 0.7, 50)
    big = cells.shrink(1000, 300, 0.7, 50)
    assert abs(small - 0.7) < abs(big - 0.7)
    assert abs(big - 0.3) < 0.02


def test_prior_weight_is_large_when_cells_differ_only_by_chance():
    even = [(100, 70)] * 50
    spread = [(100, 40), (100, 95)] * 25
    assert cells.prior_weight(even, 0.7, 30) > cells.prior_weight(spread, 0.7, 30)


def test_cell_survival_rates_are_shares(settings):
    res = min(GridSettings().resolutions)
    result = cells.cell_survival(res, "카페", settings.survival_window_years, settings.survival_min_opened, settings.survival_prior_min_opened)
    assert result["end"] - result["start"] + 1 == settings.survival_window_years
    assert result["cells"] and all(0 <= c["rate"] <= 1 and c["opened"] >= settings.survival_min_opened for c in result["cells"])


def test_cell_survival_detail_lists_all_first(settings, conn):
    res = min(GridSettings().resolutions)
    cell = conn.execute(text(
        "SELECT cell FROM cell_survival WHERE res = :res AND grp = '전체' GROUP BY cell ORDER BY sum(opened) DESC LIMIT 1"
    ), {"res": res}).scalar_one()
    detail = cells.cell_survival_detail(cell, settings.survival_window_years, settings.survival_min_opened, settings.survival_prior_min_opened)
    assert detail["groups"][0]["group"] == "전체"
    assert cells.cell_survival_detail("nope", 10, 10, 30) is None


def test_seoul_flow_months_add_up_to_years(last_year):
    flow = cells.seoul_flow("전체")
    year = next(y for y in flow["years"] if y["year"] == last_year)
    months = [m for m in flow["months"] if m["month"].startswith(str(last_year))]
    assert sum(m["opened"] for m in months) == year["opened"]
    assert sum(m["closed"] for m in months) == year["closed"]


def test_story_matches_seoul_metrics(settings, conn, last_year):
    s = story.story(StorySettings(), GridSettings().resolutions, settings.flow_default_start_year, settings.rate_min_base,
                    {"years": settings.survival_years, "window_years": settings.survival_window_years,
                     "prior_min_opened": settings.survival_prior_min_opened})
    net = conn.execute(text("SELECT net FROM district_year WHERE trdar_cd = 'SEOUL' AND grp = '전체' AND year = :y"), {"y": last_year}).scalar_one()
    assert s["year"] == last_year and s["decline"]["net"] == net
    assert s["decline"]["series"][0][0] == settings.flow_default_start_year
    assert s["place"]["low"]["rate"] <= s["place"]["p10"] <= s["place"]["p90"] <= s["place"]["high"]["rate"]
    assert all(c["net"] > 0 for c in s["next"]["cells"])


def test_find_and_resolve_cells():
    found = cells.find_cells("연남동", None, 20)
    assert found and all("연남동" in r["name"] for r in found)
    res = min(GridSettings().resolutions)
    assert cells.resolve_cell(found[0]["cell"], res) == {"cell": found[0]["cell"]}
    assert "candidates" in cells.resolve_cell("동", res)


def test_survival_ranking_matches_map(settings):
    res = min(GridSettings().resolutions)
    args = (settings.survival_window_years, settings.survival_min_opened, settings.survival_prior_min_opened)
    ranking = cells.survival_ranking(res, "카페", None, 5, *args)
    on_map = sorted(cells.cell_survival(res, "카페", *args)["cells"], key=lambda c: c["rate"])
    assert [c["cell"] for c in ranking["shortest"]] == [c["cell"] for c in on_map[:5]]
    in_area = cells.survival_ranking(res, "카페", "마포구", 50, *args)
    assert all("마포구" in c["name"] for c in in_area["longest"])


def test_mcp_tools_registered():
    import asyncio

    from app.mcp_server import mcp

    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert {"find_cells", "cell_trend", "survival_ranking", "cell_survival", "seoul_overview"} <= names
