"""ISO weeks (Monday to Sunday) in the site's time zone."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.utils import timezone


@dataclass(frozen=True)
class Week:
    year: int
    number: int

    @classmethod
    def of(cls, d: date) -> "Week":
        y, n, _ = d.isocalendar()
        return cls(y, n)

    @classmethod
    def current(cls) -> "Week":
        return cls.of(timezone.localdate())

    @classmethod
    def parse(cls, text: str) -> "Week | None":
        try:
            y, n = text.split("-W")
            w = cls(int(y), int(n))
            _ = w.monday  # raises ValueError for a week that does not exist
            return w
        except (ValueError, AttributeError):
            return None

    @property
    def monday(self) -> date:
        return date.fromisocalendar(self.year, self.number, 1)

    @property
    def sunday(self) -> date:
        return self.monday + timedelta(days=6)

    def bounds(self) -> tuple[datetime, datetime]:
        tz = timezone.get_current_timezone()
        start = datetime.combine(self.monday, time.min, tzinfo=tz)
        return start, start + timedelta(days=7)

    def prev(self) -> "Week":
        return Week.of(self.monday - timedelta(days=7))

    def next(self) -> "Week":
        return Week.of(self.monday + timedelta(days=7))

    def __str__(self) -> str:
        return f"{self.year}-W{self.number:02d}"

    def label(self) -> str:
        a, b = self.monday, self.sunday
        if a.month == b.month:
            return f"{a:%b} {a.day} to {b.day}, {b.year}"
        return f"{a:%b} {a.day} to {b:%b} {b.day}, {b.year}"
