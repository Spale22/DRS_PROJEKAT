"""Page limits and validation shared by list services."""

from backend.services.errors import ValidationError


DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
MAX_PAGE = (2**63 - 1) // MAX_PAGE_SIZE + 1


def validate_page(page: int, page_size: int) -> None:
    if type(page) is not int or not 1 <= page <= MAX_PAGE:
        raise ValidationError(
            "Paginacija nije ispravna.",
            {"page": f"Stranica mora biti ceo broj od 1 do {MAX_PAGE}."},
        )
    if type(page_size) is not int or not 1 <= page_size <= MAX_PAGE_SIZE:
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
