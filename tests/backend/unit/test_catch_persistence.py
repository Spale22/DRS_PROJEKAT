from unittest.mock import Mock

import pytest
from sqlalchemy import inspect
from sqlalchemy.dialects.mysql import BIGINT, INTEGER, MEDIUMBLOB
from sqlalchemy.orm import Session

from backend.infra.persistence.catches import delete_user_catches
from backend.infra.persistence.models import (
    Base,
    Catch,
    CatchImage,
    FishSpecies,
    Location,
    User,
)


@pytest.mark.parametrize(
    "column, target, unsigned, nullable, ondelete",
    [
        ("user_id", "users.id", True, True, "SET NULL"),
        ("location_id", "locations.id", True, False, "CASCADE"),
        ("species_id", "fish_species.id", True, False, "RESTRICT"),
    ],
)
def test_catch_foreign_key_contract(column, target, unsigned, nullable, ondelete):
    field = Catch.__table__.c[column]
    assert isinstance(field.type, BIGINT)
    assert field.type.unsigned is unsigned
    assert field.nullable is nullable
    (foreign_key,) = field.foreign_keys
    assert foreign_key.target_fullname == target
    assert foreign_key.ondelete == ondelete


def test_catch_identifier_is_unsigned_bigint_primary_key():
    identifier = Catch.__table__.c.id
    assert isinstance(identifier.type, BIGINT)
    assert identifier.type.unsigned is True
    assert identifier.primary_key
    assert identifier.autoincrement is True


def test_delete_user_catches_uses_only_the_supplied_session():
    session = Mock(spec=Session)

    delete_user_catches(session, 42)

    session.execute.assert_called_once()
    statement = session.execute.call_args.args[0]
    assert statement.is_delete
    assert statement.table.name == "catches"
    assert statement.whereclause.compare(Catch.user_id == 42)
    assert [call[0] for call in session.mock_calls] == ["execute"]


@pytest.mark.parametrize("user_id", [None, True, 0, -1, "42"])
def test_invalid_user_id_cannot_delete_anonymous_or_other_catches(user_id):
    session = Mock(spec=Session)

    with pytest.raises(ValueError, match="User ID must be a positive integer"):
        delete_user_catches(session, user_id)

    assert session.mock_calls == []


def test_delete_failure_is_propagated_without_ending_the_transaction():
    session = Mock(spec=Session)
    failure = RuntimeError("Database operation failed.")
    session.execute.side_effect = failure

    with pytest.raises(RuntimeError) as error:
        delete_user_catches(session, 42)

    assert error.value is failure
    assert [call[0] for call in session.mock_calls] == ["execute"]


def test_catch_models_are_registered_in_shared_metadata():
    assert Base.metadata.tables["catches"] is Catch.__table__
    assert Base.metadata.tables["catch_images"] is CatchImage.__table__


@pytest.mark.parametrize(
    "column, parent",
    [
        ("user_id", User),
        ("location_id", Location),
        ("species_id", FishSpecies),
    ],
)
def test_foreign_key_types_match_parent_ids(column, parent):
    local_type = Catch.__table__.c[column].type
    parent_type = parent.__table__.c.id.type
    assert isinstance(local_type, BIGINT)
    assert isinstance(parent_type, BIGINT)
    assert local_type.unsigned is True
    assert parent_type.unsigned is True


def test_catch_image_has_one_owner_and_cascades_on_catch_deletion():
    table = CatchImage.__table__
    owner = table.c.owner_id
    assert list(table.primary_key.columns.keys()) == ["owner_id"]
    assert isinstance(owner.type, BIGINT)
    assert owner.type.unsigned
    assert owner.autoincrement is False
    assert not owner.nullable
    (foreign_key,) = owner.foreign_keys
    assert foreign_key.target_fullname == "catches.id"
    assert foreign_key.ondelete == "CASCADE"


def test_image_payload_and_metadata_match_media_contract():
    columns = CatchImage.__table__.c
    assert isinstance(columns.content.type, MEDIUMBLOB)
    assert columns.mime_type.type.length == 64
    assert inspect(CatchImage).attrs.content.deferred
    for name in ("size_bytes", "width", "height"):
        column_type = columns[name].type
        assert isinstance(column_type, INTEGER)
        assert not column_type.unsigned
    assert all(not column.nullable for column in columns)
