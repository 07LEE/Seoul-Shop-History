from app.services import region


def test_region_has_every_gu(settings):
    geo = region.region_geo(settings.district_simplify_tolerance, settings.map_bounds_padding)
    assert geo is not None
    assert len(geo["gu"]["features"]) == 25
    west, south, east, north = geo["bounds"]
    assert west < 126.98 < east and south < 37.57 < north
