"""Load only the administrative dongs of one province (REGION_SIDO_CD) from a boundary GeoJSON into the region table.

Source: https://github.com/vuski/admdongkor (Statistics Korea admin-dong boundaries, WGS84)
Run: python -m app.load_region <geojson path>
"""

import argparse
import json
import logging

from sqlalchemy import text

from app.cache import bump
from app.config import RegionSettings
from app.db import engine
from app.schema import create_tables

log = logging.getLogger("load_region")

INSERT = text(
    """
    INSERT INTO region (adm_cd, name, sgg_cd, sgg_name, geom)
    VALUES (:adm_cd, :name, :sgg_cd, :sgg_name,
            ST_Multi(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(:geom), 4326))))
    """
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Load administrative dong boundaries")
    parser.add_argument("geojson_path")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    cfg = RegionSettings()

    with open(args.geojson_path, encoding="utf-8") as f:
        features = json.load(f)["features"]
    rows = [
        {
            "adm_cd": p["adm_cd2"],
            "name": p["adm_nm"],
            "sgg_cd": p["sgg"],
            "sgg_name": p["sggnm"],
            "geom": json.dumps(x["geometry"]),
        }
        for x in features
        if (p := x["properties"])["sido"] == cfg.region_sido_cd
    ]
    if not rows:
        raise SystemExit(f"No administrative dongs for province code {cfg.region_sido_cd}")

    with engine.connect() as conn:
        create_tables(conn)
        conn.execute(text("TRUNCATE region"))
        conn.execute(INSERT, rows)
        bump(conn)
        conn.commit()
    log.info("Loaded %d administrative dongs", len(rows))


if __name__ == "__main__":
    main()
