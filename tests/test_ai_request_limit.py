from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.dependencies import get_current_trip_member, get_itinerary_provider
from app.main import app
from app.models import AIRequestLimit  # noqa: F401
from app.services import destination as destination_service
from app.services.ai_request_limit import AIRequestLimitExceeded, reserve_ai_request


def test_per_user_cooldown_daily_cap_and_reset() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    user_id, other_user_id = uuid4(), uuid4()
    start = datetime(2027, 1, 1, 12, tzinfo=UTC)

    with Session(engine) as db:
        reserve_ai_request(db, user_id, now=start)
        db.commit()
        with pytest.raises(AIRequestLimitExceeded) as cooldown:
            reserve_ai_request(db, user_id, now=start + timedelta(seconds=1))
        assert cooldown.value.retry_after == 29
        db.rollback()

        reserve_ai_request(db, other_user_id, now=start + timedelta(seconds=1))
        db.commit()
        for request_number in range(1, 5):
            reserve_ai_request(db, user_id, now=start + timedelta(seconds=request_number * 30))
            db.commit()
        with pytest.raises(AIRequestLimitExceeded) as daily:
            reserve_ai_request(db, user_id, now=start + timedelta(seconds=151))
        assert daily.value.retry_after > 60
        db.rollback()

        reserve_ai_request(db, user_id, now=start + timedelta(days=1))
        db.commit()


def test_candidate_endpoint_returns_429_and_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    user_id = uuid4()

    def override_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_trip_member] = lambda: SimpleNamespace(user_id=user_id)
    app.dependency_overrides[get_itinerary_provider] = lambda: object()
    monkeypatch.setattr(destination_service, "generate_candidates", lambda *_args: [])
    try:
        with TestClient(app) as client:
            url = f"/api/trips/{uuid4()}/destination_candidates/generate"
            assert client.post(url).status_code == 202
            limited = client.post(url)
            assert limited.status_code == 429
            assert limited.json()["detail"] == "AI request limit reached"
            assert 1 <= int(limited.headers["Retry-After"]) <= 30
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
