"""Compute exact DST transition instants for an IANA timezone in a given year.

The standard library's zoneinfo module exposes tzinfo objects whose utcoffset
method varies with the datetime it is passed.  We use that property directly:
sample the offset on both sides of the year and then bisect to the second.

We deliberately do not parse the TZif file ourselves.  The tz database ships
with the interpreter on most platforms, and zoneinfo already knows how to read
it.  Re-implementing the parser would duplicate a large amount of subtle logic
for no gain.

Resolution is one second.  TZif files store transitions at second granularity,
so a finer search would only invent precision that the data does not have.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, List, Literal
from zoneinfo import ZoneInfo

__all__ = ["Transition", "find_transitions"]


# A single second, the granularity of TZif transition records.
_SECOND = timedelta(seconds=1)


@dataclass(frozen=True)
class Transition:
    """A single DST transition instant.

    Attributes:
        instant: The UTC instant of the transition, timezone-aware.
        kind: ``"enter"`` when local clocks move forward into DST,
            ``"exit"`` when they move back to standard time.
        offset_before: UTC offset in effect immediately before ``instant``.
        offset_after: UTC offset in effect immediately after ``instant``.
    """

    instant: datetime
    kind: Literal["enter", "exit"]
    offset_before: timedelta
    offset_after: timedelta

    def __post_init__(self) -> None:
        # Guard against constructing a Transition with a naive datetime.
        # Downstream code assumes ``instant`` is comparable to other aware
        # datetimes, and a naive one would raise a confusing TypeError later.
        if self.instant.tzinfo is None:
            raise ValueError("Transition.instant must be timezone-aware")


def _offset_at(zone: ZoneInfo, moment: datetime) -> timedelta:
    """Return the UTC offset that ``zone`` uses at ``moment``.

    ``moment`` must be timezone-aware.  We convert to UTC first so that the
    offset lookup does not depend on the caller's frame of reference.
    """
    return moment.astimezone(zone).utcoffset() or timedelta(0)


def _find_transition(
    zone: ZoneInfo,
    start: datetime,
    end: datetime,
    offset_start: timedelta,
) -> datetime:
    """Binary-search the first instant in ``(start, end]`` whose offset differs.

    ``start`` and ``end`` must be UTC-aware and ``offset_start`` must equal
    the offset at ``start``.  The caller guarantees that the offset at ``end``
    differs from ``offset_start``, so the search always terminates.
    """
    lo = start
    hi = end
    while hi - lo > _SECOND:
        mid = lo + (hi - lo) / 2
        # Round to whole seconds so every probe lands on a representable
        # instant.  TZif transitions are recorded at second resolution.
        mid = mid.replace(microsecond=0)
        if mid == lo:
            mid = lo + _SECOND
        if _offset_at(zone, mid) == offset_start:
            lo = mid
        else:
            hi = mid
    return hi


def _iter_transitions(
    zone: ZoneInfo, start: datetime, end: datetime
) -> Iterable[Transition]:
    """Yield every DST transition in the half-open interval ``[start, end)``.

    ``start`` and ``end`` are UTC-aware.  We walk forward in coarse steps and
    bisect whenever the offset changes.  The step size is a compromise: one
    day is short enough that a transition cannot hide inside a step (the tz
    database never schedules two transitions within 24 hours) and long enough
    that a year is only a few hundred probes.
    """
    step = timedelta(days=1)
    cursor = start
    current_offset = _offset_at(zone, cursor)
    while cursor < end:
        probe = min(cursor + step, end)
        probe_offset = _offset_at(zone, probe)
        if probe_offset != current_offset:
            instant = _find_transition(zone, cursor, probe, current_offset)
            after = _offset_at(zone, instant)
            kind: Literal["enter", "exit"]
            if after > current_offset:
                kind = "enter"
            elif after < current_offset:
                kind = "exit"
            else:
                # Should not happen: the probe differed, so the bisection
                # must land on a change.  Raising makes a corrupt tz entry
                # visible instead of silently dropping it.
                raise RuntimeError(
                    f"offset did not change at {instant.isoformat()} in {zone.key}"
                )
            yield Transition(instant, kind, current_offset, after)
            current_offset = after
            cursor = instant
        else:
            cursor = probe


def find_transitions(
    timezone_name: str,
    year: int,
    *,
    include_standard: bool = False,
) -> List[Transition]:
    """Return DST transitions for ``timezone_name`` during ``year``.

    Args:
        timezone_name: An IANA timezone identifier, e.g. ``"Europe/London"``.
        year: The calendar year to inspect.  Must be a positive integer.
        include_standard: When true, also return transitions where the offset
            changes but the change is not a DST enter/exit (for example a
            permanent redefinition of the zone's standard offset).  By
            default only DST-related changes are returned.

    Returns:
        A list of :class:`Transition` objects ordered by instant.

    Raises:
        ValueError: If ``year`` is not positive.
        zoneinfo.ZoneInfoNotFoundError: If the timezone name is unknown.
    """
    if year < 1:
        raise ValueError("year must be a positive integer")

    zone = ZoneInfo(timezone_name)
    # The year is interpreted in UTC.  A transition that falls on 31 December
    # in a far-eastern zone may therefore be reported in the following UTC
    # year; this is the documented behaviour and keeps the search window
    # independent of the zone being queried.
    start = datetime(year, 1, 1, tzinfo=timezone.utc)
    end = datetime(year + 1, 1, 1, tzinfo=timezone.utc)

    transitions = list(_iter_transitions(zone, start, end))
    if include_standard:
        return transitions
    return [t for t in transitions if _is_dst_change(zone, t)]


def _is_dst_change(zone: ZoneInfo, transition: Transition) -> bool:
    """Return True when ``transition`` is a DST enter or exit.

    A DST transition is one where the DST flag flips.  Some zones change
    their standard offset without touching DST; those are filtered out by
    default because callers asking for "DST transitions" almost never want
    them.
    """
    before = transition.instant - _SECOND
    after = transition.instant
    return _is_dst_at(zone, before) != _is_dst_at(zone, after)


def _is_dst_at(zone: ZoneInfo, moment: datetime) -> bool:
    """Return whether ``zone`` observes DST at ``moment``.

    ``dst()`` returns None for zones without DST information; treat that as
    "not DST" so filtering does not crash on fixed-offset zones.
    """
    dst = moment.astimezone(zone).dst()
    return bool(dst) and dst != timedelta(0)
