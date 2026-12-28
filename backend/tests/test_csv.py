"""CSV cells a spreadsheet could run, the encoding, and the days and clock of the admin."""

import csv
import io
from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from app.csv_export import csv_file, export_slot, safe_cell
from app.india_time import day_range, local_text, zone_label
from app.settings import Settings, get_settings


@pytest.mark.parametrize(
    "text",
    ["=1+1", "+1", "-1", "@SUM(A1)", "\t=1", "\rx", "  =1+1", " \t1", "\n=1", "\u00a0=1", "+91987"],
)
def test_a_cell_that_could_run_gets_an_apostrophe(text: str) -> None:
    assert safe_cell(text) == "'" + text


@pytest.mark.parametrize("text", ["Meera Nair", "मीरा नायर", "a=b", "1-2", "", " x", "'", "3M"])
def test_other_text_stays(text: str) -> None:
    assert safe_cell(text) == text


def test_every_cell_goes_through_it() -> None:
    data = csv_file(["=head", "n"], [[None, -5], ['say "hi"', "two\nlines, one cell"]])
    assert data.startswith(b"\xef\xbb\xbf")
    text = data.decode("utf-8-sig")
    assert text.startswith('"\'=head","n"\r\n"","\'-5"\r\n')
    rows = list(csv.reader(io.StringIO(text, newline="")))
    assert rows[2] == ['say "hi"', "two\nlines, one cell"]


def test_two_exports_at_once_and_a_failed_one_gives_its_place_back() -> None:
    with export_slot() as first, export_slot() as second, export_slot() as third:
        assert (first, second, third) == (True, True, False)
    for _ in range(3):
        with pytest.raises(RuntimeError), export_slot() as free:
            assert free
            raise RuntimeError


@pytest.fixture
def offset(monkeypatch: pytest.MonkeyPatch) -> Iterator[pytest.MonkeyPatch]:
    get_settings.cache_clear()
    yield monkeypatch
    monkeypatch.undo()
    get_settings.cache_clear()


def test_the_clock_is_a_setting(offset: pytest.MonkeyPatch) -> None:
    moment = datetime(2026, 12, 26, 18, 35, tzinfo=UTC)
    offset.delenv("DISPLAY_UTC_OFFSET_MINUTES", raising=False)
    assert (local_text(moment), zone_label()) == ("2026-12-27 00:05:00", "UTC+05:30")
    start, end = day_range(date(2026, 12, 27), date(2026, 12, 27))
    assert start == datetime(2026, 12, 26, 18, 30, tzinfo=UTC)
    assert end == datetime(2026, 12, 27, 18, 30, tzinfo=UTC)
    for minutes, expected in (("240", "UTC+04:00"), ("0", "UTC+00:00"), ("-300", "UTC-05:00")):
        offset.setenv("DISPLAY_UTC_OFFSET_MINUTES", minutes)
        get_settings.cache_clear()
        assert zone_label() == expected
    assert local_text(moment) == "2026-12-26 13:35:00"
    assert local_text(None) == ""


@pytest.mark.parametrize("minutes", ["841", "-721", "5.5", "Asia/Kolkata"])
def test_a_wrong_offset_is_refused(minutes: str) -> None:
    values = get_settings().model_dump() | {"display_utc_offset_minutes": minutes}
    with pytest.raises(ValidationError, match="display_utc_offset_minutes"):
        Settings.model_validate(values)
