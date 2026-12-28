"""CSV files for the admin: safe cells, and a limit on exports at the same time."""

import csv
import io
import threading
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Row, Select, func, literal, select
from sqlalchemy.orm import Session

from app.errors import Refusal

# Rows of one file. It is built in memory and never written to disk.
MAX_ROWS = 50_000
_AT_ONCE = 2

EXPORT_BUSY = Refusal(429, "export_busy")
EXPORT_TOO_LARGE = Refusal(422, "export_too_large")


@dataclass(frozen=True)
class CsvFile:
    name: str
    data: bytes = field(repr=False)


_slots = threading.BoundedSemaphore(_AT_ONCE)


@contextmanager
def export_slot() -> Iterator[bool]:
    """Yields whether this process has room for another export. It never waits."""
    free = _slots.acquire(blocking=False)
    try:
        yield free
    finally:
        if free:
            _slots.release()


def safe_cell(value: object) -> str:
    """The text of a cell, with an apostrophe in front if a spreadsheet could run it.

    Mobiles start with + and get one too, which also keeps Excel from rounding them.
    """
    text = "" if value is None else str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.lstrip(" ").startswith(("\t", "\r")):
        return "'" + text
    return text


def csv_file(header: Sequence[str], rows: Iterable[Sequence[object]]) -> bytes:
    """Every cell quoted and safe. The mark in front makes Excel read it as UTF-8."""
    out = io.StringIO(newline="")
    writer = csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    writer.writerow([safe_cell(name) for name in header])
    writer.writerows([safe_cell(value) for value in row] for row in rows)
    return out.getvalue().encode("utf-8-sig")


class _TooManyRowsError(Exception):
    pass


def csv_of_query(
    session: Session,
    query: Select[Any],
    header: Sequence[str],
    cells: Callable[[Row[Any]], Sequence[object]],
) -> tuple[bytes, int] | Refusal:
    """The file and its number of rows. Counted first, so that a refusal is quick."""
    too_large = Refusal(EXPORT_TOO_LARGE.status, EXPORT_TOO_LARGE.code, {"max_rows": MAX_ROWS})
    capped = query.limit(MAX_ROWS + 1)
    counted = capped.with_only_columns(literal(1).label("one")).order_by(None).subquery()
    if (session.scalar(select(func.count()).select_from(counted)) or 0) > MAX_ROWS:
        return too_large
    found = session.execute(capped.execution_options(yield_per=1000))
    count = 0

    def rows() -> Iterator[Sequence[object]]:
        nonlocal count
        for row in found:
            count += 1
            # Rows can still be added after the counting. Never leave out the oldest silently.
            if count > MAX_ROWS:
                raise _TooManyRowsError
            yield cells(row)

    try:
        data = csv_file(header, rows())
    except _TooManyRowsError:
        found.close()
        return too_large
    return data, count
