from datetime import date
from unittest.mock import Mock

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.domain.users import RegistrationData
from backend.infra.persistence.identity import (
    SqlAlchemyLoginAccounts,
    SqlAlchemyRegistrationUnitOfWork,
)
from backend.infra.persistence.models import User
from backend.infra.security.passwords import PasswordVerifier, hash_password
from backend.services.errors import Unavailable
from backend.services.identity import RegistrationService
from backend.services.login import InvalidCredentials, LoginService

pytestmark = pytest.mark.mysql_only


@pytest.fixture
def account(user_database):
    data = RegistrationData(
        "Nikola",
        "Test",
        "nikola@example.test",
        date(2000, 5, 20),
        "muski",
        "Srbija",
        "Test ulica",
        "12A",
        " Original password ",
    )
    user = RegistrationService(
        lambda: SqlAlchemyRegistrationUnitOfWork(user_database.sessions),
        hash_password,
    ).register(data)
    return user


def test_registered_account_can_be_checked_without_mutating_its_password_or_version(
    user_database, account
):
    reader = SqlAlchemyLoginAccounts(user_database.sessions)
    before = reader.by_email(account.email)
    assert user_database.engine.pool.checkedout() == 0
    service = LoginService(reader, Mock(), PasswordVerifier().verify)
    result = service.authenticate(
        " NIKOLA@example.test ", " Original password ", client_ip="192.0.2.1"
    )
    assert (result.id, result.role, result.auth_version) == (account.id, "fisher", 1)
    assert reader.by_email(account.email) == before
    assert before.password_hash not in repr(before)
    assert user_database.engine.pool.checkedout() == 0


@pytest.mark.parametrize("email", ["missing@example.test", "níkola@example.test"])
def test_lookup_does_not_treat_mysql_collation_aliases_as_the_canonical_identity(
    user_database, account, email
):
    reader = SqlAlchemyLoginAccounts(user_database.sessions)
    assert reader.by_email(email) is None
    with pytest.raises(InvalidCredentials):
        LoginService(reader, Mock(), PasswordVerifier().verify).authenticate(
            email,
            " Original password ",
            client_ip="192.0.2.1",
        )


def test_each_login_reads_the_current_role_password_and_auth_version(
    user_database, account
):
    service = LoginService(
        SqlAlchemyLoginAccounts(user_database.sessions),
        Mock(),
        PasswordVerifier().verify,
    )
    with user_database.sessions.begin() as session:
        session.execute(
            update(User)
            .where(User.id == int(account.id))
            .values(
                role="author",
                auth_version=2,
                password_hash=hash_password("New password"),
            )
        )
    with pytest.raises(InvalidCredentials):
        service.authenticate(
            account.email, " Original password ", client_ip="192.0.2.1"
        )
    result = service.authenticate(account.email, "New password", client_ip="192.0.2.1")
    assert (result.role, result.auth_version) == ("author", 2)
    with user_database.sessions.begin() as session:
        session.execute(User.__table__.delete().where(User.id == int(account.id)))
    with pytest.raises(InvalidCredentials):
        service.authenticate(account.email, "New password", client_ip="192.0.2.1")


def test_mysql_read_failure_is_safe_and_does_not_leave_a_connection_checked_out(
    user_database, monkeypatch
):
    def unavailable(*_args, **_kwargs):
        raise OperationalError(None, None, RuntimeError("private-sql-details"))

    reader = SqlAlchemyLoginAccounts(user_database.sessions)
    with monkeypatch.context() as patch:
        patch.setattr(Session, "execute", unavailable)
        with pytest.raises(Unavailable) as raised:
            reader.by_email("nikola@example.test")
    assert "private-sql-details" not in str(raised.value)
    assert user_database.engine.pool.checkedout() == 0
    with user_database.sessions() as session:
        assert session.scalar(select(User.id)) is None
