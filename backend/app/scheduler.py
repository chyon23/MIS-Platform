"""All scheduled jobs in one long-running process (the `scheduler` container), so a server needs no cron.
Run: python -m app.scheduler

Times are Bangladesh time (UTC+6, no daylight saving). Each job is isolated: one failure is logged and the
others keep running. Daily jobs run once per day at or after their time (also right after a restart that
missed the time); every job they call is safe to repeat (alerts, reminders and anchors never duplicate).
"""
import datetime as dt
import os
import time
import traceback

BD = dt.timezone(dt.timedelta(hours=6))  # fixed offset: slim images carry no tz database


def _hhmm(name: str, default: str) -> dt.time:
    return dt.time.fromisoformat(os.environ.get(name, default))


def job_remind():
    from .jobs import remind
    return f"{len(remind())} reminder(s)"


def job_email_in():
    if not os.environ.get("IMAP_HOST"):
        return "skipped (IMAP_HOST not set)"
    from .email_in import poll
    poll()
    return "polled"


def job_silent_agents():
    from .jobs import silent_agents
    return f"{len(silent_agents())} silent agent alert(s)"


def job_kpi():
    from .jobs import kpi_alerts
    return f"{len(kpi_alerts())} new KPI alert(s)"


def job_auto_reports():
    from .jobs import auto_reports
    return f"{len(auto_reports())} report(s) built"


def job_retention():
    from .jobs import purge_files
    return f"{sum(x['files_deleted'] for x in purge_files())} file(s) deleted"


def job_summary():
    from .ranking import morning_summaries
    return f"{len(morning_summaries())} summary email(s)"


def job_anchor():
    from .jobs import anchor
    return f"{len(anchor())} anchor(s)"


def job_backup():
    if not os.environ.get("BACKUP_KEY"):
        return "skipped (BACKUP_KEY not set)"
    from .backup import create
    return f"written {create().name}"


def job_restore_test():
    if not os.environ.get("BACKUP_KEY"):
        return "skipped (BACKUP_KEY not set)"
    from .backup import restore_test
    result = restore_test()
    if not result["ok"]:
        raise RuntimeError(f"RESTORE TEST FAILED: {result['problems']}")
    return f"restore test ok ({result['backup']})"


INTERVAL = [  # (name, every minutes, job)
    ("remind", 15, job_remind),
    ("email_in", 5, job_email_in),
    ("auto_reports", 5, job_auto_reports),
    ("silent_agents", 60, job_silent_agents),
]
DAILY = [  # (name, time, job, only on day of month)
    ("kpi_alerts", _hhmm("KPI_ALERT_TIME", "21:00"), job_kpi, None),
    ("summary", _hhmm("SUMMARY_TIME", "08:00"), job_summary, None),
    ("anchor", _hhmm("ANCHOR_TIME", "23:30"), job_anchor, None),
    ("backup", _hhmm("BACKUP_TIME", "02:00"), job_backup, None),
    ("retention", _hhmm("RETENTION_TIME", "03:00"), job_retention, None),
    ("restore_test", _hhmm("RESTORE_TEST_TIME", "04:00"), job_restore_test, 1),
]


def due(now: dt.datetime, last_interval: dict, last_daily: dict) -> list[tuple[str, object]]:
    """Which jobs should run at `now` (Bangladesh time). Pure, so it can be tested."""
    out = []
    for name, minutes, job in INTERVAL:
        last = last_interval.get(name)
        if last is None or now - last >= dt.timedelta(minutes=minutes):
            out.append((name, job))
    for name, at, job, day in DAILY:
        if (day is None or now.day == day) and now.time() >= at and last_daily.get(name) != now.date():
            out.append((name, job))
    return out


def run_forever(tick_seconds: int = 30) -> None:
    last_interval, last_daily = {}, {}
    print("scheduler started", flush=True)
    while True:
        now = dt.datetime.now(BD)
        for name, job in due(now, last_interval, last_daily):
            if name in dict((n, 1) for n, _, _ in INTERVAL):
                last_interval[name] = now
            else:
                last_daily[name] = now.date()
            try:
                print(f"{now:%Y-%m-%d %H:%M} {name}: {ascii(job())}", flush=True)
            except Exception:  # keep the other jobs running; the log shows what failed
                print(f"{now:%Y-%m-%d %H:%M} {name}: FAILED\n{traceback.format_exc()}", flush=True)
        time.sleep(tick_seconds)


if __name__ == "__main__":
    run_forever()
