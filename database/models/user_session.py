# FILE: database/models/user_session.py

from sqlalchemy import Column, BigInteger, String, Integer, JSON, TIMESTAMP, text
from .base import Base


class UserSession(Base):
    """Stores user conversation state for persistence across restarts."""
    
    __tablename__ = "user_sessions"

    user_id = Column(BigInteger, primary_key=True)
    current_module = Column(String(50), nullable=True)
    current_state = Column(String(50), nullable=True)
    selected_panel_id = Column(Integer, nullable=True)
    selected_panel_name = Column(String(100), nullable=True)
    selected_username = Column(String(255), nullable=True)
    extra_data = Column(JSON, nullable=True)
    updated_at = Column(
        TIMESTAMP,
        server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP")
    )