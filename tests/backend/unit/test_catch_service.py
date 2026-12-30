from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from backend.services.authentication import CurrentUser, Unauthenticated
from backend.services.catch_queries import CatchRecord
from backend.services.resource_ids import MAX_RESOURCE_ID
from backend.services.catches import (
    CatchService,
    validate_catch_fields,
    validate_catch_page,
)
from backend.services.errors import Forbidden, NotFound, Unavailable, ValidationError
from backend.services.fishing_config import CATCH_MAX_PAGE, CATCH_MAX_PAGE_SIZE
from backend.services.realtime import CATCH_CREATED


ACTOR = CurrentUser("42", "fisher", "session", 1)
FIELDS = {
    "species_id": "8",
    "weight_kg": Decimal("2.125"),
    "length_cm": Decimal("35.50"),
    "caught_on": "2026-12-20",
}
RECORD = CatchRecord(
    "9",
    "7",
    "River",
    "8",
    "Carp",
    "42",
    "Nikola",
    "Primer",
    Decimal("2.125"),
    Decimal("35.50"),
    date(2026, 12, 20),
    True,
)


@pytest.fixture
def ports():
    uow = MagicMock()
    uow.__enter__.return_value = uow
    uow.users.read.return_value = SimpleNamespace(id=ACTOR.id, role=ACTOR.role)
    uow.catches.create.return_value = RECORD
    uow.catches.update.return_value = RECORD
    uow.catches.read_owner.return_value = ACTOR.id
    uow.catches.lock_owner.return_value = ACTOR.id
    processor = Mock()
    publisher = Mock()
    return (
        CatchService(lambda: uow, process_image=processor, publisher=publisher),
        uow,
        processor,
        publisher,
    )


def test_valid_catch_has_exact_mysql_precision_and_unsigned_species():
    result, remove = validate_catch_fields(
        {**FIELDS, "species_id": str(MAX_RESOURCE_ID)}
    )
    assert result == {
        "species_id": MAX_RESOURCE_ID,
        "weight_kg": Decimal("2.125"),
        "length_cm": Decimal("35.50"),
        "caught_on": date(2026, 12, 20),
    }
    assert not remove


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("species_id", True),
        ("species_id", "01"),
        ("species_id", MAX_RESOURCE_ID + 1),
        ("weight_kg", 0),
        ("weight_kg", -1),
        ("weight_kg", "1.3"),
        ("weight_kg", Decimal("1.0001")),
        ("weight_kg", Decimal("100000")),
        ("weight_kg", Decimal("NaN")),
        ("length_cm", float("inf")),
        ("length_cm", True),
        ("length_cm", Decimal("99999.999")),
        ("caught_on", "2026-02-30"),
        ("caught_on", "20261220"),
        ("caught_on", "0999-12-31"),
        ("user_id", "99"),
        ("location_id", "9"),
    ],
)
def test_invalid_catch_data_is_rejected(name, value):
    with pytest.raises(ValidationError) as error:
        validate_catch_fields({**FIELDS, name: value})
    assert name in error.value.fields


def test_create_requires_all_fields_and_patch_supports_explicit_removal():
    with pytest.raises(ValidationError) as error:
        validate_catch_fields({})
    assert set(error.value.fields) == set(FIELDS)
    assert validate_catch_fields({"remove_image": True}, partial=True) == ({}, True)
    with pytest.raises(ValidationError):
        validate_catch_fields({"remove_image": "true"}, partial=True)


@pytest.mark.parametrize(
    ("page", "size"),
    [(0, 1), (True, 1), (1, 0), (CATCH_MAX_PAGE + 1, 1), (1, CATCH_MAX_PAGE_SIZE + 1)],
)
def test_invalid_pagination(page, size):
    with pytest.raises(ValidationError):
        validate_catch_page(page, size)


def test_create_uses_shared_transaction_and_publishes_only_after_context_exit(ports):
    service, uow, processor, publisher = ports
    order = Mock()
    order.attach_mock(uow, "uow")
    order.attach_mock(publisher, "publisher")
    assert service.create(ACTOR, "7", FIELDS, b"image") == RECORD
    processor.assert_called_once_with(b"image")
    uow.users.read.assert_called_once_with(ACTOR, lock=True)
    uow.catches.require_location.assert_called_once_with(7, lock=True)
    uow.catches.require_species.assert_called_once_with(8)
    uow.catches.create.assert_called_once_with(
        7, 42, validate_catch_fields(FIELDS)[0], processor.return_value
    )
    publisher.publish_event.assert_called_once_with(
        CATCH_CREATED, {"location_id": "7", "catch_id": "9"}
    )
    names = [call[0] for call in order.mock_calls]
    assert (
        names.index("uow.commit")
        < names.index("uow.__exit__")
        < names.index("publisher.publish_event")
    )


def test_failed_commit_never_publishes(ports):
    service, uow, _, publisher = ports
    uow.commit.side_effect = Unavailable("SQL failure")
    with pytest.raises(Unavailable):
        service.create(ACTOR, "7", FIELDS)
    publisher.publish_event.assert_not_called()


def test_unavailable_event_publisher_does_not_turn_committed_create_into_failure(ports):
    service, uow, _, publisher = ports
    publisher.publish_event.side_effect = Unavailable("Redis failure")
    assert service.create(ACTOR, "7", FIELDS) == RECORD
    uow.commit.assert_called_once()


@pytest.mark.parametrize("owner", ["43", None])
def test_only_owner_can_update_or_delete(ports, owner):
    service, uow, _, publisher = ports
    uow.catches.lock_owner.return_value = owner
    with pytest.raises(Forbidden):
        service.update(ACTOR, "9", {"weight_kg": 4})
    with pytest.raises(Forbidden):
        service.delete(ACTOR, "9")
    uow.catches.update.assert_not_called()
    uow.catches.delete.assert_not_called()
    uow.commit.assert_not_called()
    publisher.publish_event.assert_not_called()


def test_patch_preserves_omitted_image_and_does_not_publish(ports):
    service, uow, processor, publisher = ports
    service.update(ACTOR, "9", {"weight_kg": 4})
    uow.catches.update.assert_called_once_with(
        9, {"weight_kg": Decimal("4.000")}, None, False
    )
    processor.assert_not_called()
    publisher.publish_event.assert_not_called()
    service.update(ACTOR, "9", {"remove_image": True})
    uow.catches.update.assert_called_with(9, {}, None, True)
    with pytest.raises(ValidationError):
        service.update(ACTOR, "9", {"remove_image": True}, b"image")
    with pytest.raises(ValidationError):
        service.update(ACTOR, "9", {})


def test_invalid_image_never_creates_catch(ports):
    service, uow, processor, publisher = ports
    processor.side_effect = ValidationError("Invalid image")
    with pytest.raises(ValidationError):
        service.create(ACTOR, "7", FIELDS, b"bad")
    uow.catches.create.assert_not_called()
    uow.commit.assert_not_called()
    publisher.publish_event.assert_not_called()


def test_admin_is_read_only_and_revoked_role_cannot_write(ports):
    service, uow, _, publisher = ports
    admin = CurrentUser("42", "admin", "session", 1)
    with pytest.raises(Forbidden):
        service.create(admin, "7", FIELDS)
    with pytest.raises(Forbidden):
        service.list_mine(admin)
    uow.users.read.return_value.role = "author"
    with pytest.raises(Unauthenticated):
        service.create(ACTOR, "7", FIELDS)
    uow.catches.create.assert_not_called()
    uow.commit.assert_not_called()
    publisher.publish_event.assert_not_called()


def test_missing_location_and_image_are_not_found(ports):
    service, uow, _, _ = ports
    uow.catches.require_location.side_effect = NotFound("Missing")
    with pytest.raises(NotFound):
        service.record(ACTOR, "7")
    uow.catches.read_image.return_value = None
    with pytest.raises(NotFound):
        service.read_image(ACTOR, "9")


@pytest.mark.parametrize("owner", ["43", None])
def test_image_replacement_rejects_nonowner_before_processing(ports, owner):
    service, uow, processor, _ = ports
    uow.catches.read_owner.return_value = owner
    with pytest.raises(Forbidden):
        service.update(ACTOR, "9", {"weight_kg": 4}, b"image")
    processor.assert_not_called()
    uow.catches.lock_owner.assert_not_called()
    uow.catches.update.assert_not_called()
    uow.commit.assert_not_called()


def test_image_replacement_processes_between_read_and_locked_write(ports):
    service, uow, processor, publisher = ports
    order = Mock()
    order.attach_mock(uow, "uow")
    order.attach_mock(processor, "processor")
    assert service.update(ACTOR, "9", {}, b"image") == RECORD
    names = [call[0] for call in order.mock_calls]
    assert names.index("uow.__exit__") < names.index("processor")
    assert names.index("processor") < names.index("uow.catches.lock_owner")
    uow.users.read.assert_any_call(ACTOR, lock=False)
    uow.users.read.assert_any_call(ACTOR, lock=True)
    uow.catches.update.assert_called_once_with(9, {}, processor.return_value, False)
    uow.commit.assert_called_once()
    publisher.publish_event.assert_not_called()


@pytest.mark.parametrize("changed", ["owner", "identity"])
def test_image_replacement_rechecks_grant_after_processing(ports, changed):
    service, uow, processor, _ = ports

    def process(_content):
        if changed == "owner":
            uow.catches.lock_owner.return_value = None
        else:
            uow.users.read.side_effect = Unauthenticated()
        return Mock()

    processor.side_effect = process
    with pytest.raises(Forbidden if changed == "owner" else Unauthenticated):
        service.update(ACTOR, "9", {"weight_kg": 4}, b"image")
    processor.assert_called_once()
    uow.catches.update.assert_not_called()
    uow.commit.assert_not_called()


def test_shared_catch_page_bounds_preserve_both_errors():
    from backend.services.pagination import MAX_PAGE, MAX_PAGE_SIZE, validate_account_page

    validate_catch_page(1, 1)
    validate_catch_page(MAX_PAGE, MAX_PAGE_SIZE)
    for page, size in ((True, False), (0, 0), (MAX_PAGE + 1, MAX_PAGE_SIZE + 1)):
        with pytest.raises(ValidationError) as error:
            validate_catch_page(page, size)
        assert set(error.value.fields) == {"page", "page_size"}
    with pytest.raises(ValidationError):
        validate_account_page(1, 51)
