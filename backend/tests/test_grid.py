import h3
from sqlalchemy import text

from app.config import GridSettings


def test_every_located_business_has_one_cell_per_resolution(conn):
    resolutions = GridSettings().resolutions
    located = conn.execute(text("SELECT count(*) FROM business WHERE geom IS NOT NULL")).scalar_one()
    counts = dict(conn.execute(text("SELECT res, count(DISTINCT business_id) FROM business_cell GROUP BY res")).all())
    assert counts == {res: located for res in resolutions}


def test_cells_contain_the_business_and_nest_in_coarser_cells(conn):
    finest, *coarser = sorted(GridSettings().resolutions, reverse=True)
    rows = conn.execute(text("""
        SELECT ST_Y(b.geom), ST_X(b.geom), array_agg(c.cell ORDER BY c.res DESC)
        FROM business b JOIN business_cell c USING (business_id)
        GROUP BY b.business_id, b.geom ORDER BY b.business_id LIMIT 500
    """)).all()
    for lat, lng, cells in rows:
        assert cells[0] == h3.latlng_to_cell(lat, lng, finest)
        assert cells[1:] == [h3.cell_to_parent(cells[0], res) for res in coarser]


def test_cell_counts_add_up_every_row(conn):
    bad = conn.execute(text("SELECT count(*) FROM cell_year WHERE open_start + opened - closed <> open_end")).scalar_one()
    assert bad == 0


def test_cell_groups_sum_to_all(conn):
    bad = conn.execute(text(
        """
        SELECT count(*) FROM (
            SELECT res, cell, year, sum(open_end) FILTER (WHERE grp <> '전체') AS parts,
                   max(open_end) FILTER (WHERE grp = '전체') AS total
            FROM cell_year GROUP BY res, cell, year
        ) x WHERE parts <> total
        """
    )).scalar_one()
    assert bad == 0


def test_cells_cover_every_located_open_business(conn, last_year):
    # Seoul total minus businesses without a location equals the sum over cells, at every resolution.
    rows = conn.execute(text(
        """
        SELECT c.res, sum(c.open_end),
               (SELECT open_end FROM district_year WHERE trdar_cd = 'SEOUL' AND grp = '전체' AND year = :y)
             - (SELECT count(*) FROM business b JOIN uptae_group g ON g.uptae = coalesce(b.uptae, '')
                WHERE g.grp <> '제외' AND b.geom IS NULL AND b.opened_on <= make_date(:y, 12, 31)
                  AND (b.closed_on IS NULL OR b.closed_on > make_date(:y, 12, 31)))
        FROM cell_year c WHERE c.grp = '전체' AND c.year = :y GROUP BY c.res
        """
    ), {"y": last_year}).all()
    assert rows and all(cells == expected for _, cells, expected in rows)
