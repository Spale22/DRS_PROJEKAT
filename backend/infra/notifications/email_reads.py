from typing import Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.services.mail import (
    EmailKind,
    EmailNotification,
    location_comment_email,
    role_decision_email,
)


ROLE_DECISION = text("""
    SELECT requester.email, role_request.status, role_request.rejection_reason
    FROM role_requests AS role_request
    JOIN users AS requester ON requester.id = role_request.user_id
    WHERE role_request.id = :resource_id AND role_request.status IN ('approved', 'rejected')
""")

LOCATION_COMMENT = text("""
    SELECT author.email, location.name, location_comment.title, location_comment.body,
           CONCAT(commenter.first_name, ' ', commenter.last_name) AS commenter_name
    FROM comments AS location_comment
    JOIN locations AS location ON location.id = location_comment.location_id
    JOIN users AS author ON author.id = location.author_id
    LEFT JOIN users AS commenter ON commenter.id = location_comment.user_id
    WHERE location_comment.id = :resource_id
""")


def read_email_notification(
    session: Session, kind: EmailKind, resource_id: int
) -> Optional[EmailNotification]:
    params = {"resource_id": resource_id}
    if kind is EmailKind.ROLE_DECISION:
        row = session.execute(ROLE_DECISION, params).mappings().one_or_none()
        if row is None:
            return None
        return role_decision_email(row["email"], row["status"], row["rejection_reason"])

    if kind is EmailKind.LOCATION_COMMENT:
        row = session.execute(LOCATION_COMMENT, params).mappings().one_or_none()
        if row is None:
            return None
        return location_comment_email(
            row["email"], row["name"], row["commenter_name"], row["title"], row["body"]
        )

    raise ValueError("Unknown email notification kind.")
