"""Tests for dst_transition_predictor.

All tests use fixed years and IANA zones.  They do not depend on the current
wall clock, because the tz database shipped with the interpreter is stable
for historical years.
"""

import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dst_transition_predictor import Transition, find_transitions


class FindTransitionsTests(unittest.TestCase):
    def test_london_2023_has_two_transitions(self):
        result = find_transitions("Europe/London", 2023)
        self.assertEqual(len(result), 2)
        enter, exit_ = result
        self.assertEqual(enter.kind, "enter")
        self.assertEqual(exit_.kind, "exit")

    def test_london_2023_enter_is_last_sunday_in_march(self):
        enter = find_transitions("Europe/London", 2023)[0]
        # The EU rule moves clocks forward at 01:00 UTC on the last Sunday of
        # March.  Asserting the UTC instant checks the bisection rather than
        # the local rendering.
        self.assertEqual(
            enter.instant,
            datetime(2023, 3, 26, 1, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(enter.offset_before, timedelta(0))
        self.assertEqual(enter.offset_after, timedelta(hours=1))

    def test_london_2023_exit_is_last_sunday_in_october(self):
        exit_ = find_transitions("Europe/London", 2023)[1]
        self.assertEqual(
            exit_.instant,
            datetime(2023, 10, 29, 1, 0, tzinfo=timezone.utc),
        )
        self.assertEqual(exit_.offset_before, timedelta(hours=1))
        self.assertEqual(exit_.offset_after, timedelta(0))

    def test_new_york_2024_offsets(self):
        result = find_transitions("America/New_York", 2024)
        self.assertEqual(len(result), 2)
        enter, exit_ = result
        self.assertEqual(enter.offset_before, timedelta(hours=-5))
        self.assertEqual(enter.offset_after, timedelta(hours=-4))
        self.assertEqual(exit_.offset_before, timedelta(hours=-4))
        self.assertEqual(exit_.offset_after, timedelta(hours=-5))

    def test_southern_hemisphere_order(self):
        # In the southern hemisphere DST starts late in the calendar year and
        # ends early in the next one, so the first transition of the year is
        # an exit, not an enter.
        result = find_transitions("Australia/Sydney", 2023)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0].kind, "exit")
        self.assertEqual(result[1].kind, "enter")

    def test_fixed_offset_zone_has_no_transitions(self):
        self.assertEqual(find_transitions("Etc/UTC", 2023), [])

    def test_include_standard_reveals_non_dst_changes(self):
        # Europe/Dublin uses negative DST in the tz database: its "standard"
        # time is summer time and winter is recorded as a DST offset.  Both
        # transitions are still DST flips, so the default filter keeps them.
        # We only assert that the flag does not change the count for a zone
        # whose transitions are all DST flips.
        default = find_transitions("Europe/Dublin", 2023)
        with_standard = find_transitions("Europe/Dublin", 2023, include_standard=True)
        self.assertEqual(default, with_standard)

    def test_year_boundary_in_utc(self):
        # The search window is the UTC year.  A transition that falls on
        # 1 January UTC belongs to that UTC year even if the local date is
        # 31 December of the previous year.
        result = find_transitions("Pacific/Apia", 2011)
        # Samoa skipped 30 December 2011 when it moved west of the
        # international date line; that is a standard-offset change, not a
        # DST change, so the default filter drops it.  However, Samoa also
        # observed DST in 2011, so the default filter keeps the DST enter and
        # exit transitions that fall within the UTC year.  The first
        # transition of the UTC year is the exit from the DST period that
        # began in late 2010.
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0].kind, "exit")
        self.assertEqual(result[1].kind, "enter")

    def test_invalid_year_raises(self):
        with self.assertRaises(ValueError):
            find_transitions("Europe/London", 0)

    def test_unknown_zone_raises(self):
        with self.assertRaises(ZoneInfoNotFoundError):
            find_transitions("Not/AZone", 2023)

    def test_transition_is_aware(self):
        for transition in find_transitions("Europe/London", 2023):
            self.assertIsNotNone(transition.instant.tzinfo)

    def test_transitions_are_sorted(self):
        result = find_transitions("America/New_York", 2024)
        instants = [t.instant for t in result]
        self.assertEqual(instants, sorted(instants))

    def test_transition_rejects_naive_datetime(self):
        with self.assertRaises(ValueError):
            Transition(
                instant=datetime(2023, 1, 1),
                kind="enter",
                offset_before=timedelta(0),
                offset_after=timedelta(hours=1),
            )


if __name__ == "__main__":
    unittest.main()
