from datetime import datetime
from unittest.mock import MagicMock

import pytest

from backend.services.admin_users import AdminUser, AdminUserPage, AdminUserService
from backend.services.authentication import CurrentUser, Unauthenticated
from backend.services.errors import (
    Conflict,
    Forbidden,
    NotFound,
    Unavailable,
    ValidationError,
)
from backend.services.ranking_cache import RankingChange


ADMIN = CurrentUser("2", "admin", "admin-session", 1)
TARGET = AdminUser(
    "42", "Ime", "Prezime", "user@example.test", "author", datetime(2026, 12, 22)
)


def ports():
    uow = MagicMock()
    uow.__enter__.return_value = uow
    uow.accounts.lock_target.return_value = TARGET
    uow.accounts.admin_count.return_value = 2
    invalidate = MagicMock(return_value=True)
    return AdminUserService(lambda: uow, invalidate), uow, invalidate


@pytest.mark.parametrize("mode", ["account_only", "with_resources"])
def test_deletion_commits_and_closes_before_ranking_invalidation(mode):
    service, uow, invalidate = ports()
    order = []
    uow.accounts.delete_resources.side_effect = lambda _id: order.append("resources")
    uow.accounts.delete_account.side_effect = lambda _id: order.append("account")
    uow.commit.side_effect = lambda: order.append("commit")
    uow.__exit__.side_effect = lambda *_: order.append("close")
    invalidate.side_effect = lambda *_: order.append("invalidate") or True
    result = service.delete(ADMIN, "42", mode)
    assert (result.id, result.mode) == ("42", mode)
    assert order == (["resources"] if mode == "with_resources" else []) + [
        "account",
        "commit",
        "close",
        "invalidate",
    ]
    uow.accounts.lock_target.assert_called_once_with(ADMIN, "42")
    uow.accounts.delete_account.assert_called_once_with("42")
    invalidate.assert_called_once_with(RankingChange.USER_DELETED)


@pytest.mark.parametrize("role", ["fisher", "author"])
def test_non_admin_cannot_list_or_delete(role):
    service, uow, invalidate = ports()
    actor = CurrentUser("2", role, "sid", 1)
    with pytest.raises(Forbidden):
        service.list(actor)
    with pytest.raises(Forbidden):
        service.delete(actor, "42", "account_only")
    uow.__enter__.assert_not_called()
    invalidate.assert_not_called()


@pytest.mark.parametrize(
    "mode", [None, "", "all", "ACCOUNT_ONLY", True, ["account_only"]]
)
def test_delete_requires_explicit_valid_mode_before_sql(mode):
    service, uow, _ = ports()
    with pytest.raises(ValidationError):
        service.delete(ADMIN, "42", mode)
    uow.__enter__.assert_not_called()


@pytest.mark.parametrize(
    "user_id", [None, 42, "0", "-1", "01", "x", "18446744073709551616"]
)
def test_invalid_user_id_does_not_reach_sql(user_id):
    service, uow, _ = ports()
    with pytest.raises(NotFound):
        service.delete(ADMIN, user_id, "account_only")
    uow.__enter__.assert_not_called()


@pytest.mark.parametrize(
    "target,count,error",
    [
        (
            AdminUser(
                "2",
                "Admin",
                "Self",
                "self@example.test",
                "admin",
                datetime(2026, 12, 22),
            ),
            2,
            Forbidden,
        ),
        (
            AdminUser(
                "42",
                "Admin",
                "Last",
                "last@example.test",
                "admin",
                datetime(2026, 12, 22),
            ),
            1,
            Conflict,
        ),
    ],
)
def test_self_and_last_admin_protection_prevent_all_deletion(target, count, error):
    service, uow, invalidate = ports()
    uow.accounts.lock_target.return_value = target
    uow.accounts.admin_count.return_value = count
    with pytest.raises(error):
        service.delete(ADMIN, target.id, "with_resources")
    uow.accounts.delete_resources.assert_not_called()
    uow.accounts.delete_account.assert_not_called()
    uow.commit.assert_not_called()
    invalidate.assert_not_called()


@pytest.mark.parametrize(
    "stage,error",
    [
        ("lock_target", Unauthenticated()),
        ("lock_target", NotFound("missing")),
        ("delete_resources", Unavailable("SQL unavailable")),
        ("delete_account", Conflict("concurrent write")),
        ("commit", Unavailable("commit failed")),
    ],
)
def test_failed_transaction_never_invalidates(stage, error):
    service, uow, invalidate = ports()
    getattr(uow if stage == "commit" else uow.accounts, stage).side_effect = error
    with pytest.raises(type(error)):
        service.delete(ADMIN, "42", "with_resources")
    invalidate.assert_not_called()
    if stage != "commit":
        uow.commit.assert_not_called()


@pytest.mark.parametrize("failure", [False, Unavailable("Redis down")])
def test_failed_post_commit_invalidation_does_not_report_a_rollback(failure, caplog):
    service, uow, invalidate = ports()
    if isinstance(failure, Exception):
        invalidate.side_effect = failure
    else:
        invalidate.return_value = failure
    assert service.delete(ADMIN, "42", "account_only").id == "42"
    uow.commit.assert_called_once()
    assert "User deletion committed; ranking invalidation unavailable" in caplog.text


def test_admin_list_rechecks_identity_and_never_commits():
    service, uow, invalidate = ports()
    page = AdminUserPage((TARGET,), 2, 10, 11)
    uow.accounts.list.return_value = page
    assert service.list(ADMIN, "author", 2, 10) is page
    uow.users.read.assert_called_once_with(ADMIN)
    uow.accounts.list.assert_called_once_with("author", 2, 10)
    uow.commit.assert_not_called()
    invalidate.assert_not_called()


@pytest.mark.parametrize(
    "role,page,size",
    [
        ("unknown", 1, 20),
        ("all", 0, 20),
        ("all", 1, 51),
        ("all", True, 20),
        ("all", 1, False),
    ],
)
def test_list_rejects_invalid_filter_or_pagination(role, page, size):
    service, uow, _ = ports()
    with pytest.raises(ValidationError):
        service.list(ADMIN, role, page, size)
    uow.__enter__.assert_not_called()
