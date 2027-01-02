"""Other time zones that the clock shows: which there are, what they are called, and the time in them. No Qt.

Windows has no data for Python's ``zoneinfo``, so it comes from the package ``tzdata``. Neither is read before a zone is
chosen or looked for.
"""

import logging
from dataclasses import dataclass
from datetime import UTC
from functools import lru_cache
from typing import TYPE_CHECKING

from sys_stat_widgets.config import ClockZone

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import datetime, tzinfo

log = logging.getLogger(__name__)

# The data names one or a few cities for each zone. These are others that people look for.
_MORE = {
    "America/Chicago": ("Austin", "Dallas", "Houston", "Minneapolis", "New Orleans"),
    "America/Edmonton": ("Calgary",),
    "America/Los_Angeles": ("Las Vegas", "Portland", "San Diego", "San Francisco", "Seattle"),
    "America/New_York": ("Atlanta", "Boston", "Miami", "Philadelphia", "Washington, D.C."),
    "America/Sao_Paulo": ("Brasilia", "Rio de Janeiro"),
    "America/Toronto": ("Montreal", "Ottawa"),
    "Africa/Johannesburg": ("Cape Town",),
    "Asia/Dubai": ("Abu Dhabi",),
    "Asia/Kolkata": ("Bengaluru", "Chennai", "Hyderabad", "Mumbai", "New Delhi", "Pune"),
    "Asia/Shanghai": ("Beijing", "Guangzhou", "Shenzhen"),
    "Asia/Tokyo": ("Kyoto", "Osaka"),
    "Australia/Sydney": ("Canberra",),
    "Europe/Berlin": ("Cologne", "Frankfurt", "Hamburg", "Munich"),
    "Europe/London": ("Edinburgh", "Manchester"),
    "Europe/Madrid": ("Barcelona",),
    "Europe/Paris": ("Lyon", "Marseille"),
    "Europe/Rome": ("Milan", "Naples"),
    "Europe/Zurich": ("Basel", "Geneva"),
}


@dataclass(frozen=True, slots=True)
class ZoneTime:
    name: str
    at: datetime  # local time there, without a time zone


@dataclass(frozen=True, slots=True)
class Place:
    """One that can be chosen."""

    city: str
    country: str
    zone: str

    @property
    def label(self) -> str:
        return f"{self.city}, {self.country}" if self.country else self.city


def exists(zone: str) -> bool:
    """Whether there is a time zone of this name. Asked before ``zoneinfo``, which opens a file of any name."""
    return zone in _names()


def city(zone: str) -> str:
    """``Buenos Aires`` for ``America/Argentina/Buenos_Aires``."""
    return zone.rpartition("/")[2].replace("_", " ")


def times(chosen: Iterable[ClockZone], now: datetime) -> tuple[ZoneTime, ...]:
    """What time it is in each at ``now``, which has a time zone. One that is not known is left out."""
    found = ((z.name, _find(z.zone)) for z in chosen)
    return tuple(ZoneTime(name, now.astimezone(tz).replace(tzinfo=None)) for name, tz in found if tz is not None)


@lru_cache(maxsize=1)
def places() -> tuple[Place, ...]:
    """All that can be chosen, by name."""
    countries = dict(line.split("\t")[:2] for line in _lines("zoneinfo/iso3166.tab"))
    found = [Place("UTC", "", "UTC")]
    for line in _lines("zoneinfo/zone.tab"):
        code, _, zone, *_ = line.split("\t")
        found += [Place(name, countries.get(code, ""), zone) for name in (city(zone), *_MORE.get(zone, ()))]
    return tuple(sorted(found, key=lambda place: place.label))


def is_in(city: str, zone: str) -> bool:
    """Whether it is one of the places to choose there."""
    return any(place.city == city and place.zone == zone for place in places())


def chosen(zone: str, name: str, in_city: str = "") -> ClockZone:
    """As it is kept: without a city that the zone is named after. Without a name it has that of its city."""
    usual = city(zone)
    return ClockZone(zone, name or in_city or usual, "" if in_city == usual else in_city)


def place_of(zone: ClockZone) -> Place:
    """What was chosen. A file written by hand may not say: then that of its name if there is one in its zone, as
    Mumbai and Kolkata have the same.
    """
    usual = city(zone.zone)
    same = {place.city: place for place in places() if place.zone == zone.zone}
    return same.get(zone.city) or same.get(zone.name) or same.get(usual) or Place(usual, "", zone.zone)


@lru_cache(maxsize=32)
def _find(zone: str) -> tzinfo | None:
    from zoneinfo import ZoneInfo

    if zone == "UTC":
        return UTC
    try:
        return ZoneInfo(zone) if exists(zone) else None
    except (OSError, ValueError, KeyError) as e:
        log.warning("The time zone %s can't be read (%s)", zone, e)
        return None


@lru_cache(maxsize=1)
def _names() -> frozenset[str]:
    return frozenset(_lines("zones"))


def _lines(name: str) -> list[str]:
    """Of a file in ``tzdata``; none if it can't be read."""
    from importlib.resources import files

    try:
        text = files("tzdata").joinpath(name).read_text(encoding="utf-8")
    except (OSError, ImportError) as e:
        log.warning("The list of time zones can't be read (%s)", e)
        return []
    return [line for line in text.splitlines() if line and not line.startswith("#")]
