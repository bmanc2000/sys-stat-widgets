"""Calendar maths. Weeks start on Sunday, as in the mockup."""

import calendar
from dataclasses import dataclass
from datetime import date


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

    def around(self) -> tuple[date, date]:
        """The month before this one, this one and the next: the first day, and the day after the last one."""
        before, after = self.move(-1), self.move(2)
        end = date.max if after == self.move(1) else date(after.year, after.month, 1)
        return date(before.year, before.month, 1), end
