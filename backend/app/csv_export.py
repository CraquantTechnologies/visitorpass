"""CSV files for the admin: safe cells, and a limit on exports at the same time."""

import csv
import io
import threading
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager

from app.errors import Refusal

# Rows of one file. It is built in memory and never written to disk.
MAX_ROWS = 50_000
_AT_ONCE = 2

EXPORT_BUSY = Refusal(429, "export_busy")
EXPORT_TOO_LARGE = Refusal(422, "export_too_large")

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
