"""Small helpers shared by the table classes."""

from datetime import datetime, timezone

from sqlalchemy import ARRAY, Column, DateTime, String
from sqlmodel import Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def time_field(nullable: bool = False, default_now: bool = True, index: bool = False):
    """A timezone-aware timestamp column."""
    return Field(
        default_factory=utcnow if default_now else None,
        sa_type=DateTime(timezone=True),
        nullable=nullable,
        index=index,
    )


def text_list_field():
    """A Postgres text[] column, used for allergen lists."""
    return Field(default_factory=list, sa_column=Column(ARRAY(String), nullable=False, server_default="{}"))
