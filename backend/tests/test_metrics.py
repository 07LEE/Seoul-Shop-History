from sqlalchemy import text


def test_counts_add_up_every_row(conn):
    bad = conn.execute(text("SELECT count(*) FROM district_year WHERE open_start + opened - closed <> open_end")).scalar_one()
    assert bad == 0


def test_groups_sum_to_all(conn):
    bad = conn.execute(text(
        """
        SELECT count(*) FROM (
            SELECT trdar_cd, year, sum(open_end) FILTER (WHERE grp <> '전체') AS parts,
                   max(open_end) FILTER (WHERE grp = '전체') AS total
            FROM district_year GROUP BY trdar_cd, year
        ) x WHERE parts <> total
        """
    )).scalar_one()
    assert bad == 0


def test_seoul_matches_open_businesses(conn):
    seoul, actual = conn.execute(text(
        """
        SELECT (SELECT open_end FROM district_year WHERE trdar_cd = 'SEOUL' AND grp = '전체'
                ORDER BY year DESC LIMIT 1),
               (SELECT count(*) FROM business b JOIN uptae_group g ON g.uptae = coalesce(b.uptae, '')
                WHERE g.grp <> '제외' AND b.closed_on IS NULL)
        """
    )).one()
    assert seoul == actual


def test_every_uptae_has_a_group(conn):
    missing = conn.execute(text(
        "SELECT count(DISTINCT coalesce(uptae, '')) FROM business WHERE coalesce(uptae, '') NOT IN (SELECT uptae FROM uptae_group)"
    )).scalar_one()
    assert missing == 0


def test_numeric_areas_are_kept(conn):
    # Values like "1,926.52" or ".00" must parse instead of turning into NULL.
    lost = conn.execute(text(
        """
        SELECT count(*) FROM license_raw r JOIN shop s USING (service, mgtno)
        WHERE replace(trim(r.data->>'SITEAREA'), ',', '') ~ '^\\d*\\.?\\d+$' AND s.area IS NULL
        """
    )).scalar_one()
    assert lost == 0
