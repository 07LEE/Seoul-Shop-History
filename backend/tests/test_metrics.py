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


def test_months_add_up_to_years(conn):
    bad = conn.execute(text(
        """
        SELECT count(*) FROM (
            SELECT grp, extract(year FROM month)::int AS year, sum(opened) AS opened, sum(closed) AS closed,
                   max(open_end) FILTER (WHERE extract(month FROM month) = 12) AS open_end
            FROM seoul_month GROUP BY 1, 2
        ) m JOIN district_year d ON d.trdar_cd = 'SEOUL' AND d.grp = m.grp AND d.year = m.year
        WHERE m.opened <> d.opened OR m.closed <> d.closed OR (m.open_end IS NOT NULL AND m.open_end <> d.open_end)
        """
    )).scalar_one()
    assert bad == 0


def test_bulk_closings_are_part_of_closings(conn):
    bad = conn.execute(text("SELECT count(*) FROM seoul_month WHERE bulk_closed > closed OR bulk_closed < 0")).scalar_one()
    assert bad == 0


def test_every_business_has_one_group(conn):
    missing, extra = conn.execute(text(
        """
        SELECT (SELECT count(*) FROM business b WHERE NOT EXISTS (SELECT 1 FROM business_group g WHERE g.business_id = b.business_id)),
               (SELECT count(*) FROM business_group) - (SELECT count(*) FROM business)
        """
    )).one()
    assert missing == 0 and extra == 0


def test_name_rules_only_split_other(conn):
    # Only businesses whose license type maps to 기타 may get a group from their name.
    moved = conn.execute(text(
        """
        SELECT count(*) FROM business b
        JOIN uptae_group u ON u.uptae = coalesce(b.uptae, '')
        JOIN business_group g ON g.business_id = b.business_id
        WHERE u.grp <> g.grp AND u.grp <> '기타'
        """
    )).scalar_one()
    assert moved == 0


def test_name_rule_examples(conn):
    from app.metrics import NAME_RULES_CSV
    import csv
    import re

    rules = [(r["grp"], re.compile(r["pattern"])) for r in csv.DictReader(NAME_RULES_CSV.open(encoding="utf-8"))]
    first = lambda name: next((g for g, p in rules if p.search(name.lower())), "기타")  # noqa: E731
    assert first("히도커피") == "카페"
    assert first("싸다김밥 마포역점") == "분식"
    assert first("주주상회") == "기타"
    assert first("달인 핫바") == "기타"


def test_survival_counts(conn):
    bad, cohorts = conn.execute(text(
        "SELECT count(*) FILTER (WHERE survived > opened OR opened = 0), count(*) FROM seoul_survival"
    )).one()
    assert cohorts > 0 and bad == 0


def test_survival_only_for_followed_years(conn):
    import os

    years = int(os.environ["SURVIVAL_YEARS"])
    last = conn.execute(text("SELECT max(year) FROM seoul_survival")).scalar_one()
    assert last + years < conn.execute(text("SELECT extract(year FROM current_date)::int")).scalar_one() + 1


def test_cell_survival_adds_up_to_located_seoul(conn):
    # Each cell resolution splits the located businesses of Seoul, so the sums can't exceed the Seoul figures.
    rows = conn.execute(text(
        """
        SELECT c.res, sum(c.opened), sum(c.survived), s.opened, s.survived
        FROM cell_survival c JOIN seoul_survival s ON s.grp = c.grp AND s.year = c.year
        WHERE c.grp = '전체' GROUP BY c.res, s.opened, s.survived, c.year
        """
    )).all()
    assert rows and all(o <= so and v <= sv for _, o, v, so, sv in rows)
    per_res = conn.execute(text("SELECT res, sum(opened) FROM cell_survival WHERE grp = '전체' GROUP BY res")).all()
    assert len({n for _, n in per_res}) == 1


def test_every_cell_has_a_name(conn):
    unnamed = conn.execute(text(
        "SELECT count(*) FROM (SELECT DISTINCT res, cell FROM cell_year) c LEFT JOIN cell_name n USING (res, cell) WHERE n.name IS NULL"
    )).scalar_one()
    assert unnamed == 0
