"""Positive BIGINT UNSIGNED identifiers used by database-backed resources."""

from typing import Union

from backend.services.errors import ValidationError


ResourceId = Union[int, str]
MAX_RESOURCE_ID = 2**64 - 1


def is_resource_number(value: object) -> bool:
    return type(value) is int and 1 <= value <= MAX_RESOURCE_ID


def is_resource_id(value: object) -> bool:
    """Wire IDs must be canonical ASCII decimal strings."""
    return (
        type(value) is str
        and 1 <= len(value) <= 20
        and value.isascii()
        and value.isdecimal()
        and value[0] != "0"
        and is_resource_number(int(value))
    )


def parse_resource_id(value: ResourceId, field: str) -> int:
    if not (is_resource_number(value) or is_resource_id(value)):
        raise ValidationError(
            "Identifikator nije ispravan.",
            {field: "Očekivan je pozitivan BIGINT UNSIGNED identifikator."},
        )
    return int(value)
