"""Application limits for catch records and the forecast response contract."""

from datetime import date
from decimal import Decimal

from backend.services.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE, MAX_PAGE_SIZE

CATCH_WRITE_ROLES = ("fisher", "author")
CATCH_READ_ROLES = (*CATCH_WRITE_ROLES, "admin")
CATCH_FIRST_PAGE = 1
CATCH_PAGE_SIZE = DEFAULT_PAGE_SIZE
CATCH_MAX_PAGE_SIZE = MAX_PAGE_SIZE
CATCH_MAX_PAGE = MAX_PAGE

CATCH_MEASUREMENTS = {
    "weight_kg": (Decimal("0.001"), Decimal("99999.999")),
    "length_cm": (Decimal("0.01"), Decimal("99999.99")),
}
CATCH_MIN_DATE = date(1000, 1, 1)
CATCH_MEASUREMENT_TEXT_LIMIT = 32
CATCH_FIELDS = frozenset({"species_id", "weight_kg", "length_cm", "caught_on"})

FORECAST_RETRY_AFTER_SECONDS = 2
