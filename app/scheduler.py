from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from .config import validate_schedule
from .db import Database


def schedule_window(current: datetime, at: str, timezone: str) -> tuple[datetime, datetime]:
    """One run per local calendar day, including DST changes and a missed startup run."""
    validate_schedule(at, timezone)
    zone = ZoneInfo(timezone)
    local = current.astimezone(zone)
    hour, minute = map(int, at.split(":"))
    today = local.replace(hour=hour, minute=minute, second=0, microsecond=0, fold=0)
    # Roundtrip normalizes a nonexistent spring-forward time to the next valid local time.
    today = today.astimezone(UTC).astimezone(zone)
    if current.astimezone(UTC) >= today.astimezone(UTC):
        due = today
        next_day = local.date() + timedelta(days=1)
        next_run = datetime.combine(next_day, datetime.min.time(), zone).replace(
            hour=hour, minute=minute
        )
    else:
        previous = local.date() - timedelta(days=1)
        due = datetime.combine(previous, datetime.min.time(), zone).replace(
            hour=hour, minute=minute
        )
        next_run = today
    return due.astimezone(UTC), next_run.astimezone(UTC)


def schedule(db: Database, timezone: str) -> dict:
    return db.setting("schedule", {"time": "04:00", "timezone": timezone})


def enqueue_checks(db: Database) -> list[int]:
    return [
        db.enqueue("check", {"url": c["url"]}, f"check:{c['id']}")
        for c in db.rows("SELECT * FROM channels WHERE subscribed=1 AND initialized=1")
    ]


def tick(db: Database, timezone: str, current: datetime | None = None) -> None:
    current = current or datetime.now(UTC)
    saved = schedule(db, timezone)
    due, _ = schedule_window(current, saved["time"], saved["timezone"])
    last = db.setting("last_scheduled")
    if last and datetime.fromisoformat(last) >= due:
        return
    # A crash between these two statements repeats the checks once; jobs are deduplicated.
    enqueue_checks(db)
    db.set_setting("last_scheduled", due.isoformat())
