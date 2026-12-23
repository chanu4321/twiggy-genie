"""Genie's conversation, kept on the server so a browser can't rewrite what was said or shown."""

from datetime import datetime
from typing import Optional

from sqlalchemy import Column
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from models._types import time_field


class ChatMessage(SQLModel, table=True):
    """One message in a user's chat with Genie, in the OpenAI chat format."""

    __tablename__ = "chat_messages"
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="users.id", index=True, ondelete="CASCADE")
    role: str  # user, assistant or tool
    content: str = ""
    tool_calls: Optional[list[dict]] = Field(default=None, sa_column=Column(JSONB, nullable=True))
    tool_call_id: Optional[str] = None
    created_at: datetime = time_field(index=True)


class GenieState(SQLModel, table=True):
    """What Genie needs between turns: the preview waiting for the user's yes, and the chat's constraints."""

    __tablename__ = "genie_state"
    user_id: int = Field(foreign_key="users.id", primary_key=True, ondelete="CASCADE")
    # {"confirmation_id", "total", "needs_high_value_ack", "first_yes"} while a preview waits, else None
    pending_preview: Optional[dict] = Field(default=None, sa_column=Column(JSONB, nullable=True))
    # Allergens and other limits the user said in this chat, on top of their profile
    constraints: dict = Field(default_factory=dict, sa_column=Column(JSONB, nullable=False, server_default="{}"))
