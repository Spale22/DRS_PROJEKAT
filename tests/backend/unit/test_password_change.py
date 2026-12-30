from unittest.mock import MagicMock

import pytest

from backend.services.authentication import CurrentUser
from backend.services.errors import Unavailable, ValidationError
from backend.services.passwords import PasswordService
from backend.services.realtime import SESSION_REVOKED


ACTOR = CurrentUser("42", "fisher", "a" * 43, 1)


def setup_service():
    read, write = MagicMock(), MagicMock()
    for uow in (read, write):
        uow.__enter__.return_value = uow
    read.users.password_hash.return_value = "old-hash"
    verify, hash_password = (
        MagicMock(return_value=True),
        MagicMock(return_value="new-hash"),
    )
    sessions, publisher = MagicMock(), MagicMock()
    factory = MagicMock(side_effect=[read, write])
    return (
        PasswordService(factory, verify, hash_password, sessions, publisher),
        factory,
        read,
        write,
        verify,
        hash_password,
        sessions,
        publisher,
    )


@pytest.mark.parametrize(
    "current,new",
    [
        ("", "abcdefgh"),
        (None, "abcdefgh"),
        ("a" * 129, "abcdefgh"),
        ("old", "short"),
        ("old", " " * 8),
        ("old", "a" * 129),
        ("old", None),
    ],
)
def test_invalid_password_input_does_not_read_hash_or_touch_sessions(current, new):
    service, factory, _, _, verify, hasher, sessions, publisher = setup_service()
    with pytest.raises(ValidationError):
        service.change(ACTOR, current, new)
    for mock in (factory, verify, hasher, sessions.revoke, publisher.publish_event):
        mock.assert_not_called()


def test_hashing_is_outside_both_transactions_and_password_whitespace_is_preserved():
    service, _, read, write, verify, hasher, sessions, publisher = setup_service()

    def checked(original, current):
        read.__exit__.assert_called_once()
        write.__enter__.assert_not_called()
        assert (original, current) == ("old-hash", " Current password ")
        return True

    verify.side_effect = checked

    def hashed(new):
        read.__exit__.assert_called_once()
        write.__enter__.assert_not_called()
        assert new == " New password "
        return "new-hash"

    hasher.side_effect = hashed
    sessions.revoke.side_effect = lambda _sid: write.commit.assert_called_once()
    service.change(ACTOR, " Current password ", " New password ")
    write.users.change_password.assert_called_once_with(ACTOR, "old-hash", "new-hash")
    publisher.publish_event.assert_called_once_with(
        SESSION_REVOKED, {"session_id": ACTOR.session_id}
    )


def test_wrong_current_password_is_a_field_error_without_a_write():
    service, factory, _, write, verify, hasher, sessions, publisher = setup_service()
    verify.return_value = False
    with pytest.raises(ValidationError) as failure:
        service.change(ACTOR, "wrong", "New password")
    assert set(failure.value.fields) == {"current_password"}
    assert factory.call_count == 1
    for mock in (write.commit, hasher, sessions.revoke, publisher.publish_event):
        mock.assert_not_called()


def test_password_budget_is_checked_before_read_and_success_clears_it():
    service, factory, read, write, verify, hasher, sessions, publisher = setup_service()
    budget = MagicMock()
    service._credential_budget = budget
    service.change(ACTOR, "current", "New password")
    budget.check_password.assert_called_once_with(ACTOR.id)
    budget.finish_password.assert_called_once_with(ACTOR.id, succeeded=True)
    factory.assert_called()


def test_wrong_password_finishes_budget_as_unsuccessful():
    service, _, _, _, verify, hasher, _, _ = setup_service()
    budget = MagicMock()
    service._credential_budget = budget
    verify.return_value = False
    with pytest.raises(ValidationError):
        service.change(ACTOR, "wrong", "New password")
    budget.finish_password.assert_called_once_with(ACTOR.id, succeeded=False)


def test_failed_commit_never_revokes_or_publishes():
    service, _, _, write, _, _, sessions, publisher = setup_service()
    write.commit.side_effect = Unavailable("SQL failure")
    with pytest.raises(Unavailable):
        service.change(ACTOR, "current", "New password")
    sessions.revoke.assert_not_called()
    publisher.publish_event.assert_not_called()


def test_redis_cleanup_failure_after_commit_does_not_undo_confirmed_password_change(
    caplog,
):
    service, _, _, write, _, _, sessions, publisher = setup_service()
    sessions.revoke.side_effect = Unavailable("private dependency detail")
    publisher.publish_event.return_value = False
    service.change(ACTOR, " Current password ", " New password ")
    write.commit.assert_called_once()
    publisher.publish_event.assert_called_once()
    assert "private dependency detail" not in caplog.text
    assert "Current password" not in caplog.text and "New password" not in caplog.text
