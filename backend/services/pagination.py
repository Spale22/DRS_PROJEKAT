"""Page limits and validation shared by list services."""

from backend.services.errors import ValidationError


DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
MAX_PAGE = (2**63 - 1) // MAX_PAGE_SIZE + 1


def is_valid_page(page: object) -> bool:
    return type(page) is int and 1 <= page <= MAX_PAGE


def is_valid_page_size(page_size: object) -> bool:
    return type(page_size) is int and 1 <= page_size <= MAX_PAGE_SIZE


def validate_page(page: int, page_size: int) -> None:
    if not is_valid_page(page):
        raise ValidationError(
            "Paginacija nije ispravna.",
            {"page": f"Stranica mora biti ceo broj od 1 do {MAX_PAGE}."},
        )
    if not is_valid_page_size(page_size):
        raise ValidationError(
            "Paginacija nije ispravna.",
            {"page_size": f"Veličina stranice mora biti od 1 do {MAX_PAGE_SIZE}."},
        )


def validate_account_page(page: int, page_size: int) -> None:
    if (
        type(page) is not int
        or not 1 <= page <= 1_000_000
        or type(page_size) is not int
        or not 1 <= page_size <= 50
    ):
        raise ValidationError("Paginacija nije ispravna.")
