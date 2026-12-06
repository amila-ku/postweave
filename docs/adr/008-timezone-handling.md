# ADR-008: Multi-Timezone Scheduling Strategy

**Status:** Accepted  
**Date:** 2025-01-01  
**Deciders:** Engineering Lead  
**Review finding:** Major — entirely absent from original plan

---

## Context

Users schedule posts for audiences in specific timezones. A user in Colombo (UTC+5:30) scheduling a post for 9 AM New York time must have the post publish at 9 AM EST/EDT, not at whatever local time they happen to be in. Daylight Saving Time transitions add further complexity — a post scheduled for "9 AM New York" on a date before a DST transition must resolve correctly to the post-transition UTC time.

Storing naive `datetime` objects causes systematic off-by-hours errors. This is a data model decision that must be made before any scheduling code is written — it is expensive to fix retroactively.

## Decision

### Rule: all `scheduled_at` values stored as UTC in the database

No exceptions. The database never stores naive datetimes or timezone-offset datetimes — only UTC.

### Rule: IANA timezone string stored alongside UTC time

The `Post` entity stores both:
- `scheduled_at_utc: datetime` — the resolved UTC publish time (used by the scheduler)
- `user_timezone: str` — the IANA timezone string at time of scheduling (e.g. `America/New_York`)

The `user_timezone` field is used for display only — showing the user their post time in their local timezone. It is not used for scheduling logic.

### Timezone value object

```python
# modules/posts/entities/value_objects.py

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo   # Python 3.9+ stdlib

@dataclass(frozen=True)
class ScheduledTime:
    utc: datetime           # always UTC, always timezone-aware
    iana_timezone: str      # e.g. "America/New_York", "Asia/Colombo"

    def __post_init__(self):
        if self.utc.tzinfo is None:
            raise ValueError("scheduled_at_utc must be timezone-aware")
        if self.utc.tzinfo.utcoffset(self.utc).total_seconds() != 0:
            raise ValueError("scheduled_at_utc must be UTC (offset must be zero)")

    @classmethod
    def from_local(cls, local_dt: datetime, iana_timezone: str) -> "ScheduledTime":
        tz = ZoneInfo(iana_timezone)
        if local_dt.tzinfo is None:
            local_dt = local_dt.replace(tzinfo=tz)
        utc_dt = local_dt.astimezone(ZoneInfo("UTC"))
        return cls(utc=utc_dt, iana_timezone=iana_timezone)

    def to_local(self) -> datetime:
        return self.utc.astimezone(ZoneInfo(self.iana_timezone))
```

### API contract

The frontend sends `scheduled_at` as an ISO 8601 string **with timezone offset** and a separate `timezone` field (IANA string):

```json
{
  "scheduled_at": "2025-03-08T09:00:00-05:00",
  "timezone": "America/New_York"
}
```

The backend converts to UTC on receipt using `ScheduledTime.from_local()`. The stored UTC value is `2025-03-08T14:00:00+00:00`.

**Why both fields?** The ISO 8601 offset (`-05:00`) tells us the offset at the time the user clicked "schedule". The IANA timezone string (`America/New_York`) tells us the *intent* — if we need to display or reschedule, we use the IANA string to resolve DST correctly.

### Frontend responsibility

- Display all post times in the user's selected workspace timezone (stored in `Workspace.default_timezone`).
- The `TimeSlotPicker` component must use `Intl.DateTimeFormat` with the workspace timezone — never `Date.toLocaleString()` without explicit timezone.
- Use `date-fns-tz` for timezone-aware date manipulation in the frontend (already approved in §6.3 — add `date-fns-tz` to the approved library list).

### Workspace timezone setting

Add `default_timezone: str` to the `Workspace` entity. Defaults to the timezone detected from the first user's browser on workspace creation. Users can change it in workspace settings.

## Consequences

**Positive**
- UTC storage is unambiguous — no DST ambiguity in the database.
- IANA timezone string enables correct DST resolution for future rescheduling.
- `ScheduledTime` value object enforces correctness at the domain layer.

**Negative / trade-offs**
- Adds `timezone` field to every scheduling API request — frontend must always send it.
- `date-fns-tz` dependency added to frontend.
- `zoneinfo` requires `tzdata` package on Alpine Linux Docker images — add to Dockerfile.

## Environment / dependencies

Backend: `tzdata` system package in Dockerfile (required for `zoneinfo` on Alpine).  
Frontend: add `date-fns-tz` to approved libraries in `CLAUDE.md §6.3`.
