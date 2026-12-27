"""Parse list query parameters while preserving each API's accepted syntax."""

import re

from flask import request

from backend.services.errors import ValidationError
from backend.services.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE


def page_number(name: str, default: int) -> int:
    raw = request.args.get(name)
    if raw is None:
        return default
    if not raw.isascii() or not raw.isdecimal():
        raise ValidationError(
            "Paginacija nije ispravna.",
            {name: "Vrednost mora biti pozitivan ceo broj."},
        )
    digits = raw.lstrip("0") or "0"
    if len(digits) > len(str(MAX_PAGE)):
        raise ValidationError(
            "Paginacija nije ispravna.", {name: "Vrednost je prevelika."}
        )
    return int(digits)


def account_pagination(filter_name: str | None = None) -> tuple[int, int]:
    allowed = {"page", "page_size"}
    if filter_name:
        allowed.add(filter_name)
    if set(request.args) - allowed or any(
        len(request.args.getlist(key)) != 1 for key in request.args
    ):
        raise ValidationError(
            "Parametri liste nisu ispravni."
            if filter_name
            else "Paginacija nije ispravna."
        )
    page = request.args.get("page", "1")
    size = request.args.get("page_size", str(DEFAULT_PAGE_SIZE))
    if any(re.fullmatch(r"[1-9][0-9]{0,6}", value) is None for value in (page, size)):
        raise ValidationError("Paginacija nije ispravna.")
    return int(page), int(size)
