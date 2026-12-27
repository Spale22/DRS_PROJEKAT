from dataclasses import replace
from datetime import date, datetime
from unittest.mock import MagicMock

import pytest

from backend.api.profile_fields import ProfileFields
from backend.services.authentication import CurrentUser
from backend.services.errors import ValidationError
from backend.services.profile import Profile, ProfileService, validate_changes
from backend.services.ranking_cache import RankingChange


ACTOR = CurrentUser("42", "author", "session", 1)
PROFILE = Profile(
    "42",
    "user@example.test",
    "Ime",
    "Prezime",
    date(2000, 1, 1),
    "muski",
    "Srbija",
    "Ulica",
    "12A",
    "author",
    datetime(2026, 1, 1),
)


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"role": "admin"},
        {"id": "43"},
        {"auth_version": 2},
        {"password_hash": "x"},
        {"first_name": " "},
        {"country": None},
        {"street_number": 12},
        {"street": "a" * 151},
        {"email": "invalid"},
        {"birth_date": date(2030, 1, 1)},
        {"birth_date": "2000-01-01"},
    ],
)
def test_profile_validation_rejects_bad_or_protected_changes(changes):
    with pytest.raises(ValidationError):
        validate_changes(changes, date(2026, 1, 1))


@pytest.mark.parametrize(
    "field, value", [("email", "invalid@host..test"), ("birth_date", "2000-1-01")]
)
def test_partial_profile_wire_errors_keep_the_profile_envelope(field, value):
    with pytest.raises(ValidationError) as error:
        ProfileFields(partial=True).load({field: value})
    assert str(error.value) == "Podaci profila nisu ispravni."
    assert set(error.value.fields) == {field}


def test_partial_profile_wire_input_normalizes_only_supplied_fields():
    assert ProfileFields(partial=True).load(
        {"email": " USER@Example.test ", "birth_date": "1000-01-01"}
    ) == {"email": "user@example.test", "birth_date": date(1000, 1, 1)}


def test_partial_profile_is_cleaned_without_adding_missing_fields():
    assert validate_changes(
        {"street": " Nova ", "email": " USER@EXAMPLE.TEST "}, date.today()
    ) == {
        "street": "Nova",
        "email": "user@example.test",
    }


def test_author_name_invalidates_only_after_successful_commit_even_when_cache_fails():
    uow = MagicMock()
    uow.__enter__.return_value = uow
    uow.users.read.return_value = PROFILE
    uow.users.update.return_value = replace(PROFILE, first_name="Novo")
    calls = []
    uow.commit.side_effect = lambda: calls.append("commit")
    service = ProfileService(lambda: uow, lambda change: calls.append(change) or False)
    assert service.update(ACTOR, {"first_name": "Novo"}).first_name == "Novo"
    assert calls == ["commit", RankingChange.AUTHOR_PROFILE]
    uow.users.read.assert_called_once_with(ACTOR, lock=True)


def test_failed_commit_does_not_invalidate():
    uow = MagicMock()
    uow.__enter__.return_value = uow
    uow.users.read.return_value = PROFILE
    uow.users.update.return_value = replace(PROFILE, first_name="Novo")
    uow.commit.side_effect = RuntimeError("commit failed")
    invalidate = MagicMock()
    with pytest.raises(RuntimeError):
        ProfileService(lambda: uow, invalidate).update(ACTOR, {"first_name": "Novo"})
    invalidate.assert_not_called()


@pytest.mark.parametrize(
    "role,changes", [("fisher", {"first_name": "Novo"}), ("author", {"street": "Nova"})]
)
def test_private_changes_or_fisher_name_do_not_invalidate_rankings(role, changes):
    uow = MagicMock()
    uow.__enter__.return_value = uow
    before = replace(PROFILE, role=role)
    uow.users.read.return_value = before
    uow.users.update.return_value = replace(before, **changes)
    invalidate = MagicMock()
    ProfileService(lambda: uow, invalidate).update(replace(ACTOR, role=role), changes)
    invalidate.assert_not_called()
