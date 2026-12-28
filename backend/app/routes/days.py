"""Day ranges of the admin's lists, reports and exports. Both days are included."""

from datetime import date
from typing import Annotated, ClassVar, Self

from pydantic import BaseModel, Field, model_validator

Day = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))]

# For the reports, the audit trail and every export.
REPORT_DAYS = 92


def check_days(first: date, last: date, max_days: int) -> None:
    if not 0 <= (last - first).days < max_days:
        raise ValueError(f"the days must be in order and at most {max_days}")


class DaysIn(BaseModel):
    max_days: ClassVar[int] = REPORT_DAYS

    date_from: Day
    date_to: Day

    @model_validator(mode="after")
    def _check_days(self) -> Self:
        check_days(self.date_from, self.date_to, self.max_days)
        return self
