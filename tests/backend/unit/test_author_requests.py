from datetime import datetime
from unittest.mock import MagicMock

import pytest

from backend.services.author_requests import (
    AuthorRequest,
    AuthorRequestPage,
    AuthorRequestService,
)
from backend.services.authentication import CurrentUser, Unauthenticated
from backend.services.errors import Conflict, Forbidden, Unavailable, ValidationError
from backend.services.pagination import validate_account_page
from backend.services.realtime import ROLE_REQUEST_CREATED


ACTOR = CurrentUser("42", "fisher", "sid", 1)
PENDING = AuthorRequest("91", "pending", None, datetime(2026, 12, 19), None)


def service_with_ports():
    uow, publisher = MagicMock(), MagicMock()
    uow.__enter__.return_value = uow
    uow.requests.has_pending.return_value = False
    uow.requests.create.return_value = PENDING
    return AuthorRequestService(lambda: uow, publisher), uow, publisher


def test_creation_locks_identity_before_pending_check_and_publishes_only_after_commit():
    service, uow, publisher = service_with_ports()
    calls = MagicMock()
    calls.attach_mock(uow, "uow")
    calls.attach_mock(publisher, "publisher")
    assert service.create(ACTOR) == PENDING
    uow.users.read.assert_called_once_with(ACTOR, lock=True)
    uow.requests.has_pending.assert_called_once_with("42")
    uow.requests.create.assert_called_once_with("42")
    publisher.publish_event.assert_called_once_with(
        ROLE_REQUEST_CREATED, {"request_id": "91"}
    )
    names = [call[0] for call in calls.mock_calls]
    assert names.index("uow.users.read") < names.index("uow.requests.has_pending")
    assert (
        names.index("uow.commit")
        < names.index("uow.__exit__")
        < names.index("publisher.publish_event")
    )


def test_pending_conflict_does_not_commit_or_publish():
    service, uow, publisher = service_with_ports()
    uow.requests.has_pending.return_value = True
    with pytest.raises(Conflict):
        service.create(ACTOR)
    uow.requests.create.assert_not_called()
    uow.commit.assert_not_called()
    publisher.publish_event.assert_not_called()


@pytest.mark.parametrize("role", ["author", "admin"])
def test_only_fisher_can_create(role):
    service, uow, publisher = service_with_ports()
    with pytest.raises(Forbidden):
        service.create(CurrentUser("42", role, "sid", 1))
    uow.__enter__.assert_not_called()
    publisher.publish_event.assert_not_called()


@pytest.mark.parametrize("where", ["identity", "insert", "commit"])
def test_failed_write_does_not_claim_event_delivery(where):
    service, uow, publisher = service_with_ports()
    if where == "identity":
        uow.users.read.side_effect = Unauthenticated()
    elif where == "insert":
        uow.requests.create.side_effect = Unavailable("SQL insert failed")
    else:
        uow.commit.side_effect = Unavailable("SQL commit failed")
    with pytest.raises((Unavailable, Unauthenticated)):
        service.create(ACTOR)
    publisher.publish_event.assert_not_called()


@pytest.mark.parametrize("failure", [False, Unavailable("publisher down")])
def test_event_failure_does_not_undo_confirmed_sql_result(failure, caplog):
    service, uow, publisher = service_with_ports()
    if isinstance(failure, Exception):
        publisher.publish_event.side_effect = failure
    else:
        publisher.publish_event.return_value = failure
    assert service.create(ACTOR) == PENDING
    uow.commit.assert_called_once()
    assert "delivery was not confirmed" in caplog.text


@pytest.mark.parametrize("role", ["fisher", "author"])
def test_history_uses_only_current_user_and_does_not_publish(role):
    service, uow, publisher = service_with_ports()
    actor = CurrentUser("42", role, "sid", 1)
    result = AuthorRequestPage((PENDING,), 2, 10, 11, True)
    uow.requests.history.return_value = result
    assert service.history(actor, 2, 10) == result
    uow.users.read.assert_called_once_with(actor)
    uow.requests.history.assert_called_once_with("42", 2, 10)
    uow.commit.assert_not_called()
    publisher.publish_event.assert_not_called()


def test_admin_cannot_use_private_request_history_endpoint():
    service, uow, _ = service_with_ports()
    with pytest.raises(Forbidden):
        service.history(CurrentUser("42", "admin", "sid", 1))
    uow.__enter__.assert_not_called()


@pytest.mark.parametrize(
    "page,page_size",
    [(0, 10), (-1, 10), (True, 10), (1, 0), (1, 51), (1_000_001, 10), ("1", 10)],
)
def test_invalid_pagination_is_rejected_before_database_access(page, page_size):
    with pytest.raises(ValidationError):
        validate_account_page(page, page_size)
