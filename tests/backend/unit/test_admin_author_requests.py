from dataclasses import replace
from datetime import datetime
from unittest.mock import MagicMock

import pytest

from backend.services.admin_author_requests import (
    AdminAuthorRequest,
    AdminAuthorRequestPage,
    AdminAuthorRequestService,
    Requester,
    validate_decision,
)
from backend.services.authentication import CurrentUser, Unauthenticated
from backend.services.errors import Conflict, Forbidden, Unavailable, ValidationError
from backend.services.job_queue import QueueName, QueueUnavailable
from backend.services.mail import EmailKind
from backend.services.ranking_cache import RankingChange


ADMIN = CurrentUser("2", "admin", "admin-sid", 1)
APPROVED = AdminAuthorRequest(
    "91",
    "approved",
    None,
    datetime(2026, 12, 19),
    datetime(2026, 12, 19),
    Requester("42", "Ime", "Prezime", "user@example.test", "author"),
    "2",
)


def ports():
    uow = MagicMock()
    uow.__enter__.return_value = uow
    uow.requests.decide.return_value = APPROVED
    queue, invalidate = MagicMock(), MagicMock()
    queue.enqueue.return_value = "job-id"
    return (
        AdminAuthorRequestService(lambda: uow, queue, invalidate),
        uow,
        queue,
        invalidate,
    )


def test_approval_commits_before_email_and_invalidates_after_commit_and_close():
    service, uow, queue, invalidate = ports()
    order = []
    uow.commit.side_effect = lambda: order.append("commit")
    queue.enqueue.side_effect = lambda *args: order.append("enqueue") or "job-id"
    uow.__exit__.side_effect = lambda *args: order.append("close")
    invalidate.side_effect = lambda *args: order.append("invalidate")
    result = service.decide(ADMIN, "91", "approved")
    assert result.request == APPROVED and result.email_queued is True
    assert order == ["commit", "close", "enqueue", "invalidate"]
    uow.requests.decide.assert_called_once_with(ADMIN, "91", "approved", None)
    queue.enqueue.assert_called_once_with(
        QueueName.EMAILS, EmailKind.ROLE_DECISION.value, 91
    )
    invalidate.assert_called_once_with(RankingChange.AUTHOR_PROFILE)


def test_rejection_normalizes_reason_and_does_not_invalidate_ranking():
    service, uow, queue, invalidate = ports()
    service.decide(ADMIN, "91", "rejected", "  Dopunite profil. \n")
    uow.requests.decide.assert_called_once_with(
        ADMIN, "91", "rejected", "Dopunite profil."
    )
    queue.enqueue.assert_called_once()
    invalidate.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [Conflict("already decided"), Unauthenticated(), Unavailable("SQL unavailable")],
)
def test_no_email_or_invalidation_when_sql_write_fails(error):
    service, uow, queue, invalidate = ports()
    uow.requests.decide.side_effect = error
    with pytest.raises(type(error)):
        service.decide(ADMIN, "91", "approved")
    uow.commit.assert_not_called()
    queue.enqueue.assert_not_called()
    invalidate.assert_not_called()


def test_invalid_decision_id_fails_before_commit_or_notification():
    service, uow, queue, invalidate = ports()
    uow.requests.decide.return_value = replace(APPROVED, id="0")
    with pytest.raises(ValidationError):
        service.decide(ADMIN, "91", "approved")
    uow.commit.assert_not_called()
    queue.enqueue.assert_not_called()
    invalidate.assert_not_called()


def test_no_email_or_invalidation_when_commit_fails():
    service, uow, queue, invalidate = ports()
    uow.commit.side_effect = Unavailable("SQL failed")
    with pytest.raises(Unavailable):
        service.decide(ADMIN, "91", "approved")
    queue.enqueue.assert_not_called()
    invalidate.assert_not_called()


def test_queue_failure_keeps_committed_decision_and_reports_no_confirmation(caplog):
    service, uow, queue, invalidate = ports()
    queue.enqueue.side_effect = QueueUnavailable()
    result = service.decide(ADMIN, "91", "approved")
    assert result.email_queued is False and result.request == APPROVED
    uow.commit.assert_called_once()
    invalidate.assert_called_once()
    assert "Email enqueue failed after commit" in caplog.text


@pytest.mark.parametrize("role", ["fisher", "author"])
def test_non_admin_never_enters_transaction(role):
    service, uow, queue, _ = ports()
    actor = CurrentUser("2", role, "sid", 1)
    with pytest.raises(Forbidden):
        service.list(actor)
    with pytest.raises(Forbidden):
        service.decide(actor, "91", "approved")
    uow.__enter__.assert_not_called()
    queue.enqueue.assert_not_called()


@pytest.mark.parametrize(
    "decision,reason",
    [
        ("pending", None),
        ("APPROVED", None),
        (None, None),
        (True, None),
        ("rejected", None),
        ("rejected", ""),
        ("rejected", " \n\t"),
        ("rejected", "x" * 1001),
        ("rejected", 7),
        ("approved", "reason"),
        ("approved", ""),
    ],
)
def test_invalid_decision_rejected_before_database(decision, reason):
    service, uow, _, _ = ports()
    with pytest.raises(ValidationError):
        service.decide(ADMIN, "91", decision, reason)
    uow.__enter__.assert_not_called()


def test_maximum_reason_and_admin_history():
    assert validate_decision("rejected", "x" * 1000) == "x" * 1000
    service, uow, queue, _ = ports()
    page = AdminAuthorRequestPage((APPROVED,), 2, 10, 11)
    uow.requests.list.return_value = page
    assert service.list(ADMIN, "approved", 2, 10) == page
    uow.users.read.assert_called_once_with(ADMIN)
    uow.requests.list.assert_called_once_with("approved", 2, 10)
    uow.commit.assert_not_called()
    queue.enqueue.assert_not_called()


@pytest.mark.parametrize(
    "status,page,page_size", [("all", 1, 10), ("pending", 0, 10), ("pending", 1, 51)]
)
def test_admin_list_input_is_validated_before_database(status, page, page_size):
    service, uow, _, _ = ports()
    with pytest.raises(ValidationError):
        service.list(ADMIN, status, page, page_size)
    uow.__enter__.assert_not_called()
