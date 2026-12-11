"""Put each business with a location into H3 hexagon cells, one row per resolution, in the business_cell table.

The cells cover all of Seoul, so businesses outside every commercial district are counted too.
The business table is rebuilt on every merge, so the cells are rebuilt with it.

Run: python -m app.grid
"""

import logging

import h3
from sqlalchemy import Connection, text

from app.cache import bump
from app.config import GridSettings
from app.db import engine

log = logging.getLogger("grid")

SELECT_POINTS = text("SELECT business_id, ST_Y(geom), ST_X(geom) FROM business WHERE geom IS NOT NULL")


def assign_cells(conn: Connection, cfg: GridSettings) -> int:
    finest, *coarser = sorted(cfg.resolutions, reverse=True)
    conn.execute(text("TRUNCATE business_cell"))
    rows = conn.execute(SELECT_POINTS).all()
    cursor = conn.connection.driver_connection.cursor()
    with cursor.copy("COPY business_cell (business_id, res, cell) FROM STDIN") as copy:
        for business_id, lat, lng in rows:
            cell = h3.latlng_to_cell(lat, lng, finest)
            copy.write_row((business_id, finest, cell))
            for res in coarser:
                copy.write_row((business_id, res, h3.cell_to_parent(cell, res)))
    bump(conn)
    conn.commit()
    return len(rows)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    cfg = GridSettings()
    with engine.connect() as conn:
        count = assign_cells(conn, cfg)
    log.info("%d businesses put into cells at resolutions %s", count, cfg.resolutions)


if __name__ == "__main__":
    main()
