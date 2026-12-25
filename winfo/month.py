"""Calendar maths and Google Calendar links. Weeks start on Sunday, as in the mockup."""

import calendar
from dataclasses import dataclass
from datetime import date

_GOOGLE = "https://calendar.google.com/calendar/r"


@dataclass(frozen=True, order=True, slots=True)
class Month:
    year: int
    month: int

    @classmethod
    def of(cls, day: date) -> Month:
        return cls(day.year, day.month)

    @property
    def first_column(self) -> int:
        """Column of the 1st, 0 for Sunday."""
        return (date(self.year, self.month, 1).weekday() + 1) % 7

    @property
    def days(self) -> int:
        return calendar.monthrange(self.year, self.month)[1]

    @property
    def title(self) -> str:
        return f"{calendar.month_name[self.month]} {self.year}"

    def move(self, months: int) -> Month:
        """Earlier or later, within the years Python can handle."""
        index = min(max(self.year * 12 + self.month - 1 + months, 12), 9999 * 12 + 11)
        return Month(index // 12, index % 12 + 1)


def day_url(day: date) -> str:
    return f"{_GOOGLE}/day/{day.year}/{day.month}/{day.day}"


def month_url(day: date) -> str:
    return f"{_GOOGLE}/month/{day.year}/{day.month}/{day.day}"
