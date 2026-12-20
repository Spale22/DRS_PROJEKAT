"""Catch persistence operations used during transactional user deletion."""

from sqlalchemy import delete
from sqlalchemy.orm import Session

from backend.infra.persistence.models.catches import Catch


def delete_user_catches(session: Session, user_id: int) -> None:
    """Delete a user's catches using the caller's transaction."""
    if type(user_id) is not int or user_id <= 0:
        raise ValueError("User ID must be a positive integer.")
    session.execute(delete(Catch).where(Catch.user_id == user_id))
