from datetime import UTC, datetime, time, timedelta
from math import ceil
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

DAILY_LIMIT = 5
COOLDOWN_SECONDS = 30


class AIRequestLimitExceeded(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__("AI request limit reached")


def reserve_ai_request(db: Session, user_id: UUID, *, now: datetime | None = None) -> None:
    """Atomically claim one request for a user in the current UTC day."""
    current = now or datetime.now(UTC)
    if current.tzinfo is None:
        raise ValueError("now must have a timezone")
    current = current.astimezone(UTC)
    day = current.date().toordinal()
    timestamp = current.timestamp()
    claimed = db.execute(
        text("""
            INSERT INTO ai_request_limits (user_id, day, count, next_allowed_at)
            VALUES (:user_id, :day, 1, :next_allowed_at)
            ON CONFLICT (user_id) DO UPDATE SET
                day = excluded.day,
                count = CASE WHEN ai_request_limits.day = :day
                    THEN ai_request_limits.count + 1 ELSE 1 END,
                next_allowed_at = excluded.next_allowed_at
            WHERE ai_request_limits.next_allowed_at <= :timestamp AND
                (ai_request_limits.day != :day OR
                 ai_request_limits.count < :daily_limit)
            RETURNING user_id
        """),
        {
            "user_id": str(user_id),
            "day": day,
            "next_allowed_at": timestamp + COOLDOWN_SECONDS,
            "daily_limit": DAILY_LIMIT,
            "timestamp": timestamp,
        },
    ).first()
    if claimed is not None:
        return

    row = db.execute(
        text("SELECT day, count, next_allowed_at FROM ai_request_limits WHERE user_id = :user_id"),
        {"user_id": str(user_id)},
    ).one()
    if row.day == day and row.count >= DAILY_LIMIT:
        next_day = datetime.combine(current.date() + timedelta(days=1), time.min, UTC)
        retry_after = ceil(max(next_day.timestamp(), row.next_allowed_at) - timestamp)
    else:
        retry_after = ceil(row.next_allowed_at - timestamp)
    raise AIRequestLimitExceeded(max(1, retry_after))
