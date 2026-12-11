import pytest

from app.services import districts


def test_mask_small_empties_noisy_values():
    row = {"open_start": 3, "open_end": 5, "net": 2, "close_rate": 0.5, "avg_age_open": 1.0}
    masked = districts.mask_small(row, 20)
    assert masked["close_rate"] is None and masked["avg_age_open"] is None
    assert masked["net"] == 2 and masked["open_end"] == 5
    assert districts.mask_small({**row, "open_start": 20}, 20)["close_rate"] == 0.5


def test_map_values_hide_small_districts(settings, last_year):
    rows = districts.district_metrics(last_year, "전체", settings.rate_min_base)
    small = [r for r in rows if r["open_start"] < settings.rate_min_base]
    assert small and all(r["close_rate"] is None for r in small)


@pytest.mark.parametrize("metric", ["net", "close_rate", "avg_age_open"])
def test_ranking_matches_map_values(settings, last_year, metric):
    rows = districts.district_metrics(last_year, "카페", settings.rate_min_base)
    expected = [r["trdar_cd"] for r in sorted((r for r in rows if r[metric] is not None),
                                               key=lambda r: (r[metric], r["open_end"]), reverse=True)[:5]]
    ranking = districts.district_ranking(last_year, "카페", metric, 5, settings.rate_min_base)
    assert [r["trdar_cd"] for r in ranking["top"]] == expected


def test_ranking_rejects_unknown_metric(settings, last_year):
    with pytest.raises(ValueError):
        districts.district_ranking(last_year, "전체", "stage", 5, settings.rate_min_base)


def test_rising_change_equals_openings_minus_closings(settings):
    result = districts.rising_districts("전체", None, None, None, "count", 2000, settings.mix_compare_years,
                                        settings.rate_min_base)
    rows = result["rising"] + [result["seoul"]]
    assert all(r["opened"] - r["closed"] == r["change"] for r in rows)


def test_group_shares_exclude_unclassified(settings):
    result = districts.uptae_shift("서울", None, None, settings.mix_compare_years)
    assert all(g["group"] != districts.UNCLASSIFIED for g in result["groups"])
    assert sum(g["share_now_pct"] for g in result["groups"]) == pytest.approx(100, abs=0.5)


def test_panel_mix_matches_mcp(settings, last_year):
    cd = districts.find_districts("연남동(홍대)", 1)[0]["trdar_cd"]
    trend = districts.district_trend(cd, "전체", last_year, settings.mix_compare_years, settings.rate_min_base)
    shift = districts.uptae_shift(cd, last_year - settings.mix_compare_years, last_year, settings.mix_compare_years)
    assert trend["mix"]["groups"] == shift["groups"]


def test_ambiguous_name_returns_candidates(settings):
    result = districts.district_flow("경리단길", "전체", None, None, settings.mix_compare_years, settings.rate_min_base)
    assert "error" in result and len(result["candidates"]) >= 2


def test_exact_name_resolves(settings):
    result = districts.district_flow("연남동(홍대)", "전체", None, None, settings.mix_compare_years, settings.rate_min_base)
    assert result["district"]["name"] == "연남동(홍대)"
    assert len(result["years"]) == settings.mix_compare_years + 1
