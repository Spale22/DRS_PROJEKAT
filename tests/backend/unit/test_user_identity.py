import pytest
from werkzeug.security import check_password_hash

from backend.domain.users import normalize_email
from backend.infra.persistence.models import Base
from backend.infra.security.passwords import hash_password
from db.seed.users import AdminCredentials


def test_email_identity_ignores_case_and_surrounding_whitespace():
    assert normalize_email("  Nikola@Example.com  ") == "nikola@example.com"


@pytest.mark.parametrize("email", ["", "   ", None, 123])
def test_empty_or_non_text_email_is_rejected(email):
    with pytest.raises(ValueError, match="Email must not be empty"):
        normalize_email(email)


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"ADMIN_EMAIL": "not-an-email", "ADMIN_PASSWORD": "private-password"},
        {"ADMIN_EMAIL": "admin@example.test"},
        {
            "ADMIN_EMAIL": "x" * 255 + "@example.test",
            "ADMIN_PASSWORD": "private-password",
        },
    ],
)
def test_admin_credentials_fail_without_disclosing_values(env):
    with pytest.raises(ValueError) as raised:
        AdminCredentials.from_env(env)
    for value in env.values():
        assert value not in str(raised.value)


def test_admin_credentials_are_normalized_and_excluded_from_repr():
    credentials = AdminCredentials(" Admin@Example.test ", "private-password")
    assert credentials.email == "admin@example.test"
    assert credentials.email not in repr(credentials)
    assert credentials.password not in repr(credentials)


def test_password_hash_is_salted_and_verifiable():
    first = hash_password("private-password")
    second = hash_password("private-password")
    assert first.startswith("scrypt:")
    assert first != second
    assert check_password_hash(first, "private-password")
    assert not check_password_hash(first, "wrong-password")


def test_user_model_resolves_existing_foreign_key_targets():
    for table in Base.metadata.tables.values():
        for foreign_key in table.foreign_keys:
            assert foreign_key.column.table.name in Base.metadata.tables
