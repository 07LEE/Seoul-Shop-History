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
    lots = conn.execute(text("SELECT lots FROM seoul_lots WHERE year = :y"), {"y": last_year}).scalar_one()
    assert s["space"]["lots_end"] == lots and 0 <= s["space"]["share"] <= 1
    assert s["space"]["spread"]["spread"] >= s["space"]["stack"]["spread"]


def test_new_lot_share():
    assert story.new_lot_share(100, 200, 100, 200) == 1.0
    assert story.new_lot_share(100, 100, 100, 200) == 0.0
    assert abs(story.new_lot_share(100, 150, 100, 250) - 1 / 3) < 1e-9
    assert story.new_lot_share(100, 90, 100, 80) == 0.0
    assert story.new_lot_share(0, 10, 0, 50) == 0.2


def test_cell_trend_lots_only_for_all(conn, last_year):
    cell = conn.execute(text("SELECT cell FROM cell_lots WHERE year = :y ORDER BY businesses DESC LIMIT 1"), {"y": last_year}).scalar_one()
    every = {r["year"]: r for r in cells.cell_trend(cell, "전체")["years"]}
    assert every[last_year]["lots"] and every[last_year]["lot_businesses"] >= every[last_year]["lots"]
    assert all(r["lots"] is None for r in cells.cell_trend(cell, "카페")["years"])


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


def test_cell_search_api():
    from app.main import cell_search

    hits = cell_search("연남")
    assert hits and all("연남" in h["name"] and h["res"] == min(GridSettings().resolutions) for h in hits)
    assert cell_search(" ") == []


def test_cache_follows_data_version(conn):
    from app import cache

    calls = []
    build = lambda: calls.append(1) or len(calls)  # noqa: E731
    assert cache.memo("t", build) == cache.memo("t", build) == 1
    cache.bump(conn)
    conn.commit()
    assert cache.memo("t", build) == 2
    tag = cache.etag(cache.version(), "/api/story?")
    assert cache.matches(f"W/{tag}", tag) and cache.matches(f'"x", {tag}', tag) and not cache.matches(None, tag)


def test_mcp_tools_registered():
    import asyncio

    from app.mcp_server import mcp

    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert {"find_cells", "cell_trend", "survival_ranking", "cell_survival", "seoul_overview"} <= names


def test_next_collection_time():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.scheduler import next_run

    tz = ZoneInfo("Asia/Seoul")
    now = datetime(2026, 12, 11, 22, 30, tzinfo=tz)
    assert next_run(None, now, 7, 4) == datetime(2026, 12, 12, 4, tzinfo=tz)
    assert next_run(datetime(2026, 12, 10, 22, 48, tzinfo=tz), now, 7, 4) == datetime(2026, 12, 17, 4, tzinfo=tz)
    # Overdue: the next 4 o'clock, not right away.
    assert next_run(datetime(2026, 11, 1, 5, tzinfo=tz), now, 7, 4) == datetime(2026, 12, 12, 4, tzinfo=tz)


def test_data_info():
    from app.services import shops

    d = shops.data_info("Asia/Seoul")
    assert d["fetched_on"] and d["last_record"] and d["licenses"] >= d["businesses"] > d["unlocated"] >= 0


def test_outlook_next_to_seoul():
    from app import mcp_server

    o = mcp_server._outlook("8830e1d847fffff", "카페")
    assert o["name"] and o["year"] == o["years"][-1]["year"] and o["close_years"][1] == o["year"]
    assert 0 < o["share"] < 1 and 0 < o["seoul_share"] < 1 and 0 < o["close_rate"] < 1 and 0 < o["seoul_close_rate"] < 1
    assert o["open_end"] == o["years"][-1]["open_end"]
    assert o["survival"] is None or o["survival"]["group"] == "카페"
    both = mcp_server.compare_cells(["8830e1d847fffff", "없는동네"], "카페")
    assert both[0]["cell"] == "8830e1d847fffff" and "error" in both[1]
