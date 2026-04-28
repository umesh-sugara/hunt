from datetime import datetime, timezone


def as_utc(dt: datetime) -> datetime:
    """Ensure a datetime is timezone-aware as UTC.

    BSON Date round-trips through Beanie/Motor as a tz-naive datetime;
    use this helper anywhere we compare or serialize a datetime read back
    from MongoDB so timestamps stay consistent.
    """
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
