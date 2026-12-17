"""One place for 'what time is it', so tests can control it.
All timestamps are stored as fixed-format UTC strings (see docs: why strings, not BSON dates)."""
from datetime import datetime, timezone, timedelta

_override = None


def now() -> datetime:
    return _override() if _override else datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def now_iso() -> str:
    return iso(now())


def bucket_of(ts: str) -> str:
    """Minute bucket 'YYYY-MM-DDTHH:MM' of an ISO timestamp."""
    return ts[:16]


def parse_bucket(bucket: str) -> datetime:
    return datetime.strptime(bucket, "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)


def today_str() -> str:
    return now().strftime("%Y-%m-%d")


def days_ago(n: int) -> str:
    return (now() - timedelta(days=n)).strftime("%Y-%m-%d")


def set_clock(fn):
    """fn() -> datetime, or None to restore the real clock."""
    global _override
    _override = fn
