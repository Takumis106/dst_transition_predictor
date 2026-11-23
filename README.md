# dst_transition_predictor

Finds the exact datetimes when a given IANA timezone transitions into or out of DST for a specified year.

```python
from dst_transition_predictor import find_transitions

for t in find_transitions("Europe/London", 2023):
    print(t.kind, t.instant.isoformat(), t.offset_before, "->", t.offset_after)
# enter 2023-03-26T01:00:00+00:00 0:00:00 -> 1:00:00
# exit  2023-10-29T01:00:00+00:00 1:00:00 -> 0:00:00
```

## Why this exists

`zoneinfo` can tell you the offset at a given instant, but it does not expose the
instants at which the offset changes.  Answering "when do the clocks go forward
this year?" therefore means either parsing TZif by hand or sampling the offset
and bisecting.  This library does the latter: it samples once a day, bisects to
the second when the offset changes, and reports each transition as a
`Transition` with the UTC instant and the offsets on either side.

The trade-off is resolution.  TZif records transitions at second granularity,
so the search stops at one second.  A finer result would be fabricated.

## API

### `find_transitions(timezone_name, year, *, include_standard=False)`

Returns a list of `Transition` objects ordered by instant.  `timezone_name` is
an IANA identifier such as `"America/New_York"`; `year` is a positive integer.
The search window is the calendar year in UTC, so a transition that falls on
31 December in a far-eastern zone may be reported in the following UTC year.

By default only DST enter/exit changes are returned.  Pass
`include_standard=True` to also see offset changes that are not DST flips, such
as a zone redefining its standard offset.

Raises `ValueError` for a non-positive year and `zoneinfo.ZoneInfoNotFoundError`
for an unknown zone.

### `Transition`

A frozen dataclass with fields `instant` (timezone-aware UTC datetime), `kind`
(`"enter"` or `"exit"`), `offset_before`, and `offset_after` (both
`datetime.timedelta`).  Constructing one with a naive `instant` raises
`ValueError`.

## The awkward edge

Not every offset change is a DST change.  Samoa skipped 30 December 2011 when
it moved across the international date line; that is a standard-offset change,
and the default filter drops it.  If you need those, pass
`include_standard=True` and inspect `offset_before` and `offset_after` yourself.
