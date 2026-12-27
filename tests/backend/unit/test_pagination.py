from datetime import datetime, timedelta, timezone

import pytest
from flask import Flask

from backend.api.pagination import account_pagination, page_number
from backend.api.timestamps import utc_timestamp
from backend.services.errors import ValidationError
from backend.services.pagination import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE,
    MAX_PAGE_SIZE,
    validate_account_page,
    validate_page,
)


@pytest.mark.parametrize("filter_name", [None, "role", "status"])
def test_account_query_defaults_and_allowed_filters(filter_name):
    app = Flask(__name__)
    with app.test_request_context("/"):
        assert account_pagination(filter_name) == (1, DEFAULT_PAGE_SIZE)
    query = {"page": "2", "page_size": "50"}
    if filter_name:
        query[filter_name] = "all"
    with app.test_request_context("/", query_string=query):
        assert account_pagination(filter_name) == (2, 50)


@pytest.mark.parametrize(
    "query",
    ["page=01", "page=0", "page=1&page=2", "role=a&role=b", "status=all", "page=٢"],
)
def test_admin_users_rejects_bad_query_parameters(query):
    with Flask(__name__).test_request_context(f"/?{query}"):
        with pytest.raises(ValidationError):
            account_pagination("role")


def test_location_page_syntax_and_limits_are_distinct_from_account_pages():
    with Flask(__name__).test_request_context("/?page=002&page=3"):
        assert page_number("page", 1) == 2
        assert page_number("page_size", DEFAULT_PAGE_SIZE) == DEFAULT_PAGE_SIZE
    validate_page(MAX_PAGE, MAX_PAGE_SIZE)
    with pytest.raises(ValidationError):
        validate_account_page(MAX_PAGE, MAX_PAGE_SIZE)
    for page, size in [(0, 1), (MAX_PAGE + 1, 1), (1, MAX_PAGE_SIZE + 1)]:
        with pytest.raises(ValidationError):
            validate_page(page, size)


def test_utc_timestamps_convert_offsets_and_preserve_requested_precision():
    local = datetime(2026, 12, 20, 1, 2, 3, 456000)
    assert utc_timestamp(local) == "2026-12-20T01:02:03Z"
    aware = local.replace(tzinfo=timezone(timedelta(hours=2)))
    assert utc_timestamp(aware, timespec="auto") == "2026-12-19T23:02:03.456000Z"
