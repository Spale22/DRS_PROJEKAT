from datetime import datetime
from unittest.mock import Mock

import pytest

from backend.services.author_profiles import AuthorDetails, AuthorProfiles
from backend.services.errors import NotFound, Unavailable, ValidationError


@pytest.mark.parametrize(
    "identifier,page,size",
    [
        ("0", 1, 20),
        ("01", 1, 20),
        ("18446744073709551616", 1, 20),
        ("1", 0, 20),
        ("1", 1, 101),
    ],
)
def test_invalid_author_or_page_never_reaches_storage(identifier, page, size):
    read, record = Mock(), Mock()
    with pytest.raises(ValidationError):
        AuthorProfiles(read, record).get(identifier, page, size)
    read.assert_not_called()
    record.assert_not_called()


def test_no_record_lookup_for_missing_author_or_empty_collection():
    read, record = Mock(return_value=None), Mock()
    profiles = AuthorProfiles(read, record)
    with pytest.raises(NotFound):
        profiles.get("7")
    read.return_value = AuthorDetails(
        "7", "Ana", "Primer", datetime(2025, 1, 1), False, None, 0, ()
    )
    assert profiles.get("7").largest_catch is None
    record.assert_not_called()


def test_record_is_independent_of_page_and_failure_is_not_an_empty_record():
    details = AuthorDetails(
        "7", "Ana", "Primer", datetime(2025, 1, 1), False, None, 1, ()
    )
    read, record = (
        Mock(return_value=details),
        Mock(side_effect=Unavailable("Nedostupno")),
    )
    with pytest.raises(Unavailable):
        AuthorProfiles(read, record).get("7", 2, 20)
    read.assert_called_once_with(7, 2, 20)
    record.assert_called_once_with(7)
