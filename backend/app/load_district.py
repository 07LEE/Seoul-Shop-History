"""Load the Seoul commercial district analysis (area-district) SHP zip into the district table and reassign each business to a district.

Source: https://data.seoul.go.kr/dataList/OA-15560/S/1/datasetView.do
Run: python -m app.load_district <zip path>
"""

import argparse
import io
import json
import logging
import zipfile

import shapefile
from sqlalchemy import text

from app.collect import ASSIGN_DISTRICT
from app.config import DistrictSettings, MetricSettings
from app.db import engine
from app.metrics import build_metrics
from app.schema import create_tables

log = logging.getLogger("load_district")

INSERT = text(
    """
    INSERT INTO district (trdar_cd, name, kind_cd, kind_name, signgu_cd, signgu_name,
                          adstrd_cd, adstrd_name, area_m2, geom)
    VALUES (:trdar_cd, :name, :kind_cd, :kind_name, :signgu_cd, :signgu_name,
            :adstrd_cd, :adstrd_name, :area_m2,
            ST_Multi(ST_MakeValid(ST_Transform(ST_SetSRID(ST_GeomFromGeoJSON(:geom), :srid), 4326))))
    """
)


def read_zip(path: str) -> shapefile.Reader:
    # File names inside the zip are CP949, so find entries by extension instead of name.
    z = zipfile.ZipFile(path)
    parts = {i.filename.rsplit(".", 1)[-1].lower(): io.BytesIO(z.read(i)) for i in z.infolist()}
    encoding = parts["cpg"].read().decode("ascii").strip() if "cpg" in parts else "utf-8"
    return shapefile.Reader(shp=parts["shp"], shx=parts["shx"], dbf=parts["dbf"], encoding=encoding)


def main() -> None:
    parser = argparse.ArgumentParser(description="Load commercial district SHP")
    parser.add_argument("zip_path")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    cfg = DistrictSettings()

    reader = read_zip(args.zip_path)
    rows = []
    for sr in reader.iterShapeRecords():
        r = sr.record.as_dict()
        rows.append(
            {
                "trdar_cd": str(r["TRDAR_CD"]),
                "name": r["TRDAR_CD_N"],
                "kind_cd": r["TRDAR_SE_C"],
                "kind_name": r["TRDAR_SE_1"],
                "signgu_cd": str(r["SIGNGU_CD"]),
                "signgu_name": r["SIGNGU_CD_"],
                "adstrd_cd": str(r["ADSTRD_CD"]),
                "adstrd_name": r["ADSTRD_CD_"],
                "area_m2": r["RELM_AR"],
                "geom": json.dumps(sr.shape.__geo_interface__),
                "srid": cfg.trdar_srid,
            }
        )

    with engine.connect() as conn:
        create_tables(conn)
        conn.execute(text("TRUNCATE district"))
        conn.execute(INSERT, rows)
        conn.execute(text(ASSIGN_DISTRICT))
        conn.commit()
        log.info("Loaded %d districts and assigned businesses to them", len(rows))
        build_metrics(conn, MetricSettings())
    log.info("District metrics aggregated")


if __name__ == "__main__":
    main()
