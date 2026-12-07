from sqlalchemy import Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AIRequestLimit(Base):
    __tablename__ = "ai_request_limits"

    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    day: Mapped[int] = mapped_column(Integer, nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    next_allowed_at: Mapped[float] = mapped_column(Float, nullable=False)
