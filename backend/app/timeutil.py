from datetime import datetime, timezone


def utc_now() -> str:
    """ISO-8601 UTC timestamp, e.g. 2026-12-27T08:00:00Z."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
