"""Scheduler timing (pure): interval jobs, daily jobs once per day, monthly restore test only on day 1."""
import datetime as dt
import unittest

from app.scheduler import BD, due


def names(now, li=None, ld=None):
    return [n for n, _ in due(now, li or {}, ld or {})]


class Due(unittest.TestCase):
    def test_first_tick_after_start(self):
        now = dt.datetime(2026, 12, 10, 10, 0, tzinfo=BD)  # 10:00: backup (02:00) was missed, so it runs now
        self.assertEqual(names(now), ["remind", "email_in", "auto_reports", "silent_agents", "summary", "backup", "retention"])

    def test_intervals_and_once_a_day(self):
        now = dt.datetime(2026, 12, 10, 21, 5, tzinfo=BD)
        li = {"remind": now - dt.timedelta(minutes=10), "email_in": now - dt.timedelta(minutes=5),
              "auto_reports": now - dt.timedelta(minutes=2),  # ran 2 min ago: not due (every 5)
              "silent_agents": now - dt.timedelta(minutes=30)}  # hourly
        ld = {"summary": now.date(), "backup": now.date(), "retention": now.date()}
        self.assertEqual(names(now, li, ld), ["email_in", "kpi_alerts"])
        ld["kpi_alerts"] = now.date()
        self.assertEqual(names(now, li, ld), ["email_in"])

    def test_restore_test_monthly(self):
        first = dt.datetime(2027, 1, 1, 4, 30, tzinfo=BD)
        ld = {"backup": first.date()}
        self.assertIn("restore_test", names(first, {"remind": first, "email_in": first}, ld))
        self.assertNotIn("restore_test", names(first.replace(day=2), {}, ld))


if __name__ == "__main__":
    unittest.main()
