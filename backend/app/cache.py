"""Responses built only from loaded data: kept in memory and revalidated by ETag until the data is reloaded.

Every loader (collect, district and region loads, cells, metrics) calls bump() when it changes data, so the
version moves and both the memory copies and the browsers' copies are dropped.
"""

import hashlib
import time
from typing import Any, Callable

from sqlalchemy import Connection, text

from app.db import engine

# A restart can bring new settings (and code), so it also invalidates what browsers hold.
STARTED = str(time.time_ns())

BUMP = text(
    """
    INSERT INTO data_version (id, updated_at) VALUES (1, clock_timestamp())
    ON CONFLICT (id) DO UPDATE SET updated_at = excluded.updated_at
    """
)

_memo: dict[str, tuple[str, Any]] = {}


def bump(conn: Connection) -> None:
    conn.execute(BUMP)


def version() -> str:
    with engine.connect() as conn:
        v = conn.execute(text("SELECT updated_at FROM data_version WHERE id = 1")).scalar()
    return v.isoformat() if v else "0"


def memo(name: str, build: Callable[[], Any]) -> Any:
    """build() once per data version."""
    v = version()
    hit = _memo.get(name)
    if hit is None or hit[0] != v:
        _memo[name] = hit = (v, build())
    return hit[1]


def etag(data_version: str, url: str) -> str:
    return '"' + hashlib.sha1(f"{STARTED}|{data_version}|{url}".encode()).hexdigest()[:20] + '"'


def matches(if_none_match: str | None, tag: str) -> bool:
    """nginx turns the tag weak (W/"…") when it compresses the response, so compare without the W/."""
    if not if_none_match:
        return False
    return any(t.strip().removeprefix("W/") == tag for t in if_none_match.split(","))
